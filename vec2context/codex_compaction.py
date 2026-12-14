"""Codex App Server event adapter for an explicitly initiated compaction.

The caller owns JSON-RPC transport, serialization, and thread idleness. No
transcript reading, no auth, no background tasks, and no automatic retry.
"""

from .telemetry import codex_sample


class CodexCompaction:
    def __init__(self, coordinator, thread_id, rpc):
        self.coordinator = coordinator
        self.thread = thread_id
        self.rpc = rpc
        self.turn = None
        self.item = None
        self.item_completed = False
        self.turn_completed = False
        self.sample = None
        self.operation = None

    def _bind_plan(self):
        plan = self.coordinator.plan
        if plan is None:
            return None
        if self.operation != plan.operation:
            self.operation = plan.operation
            self.turn = self.item = None
            self.item_completed = self.turn_completed = False
            self.sample = None
        return plan

    def start(self):
        """Caller must ensure thread is idle and no other compaction is active."""
        self._bind_plan()
        self.coordinator.request(lambda: self.rpc("thread/compact/start", {"threadId": self.thread}))

    def event(self, message):
        """Forward live ordered events, never replay persisted event history."""
        plan = self._bind_plan()
        if plan is None or plan.state not in {"requested", "uncertain"}:
            return
        params = message.get("params")
        if not isinstance(params, dict) or params.get("threadId") != self.thread:
            return
        method = message.get("method")
        turn = params.get("turnId")
        item = params.get("item")
        if method == "item/started" and isinstance(item, dict) and item.get("type") == "contextCompaction":
            if not isinstance(turn, str) or not isinstance(item.get("id"), str):
                return
            if self.item is None:
                self.turn, self.item = turn, item["id"]
        elif method == "item/completed" and isinstance(item, dict) and item.get("type") == "contextCompaction":
            if self.item is not None and item.get("id") == self.item and turn == self.turn:
                self.item_completed = True
        elif method == "turn/completed" and self.turn is not None:
            terminal = params.get("turn")
            if isinstance(terminal, dict) and terminal.get("id") == self.turn:
                if terminal.get("status") != "completed" or not self.item_completed:
                    self.coordinator.finish(succeeded=False)
                    return
                self.turn_completed = True
        elif method == "thread/tokenUsage/updated" and self.item_completed and turn == self.turn:
            try:
                self.sample = codex_sample(message, self.thread)
            except (ValueError, TypeError, KeyError, AttributeError):
                self.sample = None

    def finish(self, *, budget=800):
        """No reset until both successful terminal event and fresh measurement.

        The host's BudgetClient.sample must return the same live measurement;
        if a client cannot supply one, retain the existing budget.
        """
        plan = self._bind_plan()
        if (plan is None or plan.state not in {"requested", "uncertain"}
                or not self.turn_completed or self.sample is None):
            return None
        if self.coordinator.bridge.sample() != (self.sample.capacity, self.sample.used):
            return None
        return self.coordinator.finish(succeeded=True, fresh_sample=True, budget=budget)
