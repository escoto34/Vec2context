"""Host-side bridge. No automatic transcript reading or invented telemetry."""

from .budget import BudgetReport
from .store import digest, dump


class BudgetClient:
    """Synchronous host adapter; invoke must address the SAME MCP process.

    sample() returns (capacity, used) from the actual host, including all
    prior calls through the returned revision. The host owns compaction.
    """

    def __init__(self, invoke, sample, reserve=None, deduplicate=False):
        self.invoke = invoke
        self.sample = sample
        self.reserve = reserve
        self.deduplicate = deduplicate
        self._pending_checkpoint = None

    def synchronize(self, *, compacted=False, measurement=None, compaction_id=None):
        status = self.invoke("context_budget_status", {})
        if not status.get("ok"):
            raise RuntimeError("Unable to inspect budget")
        old = status.get("budget_state")
        capacity, used = self.sample() if measurement is None else measurement
        report = BudgetReport(
            capacity=capacity, used=used, reserve=self.reserve,
            revision=old["revision"] if old else None,
            compacted=compacted, compaction_id=compaction_id, deduplicate=self.deduplicate,
        )
        return self.invoke("context_budget_sync", report.model_dump())

    def before_compaction(self, checkpoint, *, operation=None):
        """Store only an explicitly supplied, reviewed L1 Draft; no grants."""
        if checkpoint is None:
            return None
        if checkpoint.get("level", 1) != 1:
            raise ValueError("Only explicit L1 checkpoints are accepted")
        fields = dict(checkpoint, level=1)
        operation = operation or digest(dump(["bridge-checkpoint-v1", fields]))[:32]
        result = self.invoke("context_checkpoint", dict(fields, operation=operation))
        if result.get("ok"):
            self._pending_checkpoint = operation
        return result

    def after_compaction(self, *, succeeded):
        """Failed compaction must not replenish the budget or clear dedup state."""
        if not succeeded or self._pending_checkpoint is None:
            return None
        result = self.synchronize(compacted=True, compaction_id=self._pending_checkpoint)
        if result.get("ok"):
            self._pending_checkpoint = None
        return result
