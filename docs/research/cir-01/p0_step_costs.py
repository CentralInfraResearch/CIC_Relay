#!/usr/bin/env python3
"""Per-job and per-step time split of one GitHub Actions run, from a raw job listing; offline, read-only.

    python3 -I p0_step_costs.py <jobs.json>

The input is a jobs listing as the GitHub API returns it (the CIR-01 baseline keeps the one of run 51003060466 at
merkle-ci experiments/evidence/CIR-01-RELAY-CI-BASELINE-001/raw/jobs/51003060466.json). For every job it prints the
offset of creation, start and end from the earliest job creation, the run time, and the time of the step whose name
starts with "Mutation" (the measurement); the rest of the run time is setup. Times are the API's, one-second resolution.
"""

import datetime as dt
import json
import sys


def ts(s):
    """An API timestamp as an aware datetime."""
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def main():
    """Print one line per job that ran, then the totals of the Go shard jobs."""
    jobs = json.load(open(sys.argv[1], encoding="utf-8"))
    t0 = min(ts(j["created_at"]) for j in jobs)
    rows = []
    for j in jobs:
        if not (j["started_at"] and j["completed_at"]):
            continue
        run = int((ts(j["completed_at"]) - ts(j["started_at"])).total_seconds())
        steps = [
            s
            for s in j["steps"]
            if s["name"].startswith("Mutation") and s["completed_at"]
        ]
        measure = (
            int(
                (
                    ts(steps[0]["completed_at"]) - ts(steps[0]["started_at"])
                ).total_seconds()
            )
            if steps
            else 0
        )
        off = [
            int((ts(j[k]) - t0).total_seconds())
            for k in ("created_at", "started_at", "completed_at")
        ]
        rows.append((j["name"], *off, run, measure))
    for r in sorted(rows, key=lambda r: r[2]):
        print("%-20s created+%5d start+%5d end+%5d run %5d measure %5d" % r)
    go = [r for r in rows if r[0].startswith("go (")]
    print(
        "go shards %d: run %d s, measure %d s, setup %d s; start +%d..+%d, end +%d..+%d"
        % (
            len(go),
            sum(r[4] for r in go),
            sum(r[5] for r in go),
            sum(r[4] - r[5] for r in go),
            min(r[2] for r in go),
            max(r[2] for r in go),
            min(r[3] for r in go),
            max(r[3] for r in go),
        )
    )


if __name__ == "__main__":
    main()
