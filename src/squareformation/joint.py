"""联合优化：多个队形放在同一块场地上时，一起找最优排法。

场景
----
「10 排 8 列」和「20 排 4 列」两个队形摆在同一块 8x20 的场地上，
80 名同学从队一变到队二。如果两个队形各排各的，移动步数会很多；
真正的优化是**同时**调整两个队形的站位，让尽量多的人物理位置不变（原地不动）。

算法
----
1. 规范解：每个队形内部按「性别分区 + 身高升序」排好；
2. 直构最优点位：让目标队形里的每个人，对应源队形里物理坐标相同的格子；
3. 两两换位爬山（只接受合法且更优的换位）+ 模拟退火跳出局部最优。

目标函数：**(违规条件数, -原地不动人数, 总位移)**，越小越好。
"""

from __future__ import annotations

import random
from typing import Dict, List, Optional, Sequence, Tuple

from .assign import build_regions, cells_ok
from .models import Cell, Formation, Layout, LogicalCell, Student


def manhattan(a: Cell, b: Cell) -> int:
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


class FormationState:
    """一个队形在联合优化过程中的状态。"""

    def __init__(self, formation: Formation, students: List[Student], tol: int,
                 fixed: bool = False):
        self.f = formation
        self.tol = tol
        self.fixed = fixed
        regions = build_regions(students, formation)
        self.gender_of: Dict[LogicalCell, str] = {}
        for reg in regions:
            for cell in reg.cells:
                self.gender_of[cell] = reg.gender
        # 规范解：区块内格子与同学一一对应
        self.assign: Dict[LogicalCell, Student] = {}
        for reg in regions:
            for cell, st in zip(reg.cells, reg.students):
                self.assign[cell] = st
        self.pos: Dict[int, LogicalCell] = {id(st): cell for cell, st in self.assign.items()}
        self.h: Dict[LogicalCell, int] = {cell: st.height for cell, st in self.assign.items()}
        self.cons: List[Tuple[LogicalCell, LogicalCell]] = self._constraints()
        self.idx = self._index()
        self.viol = self.count_violations()

    # ---- 约束 ---------------------------------------------------------- #
    def _constraints(self) -> List[Tuple[LogicalCell, LogicalCell]]:
        """需要满足的格子对 (a, b)，含义 h[a] - h[b] <= tol；跨性别分界豁免。"""
        f = self.f
        out: List[Tuple[LogicalCell, LogicalCell]] = []
        for c in range(f.cols):                                   # 条件1 列内递增
            for r in range(f.rows - 1):
                a, b = (r, c), (r + 1, c)
                if self.gender_of.get(a) == self.gender_of.get(b):
                    out.append((a, b))
        for r in range(f.rows):                                   # 条件2 行内递增
            for c in range(f.cols - 1):
                a, b = (r, c), (r, c + 1)
                if self.gender_of.get(a) == self.gender_of.get(b):
                    out.append((a, b))
        if f.order == "row":                                      # 条件3 整行递增
            for k in range(f.rows - 1):
                a, b = (k, f.cols - 1), (k + 1, 0)
                if self.gender_of.get(a) == self.gender_of.get(b):
                    out.append((a, b))
        else:                                                     # 条件4 整列递增
            for m in range(f.cols - 1):
                a, b = (f.rows - 1, m), (0, m + 1)
                if self.gender_of.get(a) == self.gender_of.get(b):
                    out.append((a, b))
        return out

    def _index(self) -> Dict[LogicalCell, List[Tuple[LogicalCell, bool]]]:
        idx: Dict[LogicalCell, List[Tuple[LogicalCell, bool]]] = {}
        for a, b in self.cons:
            idx.setdefault(a, []).append((b, True))
            idx.setdefault(b, []).append((a, False))
        return idx

    def count_violations(self) -> int:
        """统计被破坏的条件数（每对只算一次）。"""
        return sum(1 for a, b in self.cons if self.h[a] - self.h[b] > self.tol)

    def viol_around(self, changed: Sequence[LogicalCell]) -> int:
        """只统计与 changed 相关的条件（增量用）。"""
        cs = set(changed)
        return sum(1 for a, b in self.cons
                   if (a in cs or b in cs) and self.h[a] - self.h[b] > self.tol)

    def cells_ok(self, changed: Sequence[LogicalCell]) -> bool:
        return cells_ok(self.h, self.idx, changed, self.tol)

    # ---- 便捷访问 ------------------------------------------------------ #
    def phys_of(self, st: Student) -> Optional[Cell]:
        cell = self.pos.get(id(st))
        return self.f.to_phys(cell) if cell is not None else None

    def phys_map(self) -> Dict[Cell, LogicalCell]:
        return {self.f.to_phys(cell): cell for cell in self.f.logical_cells()}

    def layout(self) -> Layout:
        return Layout(formation=self.f, assign=dict(self.assign))


class JointOptimizer:
    """多个队形状态上的联合换位优化。"""

    def __init__(self, states: List[FormationState], students: List[Student],
                 tol: int, seed: int = 0):
        self.states = states
        self.students = students
        self.tol = tol
        self.rng = random.Random(seed)
        self.pairs: List[List[Tuple[int, int]]] = [self._pairs(s) for s in states]

    def _pairs(self, st: FormationState) -> List[Tuple[int, int]]:
        """同一性别区块内任意两人都可尝试换位。"""
        idx = {id(s): i for i, s in enumerate(self.students)}
        groups = [[idx[id(s)] for s in self.students if s.gender == "女"],
                  [idx[id(s)] for s in self.students if s.gender == "男"]]
        out: List[Tuple[int, int]] = []
        for group in groups:
            for a in range(len(group)):
                for b in range(a + 1, len(group)):
                    out.append((group[a], group[b]))
        return out

    # ---- 目标函数 ------------------------------------------------------ #
    def stats(self) -> Tuple[int, int]:
        """(原地不动人数, 总位移格数)：以第一个与最后一个队形为源/目标。"""
        src, dst = self.states[0], self.states[-1]
        stay = dist = 0
        for s in self.students:
            a = src.phys_of(s)
            b = dst.phys_of(s)
            if a is None or b is None:
                continue
            if a == b:
                stay += 1
            dist += manhattan(a, b)
        return stay, dist

    def score(self) -> Tuple[int, int, int]:
        """(违规条件数, -原地不动人数, 总位移) —— 越小越好；违规数必须为 0。"""
        stay, dist = self.stats()
        viol = sum(st.viol for st in self.states)
        return (viol, -stay, dist)

    # ---- 换位 ---------------------------------------------------------- #
    def try_swap(self, si: int, i: int, j: int) -> bool:
        """在第 si 个队形内换位 i<->j，合法且更优就采纳。"""
        st = self.states[si]
        if st.fixed:
            return False
        a, b = self.students[i], self.students[j]
        ca, cb = st.pos[id(a)], st.pos[id(b)]
        if ca == cb:
            return False
        src, dst = self.states[0], self.states[-1]
        last = len(self.states) - 1
        sp_a, sp_b = src.phys_of(a), src.phys_of(b)
        tp_a, tp_b = dst.phys_of(a), dst.phys_of(b)
        # 换位后：源位置互换 / 目标位置互换 / 中间队形不影响代价
        n_sp_a, n_sp_b = (sp_b, sp_a) if si == 0 else (sp_a, sp_b)
        n_tp_a, n_tp_b = (tp_b, tp_a) if si == last else (tp_a, tp_b)
        if sp_a is None or tp_a is None:
            return False
        s0 = (1 if sp_a == tp_a else 0) + (1 if sp_b == tp_b else 0)
        s1 = (1 if n_sp_a == n_tp_a else 0) + (1 if n_sp_b == n_tp_b else 0)
        d0 = manhattan(sp_a, tp_a) + manhattan(sp_b, tp_b)
        d1 = manhattan(n_sp_a, n_tp_a) + manhattan(n_sp_b, n_tp_b)
        stay, dist = self.stats()
        n_stay, n_dist = stay - s0 + s1, dist - d0 + d1
        viol = sum(x.viol for x in self.states)
        if (viol, -n_stay, n_dist) >= (viol, -stay, dist):
            return False
        # 合法性：换位后违规数不能增加（增量统计, 只看受影响的格子对）
        old_v = st.viol_around((ca, cb))
        st.h[ca], st.h[cb] = st.h[cb], st.h[ca]
        new_v = st.viol_around((ca, cb))
        if new_v > old_v:
            st.h[ca], st.h[cb] = st.h[cb], st.h[ca]
            return False
        st.viol += new_v - old_v
        st.pos[id(a)], st.pos[id(b)] = cb, ca
        st.assign[ca], st.assign[cb] = b, a
        return True

    def smart_init(self) -> None:
        """直构「最优点位」：让目标队形里的每个人，对应源队形里物理坐标相同的格子。"""
        src, dst = self.states[0], self.states[-1]
        phys1 = src.phys_map()
        ideal: Dict[int, LogicalCell] = {}
        used1 = set()
        for s in self.students:
            c2 = dst.pos.get(id(s))
            if c2 is None:
                continue
            p2 = dst.f.to_phys(c2)
            c1 = phys1.get(p2)
            if c1 is not None and src.gender_of.get(c1) == s.gender and c1 not in used1:
                ideal[id(s)] = c1
                used1.add(c1)
        free_cells = [c for c in src.f.logical_cells() if c not in used1]
        rest = [s for s in self.students if id(s) not in ideal]
        rest.sort(key=lambda s: src.f.logical_cells().index(src.pos.get(id(s), (0, 0))))
        for s, c in zip(rest, free_cells):
            ideal[id(s)] = c
        src.pos = dict(ideal)
        src.assign = {src.pos[id(s)]: s for s in self.students}
        src.h = {c: s.height for c, s in src.assign.items()}
        src.viol = src.count_violations()

    def anneal(self, iters: int, t0: float, t1: float, seed: int = 0) -> None:
        """模拟退火：允许偶尔接受略差的换位, 以跳出局部最优。"""
        rng = random.Random(seed)
        best = self._snapshot()
        best_score = best[3]
        for it in range(iters):
            temp = t0 * (t1 / t0) ** (it / max(1, iters - 1))
            si = 0 if rng.random() < 0.5 else len(self.states) - 1
            pairs = self.pairs[si]
            if not pairs:
                continue
            i, j = pairs[rng.randrange(len(pairs))]
            a, b = self.students[i], self.students[j]
            st = self.states[si]
            ca, cb = st.pos[id(a)], st.pos[id(b)]
            if ca == cb:
                continue
            old_v = st.viol_around((ca, cb))
            st.h[ca], st.h[cb] = st.h[cb], st.h[ca]
            new_v = st.viol_around((ca, cb))
            before = self.score()
            st.viol += new_v - old_v
            st.pos[id(a)], st.pos[id(b)] = cb, ca
            st.assign[ca], st.assign[cb] = b, a
            after = self.score()
            delta = ((after[0] - before[0]) * 1000
                     + (after[1] - before[1]) * 3
                     + (after[2] - before[2]))
            if after <= before or rng.random() < pow(2.718281828, -delta / max(temp, 1e-9)):
                sc = self.score()
                if sc < best_score:
                    best = self._snapshot()
                    best_score = sc
            else:
                # 回退
                st.viol -= new_v - old_v
                st.h[ca], st.h[cb] = st.h[cb], st.h[ca]
                st.pos[id(a)], st.pos[id(b)] = ca, cb
                st.assign[ca], st.assign[cb] = a, b
        self._restore(best)

    def _snapshot(self):
        return ([dict(st.pos) for st in self.states],
                [dict(st.assign) for st in self.states],
                [dict(st.h) for st in self.states],
                self.score(),
                [st.viol for st in self.states])

    def _restore(self, snap) -> None:
        poss, assigns, hs, _sc, viols = snap
        for st, p, a, h, v in zip(self.states, poss, assigns, hs, viols):
            st.pos = dict(p)
            st.assign = dict(a)
            st.h = dict(h)
            st.viol = v

    def optimize_candidates(self, restarts: int = 6, passes: int = 8,
                            seed: int = 0) -> List[Tuple[Tuple[int, int, int], tuple]]:
        """跑一遍优化，把**每一次尝试**的方案都留下来。

        返回 [(站位评分, 状态快照), ...]，顺序是尝试的先后（最后一个是退火后的）。

        为什么要留多个：站位评分最高的方案**不一定**能排出好的错峰时刻 ——
        路径之间可能互相死锁，一死锁调度就只能退化成「逐人通过」，
        用时直接等于总位移（演示名册上是 6 秒 vs 46 秒的差别）。
        流水线会把每个候选都真跑一遍调度，用错峰时间一起挑。
        """
        rng = random.Random(seed)
        best_state = self._snapshot()
        best = self.score()
        cands: List[Tuple[Tuple[int, int, int], tuple]] = []
        for attempt in range(restarts):
            if attempt == 1:                  # 直构最优点位作为起点
                self.smart_init()
                for _ in range(passes):
                    improved = False
                    for si in range(len(self.states)):
                        for (i, j) in self.pairs[si]:
                            improved |= self.try_swap(si, i, j)
                    if not improved:
                        break
            elif attempt > 1:                # 随机重启：打乱初始排列再爬山
                self._perturb(rng)
            for _ in range(passes):
                improved = False
                for si in range(len(self.states)):
                    pairs = list(self.pairs[si])
                    if attempt:
                        rng.shuffle(pairs)
                    for (i, j) in pairs:
                        improved |= self.try_swap(si, i, j)
                if not improved:
                    break
            sc = self.score()
            cands.append((sc, self._snapshot()))
            if sc < best:
                best = sc
                best_state = self._snapshot()
        # 再跑一轮退火, 跳出爬山法的局部最优
        self._restore(best_state)
        self.anneal(iters=60000, t0=2.0, t1=0.05, seed=seed + 991)
        cands.append((self.score(), self._snapshot()))
        return cands

    def optimize(self, restarts: int = 6, passes: int = 8, seed: int = 0) -> None:
        """优化到最优（和以前一样，最后停在退火后的状态）。"""
        cands = self.optimize_candidates(restarts=restarts, passes=passes, seed=seed)
        self._restore(cands[-1][1])
    def _perturb(self, rng: random.Random) -> None:
        """随机在队内做若干次合法换位, 跳出局部最优。"""
        for _ in range(max(3, len(self.students) // 8)):
            si = 0 if rng.random() < 0.5 else len(self.states) - 1
            pairs = self.pairs[si]
            if not pairs:
                continue
            i, j = pairs[rng.randrange(len(pairs))]
            a, b = self.students[i], self.students[j]
            st = self.states[si]
            ca, cb = st.pos[id(a)], st.pos[id(b)]
            h = dict(st.h)
            h[ca], h[cb] = h[cb], h[ca]
            if cells_ok(h, st.idx, (ca, cb), self.tol):
                st.h = h
                st.pos[id(a)], st.pos[id(b)] = cb, ca
                st.assign[ca], st.assign[cb] = b, a
