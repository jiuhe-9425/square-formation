"""核心算法单元测试。

运行：
    python -m pytest tests -q
    python tests/test_core.py      # 不装 pytest 也能跑
"""

import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from squareformation.assign import (assign_formation, build_regions, check_conditions,
                                    violation_count)
from squareformation.geometry import l_path, plan_path, route_text, segments_of
from squareformation.models import Formation, Student
from squareformation.pipeline import solve_scenario
from squareformation.schedule import (Edge, TransformScheduler, detect_conflicts,
                                    relaxation_rounds,
                                    solve_times)
from squareformation.scenarios import single_formation_scenario, two_formation_scenario


def _students(n, girls=0):
    out = []
    for i in range(n):
        g = "女" if i < girls else "男"
        out.append(Student(name=f"S{i}", height=160 + (i % 8), gender=g))
    return out


# --------------------------------------------------------------------------- #
# 几何
# --------------------------------------------------------------------------- #
def test_l_path():
    p = l_path((0, 0), (3, 2), "hv")
    assert p[0] == (0, 0) and p[-1] == (3, 2)
    assert len(p) == 6
    assert segments_of(p) == [("右", 3), ("下", 2)]
    assert route_text(l_path((5, 18), (0, 19), "vh")) == "下1格 / 左5格"


def test_plan_path_avoids_obstacle():
    blocked = {(1, 0), (2, 0)}
    p = plan_path((0, 0), (3, 0), blocked, 8, 8)
    assert p[0] == (0, 0) and p[-1] == (3, 0)
    assert all(c not in blocked for c in p)


# --------------------------------------------------------------------------- #
# 指派
# --------------------------------------------------------------------------- #
def test_gender_partition():
    sts = _students(12, girls=5)
    f = Formation("t", rows=3, cols=4, gender_split="col", girls_first=False)
    regs = build_regions(sts, f)
    assert sum(len(r.cells) for r in regs) == 12
    assert sum(len(r.students) for r in regs) == 12
    # 男左女右：男生区块的列号都小于女生区块
    male = [c for r in regs if r.gender == "男" for c in r.cells]
    female = [c for r in regs if r.gender == "女" for c in r.cells]
    assert max(c[1] for c in male) <= min(c[1] for c in female)


def test_height_ordering_and_violations():
    sts = _students(9, girls=0)
    f = Formation("t", rows=3, cols=3, gender_split="none")
    layout = assign_formation(sts, f, {}, tol=0)
    grid = [[0] * 3 for _ in range(3)]
    for lc, st in layout.assign.items():
        grid[lc[0]][lc[1]] = st.height
    cond = check_conditions(grid, 3, 3, 0)
    assert cond["cond1"] and cond["cond2"]
    assert violation_count(sts, f, layout.assign, 0) == 0


# --------------------------------------------------------------------------- #
# 调度
# --------------------------------------------------------------------------- #
def _simulate(people, T):
    """按秒模拟，返回撞车列表。"""
    bad = []
    for t in range(0, int(T) + 1):
        occ = defaultdict(list)
        for i, p in enumerate(people):
            if t < p.depart:
                cell = p.start
            elif t < p.arrive:
                cell = p.cells[int(t - p.depart)]
            else:
                cell = p.goal
            occ[cell].append(i)
        for cell, lst in occ.items():
            if len(lst) > 1:
                bad.append((t, cell))
    return bad


def test_scheduler_no_collision():
    people = []
    for i in range(6):
        people.append(Student(name=f"S{i}", height=170, start=(i, 0), goal=(i, 3)))
    for p in people:
        p.set_path([p.start, (p.start[0], p.start[1] + 1),
                    (p.start[0], p.start[1] + 2), p.goal])
    sch = TransformScheduler(people, 8, 8)
    T = sch.solve(restarts=2, seed=1)
    assert not _simulate(people, T), "出现碰撞"
    assert T >= 3


def test_scheduler_lower_bound():
    """总时间不可能短于最长的那条路。"""
    people = [Student(name="A", height=170, start=(0, 0), goal=(0, 5))]
    people[0].set_path([(0, i) for i in range(6)])
    sch = TransformScheduler(people, 8, 8)
    T = sch.solve(restarts=1, seed=0)
    assert T >= 5


def test_conflict_detection():
    a = Student(name="A", height=170, start=(0, 0), goal=(3, 0))
    a.set_path([(0, 0), (1, 0), (2, 0), (3, 0)])
    b = Student(name="B", height=170, start=(3, 0), goal=(0, 0))
    b.set_path([(3, 0), (2, 0), (1, 0), (0, 0)])
    confs = detect_conflicts([a, b])
    assert confs, "迎面而行应被检出为冲突"


# --------------------------------------------------------------------------- #
# 流水线
# --------------------------------------------------------------------------- #
def test_pipeline_two_formations():
    sts = _students(24, girls=8)
    sc = two_formation_scenario(sts, 4, 6, 8, 3, seed=0)
    sol = solve_scenario(sc)
    m = sol.metrics
    assert m.total == 24
    assert m.stay + m.move == 24
    assert m.violations == 0
    assert m.max_segments <= 3
    assert m.makespan <= max(1, m.serial_seconds)


def test_pipeline_single_formation():
    sts = _students(16, girls=6)
    sc = single_formation_scenario(sts, 4, 4, gender_split="row", seed=1)
    sol = solve_scenario(sc)
    assert sol.metrics.total == 16
    assert sol.metrics.violations == 0


# --------------------------------------------------------------------------- #
# 条件核验与死锁判定（0.3.11 修）
# --------------------------------------------------------------------------- #
def test_check_conditions_honours_gender_split():
    """条件核验必须跟违规数用同一套规矩：跨男女分界豁免。

    双队形模式下男女分区是硬约束，分界处允许身高倒挂。
    违规数一直豁免，条件核验原来不豁免 —— 于是界面挂红叉，
    下面却写着「违规 0」，自相矛盾。
    """
    grid = [[180, 160],
            [185, 165]]
    raw = check_conditions(grid, 2, 2, 0)
    assert raw["cond2"] is False
    split = {(0, 0): "男", (1, 0): "男", (0, 1): "女", (1, 1): "女"}
    ok = check_conditions(grid, 2, 2, 0, gender_of=split)
    assert ok["cond2"] is True
    assert ok["cond1"] is True
    same = check_conditions(grid, 2, 2, 0,
                            gender_of={(0, 0): "男", (1, 0): "男",
                                       (0, 1): "男", (1, 1): "男"})
    assert same["cond2"] is False
    sts = [Student(name="A", height=180, gender="男"),
           Student(name="B", height=160, gender="女"),
           Student(name="C", height=185, gender="男"),
           Student(name="D", height=165, gender="女")]
    f = Formation("t", rows=2, cols=2, gender_split="col", girls_first=False)
    assign = {(0, 0): sts[0], (0, 1): sts[1], (1, 0): sts[2], (1, 1): sts[3]}
    assert violation_count(sts, f, assign, 0) == 0


def test_solve_times_bound_keeps_result_and_detects_deadlock():
    """松弛轮数从 max(200, 4n) 改成 n+1：结果必须一模一样，死锁照样判得出。

    约束图只有 n 个节点，没有正环时最长路不超过 n-1 条边，
    松弛 n 轮必然收敛，第 n 轮还在变就是有正环（死锁）。
    """
    acyclic = [Edge(0, 1, 3.0), Edge(1, 2, 2.0), Edge(0, 2, 1.0)]
    s_fast, dead_fast = solve_times(3, acyclic)
    s_slow, dead_slow = solve_times(3, acyclic, iters=200)
    assert dead_fast is False and dead_slow is False
    assert s_fast == s_slow
    cyclic = [Edge(0, 1, 1.0), Edge(1, 2, 1.0), Edge(2, 0, 1.0)]
    assert solve_times(3, cyclic)[1] is True
    assert solve_times(3, cyclic, iters=200)[1] is True
    # 轮数上限必须是 n+1（不是拍脑袋的 200/4n）
    assert relaxation_rounds(1) == 2
    assert relaxation_rounds(3) == 4
    assert relaxation_rounds(50) == 51


def _run_all():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for fn in fns:
        try:
            fn()
            print(f"  [OK] {fn.__name__}")
        except Exception as exc:                       # noqa: BLE001
            failed += 1
            print(f"  [FAIL] {fn.__name__}: {type(exc).__name__}: {exc}")
    print(f"\n{len(fns) - failed}/{len(fns)} 通过")
    return failed


if __name__ == "__main__":
    raise SystemExit(1 if _run_all() else 0)
