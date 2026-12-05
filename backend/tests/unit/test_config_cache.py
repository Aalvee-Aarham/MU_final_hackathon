"""config_yaml.load caches the parsed file keyed by its modification time: an edited file is re-read at once, and a
caller mutating the returned dict never changes what the next caller gets. Decision state (kill switch, approvals,
config versions) is never cached; it stays in PostgreSQL."""

from __future__ import annotations

import os

from ops.adapters import config_yaml


def test_edit_is_picked_up_and_returned_dicts_are_independent(tmp_path):
    f = tmp_path / "demo.yaml"
    f.write_text("a: 1\nnested: {b: 2}\n", encoding="utf-8")
    first = config_yaml.load("demo", tmp_path)
    first["nested"]["b"] = 999  # a careless caller
    assert config_yaml.load("demo", tmp_path) == {"a": 1, "nested": {"b": 2}}
    f.write_text("a: 2\nnested: {b: 3}\n", encoding="utf-8")
    st = f.stat()
    os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))  # coarse-mtime filesystems: force a new mtime
    assert config_yaml.load("demo", tmp_path) == {"a": 2, "nested": {"b": 3}}


def test_non_mapping_is_still_rejected(tmp_path):
    (tmp_path / "bad.yaml").write_text("- 1\n- 2\n", encoding="utf-8")
    try:
        config_yaml.load("bad", tmp_path)
    except TypeError as exc:
        assert "mapping" in str(exc)
    else:
        raise AssertionError("a list config must be refused")
