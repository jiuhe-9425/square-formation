# -*- coding: utf-8 -*-
"""错峰时刻不能退化成「逐人通过」。

真机事故（0.3.11 修）：算法里姓名是排序的**平局打破器**，
所以改个名字会换掉初始解 —— 有时会落进互相死锁的站位方案，
调度只能退化成「逐人通过」，用时直接等于总位移（6 秒 -> 46 秒）。

现在流水线会把每个候选站位方案都真跑一遍调度，用错峰总用时一起挑。
这个测试就是守住这条线：改名字也不许掉进串行坑。
"""

import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from squareformation.geometry import segments_of  # noqa: E402
from squareformation.models import Student  # noqa: E402
from squareformation.pipeline import _pick_candidate  # noqa: E402
from squareformation.scenarios import two_formation_scenario  # noqa: E402
from squareformation.pipeline import solve_scenario  # noqa: E402
from squareformation.scenarios.demo_roster import DEMO_ROSTER  # noqa: E402


def _solve(rows):
    st = [Student(name=n, height=h, gender=g) for n, h, g in rows]
    return solve_scenario(two_formation_scenario(st, 4, 8, 8, 4, seed=0))


def _fake(makespan, stay, dist, fell_back):
    class M:
        pass
    m = M()
    m.makespan = makespan
    m.stay = stay
    m.distance = dist
    return {"score": (0, -stay, dist), "metrics": m, "fell_back": fell_back,
            "schedules": {}, "dst": None, "src": None}


def test_pick_prefers_non_deadlocked():
    """站位更好但死锁的方案，不能被选中。"""
    good = _fake(8.0, 12, 46, False)
    bad = _fake(46.0, 14, 44, True)
    assert _pick_candidate([bad, good]) is good


def test_pick_trades_one_second_per_person():
    """兑换率：多让一个人挪位 ≈ 多等 1 秒。"""
    fast = _fake(6.0, 11, 48, False)     # 站位差 3 人，快 2 秒
    calm = _fake(8.0, 14, 44, False)     # 站位好 3 人，慢 2 秒
    assert _pick_candidate([fast, calm]) is calm
    # 差 10 个人时，站位好的要多快 10 秒才值得换过去；只快 2 秒不够
    fast2 = _fake(6.0, 4, 60, False)
    calm2 = _fake(8.0, 14, 44, False)
    assert _pick_candidate([fast2, calm2]) is calm2
    # 差 4 个人、快 6 秒 -> 值得换
    fast3 = _fake(2.0, 10, 52, False)
    calm3 = _fake(8.0, 14, 44, False)
    assert _pick_candidate([fast3, calm3]) is fast3


def test_demo_schedule_is_not_serial():
    """演示名册：错峰总用时必须明显小于总位移（串行退化的用时等于总位移）。"""
    rows = [(str(r["name"]), int(r["height"]), str(r["gender"])) for r in DEMO_ROSTER]
    sol = _solve(rows)
    m = sol.metrics
    assert m.violations == 0
    assert m.makespan < m.distance / 2.0, (m.makespan, m.distance)


def test_renaming_keeps_schedule_parallel():
    """改名字也不许掉进串行坑（改名字 = 换初始解 = 换局部最优）。"""
    people = [(str(r["name"]), int(r["height"]), str(r["gender"])) for r in DEMO_ROSTER]
    names = [p[0] for p in people]
    for k in range(3):
        rng = random.Random(k)
        sh = names[:]
        rng.shuffle(sh)
        rows = [(sh[i], people[i][1], people[i][2]) for i in range(len(people))]
        m = _solve(rows).metrics
        assert m.violations == 0
        assert m.makespan < m.distance / 2.0, (k, m.makespan, m.distance)


def test_all_candidates_fall_back_delivers_picked_candidate():
    """全都退化成「逐人通过」时，交出去的也必须是**被选中那个**候选。

    以前这个分支少跑了一步：指标取的是最优候选，名册却停在最后一个
    （也就是最差的）候选上 —— 路线表、站位表和指标对不上。
    """
    import squareformation.pipeline as P

    sts = [Student(name="S%d" % i, height=160 + i, gender=("女" if i % 2 else "男"))
           for i in range(4)]
    sc = two_formation_scenario(sts, 2, 2, 2, 2, seed=0)

    calls = []
    real = P._evaluate_candidate

    def fake(sc_, roster, dst, src, width, height, restarts=4):
        idx = len(calls)
        calls.append(idx)
        m = P.Metrics(total=len(roster))
        m.stay = 0
        m.makespan = float(idx)            # 越小越好 -> 会选中最早那一个
        for st in roster:
            st.depart = float(idx)         # 路线表上的「痕迹」
        return m, {st.name: float(idx) for st in roster}, True   # 一律退化

    P._evaluate_candidate = fake
    try:
        sol = P.solve_scenario(sc)
    finally:
        P._evaluate_candidate = real

    assert len(calls) >= 3, calls        # 至少：筛一轮 + 定稿一轮 + 按选中候选重跑一次
    last = calls[-1]
    assert sol.metrics.makespan == float(last)
    assert all(s.depart == float(last) for s in sol.roster)
    assert all(v == float(last) for v in sol.schedules.values())


def test_max_segments_matches_the_routes_shown():
    """「最多段数」必须按**最终画出来的路径**算，跟路线表对得上。

    调度器会重画路线（换走法 / 绕开占位的人 / 侧身让行），
    算在调度之前就会出现「卡片说最多 2 段、旁边的路线表里有人走了 3 段」。
    """
    rows = [(str(r["name"]), int(r["height"]), str(r["gender"])) for r in DEMO_ROSTER]
    sol = _solve(rows)
    segs = [len(segments_of(s.cells)) for s in sol.roster if s.is_mover]
    assert sol.metrics.max_segments == (max(segs) if segs else 0)
    assert sol.metrics.detour == sum(1 for x in segs if x > 2)


if __name__ == "__main__":
    for fn in (test_pick_prefers_non_deadlocked, test_pick_trades_one_second_per_person,
               test_demo_schedule_is_not_serial, test_renaming_keeps_schedule_parallel,
               test_all_candidates_fall_back_delivers_picked_candidate,
               test_max_segments_matches_the_routes_shown):
        fn()
        print("[OK] " + fn.__name__)
    print("错峰时刻检查通过：没有掉进「逐人通过」的坑")