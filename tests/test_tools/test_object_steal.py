"""Tests of scripts/object_steal.py (work stealing) and of the per-worker log branches of object_queue.GitRefLog,
against a real bare remote, with the fake executor of test_object_queue."""

import sys
import threading
from collections import Counter
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import mutation_pool as mp  # noqa: E402
import object_queue as oq  # noqa: E402
import object_steal as osl  # noqa: E402

from . import (  # noqa: E402  (its catalogue, task set, fake executor and git helpers)
    test_object_queue as q,
)

CATALOGUE, POLICY, FakeExecutor, git, other_clone, taskset = (
    q.CATALOGUE,
    q.POLICY,
    q.FakeExecutor,
    q.git,
    q.other_clone,
    q.taskset,
)


@pytest.fixture
def remote(tmp_path):
    """The bare remote and clone of test_object_queue (the same function)."""
    return q.remote.__wrapped__(tmp_path)


STEAL = dict(
    POLICY, steal=True, batch_cycles=2.0, cycle_seconds=1.0, jobs=2, standby_workers=1
)


# --------------------------------------------------------------------------- per-worker log branches


def test_records_on_a_worker_branch_are_read_by_another_clone(remote):
    log = oq.GitRefLog(remote, "origin", "objq/br1")
    log.append("w1", [("results/t/000001.json", {"kind": "result", "n": 1})])
    log.append("w1", [("cleanup/t/000001.json", {"kind": "cleanup", "n": 2})])
    clone = other_clone(remote, "br1")
    other = oq.GitRefLog(clone, "origin", "objq/br1")
    other.refresh()
    assert other.one("results/t/000001.json")["n"] == 1
    assert other.one("cleanup/t/000001.json")["n"] == 2
    assert set(other.records("alive")) == {"w1.json"}
    assert set(other.branches) == {"w1"}
    # one branch, two commits, the second a child of the first
    tip = other.branches["w1"]
    assert git("rev-list", "--count", tip, cwd=clone).strip() == "2"


def test_a_branch_is_written_from_a_relative_repository_path(remote, monkeypatch):
    monkeypatch.chdir(remote.parent)
    log = oq.GitRefLog(
        remote.name, "origin", "objq/br0"
    )  # as the workflow runs it: --repo .
    log.append("w1", [("x/1.json", {"k": 1})])
    log.refresh()
    assert log.one("x/1.json")["k"] == 1


def test_a_second_writer_of_a_branch_is_refused_not_merged(remote):
    a = oq.GitRefLog(remote, "origin", "objq/br2")
    b = oq.GitRefLog(other_clone(remote, "br2"), "origin", "objq/br2")
    a.append("w1", [("x/1.json", {"k": 1})])
    with pytest.raises(mp.PoolError) as e:
        b.append(
            "w1", [("x/2.json", {"k": 2})]
        )  # b does not hold the tip a wrote: fast-forward only
    assert e.value.code == "LOG_BRANCH"
    a.refresh()
    assert a.one("x/2.json") is None and a.one("x/1.json")["k"] == 1


def test_the_same_record_on_two_branches_is_a_duplicate_and_finalize_refuses(remote):
    ts = taskset(remote)
    log = oq.GitRefLog(remote, "origin", "objq/br3")
    log.append("w1", [("results/t/000001.json", {"kind": "result", "n": 1})])
    log.append("w2", [("results/t/000001.json", {"kind": "result", "n": 2})])
    log.refresh()
    assert log.duplicates == ["results/t/000001.json"]
    with pytest.raises(mp.PoolError) as e:
        oq.finalize(log, ts, STEAL, CATALOGUE)
    assert e.value.code == "DUPLICATE"


def test_delete_all_removes_the_branches_too(remote):
    log = oq.GitRefLog(remote, "origin", "objq/br4")
    log.append("w1", [("x/1.json", {"k": 1})])
    log.write_once("claims/t/000001.json", {"k": 1})
    assert log.delete_all() == 2
    assert "objq/br4" not in git("ls-remote", "origin", cwd=remote)


# --------------------------------------------------------------------------- deal, batches, active workers


def test_the_deal_gives_the_heaviest_tasks_to_different_workers(remote):
    ts = taskset(remote)
    w = {t["task_id"]: 1.0 for t in ts["tasks"]}
    heavy = [t["task_id"] for t in ts["tasks"][:2]]
    for h in heavy:
        w[h] = 50.0
    shares = osl.deal(ts, w, ["w1", "w2", "w3"])
    assert sorted(t["task_id"] for s in shares.values() for t in s) == sorted(w)
    owners = {t["task_id"]: k for k, s in shares.items() for t in s}
    assert owners[heavy[0]] != owners[heavy[1]]
    assert shares == osl.deal(ts, w, ["w1", "w2", "w3"])


def test_a_batch_reaches_its_target_and_stays_within_the_fair_part():
    ts_ = [{"task_id": f"t{i}"} for i in range(6)]
    w = {"t0": 5.0, "t1": 4.0, "t2": 3.0, "t3": 2.0, "t4": 1.0, "t5": 1.0}
    assert [t["task_id"] for t in osl.pick(ts_, w, target=8.0, cap=100.0)] == [
        "t0",
        "t1",
    ]  # 9 >= 8
    assert [t["task_id"] for t in osl.pick(ts_, w, target=8.0, cap=7.0)] == [
        "t0",
        "t3",
    ]  # 5+4 > 7: skip t1, t2
    assert [t["task_id"] for t in osl.pick(ts_, w, target=1.0, cap=0.5)] == [
        "t0"
    ]  # heavier than the cap: alone


def test_a_worker_is_active_while_its_branch_moves(remote):
    log = oq.GitRefLog(remote, "origin", "objq/br5")
    log.append("w1", [])
    now = log.clock()
    assert osl.active_workers(log, STEAL, now) == {"w1"}
    assert osl.active_workers(log, STEAL, now + STEAL["lease_seconds"] + 1) == set()


# --------------------------------------------------------------------------- the worker


def test_a_lone_worker_steals_the_share_of_a_planned_worker_that_never_came(remote):
    ts = taskset(remote)
    ids = ts["catalogue_ids"]
    log = oq.GitRefLog(remote, "origin", "objq/st1")
    ex = FakeExecutor(ids)
    acct = osl.steal_worker(
        log, ts, STEAL, "w1", ex, ["w1", "w2"], poll=0, out=lambda *_: None
    )
    assert acct["tasks"] == len(ts["tasks"]) and acct["stolen_tasks"] >= 1
    final = oq.finalize(log, ts, STEAL, CATALOGUE)
    assert [m["id"] for m in final["mutants"]] == ids
    assert final["epochs"] == {"1": len(ts["tasks"])}


def test_owner_and_thief_never_both_get_a_task_and_finalize_accepts_once(remote):
    ts = taskset(remote)
    ids = ts["catalogue_ids"]
    a = oq.GitRefLog(remote, "origin", "objq/st2")
    b = oq.GitRefLog(other_clone(remote, "st2"), "origin", "objq/st2")
    ea, eb = FakeExecutor(ids), FakeExecutor(ids)
    accts = {}

    def run(log, name, ex):
        accts[name] = osl.steal_worker(
            log, ts, STEAL, name, ex, ["w1", "w2"], poll=0, out=lambda *_: None
        )

    th = [
        threading.Thread(target=run, args=(a, "w1", ea)),
        threading.Thread(target=run, args=(b, "w2", eb)),
    ]
    for t in th:
        t.start()
    for t in th:
        t.join()
    assert Counter(ea.requests + eb.requests) == Counter(
        t["task_id"] for t in ts["tasks"]
    )  # each measured once
    final = oq.finalize(a, ts, STEAL, CATALOGUE)
    assert [m["id"] for m in final["mutants"]] == ids
    assert accts["w1"]["tasks"] + accts["w2"]["tasks"] == len(ts["tasks"])


def test_the_owner_moves_on_when_a_thief_took_its_task_and_takes_it_back_after_the_lease(
    remote,
):
    ts = taskset(remote)
    ids = ts["catalogue_ids"]
    policy = dict(STEAL, lease_seconds=3)
    log = oq.GitRefLog(remote, "origin", "objq/st3")
    w = {t["task_id"]: 1.0 for t in ts["tasks"]}
    first = osl.deal(ts, w, ["w1"])["w1"][0]
    thief = oq.GitRefLog(other_clone(remote, "st3"), "origin", "objq/st3")
    assert thief.write_many(
        [
            (
                f"claims/{mp.plain(first['task_id'])}/{mp.epoch_name(1)}",
                {
                    "kind": "claim",
                    "task_id": first["task_id"],
                    "epoch": 1,
                    "worker": "w9",
                    "lease_seconds": 3,
                },
            )
        ]
    )  # a thief that claims and dies
    ex = FakeExecutor(ids)
    acct = osl.steal_worker(
        log,
        ts,
        policy,
        "w1",
        ex,
        ["w1"],
        seconds={i: 1.0 for i in ids},
        poll=0.2,
        out=lambda *_: None,
    )
    assert acct["conflicts"] >= 1  # its own claim of epoch 1 was refused: it moved on
    assert (
        ex.requests[-1] == first["task_id"]
    )  # measured last, once, after the thief's lease ran out
    assert ex.requests.count(first["task_id"]) == 1
    final = oq.finalize(log, ts, policy, CATALOGUE)
    assert final["epochs"] == {"1": len(ts["tasks"]) - 1, "2": 1}


def test_a_failed_task_is_claimed_again_and_finalize_accepts(remote):
    ts = taskset(remote)
    ids = ts["catalogue_ids"]
    log = oq.GitRefLog(remote, "origin", "objq/st4")
    ex = FakeExecutor(ids, fail_first=1)
    osl.steal_worker(log, ts, STEAL, "w1", ex, ["w1"], poll=0, out=lambda *_: None)
    final = oq.finalize(log, ts, STEAL, CATALOGUE)
    assert final["epochs"] == {"1": len(ts["tasks"]) - 1, "2": 1}
    assert [m["id"] for m in final["mutants"]] == ids


def test_a_thief_takes_from_an_inactive_owner_first_and_from_an_active_one_at_most_half(
    remote,
):
    ts = taskset(remote)
    t0, t1, t2, t3 = (t["task_id"] for t in ts["tasks"])
    w = {t0: 100.0, t1: 1.0, t2: 10.0, t3: 10.0}
    log = oq.GitRefLog(remote, "origin", "objq/st5")
    log.append("w3", [])  # w3 is active, w2 never came
    plan = osl.Planner(
        log,
        ts,
        dict(STEAL, cycle_seconds=100.0),
        "w1",
        w,
        ["w1", "w2", "w3"],
        osl.Cycle(100.0),
    )
    # the shares, set by hand: w1 owns t0 (claimed below), w2 (inactive) a light t1, w3 (active) t2 and t3
    plan.owner = {t0: "w1", t1: "w2", t2: "w3", t3: "w3"}
    plan.own = [next(t for t in ts["tasks"] if t["task_id"] == t0)]
    assert plan.own_batch()
    kind, got = plan.steal_batch()
    # the inactive owner first, though w3 holds 20 times its READY weight
    assert kind == "got" and [t["task_id"] for t, _ in got] == [t1]
    kind, got = plan.steal_batch()
    # from the active w3 at most half of its READY weight (10 of 20), though the target (200 s) and the fair part
    # (remaining 121 s over 2 active workers) would allow both
    assert kind == "got" and len(got) == 1 and plan.owner[got[0][0]["task_id"]] == "w3"
