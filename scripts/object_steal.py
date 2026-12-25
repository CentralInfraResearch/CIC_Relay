#!/usr/bin/env python3
"""CIR-01 P3 (research fork): work stealing for the object queue (scripts/object_queue.py).

The queue's records, epochs, fencing and finalize are unchanged; what changes is how a worker comes to a task:

  deal       the task set is dealt over the planned workers before anyone starts (weighted LPT, heaviest first:
             task_weight from measured seconds per mutant), so every worker owns a share and works it from the head
             without reading the log: it claims its next batch (create-only claim refs, one atomic push) and writes
             its records to its own log branch (GitRefLog.append: one writer, fast-forward only, never a conflict)
  active     a worker is active while its branch moves (alive/<worker>.json younger than lease_seconds); a planned
             worker that has not come, or has stopped, owns nothing it can keep: its unclaimed tasks are stolen first
  batches    sized by time, not by count: a worker claims tasks of total weight >= batch_cycles x its own measured
             coordination cycle (a read, a claim push, a record push), heaviest first, at most its fair part of what
             is left (remaining weight / active workers) unless one task is heavier; a refused claim strikes the task
             and the batch is built from the rest without a read (as object_queue.claim_batch)
  steal      when its share is done, a worker reads the log (one fetch: claim refs + log branches) and takes a batch
             from the owner with the most READY weight, inactive owners first, at most half of that owner's READY
             weight (all of it from an inactive owner)
  prefetch   the next batch is claimed in a thread while the current one is measured, once about one cycle is left
"""

from __future__ import annotations

import json
import random
import statistics
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Callable

import mutation_pool as mp
import object_queue as oq


def deal(
    ts: dict, weights: dict[str, float], workers: list[str]
) -> dict[str, list[dict]]:
    """{worker: its share, heaviest first}: every task to the least loaded worker, heaviest task first (ties by task
    id, then by the worker's place in `workers`); decided by the task set, the weights and the planned workers.
    """
    shares: dict[str, list[dict]] = {w: [] for w in workers}
    load = {w: 0.0 for w in workers}
    for t in sorted(ts["tasks"], key=lambda t: (-weights[t["task_id"]], t["task_id"])):
        w = min(workers, key=lambda x: (load[x], workers.index(x)))
        shares[w].append(t)
        load[w] += weights[t["task_id"]]
    return shares


def active_workers(log: oq.GitRefLog, policy: dict, now: float) -> set[str]:
    """The workers whose log branch moved within lease_seconds (by the wall stamp of their alive record)."""
    out = set()
    for name, rec in log.records("alive").items():
        if now - float(rec.get("wall", 0.0)) <= float(policy["lease_seconds"]):
            out.add(name[: -len(".json")] if name.endswith(".json") else name)
    return out


def pick(
    candidates: list[dict],
    weights: dict[str, float],
    target: float,
    cap: float,
) -> list[dict]:
    """A batch from candidates (heaviest first): add tasks until the batch weighs at least `target`; never above
    max(the first task's weight, cap) (a task heavier than that goes alone)."""
    if not candidates:
        return []
    first = candidates[0]
    limit = max(weights[first["task_id"]], cap)
    out, load = [first], weights[first["task_id"]]
    for t in candidates[1:]:
        if load >= target:
            break
        if load + weights[t["task_id"]] <= limit:
            out.append(t)
            load += weights[t["task_id"]]
    return out


class Cycle:
    """The worker's coordination cycle in seconds: a moving average of what a batch cost besides measuring."""

    def __init__(self, initial: float, alpha: float = 0.3, floor: float = 1.0):
        """Start at `initial` seconds."""
        self.value, self.alpha, self.floor = float(initial), alpha, floor
        self.samples: list[float] = []

    def add(self, seconds: float) -> None:
        """One more observation."""
        self.samples.append(seconds)
        self.value = max(
            self.floor, (1 - self.alpha) * self.value + self.alpha * seconds
        )


class Planner:
    """Chooses and claims this worker's next batch: from its own share without a read, then by stealing."""

    def __init__(
        self,
        log: oq.GitRefLog,
        ts: dict,
        policy: dict,
        name: str,
        weights: dict[str, float],
        planned: list[str],
        cycle: Cycle,
        out: Callable[..., None] = print,
        poll: float = 5.0,
    ):
        """The share of `name` in the deal over `planned`."""
        self.log, self.ts, self.policy, self.name = log, ts, policy, name
        self.weights, self.planned, self.cycle, self.out, self.poll = (
            weights,
            planned,
            cycle,
            out,
            poll,
        )
        self.by_id = {t["task_id"]: t for t in ts["tasks"]}
        self.shares = deal(ts, weights, planned)
        self.owner = {t["task_id"]: w for w, ts_ in self.shares.items() for t in ts_}
        self.own = list(self.shares.get(name, []))
        self.tried: set[str] = (
            set()
        )  # own tasks this worker claimed or found claimed (never tried again)
        self.struck: set[str] = (
            set()
        )  # tasks a refused push named since the last read of the log
        self.fair = sum(weights.values()) / max(1, len(planned))
        self.standby = False
        self.stealing = False
        self.stats = {
            "own_conflicts": 0,
            "steal_conflicts": 0,
            "own_batches": 0,
            "steal_batches": 0,
            "reads": 0,
            "conflicts": 0,
            "stolen_tasks": 0,
        }

    def _claim(
        self, tasks: list[dict], epochs: dict[str, int]
    ) -> list[tuple[dict, int]]:
        """One atomic push of claims; on a refusal the named tasks are struck and [] is returned."""
        recs = [
            (
                f"claims/{mp.plain(t['task_id'])}/{mp.epoch_name(epochs[t['task_id']])}",
                {
                    "kind": "claim",
                    "task_id": t["task_id"],
                    "epoch": epochs[t["task_id"]],
                    "worker": self.name,
                    "lease_seconds": self.policy["lease_seconds"],
                    "batch": len(tasks),
                },
            )
            for t in tasks
        ]
        if self.log.write_many(recs):
            return [(t, epochs[t["task_id"]]) for t in tasks]
        self.stats["conflicts"] += 1
        self.stats["steal_conflicts" if self.stealing else "own_conflicts"] += 1
        taken = set(self.log.last_conflicts) or {r for r, _ in recs}
        for t, (r, _) in zip(tasks, recs):
            if r in taken:
                self.struck.add(t["task_id"])
        return []

    def target(self) -> float:
        """The weight a batch should reach: policy batch_cycles x the current cycle."""
        return float(self.policy.get("batch_cycles", 2.0)) * self.cycle.value

    def own_batch(self) -> list[tuple[dict, int]]:
        """The next batch of the own share, claimed at epoch 1 without reading the log."""
        while True:
            left = [
                t
                for t in self.own
                if t["task_id"] not in self.tried and t["task_id"] not in self.struck
            ]
            if not left:
                return []
            batch = pick(left, self.weights, self.target(), self.fair)
            got = self._claim(batch, {t["task_id"]: 1 for t in batch})
            for t in batch:
                if got or t["task_id"] in self.struck:
                    self.tried.add(
                        t["task_id"]
                    )  # claimed now, or claimed by a thief: not ours to try again
            if got:
                self.stats["own_batches"] += 1
                return got

    def steal_batch(self) -> tuple[str, list[tuple[dict, int]]]:
        """Read the log and claim a batch from another owner: ("got", batch), ("retry", []) after a refused push,
        ("wait", []) when nothing is READY now and this worker stands by, ("done", []) when every task is final or
        this worker leaves."""
        self.stealing = True
        self.log.refresh()
        self.struck = set()
        self.stats["reads"] += 1
        now = self.log.clock()
        states = mp.fold(self.log, self.ts, self.policy, now)
        if mp.all_final(states):
            return "done", []
        active = active_workers(self.log, self.policy, now) | {self.name}
        ready = [
            t for t in self.ts["tasks"] if states[t["task_id"]]["state"] == "READY"
        ]
        remaining = sum(
            self.weights[t["task_id"]]
            for t in self.ts["tasks"]
            if states[t["task_id"]]["state"] != "DONE"
        )
        self.fair = remaining / max(1, len(active))
        if not ready:
            if not self.standby:
                slots = int(self.policy.get("standby_workers", 1))
                self.standby = any(
                    self.log.write_once(
                        f"standby/{k}.json",
                        {"kind": "standby", "worker": self.name, "slot": k},
                    )
                    for k in range(1, slots + 1)
                )
                if not self.standby:
                    self.out(
                        f"{self.name}: nothing left to steal, {slots} standby worker(s) stay; leaving"
                    )
                    return "done", []
                self.out(
                    f"{self.name}: nothing left to steal; standing by until every task is final"
                )
            return "wait", []
        per_owner: dict[str, list[dict]] = {}
        for t in ready:
            per_owner.setdefault(self.owner.get(t["task_id"], ""), []).append(t)

        def weight(ts_: list[dict]) -> float:
            return sum(self.weights[t["task_id"]] for t in ts_)

        rng = random.Random(f"{self.name}-{self.stats['reads']}")
        while per_owner:
            # inactive owners (and this worker's own READY tasks) first: nobody works them, take the heaviest first;
            # else an active owner, from the tail of its share (it works from the head), at most half of its READY
            # weight. Among the candidates the victim is drawn in proportion to its READY weight (seeded by the
            # worker and its read), so thieves do not all aim at the same owner and the same tasks
            free_pool = sorted(
                w for w in per_owner if w not in active or w == self.name
            )
            names = free_pool or sorted(per_owner)
            victim = rng.choices(names, weights=[weight(per_owner[w]) for w in names])[
                0
            ]
            free = victim not in active or victim == self.name
            heavy_first = sorted(
                per_owner[victim],
                key=lambda t: (-self.weights[t["task_id"]], t["task_id"]),
            )
            if free:
                # thieves of the same free owner spread over the head of its list: a random start among as many
                # candidates as there are active workers, drawn anew at every read (no worker always starts late)
                k = rng.randrange(min(len(heavy_first), max(1, len(active))))
                cands, cap = heavy_first[k:] + heavy_first[:k], max(
                    self.fair, weight(heavy_first)
                )
            else:
                cands = heavy_first[::-1]
                cap = min(self.fair, weight(cands) / 2)
            batch = pick(cands, self.weights, self.target(), cap)
            got = self._claim(
                batch, {t["task_id"]: states[t["task_id"]]["epoch"] + 1 for t in batch}
            )
            if got:
                self.stats["steal_batches"] += 1
                self.stats["stolen_tasks"] += sum(
                    1 for t, _ in got if self.owner.get(t["task_id"]) != self.name
                )
                return "got", got
            # refused: drop what the push named and try again from what is left, without a read
            per_owner = {
                w: [t for t in ts_ if t["task_id"] not in self.struck]
                for w, ts_ in per_owner.items()
            }
            per_owner = {w: ts_ for w, ts_ in per_owner.items() if ts_}
        return "retry", []

    def next_batch(self) -> list[tuple[dict, int]]:
        """The next batch to measure; [] when this worker is done (every task final, or it leaves)."""
        t0 = time.time()
        got = self.own_batch()
        if not got:
            while True:
                kind, got = self.steal_batch()
                if kind == "got" or kind == "done":
                    break
                if kind == "wait":
                    time.sleep(self.poll)
                    t0 = time.time()  # standing by is not coordination
        if got:
            self.cycle.add(time.time() - t0)
        return got


class BranchHeartbeat(threading.Thread):
    """Every interval, one commit on the worker's log branch with a beat for every claimed, unfinished task."""

    def __init__(self, log: oq.GitRefLog, worker: str, interval: float):
        """Beats of `worker` every `interval` seconds."""
        super().__init__(daemon=True)
        self.log, self.worker, self.interval = log, worker, interval
        self.pending: dict[tuple[str, int], int] = {}
        self.lock = threading.Lock()
        self.halt = threading.Event()

    def add(self, task_id: str, epoch: int) -> None:
        """Beat for (task, epoch) from now on."""
        with self.lock:
            self.pending[(task_id, epoch)] = 0

    def done(self, task_id: str, epoch: int) -> None:
        """No more beats for (task, epoch)."""
        with self.lock:
            self.pending.pop((task_id, epoch), None)

    def run(self) -> None:
        """Beat until stopped; an empty beat still renews alive/<worker>.json."""
        while not self.halt.wait(self.interval):
            with self.lock:
                for k in self.pending:
                    self.pending[k] += 1
                items = [
                    (
                        f"beats/{mp.plain(tid)}/{e:06d}/{self.worker}-{n:06d}.json",
                        {
                            "kind": "beat",
                            "task_id": tid,
                            "epoch": e,
                            "worker": self.worker,
                        },
                    )
                    for (tid, e), n in self.pending.items()
                ]
            self.log.append(self.worker, items)

    def stop(self) -> None:
        """Stop beating and wait for the thread."""
        self.halt.set()
        self.join()


def steal_worker(
    log: oq.GitRefLog,
    ts: dict,
    policy: dict,
    name: str,
    executor: oq.Executor,
    planned: list[str],
    seconds: dict[str, float] | None = None,
    out: Callable[..., None] = print,
    shared: oq.GitRefLog | None = None,
    share_wait: float = 600.0,
    poll: float = 5.0,
) -> dict:
    """Measure the own share, then steal, until every task is final; returns this worker's account."""
    oq.check_taskset(ts)
    session_ids = sorted(m["id"] for m in executor.prepared["mutants"])
    if session_ids != ts["catalogue_ids"]:
        raise mp.PoolError(
            "CATALOGUE_DRIFT",
            f"the prepared session holds {len(session_ids)} mutants, the task set {len(ts['catalogue_ids'])}",
        )
    jobs = int(policy.get("jobs", 4))
    weights = {t["task_id"]: oq.task_weight(t, seconds, jobs) for t in ts["tasks"]}
    t_setup = time.time()
    taken = oq.shared_setup(shared, executor, name, share_wait, out) if shared else None
    if not executor.ready:
        executor.setup(taken)
    setup_s = time.time() - t_setup
    cycle = Cycle(float(policy.get("cycle_seconds", 12.0)))
    plan = Planner(log, ts, policy, name, weights, planned, cycle, out, poll)
    log.append(
        name,
        [
            (
                f"workers/{name}.json",
                {
                    "kind": "worker",
                    "worker": name,
                    "steal": {
                        "planned": planned,
                        "own_tasks": len(plan.own),
                        "own_weight": round(
                            sum(weights[t["task_id"]] for t in plan.own), 1
                        ),
                    },
                    "ready": {
                        k: v
                        for k, v in executor.ready.items()
                        if k not in ("mutants", "shared")
                    },
                },
            )
        ],
    )
    out(
        f"{name}: owns {len(plan.own)} tasks, {sum(weights[t['task_id']] for t in plan.own):.0f} s of weight"
    )
    beat = BranchHeartbeat(log, name, policy["heartbeat_seconds"])
    beat.start()
    pool = ThreadPoolExecutor(max_workers=1)
    done = 0
    measure_s = record_s = 0.0
    try:
        batch = plan.next_batch()
        while batch:
            for t, e in batch:
                beat.add(t["task_id"], e)
            nxt: Future | None = None
            left = sum(weights[t["task_id"]] for t, _ in batch)
            for t, e in batch:
                left -= weights[t["task_id"]]
                if nxt is None and left <= cycle.value:
                    nxt = pool.submit(
                        plan.next_batch
                    )  # claim the next batch while this one finishes
                tid = mp.plain(t["task_id"])
                t1 = time.time()
                resp = executor.measure(t["task_id"], t["expected"])
                secs = time.time() - t1
                measure_s += secs
                if resp.get("error"):
                    recs = [
                        (
                            f"failed/{tid}/{mp.epoch_name(e)}",
                            {
                                "kind": "failed",
                                "task_id": t["task_id"],
                                "epoch": e,
                                "worker": name,
                                "error": resp["error"],
                            },
                        )
                    ]
                    out(
                        f"{name}: task {tid[:12]} epoch {e} FAILED: {resp['error'][:200]}"
                    )
                else:
                    recs = [
                        (
                            f"results/{tid}/{mp.epoch_name(e)}",
                            {
                                "kind": "result",
                                "plan_digest": ts["plan_digest"],
                                "task_id": t["task_id"],
                                "epoch": e,
                                "input_merkle_hash": t["input_merkle_hash"],
                                "worker": name,
                                "seconds": round(secs, 3),
                                "mutants": [
                                    {
                                        "id": v["id"],
                                        "status": v["status"],
                                        "duration_ms": v.get("duration_ms", 0),
                                        **(
                                            {"retimed": True}
                                            if v.get("retimed")
                                            else {}
                                        ),
                                        **(
                                            {"attempts": v["attempts"]}
                                            if v.get("attempts")
                                            else {}
                                        ),
                                    }
                                    for v in resp["mutants"]
                                ],
                            },
                        ),
                        (
                            f"cleanup/{tid}/{mp.epoch_name(e)}",
                            {
                                "kind": "cleanup",
                                "task_id": t["task_id"],
                                "epoch": e,
                                "worker": name,
                                "ok": True,
                                "problems": [],
                            },
                        ),
                    ]
                    done += 1
                t2 = time.time()
                log.append(name, recs)
                record_s += time.time() - t2
                beat.done(t["task_id"], e)
                stolen = plan.owner.get(t["task_id"]) != name
                out(
                    f"{name}: task {tid[:12]} ({len(t['expected'])} mutants, weight {weights[t['task_id']]:.1f}s, "
                    f"batch of {len(batch)}{', stolen from ' + str(plan.owner.get(t['task_id'])) if stolen else ''}) in {secs:.1f}s"
                )
            batch = nxt.result() if nxt is not None else plan.next_batch()
    finally:
        beat.stop()
        pool.shutdown(wait=True)
    return {
        "worker": name,
        "tasks": done,
        "setup_seconds": round(setup_s, 1),
        "measure_seconds": round(measure_s, 1),
        "record_seconds": round(record_s, 1),
        "cycle_seconds": round(cycle.value, 2),
        "cycle_median": (
            round(statistics.median(cycle.samples), 2) if cycle.samples else None
        ),
        **plan.stats,
    }


def main_worker(
    a, log: oq.GitRefLog, ts: dict, policy: dict, ex: oq.Executor, shared: oq.GitRefLog
) -> dict:
    """The command line's worker in steal mode (object_queue.py worker with a policy "steal": true)."""
    planned = [f"w{i}" for i in range(1, int(a.planned_workers) + 1)]
    secs = oq.om.read(a.seconds, "mutant seconds")["seconds"] if a.seconds else None
    acct = steal_worker(log, ts, policy, a.name, ex, planned, secs, shared=shared)
    print(json.dumps(acct))
    return acct
