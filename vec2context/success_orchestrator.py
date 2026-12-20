"""Adaptive Success Orchestrator (Lab).

Selects context assembly strategies by estimating task success probability,
token cost, and latency under multi-objective constraints, with safe
deterministic fallback when training data is scarce or uncertainty is high.
Zero external ML dependencies and zero mandatory second generative model.
"""

from dataclasses import asdict, dataclass
import json
import math
import os

from .progressive import extract_identifiers
from .evidence_policy import should_block
from .retrieval import terms

SELECTORS = ("rules", "logistic", "tree", "gbdt", "bandit", "pareto")
STRATEGIES = (
    "none",
    "selective_summary",
    "selective_enriched",
    "progressive",
    "full_scope",
    "full_history",
)


def selector_mode() -> str:
    value = os.getenv("VEC_SUCCESS_SELECTOR", "rules")
    if value not in SELECTORS:
        raise ValueError(f"VEC_SUCCESS_SELECTOR must be one of {', '.join(SELECTORS)}")
    return value


@dataclass(frozen=True)
class ContextFeatures:
    """Verifiable pre-generation state features (no oracle leakage)."""

    room_norm: float
    history_present: float
    history_fits: float
    history_pressure: float
    history_length_norm: float
    vault_fits: float
    prompt_complexity: float
    has_identifiers: float
    stage1_count_norm: float
    constraint_coverage: float
    fresh_ratio: float
    contradiction_risk: float
    position_risk: float
    model_small: float
    truncation_risk: float

    def vector(self) -> list[float]:
        return [
            self.room_norm,
            self.history_present,
            self.history_fits,
            self.history_pressure,
            self.history_length_norm,
            self.vault_fits,
            self.prompt_complexity,
            self.has_identifiers,
            self.stage1_count_norm,
            self.constraint_coverage,
            self.fresh_ratio,
            self.contradiction_risk,
            self.position_risk,
            self.model_small,
            self.truncation_risk,
        ]


def extract_features(
    prompt: str,
    *,
    available: int,
    history: list[str] | tuple[str, ...] | None = None,
    history_complete: bool = False,
    vault_notes: int = 0,
    vault_fits: bool = False,
    stage1_items: list[dict] | None = None,
    model_params_b: float = 4.0,
    max_tokens: int = 512,
    contradiction_detected: bool = False,
) -> ContextFeatures:
    """Compute bounded, verifiable decision-time features."""
    hist_bytes = sum(len(b.encode("utf-8")) for b in (history or ()))
    hist_present = 1.0 if (history_complete and history) else 0.0
    hist_fits = 1.0 if (hist_present and 0 < hist_bytes + 256 <= available) else 0.0
    room_norm = min(4.0, max(0, available) / 4096.0)
    hist_pressure = min(2.0, hist_bytes / max(1, available)) if hist_present else 0.0
    hist_len_norm = min(2.0, hist_bytes / 4096.0) if hist_present else 0.0

    p_words = terms(prompt or "")
    identifiers = extract_identifiers(prompt or "")

    items = stage1_items or []
    active = [r for r in items if r.get("content") or r.get("summary")]
    item_text = " ".join(
        f"{r.get('title', '')} {r.get('content', '')} {r.get('summary', '')}" for r in active
    )
    item_terms = set(terms(item_text))
    query_terms = set(p_words)
    overlap = len(query_terms & item_terms) / max(1, len(query_terms)) if query_terms else 1.0
    present = {r.get("id") for r in items}
    has_unfollowed = any(
        rel not in present
        for r in items
        for rel in (r.get("relations") or ())
    )
    coverage = min(1.0, 0.5 * overlap + 0.5 * min(1.0, len(active) / 2.0))
    if has_unfollowed:
        coverage *= 0.7

    fresh = sum(1 for r in items if not should_block(r.get("review")))
    fresh_ratio = (fresh / len(items)) if items else 1.0
    disputed = contradiction_detected or any(
        r.get("review") in {"disputed", "review_requested"} for r in items
    )
    # Position / dilution risk grows when raw history exceeds ~2.2 KB or >20 entries.
    pos_risk = 1.0 if (hist_present and (hist_bytes > 2200 or len(history or ()) > 20)) else 0.0

    return ContextFeatures(
        room_norm=room_norm,
        history_present=hist_present,
        history_fits=hist_fits,
        history_pressure=hist_pressure,
        history_length_norm=hist_len_norm,
        vault_fits=1.0 if vault_fits else 0.0,
        prompt_complexity=min(1.0, len(p_words) / 40.0),
        has_identifiers=1.0 if identifiers else 0.0,
        stage1_count_norm=min(1.0, len(active) / 4.0),
        constraint_coverage=coverage,
        fresh_ratio=fresh_ratio,
        contradiction_risk=1.0 if disputed else 0.0,
        position_risk=pos_risk,
        model_small=1.0 if model_params_b <= 3.5 else 0.0,
        truncation_risk=1.0 if max_tokens <= 256 else 0.0,
    )


def feasible_strategies(features: ContextFeatures, available: int) -> list[str]:
    if available < 256:
        return ["none"]
    allowed = ["none", "selective_summary", "selective_enriched", "progressive"]
    if features.vault_fits >= 0.5 and features.contradiction_risk < 0.5 and features.fresh_ratio == 1:
        allowed.append("full_scope")
    if features.history_fits >= 0.5 and not features.contradiction_risk and features.fresh_ratio == 1:
        allowed.append("full_history")
    return allowed


def deterministic_rule_select(features: ContextFeatures, available: int) -> tuple[str, str]:
    """Safe, interpretable baseline selector when learned models lack confidence."""
    if available < 256:
        return "none", "room_below_minimum"
    if features.contradiction_risk or features.fresh_ratio < 1:
        return "progressive", "review_required"
    if features.history_present and not features.history_fits:
        return "progressive", "history_overflow"
    # Prefer complete history ONLY when small, non-contradictory, and low dilution risk.
    if (
        features.history_fits >= 0.5
        and features.contradiction_risk < 0.5
        and features.position_risk < 0.5
        and features.history_pressure <= 0.65
    ):
        return "full_history", "clean_small_history_fits"
    if features.vault_fits >= 0.5 and features.contradiction_risk < 0.5 and features.fresh_ratio == 1:
        return "full_scope", "small_vault_fits"
    if features.constraint_coverage < 0.7 + 0.15 * features.prompt_complexity or features.stage1_count_norm < 0.5:
        return "progressive", "insufficient_initial_coverage"
    if features.room_norm < 0.25:
        return "selective_summary", "tight_budget_selective_summary"
    return "selective_enriched", "clean_selective_enriched"


def _sigmoid(z: float) -> float:
    if z >= 30:
        return 1.0 - 1e-13
    if z <= -30:
        return 1e-13
    return 1.0 / (1.0 + math.exp(-z))


def _dot(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


class LogisticModel:
    """L2-regularized logistic regression with diagonal Laplace uncertainty."""

    def __init__(self, l2: float = 1.0, lr: float = 0.25, steps: int = 250):
        self.l2 = l2
        self.lr = lr
        self.steps = steps
        self.weights: list[float] = []
        self.bias: float = 0.0
        self.inv_hessian: list[float] = []
        self.n_samples = 0

    def fit(self, xs: list[list[float]], ys: list[float]) -> None:
        self.n_samples = len(xs)
        if not xs:
            return
        d = len(xs[0])
        w = [0.0] * d
        b = 0.0
        n = float(len(xs))
        for _ in range(self.steps):
            gw = [self.l2 * wi / n for wi in w]
            gb = 0.0
            for x, y in zip(xs, ys, strict=True):
                p = _sigmoid(_dot(w, x) + b)
                err = p - y
                for j in range(d):
                    gw[j] += err * x[j] / n
                gb += err / n
            for j in range(d):
                w[j] -= self.lr * gw[j]
            b -= self.lr * gb
        self.weights = w
        self.bias = b
        diag = [self.l2] * d
        for x in xs:
            p = _sigmoid(_dot(w, x) + b)
            curv = p * (1.0 - p)
            for j in range(d):
                diag[j] += curv * x[j] * x[j]
        self.inv_hessian = [1.0 / max(1e-6, h) for h in diag]

    def predict(self, x: list[float]) -> tuple[float, float]:
        if not self.weights:
            return 0.5, 1.0
        z = _dot(self.weights, x) + self.bias
        p = _sigmoid(z)
        var_z = sum(v * xi * xi for v, xi in zip(self.inv_hessian, x, strict=True))
        # Uncertainty in probability space via delta method + small-sample floor.
        std_p = p * (1.0 - p) * math.sqrt(max(0.0, var_z))
        return p, min(0.5, std_p + 1.0 / max(2, self.n_samples))


@dataclass
class _TreeNode:
    feature: int | None = None
    threshold: float = 0.0
    left: "_TreeNode | None" = None
    right: "_TreeNode | None" = None
    value: float = 0.5
    count: int = 0


def _build_tree(
    xs: list[list[float]],
    ys: list[float],
    indices: list[int],
    *,
    depth: int,
    max_depth: int,
    min_leaf: int,
    prior: float = 0.5,
) -> _TreeNode:
    n = len(indices)
    # Laplace-smoothed probability for classification or raw mean for residuals.
    avg = (sum(ys[i] for i in indices) + prior * 2.0) / (n + 2.0) if prior > 0 else (sum(ys[i] for i in indices) / max(1, n))
    if depth >= max_depth or n < 2 * min_leaf:
        return _TreeNode(value=avg, count=n)
    vals = [ys[i] for i in indices]
    if max(vals) - min(vals) < 1e-9:
        return _TreeNode(value=avg, count=n)

    total_sum = sum(vals)
    best_gain = 0.0
    best_feat = None
    best_thr = 0.0
    best_split = None
    total_sq = sum(v * v for v in vals)
    parent_var = total_sq - (total_sum * total_sum) / n

    d = len(xs[0])
    for f in range(d):
        ordered = sorted(indices, key=lambda idx: xs[idx][f])
        left_sum = 0.0
        left_sq = 0.0
        for pos in range(n - min_leaf):
            idx = ordered[pos]
            v = ys[idx]
            left_sum += v
            left_sq += v * v
            if pos + 1 < min_leaf:
                continue
            nxt = ordered[pos + 1]
            if xs[idx][f] == xs[nxt][f]:
                continue
            lc = pos + 1
            rc = n - lc
            right_sum = total_sum - left_sum
            left_err = left_sq - (left_sum * left_sum) / lc
            right_err = (total_sq - left_sq) - (right_sum * right_sum) / rc
            gain = parent_var - (left_err + right_err)
            if gain > best_gain + 1e-9:
                best_gain = gain
                best_feat = f
                best_thr = 0.5 * (xs[idx][f] + xs[nxt][f])
                best_split = (ordered, lc)

    if best_feat is None or best_split is None:
        return _TreeNode(value=avg, count=n)
    ordered, cut = best_split
    return _TreeNode(
        feature=best_feat,
        threshold=best_thr,
        left=_build_tree(xs, ys, ordered[:cut], depth=depth + 1, max_depth=max_depth, min_leaf=min_leaf, prior=prior),
        right=_build_tree(xs, ys, ordered[cut:], depth=depth + 1, max_depth=max_depth, min_leaf=min_leaf, prior=prior),
        value=avg,
        count=n,
    )


def _eval_tree(node: _TreeNode, x: list[float]) -> tuple[float, int]:
    while node.feature is not None:
        node = node.left if x[node.feature] <= node.threshold else node.right
    return node.value, node.count


class DecisionTreeModel:
    """Bounded-depth CART classifier with sample-size uncertainty."""

    def __init__(self, max_depth: int = 3, min_leaf: int = 4):
        self.max_depth = max_depth
        self.min_leaf = min_leaf
        self.root: _TreeNode | None = None

    def fit(self, xs: list[list[float]], ys: list[float]) -> None:
        if not xs:
            self.root = None
            return
        self.root = _build_tree(
            xs, ys, list(range(len(xs))),
            depth=0, max_depth=self.max_depth, min_leaf=self.min_leaf, prior=0.5,
        )

    def predict(self, x: list[float]) -> tuple[float, float]:
        if self.root is None:
            return 0.5, 1.0
        p, cnt = _eval_tree(self.root, x)
        # Binomial standard error sqrt(p(1-p)/n).
        std = math.sqrt(max(1e-6, p * (1.0 - p)) / max(1, cnt))
        return p, std


class GBDTModel:
    """Pure-Python binary log-loss gradient boosted trees."""

    def __init__(self, n_estimators: int = 24, max_depth: int = 2, min_leaf: int = 4, lr: float = 0.2):
        self.n_estimators = n_estimators
        self.max_depth = max_depth
        self.min_leaf = min_leaf
        self.lr = lr
        self.base = 0.0
        self.trees: list[_TreeNode] = []
        self.n_samples = 0

    def fit(self, xs: list[list[float]], ys: list[float]) -> None:
        self.n_samples = len(xs)
        self.trees = []
        if not xs:
            return
        pos = sum(ys)
        rate = min(0.98, max(0.02, (pos + 0.5) / (len(ys) + 1.0)))
        self.base = math.log(rate / (1.0 - rate))
        logits = [self.base] * len(xs)
        indices = list(range(len(xs)))
        for _ in range(self.n_estimators):
            residuals = [y - _sigmoid(f) for y, f in zip(ys, logits, strict=True)]
            tree = _build_tree(
                xs, residuals, indices,
                depth=0, max_depth=self.max_depth, min_leaf=self.min_leaf, prior=0.0,
            )
            self.trees.append(tree)
            for i, x in enumerate(xs):
                step, _ = _eval_tree(tree, x)
                logits[i] += self.lr * step

    def predict(self, x: list[float]) -> tuple[float, float]:
        if not self.trees:
            return 0.5, 1.0
        f = self.base
        min_cnt = self.n_samples
        for tree in self.trees:
            step, cnt = _eval_tree(tree, x)
            f += self.lr * step
            min_cnt = min(min_cnt, cnt)
        p = _sigmoid(f)
        std = math.sqrt(max(1e-6, p * (1.0 - p)) / max(2, min_cnt))
        return p, std


class LinearRegressor:
    """Ridge regression for continuous cost/latency estimation and LinUCB."""

    def __init__(self, l2: float = 1.0):
        self.l2 = l2
        self.inv_a: list[list[float]] = []
        self.theta: list[float] = []
        self.n_samples = 0

    def fit(self, xs: list[list[float]], ys: list[float]) -> None:
        self.n_samples = len(xs)
        if not xs:
            return
        d = len(xs[0]) + 1  # +1 for bias
        a = [[self.l2 if i == j else 0.0 for j in range(d)] for i in range(d)]
        b = [0.0] * d
        for x_raw, y in zip(xs, ys, strict=True):
            x = [*x_raw, 1.0]
            for i in range(d):
                b[i] += x[i] * y
                for j in range(d):
                    a[i][j] += x[i] * x[j]
        inv = _invert_matrix(a)
        self.inv_a = inv
        self.theta = [sum(inv[i][j] * b[j] for j in range(d)) for i in range(d)]

    def predict(self, x_raw: list[float]) -> tuple[float, float]:
        if not self.theta:
            return 0.0, 1.0
        x = [*x_raw, 1.0]
        mean_val = _dot(self.theta, x)
        var = sum(x[i] * self.inv_a[i][j] * x[j] for i in range(len(x)) for j in range(len(x)))
        return mean_val, math.sqrt(max(0.0, var))


def _invert_matrix(mat: list[list[float]]) -> list[list[float]]:
    n = len(mat)
    aug = [row[:] + [1.0 if i == j else 0.0 for j in range(n)] for i, row in enumerate(mat)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(aug[r][col]))
        aug[col], aug[pivot] = aug[pivot], aug[col]
        div = aug[col][col]
        if abs(div) < 1e-12:
            div = 1e-12
        for j in range(2 * n):
            aug[col][j] /= div
        for r in range(n):
            if r != col and aug[r][col] != 0.0:
                factor = aug[r][col]
                for j in range(2 * n):
                    aug[r][j] -= factor * aug[col][j]
    return [row[n:] for row in aug]


@dataclass
class Prediction:
    strategy: str
    p_success: float
    uncertainty: float
    est_cost_tokens: float
    est_latency_s: float
    utility: float
    pareto_optimal: bool = False


@dataclass
class SelectionDecision:
    strategy: str
    selector: str
    used_fallback: bool
    fallback_reason: str | None
    predictions: list[Prediction]
    pareto_frontier: list[str]
    features: dict


class AdaptiveSuccessOrchestrator:
    """Multi-model, multi-objective adaptive strategy selector with safe fallback."""

    def __init__(
        self,
        selector: str = "pareto",
        *,
        cost_weight: float = 0.15,
        latency_weight: float = 0.05,
        ucb_alpha: float = 0.25,
        min_samples: int = 24,
        max_uncertainty: float = 0.28,
    ):
        if selector not in SELECTORS:
            raise ValueError(f"Unknown selector: {selector}")
        self.selector = selector
        self.cost_weight = cost_weight
        self.latency_weight = latency_weight
        self.ucb_alpha = ucb_alpha
        self.min_samples = min_samples
        self.max_uncertainty = max_uncertainty

        self.success_models: dict[str, object] = {}
        self.cost_models: dict[str, LinearRegressor] = {}
        self.latency_models: dict[str, LinearRegressor] = {}
        self.bandit_models: dict[str, LinearRegressor] = {}
        self.counts: dict[str, int] = {}
        self.total_samples = 0

    def _new_classifier(self):
        if self.selector == "logistic":
            return LogisticModel()
        if self.selector == "tree":
            return DecisionTreeModel()
        return GBDTModel()

    def fit(self, observations: list[dict]) -> None:
        """Fit per-strategy estimators from observed trial records.

        Each record requires: features (list[float] or dict), strategy (str),
        success (bool/int), total_tokens (float/int), duration_seconds (float).
        """
        by_strat: dict[str, list[dict]] = {s: [] for s in STRATEGIES}
        for row in observations:
            strat = row.get("strategy")
            if strat in by_strat:
                by_strat[strat].append(row)

        self.total_samples = sum(map(len, by_strat.values()))
        self.success_models.clear()
        self.cost_models.clear()
        self.latency_models.clear()
        self.bandit_models.clear()
        self.counts = {s: len(rows) for s, rows in by_strat.items()}

        for strat, rows in by_strat.items():
            if len(rows) < 4:
                continue
            xs = [
                r["features"].vector() if isinstance(r["features"], ContextFeatures) else (ContextFeatures(**r["features"]).vector() if isinstance(r["features"], dict)
                   else list(r["features"]))
                for r in rows
            ]
            ys = [1.0 if r["success"] else 0.0 for r in rows]
            costs = [min(4.0, (r.get("total_tokens") or 500.0) / 1000.0) for r in rows]
            lats = [min(4.0, (r.get("duration_seconds") or 5.0) / 20.0) for r in rows]
            rewards = [
                y - self.cost_weight * c - self.latency_weight * lat
                for y, c, lat in zip(ys, costs, lats, strict=True)
            ]

            clf = self._new_classifier()
            clf.fit(xs, ys)
            self.success_models[strat] = clf

            c_mod = LinearRegressor(l2=2.0)
            c_mod.fit(xs, costs)
            self.cost_models[strat] = c_mod

            l_mod = LinearRegressor(l2=2.0)
            l_mod.fit(xs, lats)
            self.latency_models[strat] = l_mod

            b_mod = LinearRegressor(l2=1.5)
            b_mod.fit(xs, rewards)
            self.bandit_models[strat] = b_mod

    def select(self, features: ContextFeatures, available: int) -> SelectionDecision:
        """Select a feasible strategy with Pareto filtering and uncertainty fallback."""
        rule_strat, rule_reason = deterministic_rule_select(features, available)
        if self.selector == "rules":
            return SelectionDecision(
                strategy=rule_strat,
                selector="rules",
                used_fallback=False,
                fallback_reason=rule_reason,
                predictions=[],
                pareto_frontier=[rule_strat],
                features=asdict(features),
            )

        if self.total_samples < self.min_samples:
            return SelectionDecision(
                strategy=rule_strat,
                selector=self.selector,
                used_fallback=True,
                fallback_reason=f"insufficient_training_data({self.total_samples}<{self.min_samples})",
                predictions=[],
                pareto_frontier=[rule_strat],
                features=asdict(features),
            )

        candidates = feasible_strategies(features, available)
        x = features.vector()
        preds: list[Prediction] = []
        for strat in candidates:
            if strat not in self.success_models:
                continue
            if self.selector == "bandit":
                mean_r, std_r = self.bandit_models[strat].predict(x)
                p_succ, p_std = self.success_models[strat].predict(x)
                c_k, _ = self.cost_models[strat].predict(x)
                l_s, _ = self.latency_models[strat].predict(x)
                util = mean_r + self.ucb_alpha * std_r
                preds.append(
                    Prediction(
                        strategy=strat,
                        p_success=p_succ,
                        uncertainty=min(0.5, p_std + std_r * 0.25),
                        est_cost_tokens=max(0.0, c_k * 1000.0),
                        est_latency_s=max(0.0, l_s * 20.0),
                        utility=util,
                    )
                )
            else:
                p_succ, p_std = self.success_models[strat].predict(x)
                c_k, _ = self.cost_models[strat].predict(x)
                l_s, _ = self.latency_models[strat].predict(x)
                c_k = max(0.0, c_k)
                l_s = max(0.0, l_s)
                util = p_succ - self.cost_weight * c_k - self.latency_weight * l_s
                preds.append(
                    Prediction(
                        strategy=strat,
                        p_success=p_succ,
                        uncertainty=p_std,
                        est_cost_tokens=c_k * 1000.0,
                        est_latency_s=l_s * 20.0,
                        utility=util,
                    )
                )

        if not preds:
            return SelectionDecision(
                strategy=rule_strat,
                selector=self.selector,
                used_fallback=True,
                fallback_reason="no_trained_feasible_models",
                predictions=[],
                pareto_frontier=[rule_strat],
                features=asdict(features),
            )

        # Compute non-dominated Pareto frontier on (maximize p_success, minimize cost, minimize latency).
        frontier_names = []
        for a in preds:
            dominated = False
            for b in preds:
                if a.strategy == b.strategy:
                    continue
                if (
                    b.p_success >= a.p_success - 1e-6
                    and b.est_cost_tokens <= a.est_cost_tokens + 1e-6
                    and b.est_latency_s <= a.est_latency_s + 1e-6
                    and (
                        b.p_success > a.p_success + 1e-6
                        or b.est_cost_tokens < a.est_cost_tokens - 1e-6
                        or b.est_latency_s < a.est_latency_s - 1e-6
                    )
                ):
                    dominated = True
                    break
            a.pareto_optimal = not dominated
            if a.pareto_optimal:
                frontier_names.append(a.strategy)

        pool = [p for p in preds if p.pareto_optimal] if self.selector == "pareto" else preds
        best = max(pool, key=lambda p: (p.utility, p.p_success, -p.est_cost_tokens))

        if best.uncertainty > self.max_uncertainty and self.selector != "bandit":
            return SelectionDecision(
                strategy=rule_strat,
                selector=self.selector,
                used_fallback=True,
                fallback_reason=f"high_uncertainty({best.uncertainty:.3f}>{self.max_uncertainty})",
                predictions=preds,
                pareto_frontier=frontier_names,
                features=asdict(features),
            )

        return SelectionDecision(
            strategy=best.strategy,
            selector=self.selector,
            used_fallback=False,
            fallback_reason=None,
            predictions=preds,
            pareto_frontier=frontier_names,
            features=asdict(features),
        )


def evaluate_lofo_selectors(
    records: list[dict],
    *,
    group_key: str = "family",
    cost_weight: float = 0.15,
    latency_weight: float = 0.05,
) -> dict:
    """Out-of-sample Leave-One-Group-Out cross-validation over paired trial matrices.

    Each input row must represent one (case_id, group, available, strategy, features,
    success, total_tokens, duration_seconds). Returns realized success, cost, latency,
    and oracle regret for every selector compared to oracle-best and fixed baselines.
    """
    # Group observations by decision instance (case_id).
    by_case: dict[str, dict[str, dict]] = {}
    case_group: dict[str, str] = {}
    for r in records:
        cid = r["case_id"]
        by_case.setdefault(cid, {})[r["strategy"]] = r
        case_group[cid] = r[group_key]

    groups = sorted(set(case_group.values()))
    selectors = list(SELECTORS)
    results: dict[str, list[dict]] = {sel: [] for sel in selectors}
    oracle_rows = []

    for cid, strat_map in by_case.items():
        # Compute per-case oracle (highest utility among realized arms).
        best_r = max(
            strat_map.values(),
            key=lambda r: (
                1.0 if r["success"] else 0.0
            ) - cost_weight * min(4.0, (r.get("total_tokens") or 500.0) / 1000.0)
            - latency_weight * min(4.0, (r.get("duration_seconds") or 5.0) / 20.0),
        )
        oracle_rows.append(best_r)

    for held_out in groups:
        train_rows = [r for r in records if r[group_key] != held_out]
        test_cases = [cid for cid, g in case_group.items() if g == held_out]

        for sel in selectors:
            orch = AdaptiveSuccessOrchestrator(
                sel, cost_weight=cost_weight, latency_weight=latency_weight
            )
            if sel != "rules":
                orch.fit(train_rows)
            for cid in test_cases:
                strat_map = by_case[cid]
                sample_row = next(iter(strat_map.values()))
                feats = (
                    sample_row["features"]
                    if isinstance(sample_row["features"], ContextFeatures)
                    else ContextFeatures(**sample_row["features"])
                )
                decision = orch.select(feats, sample_row["available"])
                chosen = decision.strategy
                # If chosen strategy wasn't materialized in the offline matrix, map to closest available arm.
                if chosen not in strat_map:
                    chosen = next(
                        (cand for cand in ("selective_enriched", "progressive", "full_history", "selective_summary", "none") if cand in strat_map),
                        next(iter(strat_map)),
                    )
                realized = strat_map[chosen]
                results[sel].append(
                    {
                        "case_id": cid,
                        "group": held_out,
                        "chosen": chosen,
                        "used_fallback": decision.used_fallback,
                        "success": bool(realized["success"]),
                        "total_tokens": realized.get("total_tokens") or 0,
                        "duration_seconds": realized.get("duration_seconds") or 0.0,
                    }
                )

    def agg(rows: list[dict]) -> dict:
        n = len(rows)
        solved = sum(1 for r in rows if r["success"])
        tot_tok = sum(r["total_tokens"] for r in rows)
        tot_sec = sum(r["duration_seconds"] for r in rows)
        return {
            "n": n,
            "solved": solved,
            "success_rate": solved / n if n else 0.0,
            "mean_tokens": tot_tok / n if n else 0.0,
            "tokens_per_solved": tot_tok / solved if solved else None,
            "mean_seconds": tot_sec / n if n else 0.0,
            "fallback_rate": sum(1 for r in rows if r.get("used_fallback")) / n if n else 0.0,
        }

    summary = {sel: agg(rows) for sel, rows in results.items()}
    summary["oracle_upper_bound"] = agg(
        [
            {
                "success": bool(r["success"]),
                "total_tokens": r.get("total_tokens") or 0,
                "duration_seconds": r.get("duration_seconds") or 0.0,
                "used_fallback": False,
            }
            for r in oracle_rows
        ]
    )
    return summary


def save_model_state(orch: AdaptiveSuccessOrchestrator) -> str:
    """Serialize trained selector metadata (no private user text)."""
    return json.dumps(
        {
            "selector": orch.selector,
            "total_samples": orch.total_samples,
            "counts": orch.counts,
        },
        ensure_ascii=False,
    )
