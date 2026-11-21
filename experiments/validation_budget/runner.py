"""Explicit submitted replay. Does not modify data or persist production policies."""
import argparse
import hashlib
import json
import random
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter, sleep

import psycopg

from adaptivedb.candidate_search.catalogue import CANDIDATE_TEMPLATES
from adaptivedb.candidate_search.models import HintSet
from adaptivedb.config import get_settings

from .measurement import execute_fresh, measure_pair
from .models import ExperimentConfig
from .policies import confirm, next_action, select_candidate, static_admits


def catalogue(templates=None):
    candidates, aliases, identities = {}, {}, {}
    for name, values in CANDIDATE_TEMPLATES if templates is None else templates:
        if name == "baseline:native":
            continue
        identity = json.dumps(values, sort_keys=True)
        canonical = identities.setdefault(identity, name)
        aliases.setdefault(canonical, []).append(name)
        candidates.setdefault(canonical, HintSet(**values))
    return candidates, aliases


def optimize(method, candidates, config, measure, native_screen, checkpoint=None) -> dict:
    started = perf_counter()
    result = {"method": method, "selected": None, "shortlisted": None,
              "discovery": {}, "confirmation": [], "screening": [],
              "decision": {"accepted": False, "reasons": ["not_searched"]},
              "optimization_wall_ms": 0.0}
    if method == "native":
        return result
    samples = {name: [] for name in candidates}
    confirmation, persistence_seconds = [], 0.

    def elapsed():
        return (perf_counter() - started - persistence_seconds) * 1000

    def persist():
        nonlocal persistence_seconds
        cost = elapsed()
        tick = perf_counter()
        result["optimization_wall_ms"] = cost
        result["discovery"] = {n: [s.to_dict() for s in values] for n, values in samples.items()}
        result["confirmation"] = [s.to_dict() for s in confirmation]
        if checkpoint:
            checkpoint(result)
        persistence_seconds += perf_counter() - tick

    try:
        if method == "static-fixed3":
            for _ in range(3):
                result["screening"].append(native_screen())
                persist()
            screens = result["screening"]
            if (any(s["status"] != "ok" for s in screens)
                    or len({(s["rows"], s["result_hash"]) for s in screens}) != 1
                    or not static_admits([s["query_ms"] for s in screens])):
                return result
        while True:
            action = next_action(samples, elapsed(), config, method)
            if action["candidate"] is None:
                break
            name = action["candidate"]
            result["inflight"] = {"candidate": name, "phase": "discovery"}
            samples[name].append(measure(name, len(samples[name]), "discovery"))
            result["inflight"] = None
            persist()
        result["discovery_stop"] = {**action, "elapsed_ms": elapsed()}
        name = select_candidate(samples, method, config)
        result["shortlisted"] = name
        if name is not None:
            for i in range(config.confirmation_count):
                result["inflight"] = {"candidate": name, "phase": "confirmation"}
                confirmation.append(measure(name, i, "confirmation"))
                result["inflight"] = None
                persist()
            result["decision"] = confirm(confirmation, elapsed(), config.reference_horizon)
            if result["decision"]["accepted"]:
                result["selected"] = name
        cost = elapsed()
        if result["selected"] is not None:
            if result["decision"]["saving_ms"] * config.reference_horizon <= cost:
                result["selected"] = None
                result["decision"]["accepted"] = False
                result["decision"]["reasons"].append("final_decision_cost")
        return result
    except BaseException as exc:
        result["aborted"] = type(exc).__name__
        raise
    finally:
        persist()


def _write(path, data):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
    for attempt in range(10):
        try:
            temporary.replace(path)
            return
        except PermissionError:
            if attempt == 9:
                raise
            sleep(.05)  # Windows antivirus/indexers can briefly deny atomic replace.


def _git(*args):
    return subprocess.check_output(["git", *args], stderr=subprocess.DEVNULL).decode(
        "utf-8", errors="replace").strip()


def _fixtures(paths):
    fixtures = []
    for path in paths:
        for row in json.loads(Path(path).read_text(encoding="utf-8")):
            if row.get("parameters"):
                raise ValueError("v1 accepts only executable, literal trusted fixtures")
            fixtures.append({"query_id": row.get("query_id", row.get("id")),
                             "sql": row["sql"], "source": path})
    ids = [q["query_id"] for q in fixtures]
    if not ids or None in ids or len(set(ids)) != len(ids):
        raise ValueError("fixtures require unique query IDs")
    return fixtures


def _metadata(conn):
    tables = [row[0] for row in conn.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname='public'").fetchall()]
    counts = {}
    for table in ("scan_orders", "crossover_orders", "crossover_customers", "products", "orders"):
        if table in tables:
            # Names are a hardcoded allowlist, never input identifiers.
            counts[table] = conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
    return {"version": conn.execute("SELECT version()").fetchone()[0], "table_counts": counts,
            "settings": conn.execute("SELECT name, setting, unit FROM pg_settings ORDER BY name").fetchall()}


def run_block(config: ExperimentConfig) -> Path:
    config.output.mkdir(parents=True, exist_ok=False)
    if "native" not in config.methods:
        raise ValueError("native method required for matched evaluation")
    started = perf_counter()
    fixtures = _fixtures(config.fixture_paths)
    arms, aliases = catalogue()
    settings = get_settings()
    data = {"status": "initializing", "queries": []}
    try:
        with (psycopg.connect(settings.postgres.dsn, autocommit=True, connect_timeout=5) as primary,
              psycopg.connect(settings.shadow_postgres.dsn, autocommit=True, connect_timeout=5) as shadow):
            manifest = {
                "created": datetime.now(UTC).isoformat(), "config": config.to_dict(),
                "git_head": _git("rev-parse", "HEAD"), "git_status": _git("status", "--short"),
                "dirty_diff_sha256": hashlib.sha256(_git("diff", "HEAD").encode()).hexdigest(),
                "source_sha256": {str(p): hashlib.sha256(p.read_bytes()).hexdigest()
                                  for p in Path("experiments/validation_budget").glob("*.py")},
                "fixtures": fixtures, "catalogue": {n: h.model_dump(exclude_none=True)
                                                   for n, h in arms.items()},
                "commands": {n: h.to_local_set_commands() for n, h in arms.items()},
                "aliases": aliases, "primary": _metadata(primary), "shadow": _metadata(shadow),
                "cost_boundary": "shared initialization and artifact persistence excluded; all method-specific screening/search/confirmation and fresh execution included",
            }
            manifest["shared_initialization_ms"] = (perf_counter() - started) * 1000
            protocol_config = {k: v for k, v in config.to_dict().items() if k not in ("seed", "output")}
            protocol = {"config": protocol_config, "fixtures": fixtures,
                        "catalogue": manifest["catalogue"], "source": manifest["source_sha256"],
                        "primary": manifest["primary"], "shadow": manifest["shadow"]}
            manifest["protocol_sha256"] = hashlib.sha256(
                json.dumps(protocol, sort_keys=True).encode()).hexdigest()
            with (config.output / "manifest.json").open("x", encoding="utf-8") as file:
                json.dump(manifest, file, indent=2)
            methods = list(config.methods)
            random.Random(42).shuffle(methods)
            offset = (config.seed - 42) % len(methods)
            methods = methods[offset:] + methods[:offset]
            data.update(status="running", method_order=methods)
            for qi, fixture in enumerate(fixtures):
                names = list(arms)
                random.Random(config.seed + qi).shuffle(names)
                candidates = {name: arms[name] for name in names}
                sql = fixture["sql"]
                record = {"query_id": fixture["query_id"], "candidate_order": names,
                          "methods": {}, "execution": {m: [] for m in methods}}
                data["queries"].append(record)
                for method in methods:
                    def measure(name, index, phase, sql=sql, candidates=candidates):
                        return measure_pair(shadow, sql, candidates[name],
                                            bool((index + config.seed + (phase == "confirmation")) % 2))

                    def checkpoint(state, method=method, record=record):
                        record["methods"][method] = state
                        _write(config.output / "results.json", data)

                    record["methods"][method] = optimize(
                        method, candidates, config, measure,
                        lambda sql=sql: execute_fresh(shadow, sql, None), checkpoint)
                    _write(config.output / "results.json", data)
                    print(f"{fixture['query_id']} {method}: selected="
                          f"{record['methods'][method]['selected']} cost="
                          f"{record['methods'][method]['optimization_wall_ms']:.1f}ms", flush=True)
                # New primary observations only; no discovery/confirmation samples reused.
                expected = None
                for index in range(max(config.horizons)):
                    evaluation_order = methods[index % len(methods):] + methods[:index % len(methods)]
                    for method in evaluation_order:
                        tick = perf_counter()
                        selected = record["methods"][method]["selected"]
                        sample = execute_fresh(primary, sql, candidates[selected] if selected else None)
                        sample["wall_ms"] = (perf_counter() - tick) * 1000
                        sample["index"] = index
                        record["execution"][method].append(sample)
                    native = record["execution"]["native"][-1]
                    if expected is None:
                        expected = (native["rows"], native["result_hash"])
                    for method in methods:
                        sample = record["execution"][method][-1]
                        sample["correct"] = (sample["status"] == "ok" and bool(sample["result_hash"])
                                             and (sample["rows"], sample["result_hash"]) == expected)
                        if not sample["correct"]:
                            raise RuntimeError(f"fresh execution failure: {fixture['query_id']} {method}")
                    if (index + 1) % 50 == 0:
                        _write(config.output / "results.json", data)
                _write(config.output / "results.json", data)
                print(f"{fixture['query_id']}: {max(config.horizons)} fresh executions/method complete",
                      flush=True)
            data["status"] = "complete"
    except BaseException as exc:
        data.update(status="failed", error=str(exc))
        raise
    finally:
        _write(config.output / "results.json", data)
    return config.output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    values = json.loads(args.config.read_text(encoding="utf-8"))
    values.update(seed=args.seed, output=args.output)
    print(run_block(ExperimentConfig(**values)))


if __name__ == "__main__":
    main()
