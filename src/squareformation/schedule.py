"""错峰出发调度：让全队同时开动、互不碰撞，并最小化全部走完的总时间。

模型
----
* 场地是一张方格网，每人每走 1 格用 1 秒，可原地等待。
* 每个人 i 有一条路径 P_i = (c_0=起点, c_1, ..., c_d=终点)，d 步、耗时 d 秒。
* 出发时刻 s_i >= 0：他在 [s_i, s_i+1) 仍站在 c_0，第 k 格在时刻 s_i+k 到达、
  在 [s_i+k, s_i+k+1) 占据该格。
* 硬约束：任一时刻同一格最多站一人（人不能互相穿过）。

关键结论
--------
1) 只要路径定下来，出发时刻就只剩一组差分约束：s_j - s_i >= w(i,j)。
   于是「最早出发时刻」= 约束图上从源点出发的最长路（Bellman-Ford 求最小可行解）。
   约束成环即死锁，必须改路径或改让行决策。

2) 冲突分三类，处理方式完全不同：
   * 同向跟随：必须保持空间先后 —— 后者出发时刻要更晚，不浪费任何时间。
   * 垂直交叉：错开 1 秒即可，纯等待。
   * 对向迎面：物理上不可能 —— 必须有一方先完全走完共用段，再由另一方进入。

3) 最小总时间 T = max_i (s_i + d_i)。下界是 max_i d_i（最长的那条路），
   实际 T 取决于让行决策 —— 用局部搜索（翻转让行方 -> 重解 -> 取更优）逼近。

4) 死锁（互堵）光靠等待解不了，需要升级策略：
   换走法 -> BFS 重规划绕开占位者 -> 侧身让行。
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set, Tuple

from .geometry import apply_sidesteps, l_path, plan_path
from .models import Cell, Student, path_dirs

Point = Cell            # (x, y) 物理坐标
Step = Tuple[Point, str]

DIR_DELTA = {"右": (1, 0), "左": (-1, 0), "下": (0, 1), "上": (0, -1)}


# --------------------------------------------------------------------------- #
# 基础
# --------------------------------------------------------------------------- #
# --------------------------------------------------------------------------- #
# 冲突
# --------------------------------------------------------------------------- #
def find_cycle(n: int, edges: List[Edge], iters: int = 400) -> List[int]:
    """在约束图里找一条正环（死锁环）。返回环上的节点下标。"""
    s = [0.0] * n
    pred: Dict[int, int] = {}
    adj: List[List[Tuple[int, float]]] = [[] for _ in range(n)]
    for e in edges:
        adj[e.frm].append((e.to, e.w))
    for _ in range(iters):
        changed = False
        for u in range(n):
            for v, w in adj[u]:
                if s[v] < s[u] + w - 1e-9:
                    s[v] = s[u] + w
                    pred[v] = u
                    changed = True
        if not changed:
            return []
    # 未收敛: 沿前驱回溯找环
    for start in range(n):
        seen = {}
        cur = start
        while cur in pred:
            if cur in seen:
                cyc = [cur]
                c = pred[cur]
                while c != cur and c in pred:
                    cyc.append(c)
                    c = pred[c]
                return cyc
            seen[cur] = True
            cur = pred[cur]
    return []


def dir_here(p: Student, k: int) -> Optional[str]:
    """在第 k 格"经过"时的行进方向（拐角格取进入方向）。"""
    if k == 0:
        return p.dirs[1] if len(p.dirs) > 1 else None
    return p.dirs[k] or None


@dataclass
class Conflict:
    """两人之间的一处冲突。"""
    a: int                    # 人的下标
    b: int
    kind: str                 # 'follow' 同向跟随 / 'cross' 垂直交叉 / 'headon' 对向
    cells: List[Tuple[int, int]] = field(default_factory=list)   # 共享格 (ka, kb)
    a_span: Tuple[int, int] = (0, 0)   # a 在共享段上的路径下标区间
    b_span: Tuple[int, int] = (0, 0)
    order: str = "a_first"    # headon/cross 时谁先过（可翻转）

    def clone(self) -> "Conflict":
        return Conflict(self.a, self.b, self.kind, list(self.cells),
                        self.a_span, self.b_span, self.order)


def build_occupancy(people: List[Student]) -> Dict[Point, List[Tuple[int, int]]]:
    occ: Dict[Point, List[Tuple[int, int]]] = {}
    for i, p in enumerate(people):
        for k, c in enumerate(p.cells):
            occ.setdefault(c, []).append((i, k))
    return occ


def detect_conflicts(people: List[Student]) -> List[Conflict]:
    """
    两两检测共享格, 并按**连续段**拆分（同一对人可能在两处交叉，必须分别建约束，
    否则对向约束的"共用段"跨度会被放大，等待时间失真）。
    分类: 同向跟随 follow / 垂直交叉 cross / 对向 headon。
    """
    occ = build_occupancy(people)
    # 每个人 -> {共享格: 对手}
    pairs: Dict[Tuple[int, int], Dict[Point, Tuple[int, int]]] = {}
    for cell, lst in occ.items():
        if len(lst) < 2:
            continue
        for x in range(len(lst)):
            for y in range(x + 1, len(lst)):
                i, ki = lst[x]
                j, kj = lst[y]
                if i == j:
                    continue
                key = (i, j) if i < j else (j, i)
                kia, kja = (ki, kj) if i < j else (kj, ki)
                pairs.setdefault(key, {})[cell] = (kia, kja)

    conflicts: List[Conflict] = []
    for (i, j), shared in pairs.items():
        items = sorted(shared.items(), key=lambda kv: kv[1][0])   # 按 a 的路径下标排序
        runs: List[List[Tuple[Point, Tuple[int, int]]]] = [[items[0]]]
        for it in items[1:]:
            if it[1][0] == runs[-1][-1][1][0] + 1:
                runs[-1].append(it)
            else:
                runs.append([it])
        for run in runs:
            ka0, kb0 = run[0][1]
            ka1, kb1 = run[-1][1]
            di = dir_here(people[i], ka0)
            dj = dir_here(people[j], kb0)
            if di is None or dj is None:
                kind = "follow"          # 有人在起点驻留
            elif di == dj:
                kind = "follow"
            elif {di, dj} in ({"右", "左"}, {"上", "下"}):
                kind = "headon"
            else:
                kind = "cross"
            conflicts.append(Conflict(
                a=i, b=j, kind=kind,
                cells=[(ka, kb) for _, (ka, kb) in run],
                a_span=(ka0, ka1), b_span=(kb0, kb1)))
    return conflicts


# --------------------------------------------------------------------------- #
# 差分约束：s_j - s_i >= w
# --------------------------------------------------------------------------- #
@dataclass
class Edge:
    frm: int
    to: int
    w: float
    why: str = ""


def build_edges(people: List[Student], conflicts: List[Conflict]) -> List[Edge]:
    """
    把冲突翻译成差分约束边。
    约定: Edge(u, v, w) 表示 s_v - s_u >= w（v 不早于 u 出发 w 秒）。

    两类约束:
      A. 强制约束（驻留）: 某人还站在自己的起点格上（他还没出发/还没走到），
         别人不能进这一格 -> 经过者必须等他先让开。这类约束没有选择余地。
      B. 选择约束（都在行进中）: 同向跟随 / 垂直交叉 / 对向，
         跟谁先后由路径顺序或让行决策决定。
    """
    edges: List[Edge] = []
    for c in conflicts:
        i, j = c.a, c.b
        pi, pj = people[i], people[j]
        # steps 是 @property, 每访问一次就重算一次 len(self.cells)。
        # 这个函数是调度器最热的函数(一次求解要调几万次), 而 steps 原来是在
        # 下面的格子循环里反复访问的 —— 一次 32 人的求解能访问六千多万次。
        # 先取出来存成局部变量, 循环里只用它, 算出来的边完全一样。
        si, sj = pi.steps, pj.steps
        # ── A. 驻留强制约束 ────────────────────────────────────────
        #   起点驻留: 某人还占着起点格 -> 路过的人必须等他先让开
        #   终点驻留: 某人走到终点后一直站着 -> 路过的人必须在他到达前走过
        for (ka, kb) in c.cells:
            if ka == 0 and kb > 0:
                edges.append(Edge(i, j, 1 - kb,
                                  f"起点驻留: {people[j].name} 等 {people[i].name} 让开起点"))
            elif kb == 0 and ka > 0:
                edges.append(Edge(j, i, 1 - ka,
                                  f"起点驻留: {people[i].name} 等 {people[j].name} 让开起点"))
            if ka == si and kb == sj:
                # 两人终点同格: 无解, 造一对矛盾约束让死锁检测抓到
                edges.append(Edge(i, j, 1, f"终点冲突: {people[i].name}/{people[j].name} 同格"))
                edges.append(Edge(j, i, 1, f"终点冲突: {people[i].name}/{people[j].name} 同格"))
            elif ka == si and kb < sj:
                # j 路过(占用 [s_j+kb, s_j+kb+1)), i 到达终点后一直占着
                # => s_j + kb + 1 <= s_i + steps_i  =>  s_i - s_j >= kb + 1 - steps_i
                edges.append(Edge(j, i, kb + 1 - si,
                                  f"终点驻留: {people[j].name} 先过 {people[i].name} 的终点"))
            elif kb == sj and ka < si:
                edges.append(Edge(i, j, ka + 1 - sj,
                                  f"终点驻留: {people[i].name} 先过 {people[j].name} 的终点"))
        # ── B. 双方都在行进中的格 ───────────────────────────────────
        passing = [(ka, kb) for (ka, kb) in c.cells if ka > 0 and kb > 0]
        if not passing:
            continue
        ka0, kb0 = passing[0]
        ka1, kb1 = passing[-1]
        if c.kind == "follow":
            da, db = dir_here(pi, ka0), dir_here(pj, kb0)
            if _is_behind(pi, pj, ka0, kb0, da, db):
                front, back = j, i
                kf, kbk = kb0, ka0
            else:
                front, back = i, j
                kf, kbk = ka0, kb0
            edges.append(Edge(front, back, kf - kbk + 1,
                              f"跟随: {people[back].name} 跟在 {people[front].name} 后面"))
        elif c.kind == "cross":
            if c.order == "a_first":
                edges.append(Edge(i, j, ka0 - kb0 + 1,
                                  f"交叉: {people[j].name} 等 {people[i].name} 1 秒"))
            else:
                edges.append(Edge(j, i, kb0 - ka0 + 1,
                                  f"交叉: {people[i].name} 等 {people[j].name} 1 秒"))
        else:  # headon: 一方必须先走完共用段, 另一方才能进
            if c.order == "a_first":
                edges.append(Edge(i, j, ka1 - kb0 + 1,
                                  f"对向: {people[j].name} 让行"))
            else:
                edges.append(Edge(j, i, kb1 - ka0 + 1,
                                  f"对向: {people[i].name} 让行"))
    return edges


def _is_behind(pi: Student, pj: Student, ka: int, kb: int, da: Optional[str],
               db: Optional[str]) -> bool:
    """在共享格上, a 是否在 b 的后面（需要让 b 先过）。
    判据不能用坐标（共享格上两人坐标相同），要用**路径下标**：
    同向同速时，下标小 = 离共享格更近 = 排在前面。"""
    if da is None or db is None:
        # 有人在起点驻留: 驻留者视为前队（他一直占着那一格）
        return da is None
    return ka > kb


def relaxation_rounds(n: int) -> int:
    """松弛轮数上限。

    约束图只有 n 个节点: 没有正环时, 最长路不超过 n-1 条边,
    松弛 n 轮必然收敛; 第 n 轮还在变 => 有正环(死锁)。
    所以 n+1 轮就足够判死锁。以前写 max(200, 4*n) 是拍脑袋的富余量:
    死锁时每轮都不收敛, 于是白白多跑一百多轮, 而死锁检测出来的
    时刻表在死锁分支里根本不会被用到 —— 纯浪费。
    """
    return max(2, n + 1)


def solve_times(n: int, edges: List[Edge], iters: int = 0) -> Tuple[List[float], bool]:
    """
    解差分约束 s_j >= s_i + w, s_i >= 0, 取最小可行解（= 最长路）。
    返回 (各人最早出发时刻, 是否存在正环/死锁)。
    """
    if iters <= 0:
        iters = relaxation_rounds(n)
    s = [0.0] * n
    adj: List[List[Tuple[int, float]]] = [[] for _ in range(n)]
    for e in edges:
        adj[e.frm].append((e.to, e.w))
    for _ in range(iters):
        changed = False
        for u in range(n):
            for v, w in adj[u]:
                if s[v] < s[u] + w - 1e-9:
                    s[v] = s[u] + w
                    changed = True
        if not changed:
            return s, False
    return s, True          # 仍在变化 => 正环


def makespan(people: List[Student], s: List[float]) -> float:
    return max((s[i] + people[i].steps for i in range(len(people))), default=0.0)


# --------------------------------------------------------------------------- #
# 调度器
# --------------------------------------------------------------------------- #
class TransformScheduler:
    """
    求一批人从 start 走到 goal 的最短总完成时间调度。
    """

    def __init__(self, people: List[Student], width: int, height: int,
                 obstacles: Optional[Set[Point]] = None,
                 detour_allowed: bool = True):
        self.people = people
        self.width = width
        self.height = height
        self.detour_allowed = detour_allowed
        # 固定障碍: 原地不动的人占的格子(他们永远不走, 别人不能穿过去)
        self.obstacles: Set[Point] = set(obstacles or ())
        self.notes: List[str] = []          # 兼容旧接口（内容由上层生成）
        self.sidestep_count: int = 0        # 侧身让行次数
        self.fell_back: bool = False        # 是否退化为逐人通过

    # ---- 路径选择 ---------------------------------------------------- #
    def choose_paths(self, passes: int = 3) -> None:
        """坐标下降: 逐人比较 先横后竖 / 先竖后横, 取冲突更少的。"""
        self._order_of = getattr(self, "_order_of", {})
        self.custom = getattr(self, "custom", {})
        for i, p in enumerate(self.people):
            self._order_of[i] = "hv"
            p.cells = l_path(p.start, p.goal, "hv")
            p.dirs = path_dirs(p.cells)
        for _ in range(passes):
            improved = False
            for i, p in enumerate(self.people):
                best = (self._conflict_score(i), p.cells, p.dirs, self._order_of.get(i, "hv"))
                for order in ("hv", "vh"):
                    cells = l_path(p.start, p.goal, order)
                    if self.obstacles and any(c in self.obstacles for c in cells):
                        alt = plan_path(p.start, p.goal, self.obstacles, self.width, self.height)
                        cells = alt if alt else cells
                    dirs = path_dirs(cells)
                    p.cells, p.dirs = cells, dirs
                    score = self._conflict_score(i)
                    if score < best[0]:
                        best = (score, cells, dirs, order)
                p.cells, p.dirs = best[1], best[2]
                self._order_of[i] = best[3]
                if best[0] < self._conflict_score(i):
                    improved = True
            if not improved:
                break

    def _conflict_score(self, idx: int) -> float:
        """某人造成的冲突代价（共享格数 + 对向冲突重罚）。"""
        occ = build_occupancy(self.people)
        score = 0.0
        for cell, lst in occ.items():
            here = [t for t in lst if t[0] == idx]
            others = [t for t in lst if t[0] != idx]
            if not here or not others:
                continue
            ki = here[0][1]
            di = dir_here(self.people[idx], ki)
            for j, kj in others:
                dj = dir_here(self.people[j], kj)
                score += 1.0
                if di and dj and {di, dj} in ({"右", "左"}, {"上", "下"}):
                    score += 3.0        # 对向冲突更贵
        return score

    # ---- 主流程 ------------------------------------------------------ #
    def solve(self, restarts: int = 6, seed: int = 0, max_rounds: int = 0) -> float:
        rng = random.Random(seed)
        n = len(self.people)
        if max_rounds <= 0:
            max_rounds = max(12, 2 * n)     # 每轮挪一次, 轮数要够解开所有死锁
        self.sidesteps = {i: [] for i in range(n)}
        self.custom = {}
        best = None
        for attempt in range(restarts):
            self.choose_paths(passes=3 if attempt == 0 else 1)
            for rnd in range(max_rounds):
                self._build_paths()
                conflicts = detect_conflicts(self.people)
                # 初始让行决策: 走得近的先过（启发式）
                for c in conflicts:
                    if c.kind in ("headon", "cross"):
                        c.order = ("a_first" if self.people[c.a].steps >= self.people[c.b].steps
                                   else "b_first")
                # 局部搜索: 翻转让行决策, 每次重解
                cur = self._evaluate(conflicts)
                for _ in range(24):
                    idxs = [k for k, c in enumerate(conflicts) if c.kind in ("headon", "cross")]
                    if not idxs:
                        break
                    k = idxs[rng.randrange(len(idxs))]
                    old = conflicts[k].order
                    conflicts[k].order = "b_first" if old == "a_first" else "a_first"
                    new = self._evaluate(conflicts)
                    if new[0] < cur[0]:
                        cur = new
                    else:
                        conflicts[k].order = old
                if cur[0][0] == float("inf"):
                    # 死锁: 给环上的人安排侧身让行, 换条路走。
                    # 互堵死锁必须"整环一起挪"才有解, 一个人挪是死循环。
                    edges = build_edges(self.people, conflicts)
                    cycle = find_cycle(n, edges)
                    if not cycle:
                        break
                    # 策略A: 给环上的人重新规划一条绕开"占位者"的路线
                    replanned = False
                    for who in cycle:
                        blocked = {self.people[j].start for j in range(n) if j != who}
                        blocked |= self.obstacles
                        newp = plan_path(self.people[who].start, self.people[who].goal,
                                         blocked, self.width, self.height)
                        if newp and len(newp) <= len(self.people[who].cells) + 6:
                            self.custom[who] = newp
                            replanned = True
                    if replanned:
                        self._build_paths()
                        continue
                    # 策略B: 换个走法(先横后竖 / 先竖后横)
                    if rnd % 2 == 0:
                        flipped = False
                        for who in cycle:
                            self._order_of[who] = ("vh" if self._order_of.get(who, "hv") == "hv"
                                                   else "hv")
                            flipped = True
                        if flipped:
                            continue
                    # 策略C: 侧身让行
                    moved = 0
                    for who in cycle:
                        if self._add_sidestep([who], conflicts):
                            moved += 1
                    if moved == 0:
                        break
                    continue
                # 关键路径过长(等待链太长)时, 给关键人安排侧移, 缩短等待
                T_now = makespan(self.people, cur[1])
                max_steps = max((p.steps for p in self.people), default=0)
                if T_now > max(2 * max_steps, 4) and rnd < max_rounds - 1:
                    crit = max(range(n), key=lambda k: cur[1][k] + self.people[k].steps)
                    # 关键路径太长: 先试重规划路线, 再试侧移
                    blocked = {self.people[j].start for j in range(n) if j != crit}
                    blocked |= self.obstacles
                    newp = plan_path(self.people[crit].start, self.people[crit].goal,
                                     blocked, self.width, self.height)
                    if newp and len(newp) <= len(self.people[crit].cells) + 6:
                        self.custom[crit] = newp
                        self._build_paths()
                        continue
                    if not self._add_sidestep([crit], conflicts):
                        break
                    continue
                # 注意: 死锁解的分数是 inf, 绝不能当成"最优解"存下来
                if cur[0][0] < float("inf") and (best is None or cur[0] < best[0]):
                    # 快照必须连路径一起存: 后续轮次加侧移会改路径,
                    # 只存时刻表会导致"路径与时刻对不上"的荒谬结果
                    snap = [(list(pp.cells), list(pp.dirs)) for pp in self.people]
                    # 必须深拷贝 Conflict: 后续轮次的局部搜索会翻转 order,
                    # 浅拷贝会让"最优方案"的让行决策被悄悄改掉
                    best = (cur[0], [c.clone() for c in conflicts], cur[1],
                            makespan(self.people, cur[1]), snap)
                break
        if best is None:
            # 全部方案都死锁: 退回严格串行（先后顺序 = 拓扑序）保底
            return self._fallback_serial()
        _, conflicts, s, T, snap = best
        for i, p in enumerate(self.people):
            p.cells, p.dirs = snap[i][0], snap[i][1]
            p.depart = s[i]
            p.arrive = s[i] + p.steps
        self.conflicts = conflicts
        self.edges = build_edges(self.people, conflicts)

        self.sidestep_count = sum(len(v) for v in self.sidesteps.values())
        return T

    def _build_paths(self) -> None:
        """按当前 sidesteps / 重规划结果重建所有人的路径。"""
        for i, p in enumerate(self.people):
            if i in self.custom:
                p.cells = list(self.custom[i])
                p.dirs = path_dirs(p.cells)
                continue
            order = self._order_of.get(i, "hv")
            base = l_path(p.start, p.goal, order)
            cells = apply_sidesteps(base, self.sidesteps.get(i, []))
            if self.obstacles and any(c in self.obstacles for c in cells):
                # L 形路径撞上固定障碍 -> 重新规划一条绕开的
                alt = plan_path(p.start, p.goal, self.obstacles, self.width, self.height)
                if alt:
                    cells = alt
            p.cells = cells
            p.dirs = path_dirs(p.cells)

    def _add_sidestep(self, cycle: List[int], conflicts: List[Conflict]) -> bool:
        """给死锁环上的一人安排一次侧移（往旁边挪 1 格绕开冲突点）。"""
        occ = build_occupancy(self.people)
        used = {c for lst in occ.values() for c in lst}
        for who in cycle:
            for c in conflicts:
                if who not in (c.a, c.b):
                    continue
                other = c.b if who == c.a else c.a
                p = self.people[who]
                # 找该人在冲突点上的路径下标
                for (ka, kb) in c.cells:
                    k = ka if who == c.a else kb
                    if k <= 0 or k + 1 >= len(p.cells):
                        continue
                    a, b = p.cells[k - 1], p.cells[k]
                    dx, dy = b[0] - a[0], b[1] - a[1]
                    # 侧移方向: 与当前行进方向垂直
                    cands = [(dy, -dx), (-dy, dx)] if dx else [(dy, -dx), (-dy, dx)]
                    for d in cands:
                        if d == (0, 0):
                            continue
                        mid = (a[0] + d[0], a[1] + d[1])
                        far = (b[0] + d[0], b[1] + d[1])
                        if not (0 <= mid[0] < self.width and 0 <= mid[1] < self.height):
                            continue
                        if not (0 <= far[0] < self.width and 0 <= far[1] < self.height):
                            continue
                        if mid in used or far in used:
                            continue
                        if any(abs(i - (k - 1)) == 0 for i, _ in self.sidesteps.get(who, [])):
                            continue
                        self.sidesteps.setdefault(who, []).append((k - 1, d))
                        return True
        return False

    def _fallback_serial(self) -> float:
        """
        保底方案: 逐个走, 但必须保证不撞人。
        每轮挑出路径不经过"未走者所在格 / 已走者终点格"的人, 让他们依次走完;
        实在挑不出来(互堵死锁)时, 给其中一人重新规划一条绕开的路线。
        """
        n = len(self.people)
        remaining = set(range(n))
        moved = set()                      # 已走完的人: 他们站在终点格
        t = 0.0
        for _ in range(n * 4 + 20):
            if not remaining:
                break
            movable = []
            for i in sorted(remaining):
                p = self.people[i]
                blocked = False
                for j in remaining:
                    if j == i:
                        continue
                    q = self.people[j]
                    if q.start in p.cells:      # 会撞上还没出发的人
                        blocked = True
                        break
                if not blocked:
                    for j in remaining:
                        if j == i:
                            continue
                        q = self.people[j]
                        if p.goal in q.cells:   # 我站在终点后, 别人还要走过来 -> 我得等他先过
                            blocked = True
                            break
                if not blocked:
                    for j in moved:
                        q = self.people[j]
                        if q.goal in p.cells:   # 会撞上已经站定的人
                            blocked = True
                            break
                if not blocked:
                    movable.append(i)
            if not movable:
                # 互堵: 给一个人重新规划绕开占位者的路线
                fixed = False
                for i in sorted(remaining):
                    blocked_cells = {self.people[j].start for j in remaining if j != i}
                    blocked_cells |= {self.people[j].goal for j in moved}
                    newp = plan_path(self.people[i].start, self.people[i].goal,
                                     blocked_cells, self.width, self.height)
                    # 必须真的换了一条路, 否则会原地打转
                    if newp and newp != self.people[i].cells:
                        self.custom[i] = newp
                        fixed = True
                if fixed:
                    self._build_paths()
                    continue
                # 连绕行的路都没有: 挑路径最短的人先走(最坏情况)
                movable = [min(remaining, key=lambda k: len(self.people[k].cells))]
            for i in movable:
                p = self.people[i]
                p.depart = t
                p.arrive = t + p.steps
                t = p.arrive
                remaining.discard(i)
                moved.add(i)
        self.fell_back = True
        return t

    def _evaluate(self, conflicts: List[Conflict]) -> Tuple[Tuple[float, float, float], List[float]]:
        """给定让行决策, 求最早出发时刻与总时间。返回 ((T, -不动数, 总步数), s)。"""
        edges = build_edges(self.people, conflicts)
        s, dead = solve_times(len(self.people), edges)
        if dead:
            return (float("inf"), 0.0, 0.0), s
        T = makespan(self.people, s)
        return (T, 0.0, sum(p.steps for p in self.people)), s

    # ---- 报告 -------------------------------------------------------- #
    def report(self) -> str:
        lines = []
        movers = [p for p in self.people if p.steps > 0]
        movers.sort(key=lambda p: (p.depart, p.name))
        T = max((p.arrive for p in self.people), default=0.0)
        lines.append(f"总完成时间 T = {T:.0f} 秒   （{len(movers)} 人需要移动，"
                     f"总步数 {sum(p.steps for p in self.people)}）")
        lines.append(f"理论下界 max(单人步数) = {max((p.steps for p in self.people), default=0)} 秒"
                     f"   串行方案 ≈ {sum(p.steps for p in self.people)} 秒")
        lines.append("")
        lines.append(f"{'出发时刻':>8}  {'姓名':<10}{'起点':>10}{'终点':>10}{'步数':>5}{'到达':>6}  路线")
        for p in movers:
            lines.append(f"{p.depart:>8.0f}  {p.name:<10}"
                         f"{f'({p.start[0]},{p.start[1]})':>10}{f'({p.goal[0]},{p.goal[1]})':>10}"
                         f"{p.steps:>5}{p.arrive:>6.0f}  {route_text(p)}")
        return "\n".join(lines)


def route_text(p: Student) -> str:
    if not p.dirs:
        return "原地不动"
    segs: List[str] = []
    for k in range(1, len(p.cells)):
        segs.append(p.dirs[k])
    # 合并连续同方向
    merged: List[Tuple[str, int]] = []
    for d in segs:
        if merged and merged[-1][0] == d:
            merged[-1] = (d, merged[-1][1] + 1)
        else:
            merged.append((d, 1))
    return " → ".join(f"{d}{k}格" for d, k in merged)
