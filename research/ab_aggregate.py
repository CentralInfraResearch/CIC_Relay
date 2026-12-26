"""Aggregate the A/B rows: per mutant and model the verdict counts, Fisher's exact test, the UNSTABLE rule."""

import collections
import glob
import json
import math
import sys


def fisher(a, b, c, d):
    """Two-sided Fisher exact test of the 2x2 table [[a, b], [c, d]]."""
    n, r1, c1 = a + b + c + d, a + b, a + c

    def p(x):
        return math.comb(r1, x) * math.comb(n - r1, c1 - x) / math.comb(n, c1)

    obs = p(a)
    lo, hi = max(0, c1 - (n - r1)), min(r1, c1)
    return min(1.0, sum(p(x) for x in range(lo, hi + 1) if p(x) <= obs * (1 + 1e-9)))


rows = [r for f in sys.argv[1:] for r in json.load(open(f))]
ok = [r for r in rows if not r.get("session_error") and not r.get("response_error")]
print(f"sessions {len(rows)}, usable {len(ok)}, failed {len(rows) - len(ok)}")
for r in rows:
    if r.get("session_error") or r.get("response_error"):
        print("  FAILED", r["session"], r.get("session_error") or r.get("response_error"))
problems = [r["session"] for r in ok if r.get("session_problems")]
print("sessions with isolation problems:", problems)
for m in ("A", "B"):
    z = [r.get("zombies_seen") for r in ok if r["model"] == m]
    ro = [r.get("reaped_orphans") for r in ok if r["model"] == m]
    print(f"model {m}: sessions {len(z)}, zombies_seen sum {sum(x or 0 for x in z)}, reaped_orphans sum {sum(x or 0 for x in ro)}")
ids = sorted({i for r in ok for i in r["verdicts"]})
out = {}
for i in ids:
    cnt = {m: collections.Counter(r["verdicts"][i]["status"] for r in ok if r["model"] == m and i in r["verdicts"]) for m in "AB"}
    statuses = sorted(set(cnt["A"]) | set(cnt["B"]))
    unstable = any(len(cnt[m]) > 1 for m in "AB")
    p = None
    if len(statuses) == 2:
        s0 = statuses[0]
        p = fisher(cnt["A"][s0], sum(cnt["A"].values()) - cnt["A"][s0], cnt["B"][s0], sum(cnt["B"].values()) - cnt["B"][s0])
    pid1_effect = (p is not None and p < 0.05) or (all(len(cnt[m]) == 1 for m in "AB") and set(cnt["A"]) != set(cnt["B"]))
    out[i] = {"A": dict(cnt["A"]), "B": dict(cnt["B"]), "fisher_p": p, "UNSTABLE": unstable, "pid1_effect": pid1_effect}
    print(f"{i[:12]}  A {dict(cnt['A'])}  B {dict(cnt['B'])}  p={p if p is None else round(p, 4)}  {'UNSTABLE' if unstable else 'stable'}  {'PID1 EFFECT' if pid1_effect else 'no PID1 effect'}")
json.dump(out, open("ab-summary.json", "w"), indent=1)
