"""Real login (OIDC bearer tokens), AUTH_MODE=oidc. The API verifies the JWT signature with the identity provider's
published keys (RS256/ES256 only), and its issuer, audience and expiry; the role comes from a groups claim mapped in
config/auth.yaml. Demo headers are ignored, a token can never grant the agent or system role, and an unmapped group
can do nothing. The IdP signing key is a locally generated RSA key injected in place of the JWKS fetch."""

from __future__ import annotations

import time
from datetime import UTC, datetime

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from support.memory_store import MemoryStore

from ops.adapters import policy_config
from ops.adapters.clock import FixedClock
from ops.entrypoints import auth, bootstrap
from ops.entrypoints.api import app

client = TestClient(app)
ISS, AUD = "https://idp.example.test/realms/ops", "cha-bagan-api"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER = rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture(autouse=True)
def oidc(monkeypatch):
    monkeypatch.setenv("AUTH_MODE", "oidc")
    monkeypatch.setenv("OIDC_ISSUER", ISS)
    monkeypatch.setenv("OIDC_AUDIENCE", AUD)
    monkeypatch.setenv("OIDC_JWKS_URL", "https://idp.example.test/jwks")
    monkeypatch.setattr(auth, "_signing_key", lambda token: KEY.public_key())
    s = bootstrap.build(MemoryStore(), FixedClock(datetime(2026, 12, 4, 4, 0, tzinfo=UTC)), policy_config.load())
    bootstrap.override(s)
    yield
    bootstrap.override(None)


def token(groups=("cha-bagan-sre",), key=KEY, alg="RS256", **over):
    now = int(time.time())
    claims = {
        "iss": ISS,
        "aud": AUD,
        "sub": "u-1",
        "preferred_username": "alice",
        "groups": list(groups),
        "iat": now,
        "exp": now + 300,
        **over,
    }
    return {"Authorization": f"Bearer {jwt.encode(claims, key, algorithm=alg)}"}


def test_valid_token_maps_group_to_role():
    assert client.get("/incidents", headers=token()).status_code == 200
    who = client.get("/auth/me", headers=token(groups=["cha-bagan-platform"])).json()
    assert who == {"user": "alice", "role": "platform", "service": None, "mode": "oidc"}


def test_owner_group_carries_its_service():
    who = client.get("/auth/me", headers=token(groups=["cha-bagan-owner-payments"])).json()
    assert (who["role"], who["service"]) == ("owner", "payments-api")


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"X-Demo-User": "alice", "X-Demo-Role": "platform"},  # demo headers are ignored in oidc mode
        {"Authorization": "Bearer not-a-jwt"},
        {"Authorization": "Basic YWxpY2U6cHc="},
    ],
)
def test_missing_or_malformed_credentials_are_401(headers):
    r = client.get("/incidents", headers=headers)
    assert r.status_code == 401 and r.json()["error"] == "UNAUTHENTICATED"


@pytest.mark.parametrize(
    "bad",
    [
        {"exp": int(time.time()) - 10},
        {"aud": "someone-else"},
        {"iss": "https://evil.example.test"},
    ],
)
def test_expired_wrong_audience_or_issuer_is_401(bad):
    assert client.get("/incidents", headers=token(**bad)).status_code == 401


def test_wrong_signing_key_and_weak_algorithms_are_refused():
    assert client.get("/incidents", headers=token(key=OTHER)).status_code == 401
    hs = jwt.encode(
        {
            "iss": ISS,
            "aud": AUD,
            "preferred_username": "x",
            "groups": ["cha-bagan-platform"],
            "exp": int(time.time()) + 60,
        },
        "a-shared-secret-long-enough-for-hs256",
        algorithm="HS256",
    )
    assert client.get("/incidents", headers={"Authorization": f"Bearer {hs}"}).status_code == 401
    none = jwt.encode({"iss": ISS, "aud": AUD, "groups": ["cha-bagan-platform"]}, None, algorithm="none")
    assert client.get("/incidents", headers={"Authorization": f"Bearer {none}"}).status_code == 401


def test_unmapped_group_is_403_and_a_token_never_grants_agent_or_system():
    r = client.get("/incidents", headers=token(groups=["random-group"]))
    assert r.status_code == 403 and r.json()["error"] == "FORBIDDEN_ROLE"
    assert client.get("/incidents", headers=token(groups=["agent", "system"])).status_code == 403


def test_role_rules_still_apply_with_real_identities():
    body = {"on": True, "rationale": "drill"}
    assert (
        client.post("/control/kill-switch", json=body, headers=token(groups=["cha-bagan-manager"])).status_code == 403
    )
    assert client.post("/control/kill-switch", json=body, headers=token()).status_code == 200


def test_config_edit_uses_the_verified_identity_not_headers():
    spoof = {**token(groups=["cha-bagan-manager"]), "X-Demo-Role": "sre", "X-Demo-User": "mallory"}
    r = client.patch("/slo/config", json={"objective": 0.99, "rationale": "x"}, headers=spoof)
    assert r.status_code == 403  # the manager's token decides; the spoofed sre header does not
