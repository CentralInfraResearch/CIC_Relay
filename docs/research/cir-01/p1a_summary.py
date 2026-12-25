#!/usr/bin/env python3
"""Summarise the CIR-01 P1A local experiment (B twice, C once) from its raw files; read-only and deterministic.

Inputs, all in one experiment directory: times.log (the driver's wall-clock stamps), b1/ and b2/ (the shard reports
of `go_shards.py run`), c-log/ (the pool's write-once log, its seal and evidence), cmp-*.json (`mutation_pool.py
compare`) and re-*.json (`mutation_pool.py remeasure`). Output: one JSON document on standard output.

usage: p1a_summary.py EXPERIMENT_DIR
"""

import json
import sys
from pathlib import Path


def load(p: Path) -> dict:
    """A JSON document."""
    return json.loads(p.read_text(encoding="utf-8"))


def times(d: Path) -> dict:
    """{label: (start, end)} of the B runs and C, and the per-shard B intervals, from times.log."""
    out: dict = {"shards": {}}
    for line in (d / "times.log").read_text(encoding="utf-8").splitlines():
        f = line.split()
        if f[:1] == ["B"] and f[2] in ("start", "end"):
            out.setdefault(f[1], {})[f[2]] = float(f[3])
        elif f[:1] == ["C"]:
            out.setdefault("c", {})[f[1]] = float(f[-1])
        elif len(f) >= 5 and f[1] == "shard":
            kv = dict(x.split("=", 1) for x in f[3:])
            out["shards"].setdefault(f[0], []).append(
                {
                    "shard": int(f[2]),
                    "rc": int(kv["rc"]),
                    "seconds": round(float(kv["end"]) - float(kv["start"]), 1),
                }
            )
    return out


def b_run(d: Path, label: str, t: dict) -> dict:
    """Wall clock, runner time and unit times of one B run."""
    shards = sorted(t["shards"][label], key=lambda s: s["shard"])
    units = []
    for f in sorted((d / label).glob("go-shard-*.json")):
        units += [u["seconds"] for u in load(f)["units"]]
    return {
        "wall_seconds": round(t[label]["end"] - t[label]["start"], 1),
        "runner_seconds": round(sum(s["seconds"] for s in shards), 1),
        "longest_shard_seconds": max(s["seconds"] for s in shards),
        "shards": shards,
        "unit_seconds_sum": round(sum(units), 1),
        "jobs": len(shards),
        "tool_inits": len(shards),
    }


def c_run(d: Path, t: dict) -> dict:
    """Wall clock, worker inits, utilisation, per-task preparation and teardown of the pool run."""
    log = d / "c-log"
    seal = load(log / "seal.json")
    inits = {
        p.parent.name: load(p) for p in sorted((log / "workers").glob("*/init.json"))
    }
    tasks = []
    busy: dict[str, float] = {}
    for rd in sorted((log / "results").iterdir()):
        for rf in sorted(rd.glob("*.json")):
            r = load(rf)
            claim = load(log / "claims" / rd.name / rf.name)
            clean = load(log / "cleanup" / rd.name / rf.name)
            dry = sum(x["seconds"] for x in r["timings"] if x["step"] == "dry-run")
            meas = sum(x["seconds"] for x in r["timings"] if x["step"] == "measure")
            row = {
                "task": rd.name[:12],
                "epoch": r["epoch"],
                "worker": r["worker"],
                "claim_to_result_seconds": round(r["at"] - claim["at"], 1),
                "dry_run_seconds": round(dry, 1),
                "measure_seconds": round(meas, 1),
                "workspace_and_start_seconds": round(r["seconds"] - dry - meas, 1),
                "teardown_seconds": round(clean["at"] - r["at"], 1),
                "measure_repeats": sum(
                    1 for x in r["timings"] if x["step"] == "measure"
                ),
            }
            tasks.append(row)
            busy[r["worker"]] = busy.get(r["worker"], 0.0) + clean["at"] - claim["at"]
    start = min(i["at"] - i["seconds"] for i in inits.values())
    end = max(load(p)["at"] for p in (log / "cleanup").rglob("*.json"))
    span = end - start
    wall = round(t["c"]["end"] - t["c"]["start"], 1)
    return {
        "wall_seconds": wall,
        "workers": len(inits),
        "tool_inits": len(inits),
        "init_seconds": {w: i["seconds"] for w, i in inits.items()},
        "runner_seconds": round(span * len(inits), 1),
        "utilisation": {w: round(busy.get(w, 0.0) / span, 3) for w in inits},
        "idle_seconds": {w: round(span - busy.get(w, 0.0), 1) for w in inits},
        "tasks": sorted(tasks, key=lambda x: -x["claim_to_result_seconds"]),
        "sum": {
            k: round(sum(x[k] for x in tasks), 1)
            for k in (
                "dry_run_seconds",
                "measure_seconds",
                "workspace_and_start_seconds",
                "teardown_seconds",
            )
        },
        "seal": {
            "digest": seal["digest"],
            "pass": seal["verdict"]["pass"],
            "verify_error": seal["verdict"]["verify_error"],
            "measurement_conflicts": seal["verdict"]["measurement_conflicts"],
            "stale": len(seal["stale"]),
            "attempts_max": max(v["attempts"] for v in seal["tasks"].values()),
            "corrupt_records": seal["corrupt_records"],
            "ci_root": seal["ci_root"],
            "judge": seal["verdict"]["judge"],
        },
    }


def main(argv: list[str]) -> int:
    """Print the summary."""
    d = Path(argv[1])
    t = times(d)
    out = {
        "schema": "cir-01-p1a-summary/1",
        "plan_digest": load(d / "plan.json")["digest"],
        "mutants": load(d / "plan.json")["count"],
        "b1": b_run(d, "b1", t),
        "b2": b_run(d, "b2", t),
        "c": c_run(d, t),
        "compare": {},
        "remeasure": {},
    }
    for f in sorted(d.glob("cmp-*.json")):
        c = load(f)
        out["compare"][f.stem] = {
            "mutants": c["mutants"],
            "same": c["same"],
            "detected_split": len(c["detected_split"]),
            "conflict": len(c["conflict"]),
            "conflicts": c["conflict"],
        }
    for f in sorted(d.glob("re-*.json")):
        r = load(f)
        out["remeasure"][f.stem] = {
            "split_mutants": len(r["rows"]),
            "deterministic": r["deterministic"],
            "rows": r["rows"],
        }
    json.dump(out, sys.stdout, indent=1, sort_keys=True)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
