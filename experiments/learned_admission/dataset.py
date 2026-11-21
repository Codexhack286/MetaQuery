"""Strict opportunity labels; never reinterpret historical gross-speedup flags."""
import hashlib
from dataclasses import fields
from math import isfinite
from statistics import median

from experiments.validation_budget.models import PairSample
from experiments.validation_budget.policies import confirm

GROUPS = {
    **{q: ("scan-selectivity", "scan-selectivity")
       for q in ("scan_rare", "scan_medium", "scan_common")},
    **{q: ("join-crossover", "join-crossover") for q in ("join_selective", "join_broad")},
    **{q: (f"shop/{q}", "AdaptiveShop") for q in (
        "revenue_by_category", "top_products", "customer_spending", "sales_trend",
        "inventory_turnover", "review_avg")},
}
HORIZONS = (20, 100, 500)


def nonnegative(value) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("missing/invalid numeric evidence") from exc
    if not isfinite(number) or number < 0:
        raise ValueError("negative or nonfinite evidence")
    return number


def walk(plan):
    yield plan
    for child in plan.get("Plans", []):
        yield from walk(child)


def admission_features(probe: dict, horizon: int) -> dict[str, float]:
    samples = probe["samples"]
    if len(samples) != 3:
        raise ValueError("three independent admission probes required")
    plan = probe["plan"]
    nodes = list(walk(plan))
    return {
        "native_median_ms": median(nonnegative(s["query_ms"]) for s in samples),
        "horizon": nonnegative(horizon),
        "est_cost": nonnegative(plan.get("Total Cost")),
        "est_rows": nonnegative(plan.get("Plan Rows")),
        "num_joins": float(sum("Join" in n.get("Node Type", "") or
                              n.get("Node Type") == "Nested Loop" for n in nodes)),
        "num_sorts": float(sum(n.get("Node Type") in ("Sort", "Incremental Sort") for n in nodes)),
        "num_aggs": float(sum(n.get("Node Type") in ("Aggregate", "Group") for n in nodes)),
        "parallel": float(any(n.get("Parallel Aware") or n.get("Workers Planned", 0) for n in nodes)),
    }


def policy_net_ms(admitted: bool, incremental_net_ms: float, probe_ms: float,
                  inference_ms: float = 0.0) -> float:
    probe_ms, inference_ms = nonnegative(probe_ms), nonnegative(inference_ms)
    if not isfinite(incremental_net_ms):
        raise ValueError("nonfinite net target")
    return -probe_ms - inference_ms + (incremental_net_ms if admitted else 0.)


def _validate_evidence(record):
    query_id = record["query_id"]
    if query_id not in GROUPS or (
        record["template_group"], record["generator_family"]) != GROUPS[query_id]:
        raise ValueError("unregistered query/group correspondence")
    probe, decision = record["probe"], record["decision"]
    if probe["status"] != "complete" or len(probe["samples"]) != 3:
        raise ValueError("incomplete paid probe")
    reference = (probe["samples"][0]["rows"], probe["samples"][0]["result_hash"])
    if not reference[1] or any(s["status"] != "ok" or (s["rows"], s["result_hash"]) != reference
                               for s in probe["samples"]):
        raise ValueError("invalid native probe evidence")
    ids = [s["sample_id"] for s in probe["samples"]] + [probe["plan_sample_id"]]
    raw_pairs = []
    for samples in decision.get("discovery", {}).values():
        if len(samples) > 3:
            raise ValueError("discovery exceeded fixed sample count")
        raw_pairs.extend(samples)
    confirmations = decision.get("confirmation", [])
    raw_pairs.extend(confirmations)
    pair_fields = {f.name for f in fields(PairSample)}
    for raw in raw_pairs:
        sample = PairSample(**{k: v for k, v in raw.items() if k in pair_fields})
        if not sample.correct or (sample.native_rows, sample.native_hash) != reference:
            raise ValueError("invalid paired evidence")
        ids.append(raw["sample_id"])
    for samples in record["execution"].values():
        for s in samples:
            if s["status"] != "ok" or not s["correct"] or (s["rows"], s["result_hash"]) != reference:
                raise ValueError("invalid fresh execution evidence")
            ids.append(s["sample_id"])
    prefix = f"{record['seed']}/{query_id}/"
    if (any(not isinstance(i, str) or not i.startswith(prefix) for i in ids)
            or len(set(ids)) != len(ids)):
        raise ValueError("overlapping/invalid observation identities")
    if decision["selected"] is not None:
        if not confirmations:
            raise ValueError("missing confirmation evidence")
        samples = [PairSample(**{k: v for k, v in r.items() if k in pair_fields}) for r in confirmations]
        if (decision.get("shortlisted") != decision["selected"]
                or len(decision.get("discovery", {}).get(decision["selected"], [])) != 3
                or not decision.get("decision", {}).get("accepted")
                or not confirm(samples, nonnegative(decision["optimization_wall_ms"]), 100)["accepted"]):
            raise ValueError("unsupported confirmation acceptance")


def opportunity_rows(record: dict) -> list[dict]:
    try:
        if record["status"] != "complete":
            raise ValueError("incomplete opportunity")
        _validate_evidence(record)
        probe = record["probe"]
        cost = nonnegative(record["decision"]["optimization_wall_ms"])
        probe_cost = nonnegative(probe["cost_ms"])
        streams = record["execution"]
        if any(len(streams[name]) != 500 for name in ("native", "action")):
            raise ValueError("incomplete evaluation prefixes")
        for samples in streams.values():
            for sample in samples:
                if not sample["correct"]:
                    raise ValueError("invalid execution evidence")
                nonnegative(sample["wall_ms"])
        accepted = record["decision"]["selected"] is not None
        rows = []
        for horizon in HORIZONS:
            net = (sum(s["wall_ms"] for s in streams["native"][:horizon])
                   - sum(s["wall_ms"] for s in streams["action"][:horizon]) - cost)
            rows.append({
                "query_id": record["query_id"], "template_group": record["template_group"],
                "generator_family": record["generator_family"], "horizon": horizon,
                "features": admission_features(probe, horizon),
                "accepted": accepted, "y_profitable_search": accepted and net > 0,
                "incremental_action_net_ms": net, "probe_cost_ms": probe_cost,
                "action_cost_ms": cost, "sample_weight": 1 / 3,
            })
        return rows
    except (KeyError, TypeError) as exc:
        raise ValueError("missing opportunity evidence") from exc


def pilot_readiness(records: list[dict], registry: dict | None = None) -> dict:
    positive, negative, invalid = set(), set(), []
    for record in records:
        try:
            if registry is not None:
                identity = registry.get(record.get("query_id"), {})
                if record.get("sql_sha256") != identity.get("sql_sha256"):
                    raise ValueError("fixture identity differs from registry")
            primary = next(r for r in opportunity_rows(record) if r["horizon"] == 100)
            (positive if primary["y_profitable_search"] else negative).add(primary["template_group"])
        except ValueError as exc:
            invalid.append({"query_id": record.get("query_id"), "reason": str(exc)})
    negative -= positive
    reasons = []
    ids = [r.get("query_id") for r in records]
    if len(ids) != len(GROUPS) or set(ids) != set(GROUPS):
        reasons.append("incomplete_or_duplicate_eleven_query_inventory")
    if len(positive) < 2:
        reasons.append("fewer_than_two_positive_template_groups_at_H100")
    if len(negative) < 2:
        reasons.append("fewer_than_two_other_negative_template_groups_at_H100")
    if invalid:
        reasons.append("invalid_or_incomplete_opportunities")
    return {"ready": not reasons, "primary_horizon": 100, "positive_groups": sorted(positive),
            "negative_groups": sorted(negative), "invalid": invalid, "reasons": reasons}


def group_registry(fixtures: list[dict]) -> dict:
    ids = [q["query_id"] for q in fixtures]
    if len(set(ids)) != len(ids) or set(ids) != set(GROUPS):
        raise ValueError("expected exactly eleven registered trusted fixtures")
    return {q["query_id"]: {
        "template_group": GROUPS[q["query_id"]][0],
        "generator_family": GROUPS[q["query_id"]][1],
        "sql_sha256": hashlib.sha256(q["sql"].encode()).hexdigest(),
    } for q in fixtures}
