"""Git-native remediation adapter (R11, D15): a real local bare repository driven by the `git` CLI.

`runtime/gitops/infra-mesh.git` is the desired-state repository, seeded from the stored change history so that HEAD
holds the current (bad) value; `runtime/gitops/work/` is our working clone. It never touches the organizer repository
or any remote. Every operation is idempotent so the saga can resume by inspection after a crash: a branch that already
exists is reused, a merge that already happened is reported, and nothing is ever force-pushed.

Edits are field-level: the YAML is parsed, only the intended fields are set (each only if HEAD still holds the
expected value), and every other leaf is compared before and after. A plain `git revert` is never used: it would
erase later, unrelated changes to the same object.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import os
import subprocess
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

import yaml

from ops.domain.errors import DomainError

SPEC = "spec"
_ENV_KEEP = ("PATH", "HOME", "LANG", "LC_ALL", "SYSTEMROOT", "TMPDIR")


def _scalar(value: Any) -> Any:
    s = str(value)
    return int(s) if s.lstrip("-").isdigit() else s


def _get(doc: Mapping[str, Any], dotted: str) -> Any:
    node: Any = doc.get(SPEC, {})
    for part in dotted.split("."):
        if not isinstance(node, Mapping) or part not in node:
            return None
        node = node[part]
    return None if node is None else str(node)


def _set(doc: dict[str, Any], dotted: str, value: Any) -> None:
    node = doc.setdefault(SPEC, {})
    parts = dotted.split(".")
    for part in parts[:-1]:
        node = node.setdefault(part, {})
    node[parts[-1]] = _scalar(value)


def leaves(node: Any, prefix: str = "") -> dict[str, str]:
    if isinstance(node, Mapping):
        out: dict[str, str] = {}
        for k, v in node.items():
            out.update(leaves(v, f"{prefix}.{k}" if prefix else str(k)))
        return out
    return {prefix: json.dumps(node, sort_keys=True)}


def _dump(doc: Mapping[str, Any]) -> str:
    return yaml.safe_dump(dict(doc), sort_keys=False, default_flow_style=False)


class GitRepo:
    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.bare = self.root / "infra-mesh.git"
        self.work = self.root / "work"

    # ---- plumbing ---------------------------------------------------------------------------------------------

    def _git(
        self, *args: str, cwd: Path | None = None, env: Mapping[str, str] | None = None, check: bool = True
    ) -> str:
        base = {k: v for k, v in os.environ.items() if k in _ENV_KEEP}
        base.update(
            {
                "GIT_CONFIG_NOSYSTEM": "1",
                "GIT_TERMINAL_PROMPT": "0",
                "GIT_AUTHOR_NAME": "cha-bagan-ops",
                "GIT_AUTHOR_EMAIL": "cha-bagan-ops@localhost",
                "GIT_COMMITTER_NAME": "cha-bagan-ops",
                "GIT_COMMITTER_EMAIL": "cha-bagan-ops@localhost",
            }
        )
        base.update(env or {})
        cmd = [
            "git",
            "-c",
            "commit.gpgsign=false",
            "-c",
            "init.defaultBranch=main",
            "-c",
            "core.hooksPath=/dev/null",
            *args,
        ]
        proc = subprocess.run(cmd, cwd=cwd or self.work, env=base, capture_output=True, text=True, check=False)
        if check and proc.returncode != 0:
            raise DomainError("DEGRADED_DEPENDENCY", f"git {args[0]} failed", proc.stderr.strip()[-400:])
        return proc.stdout.strip()

    def ready(self) -> bool:
        return (self.bare / "HEAD").exists() and (self.work / ".git").exists()

    def _sync(self) -> None:
        self._git("fetch", "--prune", "origin")

    def _main_file(self, path: str) -> str | None:
        out = subprocess.run(
            ["git", "show", f"origin/main:{path}"], cwd=self.work, capture_output=True, text=True, check=False
        )
        return out.stdout if out.returncode == 0 else None

    # ---- seeding from stored change history -------------------------------------------------------------------

    def seed(self, revisions: Iterable[Mapping[str, Any]]) -> None:
        """Build history from change records {path, kind, name, field, previous, current, commit, principal,
        committed_at, message}. The first state of each field is its earliest `previous` value. Idempotent."""
        if self.ready():
            return
        revs = sorted(revisions, key=lambda r: (r["committed_at"], r["commit"]))
        if not revs:
            raise ValueError("no change history to seed the desired-state repository from")
        self.root.mkdir(parents=True, exist_ok=True)
        self._git("init", "--bare", str(self.bare), cwd=self.root)
        self._git("clone", str(self.bare), str(self.work), cwd=self.root)
        docs: dict[str, dict[str, Any]] = {}
        for r in revs:
            doc = docs.setdefault(
                r["path"],
                {
                    "apiVersion": "networking.istio.io/v1",
                    "kind": r.get("kind"),
                    "metadata": {"name": r.get("name")},
                    SPEC: {"host": r.get("name")},
                },
            )
            if _get(doc, r["field"]) is None and r.get("previous") is not None:
                _set(doc, r["field"], r["previous"])
        self._write_all(docs)
        self._commit("seed: desired state before the recorded change history", None, revs[0]["committed_at"])
        groups: dict[str, list[Mapping[str, Any]]] = {}
        for r in revs:
            groups.setdefault(r["commit"], []).append(r)
        for sha, rs in sorted(groups.items(), key=lambda kv: kv[1][0]["committed_at"]):
            for r in rs:
                _set(docs[r["path"]], r["field"], r["current"])
            self._write_all({r["path"]: docs[r["path"]] for r in rs})
            first = rs[0]
            msg = f"{first.get('message') or 'change'}\n\nOriginal-Commit: {sha}"
            if first.get("change_record"):
                msg += f"\nChange-Record: {first['change_record']}"
            self._commit(msg, first.get("principal"), first["committed_at"])
        self._git("push", "origin", "HEAD:refs/heads/main")
        self._sync()

    def _write_all(self, docs: Mapping[str, Mapping[str, Any]]) -> None:
        for path, doc in docs.items():
            f = self.work / path
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(_dump(doc), encoding="utf-8")
            self._git("add", path)

    def _commit(self, message: str, author: str | None, at: str) -> None:
        env = {"GIT_AUTHOR_DATE": at, "GIT_COMMITTER_DATE": at}
        if author:
            env.update(GIT_AUTHOR_NAME=author.split("@")[0], GIT_AUTHOR_EMAIL=author)
        self._git("commit", "--allow-empty", "-m", message, env=env)

    # ---- GitOps port ------------------------------------------------------------------------------------------

    def head_values(self, target: Mapping[str, Any], fields: Sequence[str]) -> dict[str, str | None]:
        self._sync()
        text = self._main_file(target["path"])
        doc = yaml.safe_load(text) if text else {}
        return {f: _get(doc or {}, f) for f in fields}

    def patch(self, target: Mapping[str, Any], changes: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        """Dry-run field-level patch against main. A field whose HEAD value is neither the expected current value
        nor already the desired value was changed after the cause: it is preserved, never overwritten."""
        self._sync()
        old_text = self._main_file(target["path"])
        if old_text is None:
            raise DomainError("NOT_FOUND", f"{target['path']} is not in the desired-state repository")
        doc = yaml.safe_load(old_text) or {}
        before = leaves(doc)
        changed, preserved, already = {}, {}, {}
        for c in changes:
            head = _get(doc, c["path"])
            if head == c["desired"]:
                already[c["path"]] = head
            elif head == c["expected_current"]:
                _set(doc, c["path"], c["desired"])
                changed[c["path"]] = {"from": head, "to": c["desired"]}
            else:
                preserved[c["path"]] = {
                    "head": head,
                    "expected": c["expected_current"],
                    "desired": c["desired"],
                    "last_commit": self._last_commit(target["path"]),
                }
        new_text = _dump(doc)
        diff = "".join(
            difflib.unified_diff(
                old_text.splitlines(True), new_text.splitlines(True), f"a/{target['path']}", f"b/{target['path']}"
            )
        )
        untouched = sorted(
            k for k, v in leaves(doc).items() if before.get(k) == v and k[len(SPEC) + 1 :] not in changed
        )
        return {
            "path": target["path"],
            "base_sha": self._git("rev-parse", "origin/main"),
            "content": new_text,
            "diff": diff,
            "diff_digest": hashlib.sha256(f"{target['path']}\n{diff}".encode()).hexdigest(),
            "changed": changed,
            "preserved": preserved,
            "already": already,
            "untouched": untouched,
        }

    def _last_commit(self, path: str) -> dict[str, str]:
        line = self._git("log", "-1", "--format=%h%x09%ae%x09%s", "origin/main", "--", path)
        sha, author, subject = (line.split("\t") + ["", "", ""])[:3]
        return {"sha": sha, "author": author, "subject": subject}

    def branch_sha(self, branch: str) -> str | None:
        out = self._git("ls-remote", "--heads", "origin", branch)
        return out.split()[0] if out else None

    def push_branch(self, branch: str, target: Mapping[str, Any], content: str, message: str) -> dict[str, Any]:
        existing = self.branch_sha(branch)
        if existing:
            return {"branch": branch, "sha": existing, "created": False}
        self._sync()
        self._git("checkout", "-q", "-B", branch, "origin/main")
        (self.work / target["path"]).write_text(content, encoding="utf-8")
        self._git("add", target["path"])
        self._git("commit", "-q", "-m", message)
        self._git("push", "-q", "origin", f"{branch}:refs/heads/{branch}")
        self._git("checkout", "-q", "--detach", "origin/main")
        return {"branch": branch, "sha": self.branch_sha(branch), "created": True}

    def ci(self, branch: str, target: Mapping[str, Any], intended: Sequence[str]) -> dict[str, Any]:
        """Simulated CI (labelled): path allowlist, YAML parses, only the intended fields changed, and every other
        field equals main's current value (so later emergency changes are preserved)."""
        self._sync()
        files = [f for f in self._git("diff", "--name-only", f"origin/main...origin/{branch}").splitlines() if f]
        checks = [{"name": "path_allowlist", "passed": files == [target["path"]], "detail": files}]
        branch_text = subprocess.run(
            ["git", "show", f"origin/{branch}:{target['path']}"],
            cwd=self.work,
            capture_output=True,
            text=True,
            check=False,
        ).stdout
        main_text = self._main_file(target["path"]) or ""
        try:
            b_doc, m_doc = yaml.safe_load(branch_text) or {}, yaml.safe_load(main_text) or {}
            checks.append({"name": "yaml_parses", "passed": True, "detail": "ok"})
        except yaml.YAMLError as exc:
            checks.append({"name": "yaml_parses", "passed": False, "detail": str(exc)[:200]})
            return {"passed": False, "checks": checks, "provenance": "simulated"}
        b, m = leaves(b_doc), leaves(m_doc)
        diff_fields = sorted(
            k[len(SPEC) + 1 :] if k.startswith(SPEC + ".") else k for k in set(b) | set(m) if b.get(k) != m.get(k)
        )
        unexpected = [f for f in diff_fields if f not in intended]
        checks.append(
            {
                "name": "only_intended_fields",
                "passed": not unexpected,
                "detail": {"changed": diff_fields, "unexpected": unexpected},
            }
        )
        return {"passed": all(c["passed"] for c in checks), "checks": checks, "provenance": "simulated"}

    def merge(self, branch: str, message: str) -> dict[str, Any]:
        self._sync()
        tip = self.branch_sha(branch)
        if tip is None:
            raise DomainError("NOT_FOUND", f"branch {branch} does not exist")
        merged = (
            subprocess.run(
                ["git", "merge-base", "--is-ancestor", tip, "origin/main"], cwd=self.work, check=False
            ).returncode
            == 0
        )
        if merged:
            return {"merge_sha": self._git("rev-parse", "origin/main"), "already": True}
        self._git("checkout", "-q", "--detach", "origin/main")
        self._git("merge", "-q", "--no-ff", "-m", message, f"origin/{branch}")
        self._git("push", "-q", "origin", "HEAD:refs/heads/main")  # fast-forward of main only; never forced
        self._sync()
        return {"merge_sha": self._git("rev-parse", "origin/main"), "already": False}

    def delete_branch(self, branch: str) -> bool:
        if self.branch_sha(branch) is None:
            return False
        self._git("push", "-q", "origin", "--delete", branch)
        return True

    def log(self, limit: int = 20) -> list[str]:
        self._sync()
        return self._git("log", f"-{limit}", "--format=%h %ae %s", "origin/main").splitlines()
