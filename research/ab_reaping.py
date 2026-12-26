"""CIR-01 round 3: a targeted A/B of the sandbox's PID 1 on four mutants (research branch only, not part of #338).

Each session is a fresh sandboxed objmutexec session (its own covering map), measuring the given mutants once.
Model A runs the sandbox of scripts/task_sandbox_old.py (7fce0d42: PID 1 waits for the task only), model B that of
scripts/task_sandbox.py (c6ca4161: PID 1 reaps every ended child). Everything else is the same code.
"""

import argparse
import importlib.util
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import executor_sandbox as xs  # noqa: E402
import object_queue as oq  # noqa: E402
import task_sandbox as new_sb  # noqa: E402

spec = importlib.util.spec_from_file_location("task_sandbox_old", ROOT / "scripts" / "task_sandbox_old.py")
old_sb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(old_sb)  # type: ignore[union-attr]
MODELS = {"A": old_sb, "B": new_sb}


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--order", required=True, help="e.g. ABBA")
    p.add_argument("--runner", required=True)
    p.add_argument("--mutants", required=True, help="comma-separated 64-hex ids")
    p.add_argument("--out", required=True)
    p.add_argument("--repo", default=".")
    oq.add_isolation_args(p)
    p.add_argument("executor", nargs=argparse.REMAINDER)
    a = p.parse_args()
    a.executor = [x for x in a.executor if x != "--"]
    ids = a.mutants.split(",")
    rows = []
    for i, model in enumerate(a.order):
        xs.sb = MODELS[model]
        name = f"ab{a.runner}-{i}{model}"
        t0 = time.time()
        row = {"model": model, "runner": a.runner, "index": i, "session": name, "started": t0}
        try:
            ex = oq.make_executor(a, name)
            row["prepared"] = {k: ex.prepared.get(k) for k in ("prepared_digest", "prepare_ms", "toolchain")}
            ready = ex.setup(None)
            row["timeout_ms"] = ready.get("timeout_ms")
            resp = ex.measure("ab", ids)
            row["response_error"] = resp.get("error")
            row["verdicts"] = {m["id"]: {k: m.get(k) for k in ("status", "outcome", "killed_by", "duration_ms")} for m in resp.get("mutants", [])}
            ex.close()
            rec = ex.session.record(list(ex.closed or []))
            row["session_problems"] = rec["problems"]
            row["zombies_seen"] = rec.get("zombies_seen")
            row["reaped_orphans"] = rec["sandbox"].get("reaped_orphans")
            row["sandbox_module"] = Path(xs.sb.__file__).name
        except Exception as exc:  # a failed session is recorded, never retried
            row["session_error"] = f"{type(exc).__name__}: {exc}"
        row["seconds"] = round(time.time() - t0, 1)
        rows.append(row)
        print(json.dumps({k: row.get(k) for k in ("session", "model", "seconds", "session_error", "response_error")}), flush=True)
        print("  ", {i[:12]: v["status"] for i, v in (row.get("verdicts") or {}).items()}, flush=True)
        Path(a.out).write_text(json.dumps(rows, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
