"""GitHub GitOps adapter (roadmap #3): the GitOps port over the GitHub REST API, the hosted twin of the local bare
repository in `gitpr`. Same field-level patch rules (only intended fields, each only if main still holds the expected
value; a later change is preserved), plus a real pull request.

- seed: a no-op. A real repository is never seeded or rewritten; main must already hold the desired-state file.
- ci: GitHub's combined commit status for the branch head AND our own checks (one file, YAML parses, only intended
  fields changed). A pending status is reported as pending, not as a failure.
- merge: through the PR merge API, pinned to the reviewed head SHA (GitHub refuses if the branch moved); never forced.
- errors: any HTTP failure is DEGRADED_DEPENDENCY with the status code; the token is never echoed.
"""

from __future__ import annotations

import base64
import difflib
import hashlib
from collections.abc import Mapping, Sequence
from typing import Any

import httpx
import yaml

from ops.adapters.remediation.gitpr import SPEC, _dump, _get, _set, leaves
from ops.domain.errors import DomainError


class GitHubRepo:
    def __init__(
        self,
        repo: str,
        token: str,
        base: str = "main",
        api: str = "https://api.github.com",
        client: httpx.Client | None = None,
    ) -> None:
        self.repo, self.base = repo, base
        self.http = client or httpx.Client(base_url=api, timeout=15)
        self.headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    # ---- plumbing ---------------------------------------------------------------------------------------------

    def _req(self, method: str, path: str, ok: tuple[int, ...] = (200, 201), **kw: Any) -> httpx.Response | None:
        """One API call; returns None for 404/422 when the caller allows it, raises DEGRADED_DEPENDENCY otherwise."""
        try:
            r = self.http.request(method, f"/repos/{self.repo}{path}", headers=self.headers, **kw)
        except httpx.HTTPError as exc:
            raise DomainError("DEGRADED_DEPENDENCY", f"GitHub unreachable ({type(exc).__name__})") from exc
        if r.status_code in (404, 422) and 404 in ok:  # "missing" is an answer only where the caller allows it
            return None
        if r.status_code in ok:
            return r
        msg = str((r.json() if r.content else {}).get("message", ""))[:200] if r.content else ""
        raise DomainError("DEGRADED_DEPENDENCY", f"GitHub {method} {path.split('?')[0]} returned {r.status_code}", msg)

    def _file(self, path: str, ref: str) -> tuple[str, str] | None:
        r = self._req("GET", f"/contents/{path}", (200, 404), params={"ref": ref})
        if r is None:
            return None
        body = r.json()
        return base64.b64decode(body["content"]).decode(), body["sha"]

    def _ref_sha(self, branch: str) -> str | None:
        r = self._req("GET", f"/git/ref/heads/{branch}", (200, 404))
        return r.json()["object"]["sha"] if r is not None else None

    def _pr(self, branch: str) -> dict[str, Any] | None:
        owner = self.repo.split("/")[0]
        r = self._req("GET", "/pulls", params={"head": f"{owner}:{branch}", "state": "all", "base": self.base})
        prs = r.json() if r is not None else []
        return prs[0] if prs else None

    # ---- GitOps port ------------------------------------------------------------------------------------------

    def seed(self, history: Sequence[Mapping[str, Any]]) -> None:
        return None  # never write history into a real repository

    def head_values(self, target: Mapping[str, Any], fields: Sequence[str]) -> dict[str, str | None]:
        got = self._file(target["path"], self.base)
        doc = (yaml.safe_load(got[0]) or {}) if got else {}
        return {f: _get(doc, f) for f in fields}

    def patch(self, target: Mapping[str, Any], changes: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        got = self._file(target["path"], self.base)
        if got is None:
            raise DomainError("NOT_FOUND", f"{target['path']} is not on {self.repo}@{self.base}")
        old_text = got[0]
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
            "base_sha": self._ref_sha(self.base),
            "content": new_text,
            "diff": diff,
            "diff_digest": hashlib.sha256(f"{target['path']}\n{diff}".encode()).hexdigest(),
            "changed": changed,
            "preserved": preserved,
            "already": already,
            "untouched": untouched,
        }

    def _last_commit(self, path: str) -> dict[str, str]:
        r = self._req("GET", "/commits", params={"path": path, "sha": self.base, "per_page": 1})
        c = (r.json() if r is not None else [{}])[0] or {}
        commit = c.get("commit") or {}
        return {
            "sha": str(c.get("sha", ""))[:7],
            "author": (commit.get("author") or {}).get("email", ""),
            "subject": str(commit.get("message", "")).splitlines()[0] if commit.get("message") else "",
        }

    def branch_sha(self, branch: str) -> str | None:
        return self._ref_sha(branch)

    def push_branch(self, branch: str, target: Mapping[str, Any], content: str, message: str) -> dict[str, Any]:
        existing = self._ref_sha(branch)
        if existing is None:
            base_sha = self._ref_sha(self.base)
            self._req("POST", "/git/refs", (201,), json={"ref": f"refs/heads/{branch}", "sha": base_sha})
            current = self._file(target["path"], branch)
            put = {
                "message": message,
                "branch": branch,
                "content": base64.b64encode(content.encode()).decode(),
                **({"sha": current[1]} if current else {}),
            }
            self._req("PUT", f"/contents/{target['path']}", (200, 201), json=put)
        pr = self._pr(branch)
        if pr is None:
            title, _, body = message.partition("\n")
            r = self._req(
                "POST", "/pulls", (201,), json={"title": title, "head": branch, "base": self.base, "body": body.strip()}
            )
            pr = r.json() if r is not None else {}
        return {
            "branch": branch,
            "sha": self._ref_sha(branch),
            "created": existing is None,
            "pr_number": pr.get("number"),
            "pr_url": pr.get("html_url"),
            "provenance": f"github pull request ({self.repo})",
        }

    def ci(self, branch: str, target: Mapping[str, Any], intended: Sequence[str]) -> dict[str, Any]:
        r = self._req("GET", f"/compare/{self.base}...{branch}")
        files = [f["filename"] for f in (r.json() if r is not None else {}).get("files") or []]
        checks: list[dict[str, Any]] = [
            {"name": "path_allowlist", "passed": files == [target["path"]], "detail": files}
        ]
        b_text = (self._file(target["path"], branch) or ("", ""))[0]
        m_text = (self._file(target["path"], self.base) or ("", ""))[0]
        try:
            b, m = leaves(yaml.safe_load(b_text) or {}), leaves(yaml.safe_load(m_text) or {})
            checks.append({"name": "yaml_parses", "passed": True, "detail": "ok"})
        except yaml.YAMLError as exc:
            checks.append({"name": "yaml_parses", "passed": False, "detail": str(exc)[:200]})
            return {"passed": False, "checks": checks, "provenance": "github + local checks"}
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
        st = self._req("GET", f"/commits/{branch}/status")
        status = st.json() if st is not None else {}
        state, count = status.get("state"), int(status.get("total_count") or 0)
        gh_state = "none configured" if count == 0 else state
        checks.append({"name": "github_status", "passed": count == 0 or state == "success", "detail": gh_state})
        pending = count > 0 and state == "pending"
        return {
            "passed": all(c["passed"] for c in checks),
            "pending": pending,
            "checks": checks,
            "provenance": "github + local checks",
        }

    def merge(self, branch: str, message: str) -> dict[str, Any]:
        pr = self._pr(branch)
        if pr is None:
            raise DomainError("NOT_FOUND", f"no pull request for branch {branch}")
        if pr.get("merged") or pr.get("merge_commit_sha") and pr.get("state") == "closed":
            return {"merge_sha": pr.get("merge_commit_sha"), "already": True, "pr_url": pr.get("html_url")}
        head = (pr.get("head") or {}).get("sha") or self._ref_sha(branch)
        r = self._req(
            "PUT",
            f"/pulls/{pr['number']}/merge",
            (200,),
            json={"merge_method": "merge", "commit_title": message, "sha": head},
        )
        return {
            "merge_sha": (r.json() if r is not None else {}).get("sha"),
            "already": False,
            "pr_url": pr.get("html_url"),
        }

    def delete_branch(self, branch: str) -> bool:
        return self._req("DELETE", f"/git/refs/heads/{branch}", (204, 404)) is not None
