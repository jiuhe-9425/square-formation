"""指派求解：把名册排进一个队形，并让移动代价最小。

约束（按优先级）
----------------
1. **男女分区是硬约束**：男左女右 / 男前女后，分区边界处允许身高倒挂。
2. **身高排序**：队内按身高递增，允许 ±tol cm 误差；身高相近的同学视为「同高簇」，
   簇内用匈牙利算法求最优指派（先最少移动人数，再最少总位移）。
3. **移动代价最小**：先最少移动人数，再最少总位移。

坐标系
------
约束在**逻辑格**（队形内的排/列）上表达，代价在**物理格**（场地坐标）上计算。
这样同一个求解器既能服务「一个方阵内部换位」，也能服务「两块场地上的两个队形互换」。
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

from .hungarian import hungarian
from .models import Cell, Formation, Layout, LogicalCell, Student

Cell = LogicalCell   # 本模块内 cell 一律指逻辑格


@dataclass
class Region:
    """一个性别区块：格子按目标队形顺序，同学按身高升序，一一对应即规范解。"""

    cells: List[LogicalCell]
    students: List[Student]
    gender: str = ""


# --------------------------------------------------------------------------- #
# 性别分区
# --------------------------------------------------------------------------- #
def split_variants(students: List[Student], formation: Formation
                   ) -> List[Tuple[List[LogicalCell], List[LogicalCell]]]:
    """
    给出若干种性别切法，每种是 (第一性别区格子, 第二性别区格子)。

    人数除不尽时会出现「混合边界列/排」：
      gender_split='col'（左右分区）时给出两种切法 —— 边界列上两种性别各占一头，
      后者能让边界列的身高仍然递增（破坏的条件更少），由调用方择优；
      gender_split='row'（前后分区）时固定先占满上面的排（语义不允许翻转）。
    """
    f = formation
    all_cells = f.logical_cells()
    males = [s for s in students if s.gender == "男"]
    females = [s for s in students if s.gender == "女"]
    if not males or not females:
        raise ValueError("启用男女分区时，性别信息必须两种都有（否则该分区无意义）")

    order = f.order_key()
    # 「第一性别」是谁由 girls_first 决定；切法按第一性别的数量切
    n_first = len(females) if f.girls_first else len(males)
    n_second = len(males) if f.girls_first else len(females)

    if f.gender_split == "row":
        unit, total = f.cols, f.rows
        if f.split is not None:
            if not (0 < f.split < total):
                raise ValueError(f"split 超出范围 (1..{total-1})")
            if n_first > f.split * unit or n_second > (total - f.split) * unit:
                raise ValueError("按 split 指定的分区放不下（男生/女生超出容量）")
        cut = f.split * f.cols if f.split is not None else n_first
        ordered = sorted(all_cells, key=order)
        return [(ordered[:cut], ordered[cut:])]

    unit, total = f.rows, f.cols
    if f.split is not None:
        if not (0 < f.split < total):
            raise ValueError(f"split 超出范围 (1..{total-1})")
        if n_first > f.split * unit or n_second > (total - f.split) * unit:
            raise ValueError("按 split 指定的分区放不下（男生/女生超出容量）")
    col_order = sorted(all_cells, key=lambda p: (p[1], p[0]))     # 列优先切：先占满左边的列
    cut = f.split * f.rows if f.split is not None else n_first
    variants = [(col_order[:cut], col_order[cut:])]
    k = cut % f.rows                     # 混合列里第一性别的人数（在上面）
    if k != 0:                           # 边界列被两边共享 -> 尝试把该列上下对调
        c = cut // f.rows
        col_cells = [(r, c) for r in range(f.rows)]
        first_b = col_order[:cut - k] + col_cells[f.rows - k:]
        second_b = col_cells[:f.rows - k] + col_order[cut + (f.rows - k):]
        variants.append((first_b, second_b))
    return variants


def pick_split(students: List[Student], formation: Formation
               ) -> Tuple[List[LogicalCell], List[LogicalCell]]:
    """在多种切法里挑「破坏的身高条件最少」的那种。"""
    best = None
    f = formation
    for first_cells, second_cells in split_variants(students, f):
        grid = [[0] * f.cols for _ in range(f.rows)]
        h_first = sorted([s.height for s in students
                          if (s.gender == "女") == f.girls_first])
        h_second = sorted([s.height for s in students
                           if (s.gender == "女") != f.girls_first])
        fc = sorted(first_cells, key=f.order_key())
        sc = sorted(second_cells, key=f.order_key())
        for i, cell in enumerate(fc):
            grid[cell[0]][cell[1]] = h_first[i]
        for i, cell in enumerate(sc):
            grid[cell[0]][cell[1]] = h_second[i]
        bad = sum(1 for v in check_conditions(grid, f.cols, f.rows, 0).values() if not v)
        if best is None or bad < best[0]:
            best = (bad, fc, sc)
    return best[1], best[2]


def build_regions(students: List[Student], formation: Formation) -> List[Region]:
    """构造区块：cells 按目标队形顺序，students 按身高升序。"""
    f = formation
    if f.gender_split == "none":
        cells = sorted(f.logical_cells(), key=f.order_key())
        return [Region(cells=cells,
                       students=sorted(students, key=lambda s: (s.height, s.name)))]

    first_cells, second_cells = pick_split(students, f)
    g_first = "女" if f.girls_first else "男"
    g_second = "男" if f.girls_first else "女"
    return [
        Region(cells=sorted(first_cells, key=f.order_key()),
               students=sorted([s for s in students if s.gender == g_first],
                               key=lambda s: (s.height, s.name)), gender=g_first),
        Region(cells=sorted(second_cells, key=f.order_key()),
               students=sorted([s for s in students if s.gender == g_second],
                               key=lambda s: (s.height, s.name)), gender=g_second),
    ]


# --------------------------------------------------------------------------- #
# 条件核验
# --------------------------------------------------------------------------- #
def check_conditions(grid: List[List[int]], cols: int, rows: int,
                     tol: int = 0,
                     gender_of: Optional[Dict[LogicalCell, str]] = None) -> Dict[str, bool]:
    """
    核验四条约束（允许 tol 的误差）。grid[r][c] 为身高。

    返回的键是语言无关的编号（cond1..cond4），展示时由 i18n 翻译。

    gender_of: 可选的 {逻辑格: 性别} 映射。给了就**豁免跨性别分界的格子对**，
    跟 violation_count 用同一套规矩（分区优先级最高，分界处允许身高倒挂）。
    不给就是原始比较 —— 挑切法时用的就是原始比较。
    """
    def ok(a: LogicalCell, b: LogicalCell) -> bool:
        if gender_of is not None and gender_of.get(a) != gender_of.get(b):
            return True
        return grid[a[0]][a[1]] - grid[b[0]][b[1]] <= tol

    return {
        "cond1": all(ok((r, c), (r + 1, c))
                     for c in range(cols) for r in range(rows - 1)),
        "cond2": all(ok((r, c), (r, c + 1))
                     for r in range(rows) for c in range(cols - 1)),
        "cond3": all(ok((k, cols - 1), (k + 1, 0)) for k in range(rows - 1)),
        "cond4": all(ok((rows - 1, m), (0, m + 1)) for m in range(cols - 1)),
    }


def required_keys(order: str) -> List[str]:
    """目标队形必须满足的条件集（用编号）：行优先 => cond1/2/3；列优先 => cond1/2/4。"""
    return ["cond1", "cond2", "cond3" if order == "row" else "cond4"]


def required_ok(grid: List[List[int]], cols: int, rows: int, tol: int,
                order: str) -> bool:
    c = check_conditions(grid, cols, rows, tol)
    return all(c[k] for k in required_keys(order))


def build_constraint_index(cols: int, rows: int, order: str,
                           cell_gender: Dict[LogicalCell, str]
                           ) -> Dict[LogicalCell, List[Tuple[LogicalCell, bool]]]:
    """
    把四条约束展开成「格子对」索引，供 O(1) 增量校验。

    idx[cell] = [(other, is_first)]，is_first=True 表示约束为 h[cell]-h[other] <= tol。
    跨越男女分界的格子对不入索引 —— 分区优先级最高，边界处允许身高倒挂。
    """
    idx: Dict[LogicalCell, List[Tuple[LogicalCell, bool]]] = {}

    def add(a: LogicalCell, b: LogicalCell):
        if cell_gender.get(a, "") != cell_gender.get(b, ""):
            return
        idx.setdefault(a, []).append((b, True))
        idx.setdefault(b, []).append((a, False))

    for c in range(cols):                                   # 条件1: 列内递增
        for r in range(rows - 1):
            add((r, c), (r + 1, c))
    for r in range(rows):                                   # 条件2: 行内递增
        for c in range(cols - 1):
            add((r, c), (r, c + 1))
    if order == "row":                                      # 条件3: 整行递增
        for k in range(rows - 1):
            add((k, cols - 1), (k + 1, 0))
    else:                                                   # 条件4: 整列递增
        for m in range(cols - 1):
            add((rows - 1, m), (0, m + 1))
    return idx


def cells_ok(heights: Dict[LogicalCell, int], idx, changed: Sequence[LogicalCell],
              tol: int) -> bool:
    """增量校验：只有 changed 里的格子高度变了，只查与它们相关的约束。"""
    for cell in changed:
        h = heights[cell]
        for other, is_first in idx.get(cell, ()):
            if is_first:
                if h - heights[other] > tol:
                    return False
            else:
                if heights[other] - h > tol:
                    return False
    return True


def _score(moves: int, steps: int, objective: str) -> Tuple[int, int]:
    return (moves, steps) if objective == "moves" else (steps, moves)


def cost_of(assign: Dict[LogicalCell, Student], students: List[Student],
            source: Dict[int, Cell], f: Formation) -> Tuple[int, int]:
    """(移动人数, 总位移格数)，位移按物理格计算。"""
    pos = {id(st): cell for cell, st in assign.items()}
    moves = steps = 0
    for st in students:
        a = source.get(id(st))
        cell = pos.get(id(st))
        if a is None or cell is None:
            continue
        b = f.to_phys(cell)
        d = abs(a[0] - b[0]) + abs(a[1] - b[1])
        steps += d
        if d > 0:
            moves += 1
    return moves, steps


# --------------------------------------------------------------------------- #
# 核心：把名册排进一个队形
# --------------------------------------------------------------------------- #
def assign_formation(students: List[Student], formation: Formation,
                      source: Dict[int, Cell],
                      objective: str = "moves", tol: int = 0,
                      seed: int = 0) -> Layout:
    """
    求名册在 formation 里的最优站位。

    source : {id(student): 物理起点}，用于计算移动代价（原地不动有奖励）。
    """
    f = formation
    n = len(students)
    if f.size != n:
        raise ValueError(f"人数 {n} 与队形 {f.cols}列 x {f.rows}排 = {f.size} 不符")

    regs = build_regions(students, f)
    cell_gender: Dict[LogicalCell, str] = {}
    for reg in regs:
        for cell in reg.cells:
            cell_gender[cell] = reg.gender

    assign: Dict[LogicalCell, Student] = {}
    for reg in regs:
        for cell, st in zip(reg.cells, reg.students):
            assign[cell] = st

    max_dist = (f.rows - 1) * f.step_y + (f.cols - 1) * f.step_x
    BIG = n * max_dist + 1
    idx = build_constraint_index(f.cols, f.rows, f.order, cell_gender)

    def phys_of(cell: LogicalCell) -> Cell:
        return f.to_phys(cell)

    def dist_of(st: Student, cell: LogicalCell) -> int:
        a = source.get(id(st))
        if a is None:
            return 0
        b = phys_of(cell)
        return abs(a[0] - b[0]) + abs(a[1] - b[1])

    def cost_row(st: Student, cell: LogicalCell) -> int:
        d = dist_of(st, cell)
        stay = (source.get(id(st)) == phys_of(cell))
        if objective == "moves":
            return d - BIG if stay else d
        return d * (n + 1) + (0 if stay else 1)

    # ---- [B] 同高簇内自由调换（允许 ±tol 误差，换取更简单的移动） ---------
    heights = {cell: st.height for cell, st in assign.items()}
    for reg in regs:
        k = len(reg.students)
        i = 0
        while i < k:
            j = i
            while j + 1 < k and reg.students[j + 1].height - reg.students[j].height <= tol:
                j += 1
            if j > i:                          # 真的成簇才做指派
                grp = reg.students[i:j + 1]
                cells = reg.cells[i:j + 1]
                cm = [[cost_row(st, cell) for cell in cells] for st in grp]
                match = hungarian(cm)
                backup = dict(assign)
                new_h = dict(heights)
                for k2, st in enumerate(grp):
                    assign[cells[match[k2]]] = st
                    new_h[cells[match[k2]]] = st.height
                if cells_ok(new_h, idx, cells, tol):
                    heights = new_h
                else:
                    assign = backup          # 非法就回退该簇
            i = j + 1

    # ---- 局部搜索：多起点 + 随机顺序，绕开局部最优 ------------------------
    cands = [assign]
    if tol > 0:
        restarts, passes = (8, 6) if n <= 120 else ((4, 4) if n <= 300 else (2, 3))
        cands.append(local_search(assign, students, f, source, tol, objective,
                                  cell_gender, restarts=restarts, passes=passes,
                                  seed=seed + 1))
    best, best_score = None, None
    for c in cands:
        mv, stp = cost_of(c, students, source, f)
        sc = _score(mv, stp, objective)
        if best_score is None or sc < best_score:
            best_score, best = sc, c
    return Layout(formation=f, assign=best)


def local_search(assign: Dict[LogicalCell, Student], students: List[Student],
                 f: Formation, source: Dict[int, Cell], tol: int, objective: str,
                 cell_gender: Dict[LogicalCell, str],
                 restarts: int = 6, passes: int = 5, seed: int = 0
                 ) -> Dict[LogicalCell, Student]:
    """两两交换的爬山法（多起点 + 随机顺序），只接受「合法且更优」的交换。"""
    n = len(students)
    if n < 2:
        return assign
    idx = build_constraint_index(f.cols, f.rows, f.order, cell_gender)
    rng = random.Random(seed)
    pairs = [(i, j) for i in range(n) for j in range(i + 1, n)]

    base_pos = {id(st): cell for cell, st in assign.items()}
    base_h = {cell: st.height for cell, st in assign.items()}

    def phys(cell):
        return f.to_phys(cell)

    def total(pos):
        mv = stp = 0
        for st in students:
            a = source.get(id(st))
            if a is None:
                continue
            b = phys(pos[id(st)])
            d = abs(a[0] - b[0]) + abs(a[1] - b[1])
            stp += d
            mv += (d > 0)
        return mv, stp

    best_pos = dict(base_pos)
    best_mv, best_stp = total(base_pos)

    for attempt in range(restarts):
        pos = dict(base_pos)
        heights = dict(base_h)
        dist = {}
        for st in students:
            a = source.get(id(st))
            b = phys(pos[id(st)]) if a is not None else None
            dist[id(st)] = 0 if (a is None or b is None) else abs(a[0] - b[0]) + abs(a[1] - b[1])
        mv, stp = total(base_pos)
        order_pairs = list(pairs)
        if attempt:
            rng.shuffle(order_pairs)
        for _ in range(passes):
            improved = False
            for (i, j) in order_pairs:
                si, sj = students[i], students[j]
                ci, cj = pos[id(si)], pos[id(sj)]
                if ci == cj:
                    continue
                # 男女分区是硬约束：换位后每个人的性别必须仍与所在格子匹配
                if cell_gender.get(cj, "") != si.gender or cell_gender.get(ci, "") != sj.gender:
                    continue
                a_i = source.get(id(si))
                a_j = source.get(id(sj))
                b_cj, b_ci = phys(cj), phys(ci)
                d_si = 0 if a_i is None else abs(a_i[0] - b_cj[0]) + abs(a_i[1] - b_cj[1])
                d_sj = 0 if a_j is None else abs(a_j[0] - b_ci[0]) + abs(a_j[1] - b_ci[1])
                n_mv = mv - (dist[id(si)] > 0) - (dist[id(sj)] > 0) + (d_si > 0) + (d_sj > 0)
                n_stp = stp - dist[id(si)] - dist[id(sj)] + d_si + d_sj
                if _score(n_mv, n_stp, objective) >= _score(mv, stp, objective):
                    continue
                heights[ci], heights[cj] = heights[cj], heights[ci]
                if cells_ok(heights, idx, (ci, cj), tol):
                    pos[id(si)], pos[id(sj)] = cj, ci
                    dist[id(si)], dist[id(sj)] = d_si, d_sj
                    mv, stp = n_mv, n_stp
                    improved = True
                else:
                    heights[ci], heights[cj] = heights[cj], heights[ci]
            if not improved:
                break
        if _score(mv, stp, objective) < _score(best_mv, best_stp, objective):
            best_mv, best_stp = mv, stp
            best_pos = dict(pos)
    return {best_pos[id(st)]: st for st in students}


def violation_count(students: List[Student], formation: Formation,
                    assign: Dict[LogicalCell, Student], tol: int) -> int:
    """
    统计被破坏的条件数（**跨男女分界的格子对豁免**）。

    分区优先级最高，分界处允许身高倒挂，所以豁免之后才是真正的违规数。
    """
    f = formation
    regs = build_regions(students, f)
    gender_of: Dict[LogicalCell, str] = {}
    for reg in regs:
        for cell in reg.cells:
            gender_of[cell] = reg.gender
    h = {cell: st.height for cell, st in assign.items()}

    def bad(a: LogicalCell, b: LogicalCell) -> int:
        if gender_of.get(a) != gender_of.get(b):
            return 0
        return 1 if h[a] - h[b] > tol else 0

    n = 0
    for c in range(f.cols):                                   # 条件1 列内递增
        for r in range(f.rows - 1):
            n += bad((r, c), (r + 1, c))
    for r in range(f.rows):                                   # 条件2 行内递增
        for c in range(f.cols - 1):
            n += bad((r, c), (r, c + 1))
    if f.order == "row":                                      # 条件3 整行递增
        for k in range(f.rows - 1):
            n += bad((k, f.cols - 1), (k + 1, 0))
    else:                                                     # 条件4 整列递增
        for m in range(f.cols - 1):
            n += bad((f.rows - 1, m), (0, m + 1))
    return n
