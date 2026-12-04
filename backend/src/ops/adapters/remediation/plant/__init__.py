"""Store-backed simulated plant: implements the Remediation port (channel out_of_band) and the Plant port.

The plant's state is the "external system" the worker acts on. It lives in versioned `control` rows (`plant:<id>` and
`plant:ledger`) so it survives a worker restart and is shared by every worker, but it is written in its OWN
transaction, separate from the incident events: a crash between the effect and its receipt is therefore real, and
inspect-before-apply is what prevents a second effect.
"""

from __future__ import annotations

import copy
from collections.abc import Mapping
from datetime import datetime
from typing import Any

from ops.domain.errors import ConcurrencyConflict
from ops.domain.ports import TransactionalStore

from . import model

LEDGER = "plant:ledger"


def _key(incident_id: str) -> str:
    return f"plant:{incident_id}"


def _entry(incident_id: str, idempotency_key: str) -> str:
    # Execute keys are scoped per incident (commands: `incident:<id>:execute`); a ledger keyed by the bare key let a
    # second incident reusing it be "finalised by inspection" with the first incident's receipt and no effect.
    return f"{incident_id}/{idempotency_key}"


class SimulatedPlant:
    def __init__(self, store: TransactionalStore, seed: int = 7) -> None:
        self.store, self.seed = store, seed

    # ---- state ----------------------------------------------------------------------------------------------------

    def _update(self, incident_id: str, fn: Any) -> Any:
        """Read-modify-write the plant and its ledger in one transaction, retrying on a concurrent writer."""
        for _ in range(5):
            try:
                with self.store.transaction() as tx:
                    row = tx.read_control(_key(incident_id))
                    ledger_row = tx.read_control(LEDGER)
                    state = copy.deepcopy(row["value"]) if row else None
                    ledger = copy.deepcopy(ledger_row["value"]) if ledger_row else {}
                    result, state = fn(state, ledger)
                    if state is not None:
                        tx.write_control(_key(incident_id), state, row["version"] if row else 0)
                    if ledger != (ledger_row["value"] if ledger_row else {}):
                        tx.write_control(LEDGER, ledger, ledger_row["version"] if ledger_row else 0)
                    return result
            except ConcurrencyConflict:
                continue
        raise ConcurrencyConflict(_key(incident_id), -1, -1)

    def snapshot(self, incident_id: str) -> dict[str, Any] | None:
        with self.store.transaction() as tx:
            row = tx.read_control(_key(incident_id))
        return copy.deepcopy(row["value"]) if row else None

    def _prepared(self, state: dict[str, Any] | None, context: Mapping[str, Any] | None) -> dict[str, Any]:
        if state is not None:
            return state
        if context is None:
            raise ValueError("the plant for this incident has not been prepared")
        # The configuration in force while the stored data was observed (defaults to the current one).
        observed = context.get("observed_config") or context["current"]
        cal = model.calibrate(observed, context["previous"], context.get("stats"), context.get("target"))
        return model.new_state(
            incident_id=context["incident_id"],
            seed=int(context.get("seed", self.seed)),
            start=datetime.fromisoformat(context["start"]),
            target=context["target"],
            live=context["current"],
            desired=context.get("desired"),
            calibration=cal,
            controllers=context.get("controllers") or (),
            sync_windows=context.get("sync_windows") or (),
        )

    # ---- Remediation port (out_of_band) ---------------------------------------------------------------------------

    def dry_run(self, command: Mapping[str, Any]) -> dict[str, Any]:
        """Compare-and-set precondition: the live value of every field must still equal expected_current."""

        def fn(state, ledger):
            state = self._prepared(state, command.get("context"))
            changes = command["action"]["changes"]
            current = {c["path"]: state["live"].get(c["path"]) for c in changes}
            stale = {
                c["path"]: {"expected": c["expected_current"], "live": current[c["path"]]}
                for c in changes
                if current[c["path"]] != c["expected_current"]
            }
            return {"current": current, "stale": stale, "matches": not stale, "provenance": "simulated"}, state

        return self._update(command["incident_id"], fn)

    def apply(self, command: Mapping[str, Any], idempotency_key: str) -> dict[str, Any]:
        entry = _entry(command["incident_id"], idempotency_key)

        def fn(state, ledger):
            if entry in ledger:
                return ledger[entry], None
            state = self._prepared(state, command.get("context"))
            at = model._now(state)
            action = command["action"]
            if action["rung"] == "circuit_break":
                receipt = model.apply_shed(state, idempotency_key, at)
            else:
                receipt = model.apply_override(state, action["changes"], idempotency_key, at)
            receipt = {**receipt, "incident_id": command["incident_id"], "action_id": action["action_id"]}
            ledger[entry] = receipt
            return receipt, state

        return self._update(command["incident_id"], fn)

    def inspect(self, incident_id: str, idempotency_key: str) -> dict[str, Any] | None:
        with self.store.transaction() as tx:
            row = tx.read_control(LEDGER)
        receipt = (row["value"] if row else {}).get(_entry(incident_id, idempotency_key))
        return copy.deepcopy(receipt) if receipt else None

    def compensate(self, receipt: Mapping[str, Any]) -> dict[str, Any]:
        undo = [{"path": p, "desired": v} for p, v in (receipt.get("before") or {}).items()]
        key = f"undo:{receipt['idempotency_key']}"
        return self.apply(
            {
                "incident_id": receipt["incident_id"],
                "action": {"rung": "roll_back", "action_id": receipt["action_id"], "changes": undo},
            },
            key,
        )

    # ---- Plant port -----------------------------------------------------------------------------------------------

    def advance(self, incident_id: str, minutes: int) -> dict[str, Any]:
        def fn(state, ledger):
            if state is None:
                raise ValueError("the plant for this incident has not been prepared")
            seen = len(state["controller_events"])
            windows = model.tick(state, minutes)
            return {
                "windows": windows,
                "live": dict(state["live"]),
                "desired": dict(state["desired"]) if state["desired"] is not None else None,
                "synced": model.synced(state),
                "now": state["now"],
                "events": state["controller_events"][seen:],
                "provenance": "simulated",
            }, state

        return self._update(incident_id, fn)

    def set_desired(self, incident_id: str, desired: Mapping[str, Any], revision: str) -> None:
        def fn(state, ledger):
            if state is None:
                raise ValueError("the plant for this incident has not been prepared")
            model.set_desired(state, desired, revision)
            return None, state

        self._update(incident_id, fn)

    def prepare(self, context: Mapping[str, Any]) -> dict[str, Any]:
        def fn(state, ledger):
            state = self._prepared(state, context)
            return model.public(state), state

        return self._update(context["incident_id"], fn)

    def set_flags(self, incident_id: str, flags: Mapping[str, Any]) -> None:
        """X3 drill flags (runtime/plant-flags.json): drive the plant only, never fixtures or decisions."""

        def fn(state, ledger):
            if state is None:
                return None, None
            state["flags"] = dict(flags)
            return None, state

        self._update(incident_id, fn)
