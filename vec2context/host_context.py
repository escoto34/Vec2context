"""Common host-side lifecycle for different LLM clients.

No provider SDK dependency. invoke must target the SAME process, with trusted
host control separate from the model-facing tool registry. All measurements and
compaction events must come from the host, never inferred from model text.
"""

from typing import Protocol

from .budget_client import BudgetClient
from .compaction import CompactionCoordinator
from .preventive import configured_plan, retrieve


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

    def before_prompt(self, prompt):
        """Opt-in preflight; returns untrusted tool data, not system instructions.

        Do not perform host-injected recall with no measured budget. Hooks that
        run in separate processes can instead offer advisory handles only.
        """
        plan = configured_plan(prompt, self.profile)
        if plan is None:
            return None
        status = self.transport.invoke("context_budget_status", {})
        state = status.get("budget_state") or {}
        if not status.get("ok") or not state or state.get("action") == "stop_retrieval":
            return None
        return retrieve(plan, self.transport.invoke)

    def prepare_compaction(self, reviewed_checkpoint, *, operation=None):
        """Only explicit, reviewed state; never read transcripts or self-grant."""
        plan = self.compaction.prepare(reviewed_checkpoint, operation=operation)
        self.compaction.request(self.transport.request_compaction)
        return plan

    def compaction_finished(self, *, succeeded, fresh_sample=False, budget=800):
        return self.compaction.finish(succeeded=succeeded, fresh_sample=fresh_sample, budget=budget)
