"""Argo CD sync status (roadmap #3), read-only: GET /api/v1/applications/{app} with a bearer token. The saga uses it
to record "synced" only when the controller reports the merged revision Synced; it never triggers a sync itself."""

from __future__ import annotations

from typing import Any

import httpx

from ops.domain.errors import DomainError


class ArgoCd:
    def __init__(self, url: str, app: str, token: str, client: httpx.Client | None = None) -> None:
        self.app = app
        self.http = client or httpx.Client(base_url=url.rstrip("/"), timeout=10)
        self.headers = {"Authorization": f"Bearer {token}"}

    def status(self) -> dict[str, Any]:
        try:
            r = self.http.get(f"/api/v1/applications/{self.app}", headers=self.headers)
        except httpx.HTTPError as exc:
            raise DomainError("DEGRADED_DEPENDENCY", f"Argo CD unreachable ({type(exc).__name__})") from exc
        if r.status_code != 200:
            raise DomainError("DEGRADED_DEPENDENCY", f"Argo CD returned {r.status_code} for application {self.app}")
        st = r.json().get("status") or {}
        return {
            "sync": (st.get("sync") or {}).get("status"),
            "revision": (st.get("sync") or {}).get("revision"),
            "health": (st.get("health") or {}).get("status"),
            "app": self.app,
        }
