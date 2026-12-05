"""to_scenario: derivation arithmetic, gaps stay missing, ground truth never reaches the scenario document."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from to_scenario import convert

HEAD = "time,frontend-rps,frontend-success_rate,frontend-p50latency,frontend-p90latency,cart-rps,cart-success_rate,cart-p90latency"


def make_case(root: Path) -> Path:
    case = root / "boutique" / "codedefect" / "7"
    (case / "raw_data").mkdir(parents=True)
    (case / "metadata.json").write_text(json.dumps({"query": "Service Availability Disruption.",
                                                    "result": {"root_cause": "code_secret_label", "fault_object": "app/cart"}}))
    rows = ["2026-05-18 10:00:00,0,0,0,0,0,0,0"]  # warm-up row: dropped
    rows += [f"2026-05-18 10:00:{5 * i:02d},2,0.5,10,900,1,1.0,5" for i in range(1, 11)]
    rows += ["2026-05-18 10:00:55,,,,,,,"]  # gap: no rows, not zero traffic
    (case / "raw_data/metrics.csv").write_text("\n".join([HEAD, *rows]), encoding="utf-8")
    (case / "raw_data/alert.json").write_text(json.dumps({"alerts": [{"entry_service": "frontend", "url": "/cart",
                                                                      "occurrences": 4, "raw_error": "503"}]}))
    (case / "raw_data/logs.json").write_text(json.dumps({"cart": [
        '2026-05-18T10:00:20.1+08:00 {"severity":"error","message":"boom"}',
        '2026-05-18T10:00:21.1+08:00 {"severity":"info","message":"fine"}',
    ]}))
    return case


def test_convert(tmp_path):
    slug, doc, index = convert(make_case(tmp_path))
    assert slug == "cob-boutique-codedefect-7"
    rows = doc["request_observations"]["rows"]
    assert len(rows) == 10 * 10  # 10 buckets x round(2 rps x 5 s)
    assert sum(r[3] == "error" for r in rows) == 50  # success_rate 0.5
    assert {r[7] for r in rows} == {10, 900}  # p50, every tenth p90
    assert doc["window"]["start"] == "2026-05-18T10:00:05+08:00"  # offset from the kubelet log prefix
    assert [line["message"] for line in doc["log_lines"]] == ['{"severity":"error","message":"boom"}']
    errs = {m["labels"]["service"]: m["value"] for m in doc["metric_series"] if m["name"] == "http_requests_errors_total"}
    assert errs == {"frontend": 50, "cart": 0}
    assert doc["trace_spans"] == [] and doc["config_revisions"] == []  # absent in the source: nothing invented
    assert "1 of 11 buckets had a missing" in " ".join(doc["notes"])
    assert "code_secret_label" not in json.dumps(doc) and index["ground_truth"]["root_cause"] == "code_secret_label"
