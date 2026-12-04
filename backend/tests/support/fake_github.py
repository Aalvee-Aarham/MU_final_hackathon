"""TEST-ONLY fake of the GitHub REST endpoints the GitHub GitOps adapter uses, served through httpx.MockTransport:
refs, contents (base64, blob-sha preconditions), pulls (create, list, merge with head-sha check), compare, combined
status and commit history. State is in memory; nothing here is used by `src/`."""

from __future__ import annotations

import base64
import hashlib
import json
import re
from typing import Any

import httpx

TOKEN = "ghp_test_token_value"


def _blob(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()


class FakeGitHub:
    def __init__(self, repo: str = "acme/infra-mesh", files: dict[str, str] | None = None) -> None:
        self.repo, self.n = repo, 0
        self.commits: dict[str, dict[str, Any]] = {}
        root = self._commit(dict(files or {}), "seed", None)
        self.refs = {"main": root}
        self.pulls: list[dict[str, Any]] = []
        self.statuses: dict[str, list[str]] = {}
        self.requests: list[httpx.Request] = []

    def _commit(self, files: dict[str, str], message: str, parent: str | None) -> str:
        self.n += 1
        sha = hashlib.sha1(f"{self.n}:{message}".encode()).hexdigest()
        self.commits[sha] = {"files": files, "message": message, "parent": parent}
        return sha

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self.handle), base_url="https://api.github.test")

    def _ref(self, ref: str) -> str | None:
        return self.refs.get(ref) or (ref if ref in self.commits else None)

    def handle(self, req: httpx.Request) -> httpx.Response:
        self.requests.append(req)
        if req.headers.get("authorization") != f"Bearer {TOKEN}":
            return httpx.Response(401, json={"message": "Bad credentials"})
        path = req.url.path.removeprefix(f"/repos/{self.repo}")
        body = json.loads(req.content) if req.content else {}
        m, q = req.method, req.url.params
        if m == "GET" and (g := re.fullmatch(r"/git/ref/heads/(.+)", path)):
            sha = self.refs.get(g[1])
            return httpx.Response(200, json={"object": {"sha": sha}}) if sha else httpx.Response(404, json={})
        if m == "POST" and path == "/git/refs":
            name = body["ref"].removeprefix("refs/heads/")
            if name in self.refs:
                return httpx.Response(422, json={"message": "Reference already exists"})
            self.refs[name] = body["sha"]
            return httpx.Response(201, json={"ref": body["ref"]})
        if m == "DELETE" and (g := re.fullmatch(r"/git/refs/heads/(.+)", path)):
            return httpx.Response(204) if self.refs.pop(g[1], None) else httpx.Response(422, json={})
        if (g := re.fullmatch(r"/contents/(.+)", path)) and m == "GET":
            sha = self._ref(q.get("ref", "main"))
            text = self.commits[sha]["files"].get(g[1]) if sha else None
            if text is None:
                return httpx.Response(404, json={"message": "Not Found"})
            return httpx.Response(
                200,
                json={"sha": _blob(text), "encoding": "base64", "content": base64.b64encode(text.encode()).decode()},
            )
        if (g := re.fullmatch(r"/contents/(.+)", path)) and m == "PUT":
            head = self.refs[body["branch"]]
            files = dict(self.commits[head]["files"])
            if files.get(g[1]) is not None and _blob(files[g[1]]) != body.get("sha"):
                return httpx.Response(409, json={"message": "sha mismatch"})
            files[g[1]] = base64.b64decode(body["content"]).decode()
            new = self._commit(files, body["message"], head)
            self.refs[body["branch"]] = new
            return httpx.Response(200, json={"commit": {"sha": new}})
        if m == "POST" and path == "/pulls":
            if any(p["head"] == body["head"] and p["state"] == "open" for p in self.pulls):
                return httpx.Response(422, json={"message": "A pull request already exists"})
            pr = {
                "number": len(self.pulls) + 1,
                "head": body["head"],
                "base": body["base"],
                "state": "open",
                "merged": False,
                "merge_commit_sha": None,
                "title": body["title"],
            }
            self.pulls.append(pr)
            return httpx.Response(201, json=self._pr(pr))
        if m == "GET" and path == "/pulls":
            head = q.get("head", "").split(":", 1)[-1]
            return httpx.Response(200, json=[self._pr(p) for p in self.pulls if p["head"] == head])
        if m == "PUT" and (g := re.fullmatch(r"/pulls/(\d+)/merge", path)):
            pr = self.pulls[int(g[1]) - 1]
            if pr["merged"]:
                return httpx.Response(405, json={"message": "Pull Request is not mergeable"})
            if body.get("sha") != self.refs[pr["head"]]:
                return httpx.Response(409, json={"message": "Head branch was modified"})
            files = {**self.commits[self.refs["main"]]["files"], **self.commits[self.refs[pr["head"]]]["files"]}
            merge = self._commit(files, body.get("commit_title", "merge"), self.refs["main"])
            self.refs["main"] = merge
            pr.update(merged=True, state="closed", merge_commit_sha=merge)
            return httpx.Response(200, json={"sha": merge, "merged": True})
        if m == "GET" and (g := re.fullmatch(r"/compare/(.+)\.\.\.(.+)", path)):
            a, b = (self.commits[self._ref(x)]["files"] for x in (g[1], g[2]))
            changed = sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))
            return httpx.Response(200, json={"files": [{"filename": f} for f in changed]})
        if m == "GET" and (g := re.fullmatch(r"/commits/(.+)/status", path)):
            states = self.statuses.get(self._ref(g[1]) or "", [])
            state = "failure" if "failure" in states else "pending" if "pending" in states or not states else "success"
            return httpx.Response(
                200,
                json={
                    "state": state,
                    "total_count": len(states),
                    "statuses": [{"state": s, "context": "ci"} for s in states],
                },
            )
        if m == "GET" and path == "/commits":
            sha = self._ref(q.get("sha", "main"))
            c = self.commits[sha]
            return httpx.Response(
                200,
                json=[{"sha": sha, "commit": {"message": c["message"], "author": {"email": "someone@example.test"}}}],
            )
        return httpx.Response(404, json={"message": f"fake: no route {m} {path}"})

    def _pr(self, pr: dict[str, Any]) -> dict[str, Any]:
        return {
            "number": pr["number"],
            "state": pr["state"],
            "merged": pr["merged"],
            "merge_commit_sha": pr["merge_commit_sha"],
            "head": {"ref": pr["head"], "sha": self.refs.get(pr["head"])},
            "html_url": f"https://github.test/{self.repo}/pull/{pr['number']}",
        }

    def main_text(self, path: str) -> str | None:
        return self.commits[self.refs["main"]]["files"].get(path)
