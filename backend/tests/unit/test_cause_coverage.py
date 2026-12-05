"""Does the confirmed cause explain all the impact? (fixes the "agent misses a second fault and calls the rest healthy"
failure mode). A failing service is explained when a fault in the cause's service can surface on it along the call
graph (impact flows from callee toward callers, never sideways). Anything left over is a possible second fault; an
unmappable cause or no recorded impact is `unknown`, never "all explained"."""

from __future__ import annotations

from ops.domain import coverage
from ops.domain.topology import Directory

DIR = Directory.from_config(
    {
        "services": [
            {"id": s, "owner": "T"}
            for s in ("gateway-edge", "payments-api", "ledger-service", "kyc-service", "notification-service")
        ],
        "edges": [
            ["gateway-edge", "payments-api"],
            ["payments-api", "ledger-service"],
            ["payments-api", "kyc-service"],
        ],
        "ownership": {"payments-api": {"flag_prefixes": ["payments."], "configmaps": ["payments-cfg"], "images": []}},
    }
)


def target(kind, name):
    return {"kind": kind, "name": name}


def test_cause_upstream_of_every_failing_service_explains_all():
    c = coverage.assess(
        {"gateway-edge", "payments-api", "ledger-service"}, target("DestinationRule", "ledger-service"), DIR
    )
    assert c["status"] == "explained" and c["unexplained"] == [] and c["cause_service"] == "ledger-service"


def test_a_failure_the_cause_cannot_reach_is_a_possible_second_fault():
    c = coverage.assess(
        {"payments-api", "ledger-service", "kyc-service"}, target("DestinationRule", "ledger-service"), DIR
    )
    assert c["status"] == "possible_second_fault"
    assert c["unexplained"] == ["kyc-service"]  # a sibling of the cause: not reachable toward the edge
    assert "kyc-service" in c["note"] and "second" in c["note"]


def test_an_unrelated_service_failing_is_never_explained_by_shared_owner_or_namespace():
    c = coverage.assess({"payments-api", "notification-service"}, target("Deployment", "payments-api"), DIR)
    assert c["unexplained"] == ["notification-service"]


def test_cause_mapped_through_flag_and_configmap_ownership():
    assert coverage.assess({"gateway-edge"}, target("FeatureFlag", "payments.new-router"), DIR)["status"] == "explained"
    assert (
        coverage.assess({"payments-api"}, target("ConfigMap", "payments-cfg"), DIR)["cause_service"] == "payments-api"
    )


def test_unknown_is_never_reported_as_explained():
    no_impact = coverage.assess(set(), target("DestinationRule", "ledger-service"), DIR)
    assert no_impact["status"] == "unknown" and "impact" in no_impact["note"]
    unmapped = coverage.assess({"payments-api"}, target("EnvoyFilter", "mystery"), DIR)
    assert unmapped["status"] == "unknown" and unmapped["cause_service"] is None
    no_cause = coverage.assess({"payments-api"}, None, DIR)
    assert no_cause["status"] == "unknown"


def test_failing_services_outside_the_directory_are_listed_not_dropped():
    c = coverage.assess({"payments-api", "ghost-svc"}, target("Deployment", "payments-api"), DIR)
    assert c["outside_directory"] == ["ghost-svc"] and c["status"] == "possible_second_fault"
