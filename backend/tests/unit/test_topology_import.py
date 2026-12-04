"""Topology discovery from traces (roadmap #8): service-to-service call edges derived from span records (a child span
whose parent is in another service; a CLIENT span's peer address), compared with config/topology.yaml. It proposes, it
never writes: every discovered edge cites span evidence, an unseen configured edge is "not observed" (never "wrong"),
and a peer that matches no known service is listed as unknown, not guessed from a similar name."""

from __future__ import annotations

from ops.domain import topology_import as ti


def span(sid, service, kind="SERVER", parent=None, peer=None):
    return {"id": f"S-{sid}", "span_id": sid, "parent_span_id": parent, "service": service, "kind": kind, "peer": peer}


SPANS = [
    span("a1", "gateway-edge", "CLIENT"),
    span("a2", "payments-api", "SERVER", parent="a1"),  # parent in another service -> gateway-edge -> payments-api
    span("a3", "payments-api", "CLIENT", parent="a2", peer="ledger-service"),  # peer -> payments-api -> ledger-service
    span("a4", "ledger-service", "SERVER", parent="a3"),  # also parent/child; same edge, counted twice
    span("a5", "payments-api", "INTERNAL", parent="a2"),  # same service: not an edge
    span("a6", "payments-api", "CLIENT", parent="a2", peer="kyc-service.payments.svc.cluster.local"),
    span("b1", "payments-api", "CLIENT", peer="payments-api"),  # a self call is not an edge
    span("b2", "payments-api", "CLIENT", peer="mystery-db"),  # peer not in the known services
]
KNOWN = {"gateway-edge", "payments-api", "ledger-service", "kyc-service", "fx-rates-service"}


def test_edges_come_from_parent_child_and_peer_with_counts_and_evidence():
    found = ti.derive(SPANS, KNOWN)
    edges = {(e["caller"], e["callee"]): e for e in found["edges"]}
    assert set(edges) == {
        ("gateway-edge", "payments-api"),
        ("payments-api", "ledger-service"),
        ("payments-api", "kyc-service"),
    }
    led = edges[("payments-api", "ledger-service")]
    assert led["observations"] == 2 and led["via"] == ["parent_child", "peer"]
    assert led["evidence"][:2] == ["S-a3", "S-a4"] and len(led["evidence"]) <= 3
    assert edges[("payments-api", "kyc-service")]["via"] == ["peer"]  # a cluster-local DNS name resolves to the service


def test_unmatched_peers_are_unknown_not_guessed():
    found = ti.derive(SPANS, KNOWN)
    assert found["unknown_peers"] == [{"peer": "mystery-db", "caller": "payments-api", "observations": 1}]
    assert all(e["callee"] != "mystery-db" for e in found["edges"])
    assert "payments-api-cache" not in KNOWN
    near = ti.derive([span("x", "payments-api", "CLIENT", peer="payments-api-cache")], KNOWN)
    assert near["edges"] == [] and near["unknown_peers"][0]["peer"] == "payments-api-cache"  # no fuzzy matching


def test_diff_against_configured_edges():
    configured = [("gateway-edge", "payments-api"), ("payments-api", "fx-rates-service"), ("fx-cache-warmer", "x")]
    d = ti.diff(configured, ti.derive(SPANS, KNOWN))
    assert [e["caller"] + ">" + e["callee"] for e in d["confirmed"]] == ["gateway-edge>payments-api"]
    assert {(e["caller"], e["callee"]) for e in d["new"]} == {
        ("payments-api", "ledger-service"),
        ("payments-api", "kyc-service"),
    }
    assert d["not_observed"] == [["fx-cache-warmer", "x"], ["payments-api", "fx-rates-service"]]
    assert "never" in d["note"] and "overwrit" in d["note"]


def test_proposed_yaml_lists_only_new_edges_and_is_labelled():
    d = ti.diff([("gateway-edge", "payments-api")], ti.derive(SPANS, KNOWN))
    text = ti.proposed_yaml(d)
    assert text.startswith("# PROPOSED")
    assert "[payments-api, ledger-service]" in text and "gateway-edge, payments-api" not in text


def test_otlp_spans_without_an_id_cite_their_span_id():
    """Spans loaded from OTLP carry span_id but no `id`; evidence must never be None (found on a real dataset)."""
    otlp = [
        {
            "span_id": "p1",
            "parent_span_id": None,
            "service": "payments-api",
            "kind": "CLIENT",
            "peer": "ledger-service",
        },
        {"span_id": "p2", "parent_span_id": "p1", "service": "ledger-service", "kind": "SERVER", "peer": None},
    ]
    (edge,) = ti.derive(otlp, KNOWN)["edges"]
    assert edge["evidence"] == ["p1", "p2"] and None not in edge["evidence"]


def test_no_spans_is_reported_as_no_data_not_as_an_empty_topology():
    found = ti.derive([], KNOWN)
    assert found["spans"] == 0 and found["status"] == "no_data" and found["edges"] == []
    d = ti.diff([("a", "b")], found)
    assert d["status"] == "no_data" and d["not_observed"] == []  # nothing observed means nothing can be "not observed"
