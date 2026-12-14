"""Explicit host-side compaction coordination; no transcript access or grants."""

from dataclasses import dataclass
from uuid import uuid4

from .budget_client import BudgetClient


@dataclass
class CompactionPlan:
    operation: str
    checkpoint_id: str
    before_capacity: int
    before_used: int
    state: str = "prepared"


class CompactionCoordinator:
    """One coordinator per host session. The host serializes its event stream.

    Only an explicitly reviewed checkpoint is persisted. The caller owns the
    operation ID and may retry prepare with it after a lost acknowledgement.
    No compaction is triggered automatically by a model tool call.
    """

    def __init__(self, bridge: BudgetClient):
        self.bridge = bridge
        self.plan = None

    def prepare(self, checkpoint, *, operation=None):
        if self.plan is not None and self.plan.state in {"prepared", "requested", "uncertain", "rebased", "rebase_uncertain"}:
            raise RuntimeError("Previous compaction is still unresolved")
        if checkpoint is None:
            raise ValueError("Explicit reviewed checkpoint required")
        capacity, used = self.bridge.sample()
        if type(capacity) is not int or type(used) is not int or not 0 <= used <= capacity or capacity <= 0:
            raise ValueError("Invalid host sample")
        operation = operation or uuid4().hex
        if self.plan is not None and operation == self.plan.operation:
            raise ValueError("Use a new operation ID after a terminal compaction")
        result = self.bridge.invoke("context_checkpoint", dict(checkpoint, operation=operation))
        if not result.get("ok") or not result.get("items"):
            raise RuntimeError("Checkpoint not acknowledged; do not compact")
        self.plan = CompactionPlan(operation, result["items"][0]["id"], capacity, used)
        return self.plan

    def request(self, start):
        """start() requests compaction; acknowledgement is NOT completion."""
        plan = self._require("prepared")
        plan.state = "requested"
        try:
            start()
        except Exception:
            # The transport may have delivered the request. Never replay it.
            plan.state = "uncertain"
            raise

    def finish(self, *, succeeded, fresh_sample=False, budget=800):
        """Call only from the host after a terminal event and a fresh sample.

        On failure leave budget and deduplication untouched. A successful but
        ineffective compaction is not grounds to rebase or request another.
        """
        plan = self._require("requested", "uncertain")
        if not succeeded:
            plan.state = "failed"
            return None
        if not fresh_sample:
            raise ValueError("Fresh post-compaction measurement required")
        capacity, used = self.bridge.sample()
        if (type(capacity) is not int or type(used) is not int or not 0 <= used <= capacity
                or capacity <= 0 or used >= plan.before_used
                or used * 100 >= capacity * 95):
            plan.state = "ineffective"
            return None
        # Use exactly the verified measurement, not another sample taken later.
        # The host must guarantee that the sample includes prior calls.
        plan.state = "rebase_uncertain"
        result = self.bridge.synchronize(compacted=True, measurement=(capacity, used),
                                         compaction_id=plan.operation)
        if not result.get("ok"):
            return result
        plan.state = "rebased"
        return self.resume(budget=budget)

    def reconcile(self, *, budget=800):
        """Recover a lost sync acknowledgement without replaying the reset."""
        plan = self._require("rebase_uncertain")
        status = self.bridge.invoke("context_budget_status", {})
        state = status.get("budget_state") or {}
        if not status.get("ok") or state.get("last_compaction_id") != plan.operation:
            return None  # Host must reconcile manually; never guess.
        plan.state = "rebased"
        return self.resume(budget=budget)

    def resume(self, *, budget=800):
        """Retry the same targeted recovery, not the compaction itself."""
        plan = self._require("rebased")
        result = self.bridge.invoke("context_resume", {"id": plan.checkpoint_id, "budget": budget})
        if (result.get("ok") and "reglas L0 incompletas" not in result.get("message", "")
                and any(row.get("id") == plan.checkpoint_id and "content" in row
                        for row in result.get("items", []))):
            plan.state = "restored"
        return result

    def _require(self, *states):
        if self.plan is None or self.plan.state not in states:
            raise RuntimeError("Invalid compaction state")
        return self.plan
