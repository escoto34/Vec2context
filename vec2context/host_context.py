"""Common host-side lifecycle for different LLM clients.

No provider SDK dependency. invoke must target the SAME process, with trusted
host control separate from the model-facing tool registry. All measurements and
compaction events must come from the host, never inferred from model text.
"""

from typing import Protocol

from .budget_client import BudgetClient
from .compaction import CompactionCoordinator
from .preventive import configured_plan, retrieve
from . import orchestrator


class HostTransport(Protocol):
    def invoke(self, name: str, arguments: dict) -> dict: ...
    def sample(self) -> tuple[int, int]: ...
    def request_compaction(self) -> None: ...


class ContextSession:
    def __init__(self, transport: HostTransport, *, profile="advanced", reserve=None, deduplicate=True):
        if profile not in {"compact", "standard", "advanced"}:
            raise ValueError("Unknown profile")
        self.transport = transport
        self.profile = profile
        self.bridge = BudgetClient(transport.invoke, transport.sample, reserve, deduplicate)
        self.compaction = CompactionCoordinator(self.bridge)

    def synchronize(self):
        """Host guarantees the sample includes all earlier calls in the revision."""
        return self.bridge.synchronize()

    def before_prompt(self, prompt, *, history=None, history_complete=False,
                      success_options=None, count_history=None):
        """Opt-in preflight; returns untrusted tool data, not system instructions.

        For adaptive mode the sample must include the upcoming prompt, tool
        catalog and all already-injected context. History is optional, reviewed
        by the host, and not already in that sample. Set history_complete only
        when the supplied history also covers critical project rules. The
        next host measurement must account for anything actually injected.
        count_history is a trusted local counter for the standard auto path
        only. The experimental success selector retains byte accounting.
        Hooks in separate processes still return advisory handles only.
        """
        plan = configured_plan(prompt, self.profile)
        if plan is None:
            return None
        status = self.transport.invoke("context_budget_status", {})
        state = status.get("budget_state") or {}
        if not status.get("ok") or not state or state.get("action") == "stop_retrieval":
            return None

        def invoke(name, arguments):
            if self.profile == "compact" and name == "context_retrieve":
                arguments = {k: arguments[k] for k in ("query", "budget")}
            return self.transport.invoke(name, arguments)

        if orchestrator.mode() != "off":
            room = orchestrator.measured_room(state, self.transport.sample())
            if success_options is not None:
                return orchestrator.select_success(
                    plan, invoke, profile=self.profile, available=room, history=history,
                    history_complete=history_complete, prompt=prompt, **success_options)
            return orchestrator.select(plan, invoke, profile=self.profile,
                                       available=room, history=history,
                                       history_complete=history_complete, prompt=prompt,
                                       count_history=count_history)
        return retrieve(plan, invoke)

    def prepare_compaction(self, reviewed_checkpoint, *, operation=None):
        """Only explicit, reviewed state; never read transcripts or self-grant."""
        plan = self.compaction.prepare(reviewed_checkpoint, operation=operation)
        self.compaction.request(self.transport.request_compaction)
        return plan

    def compaction_finished(self, *, succeeded, fresh_sample=False, budget=800):
        return self.compaction.finish(succeeded=succeeded, fresh_sample=fresh_sample, budget=budget)
