"""HTTP identity. AUTH_MODE=demo (default): the X-Demo-User / X-Demo-Role headers of the demo role selector.
AUTH_MODE=oidc: `Authorization: Bearer <JWT>` from an OpenID Connect provider (Keycloak, Entra ID, Okta, Auth0...).

The token is verified here and nowhere else: signature against the provider's published keys (OIDC_JWKS_URL; RS256
or ES256 only, never HS256 or none), issuer (OIDC_ISSUER), audience (OIDC_AUDIENCE) and expiry. The user is a claim
(config/auth.yaml oidc.user_claim); the role comes from the first group in oidc.role_map that the token carries. Only
human roles can be mapped (the agent and system act through the worker, never over HTTP); demo headers are ignored.
"""

from __future__ import annotations

import functools
import os
from typing import Any

import jwt

from ops.adapters import config_yaml
from ops.domain.capabilities import HUMAN_ROLES, Actor
from ops.domain.errors import DomainError

ALGORITHMS = ["RS256", "ES256"]


def mode() -> str:
    return os.environ.get("AUTH_MODE", "demo")


@functools.lru_cache(maxsize=4)
def _jwks(url: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(url, cache_keys=True, lifespan=300)  # keys cached and refreshed on rotation


def _signing_key(token: str) -> Any:
    url = os.environ.get("OIDC_JWKS_URL")
    if not url:
        raise DomainError("DEGRADED_DEPENDENCY", "OIDC is on but OIDC_JWKS_URL is not set")
    return _jwks(url).get_signing_key_from_jwt(token).key


def _settings() -> dict[str, Any]:
    cfg = (config_yaml.load("auth").get("oidc") or {}) if (config_yaml.CONFIG_DIR / "auth.yaml").exists() else {}
    role_map = dict(cfg.get("role_map") or {})
    bad = {g: m for g, m in role_map.items() if (m or {}).get("role") not in HUMAN_ROLES}
    if bad:
        raise DomainError("DEGRADED_DEPENDENCY", "config/auth.yaml maps a group to a non-human role", str(sorted(bad)))
    return {
        "user_claim": str(cfg.get("user_claim") or "preferred_username"),
        "roles_claim": str(cfg.get("roles_claim") or "groups"),
        "role_map": role_map,
    }


def _unauthenticated(why: str) -> DomainError:
    return DomainError(
        "UNAUTHENTICATED", f"invalid or missing bearer token: {why}", "Sign in with the identity provider"
    )


def actor_from_bearer(authorization: str | None) -> Actor:
    if not authorization or not authorization.startswith("Bearer "):
        raise _unauthenticated("no bearer token")
    token = authorization.removeprefix("Bearer ").strip()
    issuer, audience = os.environ.get("OIDC_ISSUER"), os.environ.get("OIDC_AUDIENCE")
    if not issuer or not audience:
        raise DomainError("DEGRADED_DEPENDENCY", "OIDC is on but OIDC_ISSUER / OIDC_AUDIENCE are not set")
    try:
        if jwt.get_unverified_header(token).get("alg") not in ALGORITHMS:
            raise _unauthenticated("algorithm not allowed")
        claims = jwt.decode(
            token,
            _signing_key(token),
            algorithms=ALGORITHMS,
            audience=audience,
            issuer=issuer,
            options={"require": ["exp", "iss", "aud"]},
        )
    except jwt.PyJWTError as exc:
        raise _unauthenticated(type(exc).__name__) from exc
    s = _settings()
    user = claims.get(s["user_claim"]) or claims.get("email") or claims.get("sub")
    groups = claims.get(s["roles_claim"]) or []
    groups = [groups] if isinstance(groups, str) else list(groups)
    for group, mapping in s["role_map"].items():  # first match in config order wins
        if group in groups:
            return Actor(str(user), str(mapping["role"]), mapping.get("service"))
    raise DomainError(
        "FORBIDDEN_ROLE", f"{user} has no CHA-BAGAN role", "Ask an admin to add your group in config/auth.yaml"
    )
