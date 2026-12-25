#!/usr/bin/env python3
"""CIR-01 P1A section 8: go-mutants against gremlins on the same four Relay packages (read-only, deterministic).

  toolcheck_compare.py reduce RUN_JSON OUT_JSON    keep one record per go-mutants mutant (the run report is ~90 MB)
  toolcheck_compare.py compare REDUCED_JSON EVIDENCE_DIR
                                                   per-package table of both tools and the line overlap of their survivors

RUN_JSON is go-mutants' run report (the `latest.json` of its workspace cache); EVIDENCE_DIR holds the sealed
mutation-shard-report/2 files of the P1A pool run (gremlins verdicts). A go-mutants mutant that no test covers is
"uncovered" here, apart from the survivors, as gremlins' NOT COVERED is apart from its LIVED: efficacy is
(killed + timed out) / (killed + timed out + survived) for both tools.
"""

import glob
import hashlib
import json
import os
import sys
from collections import Counter, defaultdict

KEEP = (
    "display_id",
    "path",
    "line",
    "column",
    "family",
    "rule",
    "original",
    "replacement",
    "outcome",
    "killed_by",
)


def reduce(run_path: str, out_path: str) -> None:
    """Write the per-mutant records of a go-mutants run report, with the run's own digest and summary."""
    raw = open(run_path, "rb").read()
    run = json.loads(raw)
    mutants = [
        {**{k: m.get(k) for k in KEEP}, "uncovered": bool(m.get("uncovered"))}
        for m in sorted(
            run["mutants"], key=lambda m: (m["path"], m["line"], m["column"], m["id"])
        )
    ]
    doc = {
        "schema": "cir01-gomutants-reduced/1",
        "run_report_sha256": hashlib.sha256(raw).hexdigest(),
        "tool_version": run.get("tool_version"),
        "run_id": run.get("run_id"),
        "duration_ms": run.get("duration_ms"),
        "summary": run.get("summary"),
        "mutants": mutants,
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=0, sort_keys=True)
        f.write("\n")


def compare(reduced_path: str, evidence_dir: str) -> None:
    """Print both tools per package and how the lines of their survivors overlap."""
    gm = json.load(open(reduced_path, encoding="utf-8"))["mutants"]
    by_pkg: dict[str, Counter] = defaultdict(Counter)
    gm_lines: dict[tuple, set] = defaultdict(set)
    for m in gm:
        outcome = "uncovered" if m["uncovered"] else m["outcome"]
        by_pkg[os.path.dirname(m["path"])][outcome] += 1
        gm_lines[(m["path"], m["line"])].add(outcome)
    gr_pkg: dict[str, Counter] = defaultdict(Counter)
    gr_lines: dict[tuple, set] = defaultdict(set)
    for path in sorted(glob.glob(os.path.join(evidence_dir, "go-shard-*.json"))):
        for m in json.load(open(path, encoding="utf-8")).get("mutants", []):
            pkg, name, _kind, pos = m["id"].split("|")
            pkg = pkg.removeprefix("./")
            gr_pkg[pkg][m["status"]] += 1
            gr_lines[(pkg + "/" + name, int(pos.split(":")[0]))].add(m["status"])

    def eff(k: int, s: int) -> str:
        return "%.2f" % (100 * k / (k + s)) if k + s else "-"

    print(
        "package          | gremlins: mutants lived notcov eff% | go-mutants: mutants survived uncovered eff%"
    )
    for pkg in sorted(set(by_pkg) | set(gr_pkg)):
        g, c = gr_pkg[pkg], by_pkg[pkg]
        gk, ck = g["KILLED"] + g["TIMED OUT"], c["killed"] + c["timed-out"]
        print(
            f"{pkg:16} | {sum(g.values()):5} {g['LIVED']:5} {g['NOT COVERED']:5} {eff(gk, g['LIVED']):>6} |"
            f" {sum(c.values()):5} {c['survived']:5} {c['uncovered']:5} {eff(ck, c['survived']):>6}"
        )
    lived = {k for k, v in gr_lines.items() if "LIVED" in v}
    surv = {k for k, v in gm_lines.items() if "survived" in v}
    print(
        f"gremlins LIVED lines {len(lived)}: with a go-mutants survivor {len(lived & surv)},"
        f" go-mutants killed every mutant there {sum(1 for k in lived if gm_lines.get(k) and gm_lines[k] <= {'killed', 'timed-out'})}"
    )
    print(
        f"go-mutants survivor lines {len(surv)}: gremlins mutates the line {len(surv & set(gr_lines))},"
        f" gremlins killed every mutant there {sum(1 for k in surv if gr_lines.get(k) and gr_lines[k] <= {'KILLED', 'TIMED OUT'})},"
        f" gremlins does not mutate the line {len(surv - set(gr_lines))}"
    )


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "reduce":
        reduce(sys.argv[2], sys.argv[3])
    elif len(sys.argv) == 4 and sys.argv[1] == "compare":
        compare(sys.argv[2], sys.argv[3])
    else:
        sys.exit(__doc__)
