"""流水线：名册 + 队形 -> 站位表 + 移动路线 + 错峰出发时刻。

一次求解分四步：

1. **指派**：把名册排进目标队形（男女分区优先 + 身高容差 + 最少移动）；
   如果现状队形也可以动，就用联合优化一起排。
2. **定位**：把逻辑格翻译成物理格，得到每个人的起点与终点。
3. **路由**：给每人规划一条尽量少段、尽量短的走法。
4. **调度**：算错峰出发时刻，让全队同时开动、互不碰撞、总用时最短。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from .assign import (assign_formation, build_regions, check_conditions,
                      required_keys, violation_count)
from .geometry import segments_of
from .joint import FormationState, JointOptimizer
from .models import Cell, Formation, Layout, LogicalCell, Metrics, Solution, Student
from .routing import plan_routes
from .schedule import TransformScheduler


@dataclass
class Scenario:
    """一次求解的输入。"""

    name: str = "变阵"
    roster: List[Student] = field(default_factory=list)
    target: Formation = field(default_factory=Formation)
    source: Optional[Formation] = None                  # 现状队形
    fixed_positions: Optional[Dict[str, Cell]] = None   # 已知的现状物理位置
    optimize_source: bool = False                       # 是否连现状队形一起优化
    tol: int = 2                                        # 身高容差（cm）
    objective: str = "moves"                            # moves（先少移动人）/ steps（先少步数）
    seed: int = 0
    with_schedule: bool = True                          # 是否计算错峰出发时刻
    lang: str = "zh"                                    # 输出语言 (zh/en)

    def field_size(self) -> Tuple[int, int]:
        w = h = 0
        for f in (self.source, self.target):
            if f is None:
                continue
            fw, fh = f.field_size()
            w, h = max(w, fw), max(h, fh)
        return (w, h) if (w and h) else (self.target.cols, self.target.rows)


def _layout_positions(layout: Layout) -> Dict[str, Cell]:
    return {st.name: layout.formation.to_phys(lc)
            for lc, st in layout.assign.items()}


def _reset_students(roster: Sequence[Student]) -> None:
    """把学生的可变状态清干净（换一个候选方案时要从头再来）。"""
    for st in roster:
        st.start = None
        st.goal = None
        st.cells = []
        st.dirs = []
        st.depart = None
        st.arrive = None
        st.segments = []


def _evaluate_candidate(sc: Scenario, roster: List[Student],
                        dst_layout: Layout, src_layout: Optional[Layout],
                        width: int, height: int, restarts: int = 4):
    """把一个候选站位方案从头跑到尾：定位 -> 路由 -> 调度 -> 指标。

    返回 (metrics, schedules, fell_back)；fell_back 表示调度退化成「逐人通过」。
    """
    target = sc.target
    _reset_students(roster)

    goals = _layout_positions(dst_layout)
    starts: Dict[str, Cell] = {}
    if src_layout is not None:
        starts = _layout_positions(src_layout)
    elif sc.fixed_positions:
        starts = dict(sc.fixed_positions)
    for st in roster:
        st.goal = goals.get(st.name)
        st.start = starts.get(st.name, st.goal)
    plan_routes(roster, width, height)

    metrics = Metrics(total=len(roster))
    metrics.girls = sum(1 for s in roster if s.gender == "女")
    metrics.boys = sum(1 for s in roster if s.gender == "男")
    movers = [s for s in roster if s.is_mover]
    metrics.move = len(movers)
    metrics.stay = len(roster) - len(movers)
    metrics.distance = sum(s.distance for s in roster)
    metrics.serial_seconds = metrics.distance

    # 条件核验
    grid = [[0] * target.cols for _ in range(target.rows)]
    for lc, st in dst_layout.assign.items():
        grid[lc[0]][lc[1]] = st.height
    # 条件核验必须和 violations 用**同一套规矩**（跨男女分界豁免）：
    # 不豁免的话，界面会出现「条件 2 ✗」而下面写着「违规 0」这种自相矛盾
    # 的红叉 —— 0.3.7 修过一次同类的红叉（cond4 不适用），这里是同一个毛病的
    # 另一半：分界处允许身高倒挂是**设计如此**，不是方案有问题。
    gender_of: Dict[LogicalCell, str] = {}
    for reg in build_regions(roster, target):
        for cell in reg.cells:
            gender_of[cell] = reg.gender
    metrics.conditions = check_conditions(grid, target.cols, target.rows, sc.tol,
                                          gender_of=gender_of)
    # 只展示这个队形真的要求的条件：行优先队形不要求 cond4（整列递增），
    # 把它渲染成一个红叉会让人以为方案有问题，其实 violations 明明是 0。
    metrics.required_conditions = list(required_keys(target.order))
    # 真正的违规数要豁免跨性别分界（分区优先级最高）
    metrics.violations = violation_count(roster, target, dst_layout.assign, sc.tol)

    schedules: Dict[str, float] = {}
    fell_back = False
    if sc.with_schedule and movers:
        # 原地不动的人会一直占着格子，调度时把他们当成固定障碍
        obstacles = {s.start for s in roster if not s.is_mover and s.start is not None}
        sched = TransformScheduler(movers, width, height, obstacles=obstacles)
        metrics.makespan = sched.solve(restarts=restarts, seed=sc.seed + 7)
        schedules = {s.name: (s.depart or 0.0) for s in movers}
        fell_back = bool(getattr(sched, "fell_back", False))
        if getattr(sched, "sidestep_count", 0):
            metrics.notes.append(
                {"key": "note_sidesteps", "args": [sched.sidestep_count]})
        if fell_back:
            metrics.notes.append({"key": "note_serial_fallback", "args": []})

    # 段数必须按**最终画出来的路径**算：
    # 调度器会重画路线（换走法 / 绕开占位的人 / 侧身让行），算在调度之前
    # 就会出现「卡片说最多 2 段、旁边的路线表里却有人走了 3 段」。
    segs = [len(segments_of(s.cells)) for s in movers]
    metrics.max_segments = max(segs) if segs else 0
    metrics.detour = sum(1 for x in segs if x > 2)

    return metrics, schedules, fell_back


def _pick_candidate(evaluated: List[Dict]) -> Dict:
    """在候选里挑最终方案。

    站位分最高的方案**不一定**能排出好的错峰时刻：
    路径之间可能互相死锁，一死锁调度就退化成「逐人通过」，
    用时直接等于总位移（演示名册上是 6 秒 vs 46~60 秒的差别）。

    所以挑选规则是：
      1. 优先挑**没有退化成逐人通过**的方案（那种基本没法用）
      2. 在其中挑错峰总用时最小的
      3. 用时相同则挑站位更好的（违规少 / 原地不动多 / 位移小）
      4. 护栏：兑换率是「多让一个人挪位 ≈ 多等 1 秒」——
         站位明显更好的方案，得快出这么多秒才值得换过去
    """
    ok = [e for e in evaluated if not e["fell_back"]]
    pool = ok if ok else evaluated
    best_stay = max(e["metrics"].stay for e in evaluated)

    def key(e):
        m = e["metrics"]
        penalty = float(best_stay - m.stay)
        return (m.makespan + penalty, e["score"])

    return min(pool, key=key)


def solve_scenario(sc: Scenario) -> Solution:
    """跑完一条流水线，返回完整结果。

    站位方案不止取一个：优化器把每一次尝试都留下来，
    每个候选都真跑一遍调度，用**错峰总用时**一起挑。
    """
    roster = list(sc.roster)
    target = sc.target
    if target.size != len(roster):
        raise ValueError("人数 %d 与目标队形 %d列 x %d排 "
                         "= %d 不符" % (len(roster), target.cols, target.rows, target.size))

    width, height = sc.field_size()

    # ---- 1. 指派（可能得到多个候选站位方案）------------------------- #
    candidates: List[Tuple[Tuple[int, int, int], Layout, Optional[Layout]]] = []
    if sc.optimize_source and sc.source is not None:
        src_state = FormationState(sc.source, roster, sc.tol)
        dst_state = FormationState(target, roster, sc.tol)
        opt = JointOptimizer([src_state, dst_state], roster, sc.tol, seed=sc.seed)
        for score, snap in opt.optimize_candidates(seed=sc.seed):
            opt._restore(snap)
            candidates.append((score, dst_state.layout(), src_state.layout()))
        candidates.sort(key=lambda c: c[0])
    else:
        source: Dict[int, Cell] = {}
        if sc.fixed_positions:
            for st in roster:
                p = sc.fixed_positions.get(st.name)
                if p is not None:
                    source[id(st)] = p
        dst_layout = assign_formation(roster, target, source,
                                      objective=sc.objective, tol=sc.tol, seed=sc.seed)
        candidates.append(((0, 0, 0), dst_layout, None))

    def run_all(restarts: int) -> List[Dict]:
        out = []
        for score, dst_layout, src_layout in candidates:
            metrics, schedules, fell_back = _evaluate_candidate(
                sc, roster, dst_layout, src_layout, width, height, restarts=restarts)
            out.append({"score": score, "metrics": metrics, "schedules": schedules,
                        "fell_back": fell_back, "dst": dst_layout, "src": src_layout})
        return out

    # ---- 2~4. 每个候选真跑一遍调度，用错峰时间一起挑 ----------------- #
    # 先用低重试筛一遍：死锁的候选很贵（全重试要 4 秒，筛只要 1 秒），
    # 好候选几乎不花时间；筛完挑出最好的，再用全重试跑一次定稿。
    screened = run_all(1)
    if all(e["fell_back"] for e in screened):
        # 全都筛死了：可能只是重试次数不够，老老实实用全重试再跑一遍
        screened = run_all(4)
    best = _pick_candidate(screened)
    # 必须按 best 重跑一遍再交出去：
    # run_all 跑完，名册里每个人的起点/终点/路线停在**最后一个**评估过的
    # 候选上（候选是按评分排好序的，最后一个正好是最差的那个），
    # 而 best 可能是另一个候选 —— 不重跑的话，交出去的路线表、站位表
    # 和指标就对不上了（移动人数对不上、最多段数对不上）。
    # 重跑是幂等的：调度器用固定种子，同样的输入必然得到同样的结果。
    metrics, schedules, fell_back = _evaluate_candidate(
        sc, roster, best["dst"], best["src"], width, height, restarts=4)
    best = {"score": best["score"], "metrics": metrics, "schedules": schedules,
            "fell_back": fell_back, "dst": best["dst"], "src": best["src"]}

    return Solution(scenario_name=sc.name, roster=roster, source=best["src"],
                    target=best["dst"], metrics=best["metrics"],
                    schedules=best["schedules"])
