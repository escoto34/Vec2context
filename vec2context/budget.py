"""Opt-in context accounting for one local MCP process; no transcript access."""

from dataclasses import dataclass, field
import json

from pydantic import Field

from .store import Strict


class BudgetReport(Strict):
    capacity: int = Field(ge=1, le=10_000_000)
    used: int = Field(ge=0, le=10_000_000)
    reserve: int | None = Field(default=None, ge=0, le=10_000_000)
    revision: int | None = Field(default=None, ge=0)
    compacted: bool = False
    compaction_id: str | None = Field(default=None, pattern="^[0-9a-f]{32}$")
    deduplicate: bool = False


class BudgetState(Strict):
    capacity: int
    reported_used: int
    accounted: int
    reserve: int
    remaining: int
    revision: int
    epoch: int
    action: str
    estimated: bool = True
    last_compaction_id: str | None = None


# Deliberately pessimistic UTF-8 byte proxy plus fixed protocol allowance.
# This is NOT a guarantee for every tokenizer or host-side transformation.
OVERHEAD = 128
HEADROOM = 384
READS = frozenset({
    "context_retrieve", "memory_search", "memory_get", "memory_evidence",
    "skill_validate", "skill_list", "skill_discover", "memory_conflicts", "context_resume",
})
SEARCHES = frozenset({"context_retrieve", "memory_search"})


def default_reserve(capacity):
    return min(4096, capacity // 4)


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")


def cost(result):
    return len(encoded(result)) + OVERHEAD


class RowBudget:
    """Append-only JSON list. Recreate after external changes to the rows."""

    def __init__(self, rows, budget):
        self.rows = rows
        self._bytes = len(encoded(rows)) if rows else 2
        self._limit = 3 * budget

    @property
    def used(self):
        return (self._bytes + 2) // 3

    def try_append(self, row):
        size = self._bytes + len(encoded(row)) + (2 if self.rows else 0)
        if size > self._limit:
            return False
        self.rows.append(row)
        self._bytes = size
        return True


@dataclass
class BudgetManager:
    capacity: int = 0
    used: int = 0
    reserve: int = 0
    reserve_auto: bool = True
    peak_output: int = 0
    accounted: int = 0
    revision: int = 0
    epoch: int = 0
    deduplicate: bool = False
    seen: set[bytes] = field(default_factory=set)
    observation_stamp: int = -1
    completed_operations: set[str] = field(default_factory=set)
    last_compaction_id: str | None = None

    @property
    def active(self):
        return self.capacity > 0

    @property
    def remaining(self):
        return max(0, self.capacity - self.used - self.accounted - self.reserve)

    @property
    def action(self):
        occupied = self.used + self.accounted
        if self.remaining <= HEADROOM or occupied * 100 >= self.capacity * 95:
            return "stop_retrieval"
        if occupied * 100 >= self.capacity * 85:
            return "prepare_compaction"
        if occupied * 100 >= self.capacity * 70:
            return "economy"
        return "normal"

    def sync(self, report):
        if report.compaction_id is not None:
            if not report.compacted or report.compaction_id in self.completed_operations:
                raise ValueError("Operación de compactación inválida o repetida")
            if len(self.completed_operations) >= 4096:
                raise ValueError("Límite de operaciones de compactación de la sesión")
        reserve = default_reserve(report.capacity) if report.reserve is None else report.reserve
        if report.used > report.capacity or reserve > report.capacity:
            raise ValueError("Ocupación o reserva supera capacidad")
        if self.active:
            if report.revision != self.revision:
                raise ValueError("Informe obsoleto; consulte context_budget_status")
            if not report.compacted and (
                report.used <= self.used or report.capacity != self.capacity
            ):
                raise ValueError("Se requiere ocupación nueva o compactación confirmada por el cliente")
        elif report.revision not in (None, 0):
            raise ValueError("Primera sincronización requiere revisión cero")
        if report.compacted:
            self.epoch += 1
            self.peak_output = 0
            self.seen.clear()
            self.last_compaction_id = report.compaction_id
            if report.compaction_id is not None:
                self.completed_operations.add(report.compaction_id)
        self.capacity, self.used, self.reserve = report.capacity, report.used, reserve
        self.reserve_auto = report.reserve is None
        if self.reserve_auto:
            self._reserve_output()
        self.accounted = 0
        self.deduplicate = report.deduplicate

    def _reserve_output(self):
        target = (5 * self.peak_output + 3) // 4
        self.reserve = max(default_reserve(self.capacity), min(self.capacity // 2, target))

    def observe(self, stamp, sample):
        """Delayed observations may tighten the budget, never replenish it."""
        if stamp < self.observation_stamp:
            return False
        if stamp == self.observation_stamp:
            return True
        self.observation_stamp = stamp
        if not self.active:
            self.capacity = sample.capacity
            self.reserve = default_reserve(sample.capacity)
            self.used = sample.used
        else:
            self.capacity = min(self.capacity, sample.capacity)
            self.reserve = (default_reserve(self.capacity) if self.reserve_auto
                            else min(self.reserve, self.capacity))
            self.used = max(self.used, sample.used)
        self.peak_output = max(self.peak_output, sample.output)
        if self.reserve_auto:
            self._reserve_output()
        self.revision += 1
        return True

    def state(self):
        return BudgetState(
            capacity=self.capacity, reported_used=self.used, accounted=self.accounted,
            reserve=self.reserve, remaining=self.remaining, revision=self.revision,
            epoch=self.epoch, action=self.action, last_compaction_id=self.last_compaction_id,
        ).model_dump()

    def item_budget(self):
        if self.action == "stop_retrieval":
            return 0
        # Existing API budgets use ceil(UTF-8 bytes / 3), not actual model tokens.
        available = max(0, self.remaining - HEADROOM) // 3
        if self.action == "prepare_compaction":
            return min(available, 256)
        if self.action == "economy":
            return min(available, 512)
        return available

    def fit(self, tool, result, repeat=False):
        """Keep the largest ordered prefix that fits; do not split records."""
        if tool not in READS or not result.get("ok"):
            return result
        import hashlib

        ceiling = min(self.remaining, self.item_budget() * 3 + HEADROOM)
        rows = result.get("items", [])
        accepted = []
        hashes = []
        duplicate = False
        truncated = False
        dedup = self.deduplicate and tool in SEARCHES
        used = cost(dict(result, items=[]))
        suffix = "; resultados repetidos u omitidos por presupuesto"
        extra = len(suffix.encode("utf-8"))
        for position, row in enumerate(rows):
            raw = encoded(row)
            key = hashlib.sha256(raw).digest() if dedup else None
            if (dedup and not repeat and row.get("level") != 0 and key in self.seen):
                duplicate = True
                continue
            increment = len(raw) + (2 if accepted else 0)
            if used + increment + extra > ceiling:
                truncated = True
                break
            accepted.append(row)
            if key is not None:
                hashes.append(key)
            used += increment
        if duplicate or truncated:
            message = result["message"] + suffix
            if "strategy=full_scope" in message:
                message = message.replace("strategy=full_scope", "strategy=selective")
            result = dict(result, items=accepted, message=message)
            if truncated and (tool == "context_resume" or (
                    tool == "context_retrieve" and any(r.get("level") == 0 for r in rows[position:]))):
                result["priority_complete"] = False
            if truncated and (not accepted and tool not in SEARCHES or tool == "context_resume"):
                result["ok"] = False
        if cost(result) > ceiling:
            return {"ok": False, "message": "Sin espacio para recuperar", "items": []}
        if dedup:
            if len(self.seen) + len(hashes) > 4096:
                self.seen.clear()
            self.seen.update(hashes)
        return result

    def charge(self, result, *, include_remaining=False):
        if include_remaining and result.get("ok"):
            # Fit the optional field last. Pre-charge its maximum digit width
            # so crossing a power of ten never overstates available space.
            ceiling = min(self.remaining, self.item_budget() * 3 + HEADROOM)
            upper = cost(dict(result, remaining_estimate=self.remaining))
            if upper <= ceiling:
                result["remaining_estimate"] = self.remaining - upper
        self.accounted += cost(result)
        self.revision += 1

    def failure(self):
        # safe() emits a bounded error response outside this manager.
        self.accounted += HEADROOM + OVERHEAD
        self.revision += 1
