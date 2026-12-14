"""Claude Code host adapter: pair live PreCompact/PostCompact and StatusLine.

The host must forward ordered events, including an explicitly reviewed
checkpoint prepared before PreCompact. No summaries or transcripts are read.
"""

from .telemetry import claude_sample


class ClaudeCompaction:
    def __init__(self, coordinator, session_id):
        self.coordinator = coordinator
        self.session = session_id
        self.pre = False
        self.post = False
        self.sample = None
        self.operation = None

    def _bind_plan(self):
        plan = self.coordinator.plan
        if plan is None:
            return None
        if self.operation != plan.operation:
            self.operation = plan.operation
            self.pre = self.post = False
            self.sample = None
        return plan

    def hook(self, event):
        if event.get("session_id") != self.session:
            return
        plan = self._bind_plan()
        if plan is None or plan.state not in {"prepared", "requested", "uncertain"}:
            return
        name = event.get("hook_event_name")
        if name == "PreCompact" and not self.pre:
            # Native client is already starting compaction; never initiate a
            # second request in response to its hook.
            if plan.state == "prepared":
                self.coordinator.request(lambda: None)
            self.pre = True
        elif name == "PostCompact" and self.pre:
            self.post = True

    def usage(self, payload):
        """Forward a live response-derived status update AFTER PostCompact."""
        plan = self._bind_plan()
        if plan is None or not self.post or payload.get("session_id") != self.session:
            return
        try:
            self.sample = claude_sample(payload, self.session)
        except (ValueError, TypeError, KeyError, AttributeError):
            self.sample = None

    def finish(self, *, budget=800):
        plan = self._bind_plan()
        if (plan is None or plan.state not in {"requested", "uncertain"}
                or not self.pre or not self.post or self.sample is None):
            return None
        if self.coordinator.bridge.sample() != (self.sample.capacity, self.sample.used):
            return None
        return self.coordinator.finish(succeeded=True, fresh_sample=True, budget=budget)
