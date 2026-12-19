"""路径规划：在物理场地上给每个人安排一条尽量短、尽量直的走法。

规则
----
* 优先 2 段的 L 型路径（先横后竖 / 先竖后横）；
* 被挡了就用 3 段绕行（借一条空行或空列）；
* 谁先走由**依赖关系**决定：目标格被别人占着，那个人得先让开。
  存在互相换位的环时，按距离从大到小硬排，环内允许同时换位。

这里的坐标全部是**物理格** (x, y)。
"""

from __future__ import annotations

from collections import deque
from typing import Dict, List, Optional, Sequence, Tuple

from .models import Cell, DOWN, LEFT, RIGHT, Student, UP


def _seg_h(a: int, b: int) -> Tuple[str, int]:
    return (RIGHT if b > a else LEFT, abs(b - a))


def _seg_v(a: int, b: int) -> Tuple[str, int]:
    return (DOWN if b > a else UP, abs(b - a))


def find_path(start: Cell, goal: Cell, occupied: Dict[Cell, Student],
              owner: Student, width: int, height: int) -> List[Cell]:
    """
    找一条 <= 3 段的直线路径：优先 2 段 L 型，被挡就 3 段绕行。

    occupied 里是「还站在原地」的人；绕行时不能穿过他们（但可以走到自己的目标格）。
    """
    x1, y1 = start
    x2, y2 = goal
    if start == goal:
        return [start]

    def blocked(cell: Cell) -> bool:
        o = occupied.get(cell)
        return o is not None and o is not owner and cell != goal

    def clear_h(y: int, a: int, b: int) -> bool:
        return not any(blocked((x, y)) for x in range(min(a, b) + 1, max(a, b) + 1))

    def clear_v(x: int, a: int, b: int) -> bool:
        return not any(blocked((x, y)) for y in range(min(a, b) + 1, max(a, b) + 1))

    def build(segs: Sequence[Tuple[str, int]]) -> List[Cell]:
        cells = [start]
        x, y = start
        for d, n in segs:
            for _ in range(n):
                if d == RIGHT:
                    x += 1
                elif d == LEFT:
                    x -= 1
                elif d == DOWN:
                    y += 1
                else:
                    y -= 1
                cells.append((x, y))
        return cells

    # 2 段: 先横后竖
    if clear_h(y1, x1, x2) and clear_v(x2, y1, y2):
        return build([_seg_h(x1, x2), _seg_v(y1, y2)])
    # 2 段: 先竖后横
    if clear_v(x1, y1, y2) and clear_h(y2, x1, x2):
        return build([_seg_v(y1, y2), _seg_h(x1, x2)])
    # 3 段绕行: 横 -> 竖 -> 横（借一条空列）
    cands = []
    for cc in {x1 - 1, x1 + 1, x2 - 1, x2 + 1}:
        if not (0 <= cc < width):
            continue
        if clear_h(y1, x1, cc) and clear_v(cc, y1, y2) and clear_h(y2, cc, x2):
            cands.append((abs(cc - x1) + abs(x2 - cc), cc))
    if cands:
        _, cc = min(cands)
        return build([_seg_h(x1, cc), _seg_v(y1, y2), _seg_h(cc, x2)])
    # 3 段绕行: 竖 -> 横 -> 竖（借一条空行）
    cands = []
    for yy in {y1 - 1, y1 + 1, y2 - 1, y2 + 1}:
        if not (0 <= yy < height):
            continue
        if clear_v(x1, y1, yy) and clear_h(yy, x1, x2) and clear_v(x2, yy, y2):
            cands.append((abs(yy - y1) + abs(y2 - yy), yy))
    if cands:
        _, yy = min(cands)
        return build([_seg_v(y1, yy), _seg_h(x1, x2), _seg_v(yy, y2)])
    # 兜底: 2 段（可能仍有冲突，会在报告里体现）
    return build([_seg_h(x1, x2), _seg_v(y1, y2)])


def topological_order(movers: List[Student], deps) -> Optional[List[Student]]:
    """按依赖拓扑排序；存在环时返回 None。"""
    mset = {id(s) for s in movers}
    indeg = {id(s): 0 for s in movers}
    adj: Dict[int, List[Student]] = {id(s): [] for s in movers}
    for s in movers:
        for d in deps(s):
            if id(d) in mset:
                adj[id(d)].append(s)
                indeg[id(s)] += 1
    q = deque(s for s in movers if indeg[id(s)] == 0)
    out: List[Student] = []
    while q:
        s = q.popleft()
        out.append(s)
        for t in adj[id(s)]:
            indeg[id(t)] -= 1
            if indeg[id(t)] == 0:
                q.append(t)
    return out if len(out) == len(movers) else None


def plan_routes(students: List[Student], width: int, height: int) -> None:
    """
    给每个要移动的同学安排一条 <= 3 段的直线轨迹，并写回 st.cells。

    原地不动的人会被原地跳过：其他人会绕开他们所在的格子。
    """
    occupied: Dict[Cell, Student] = {}
    for s in students:
        if s.start is not None:
            occupied[s.start] = s

    movers = [s for s in students if s.is_mover]
    mover_ids = {id(s) for s in movers}

    def deps(s: Student) -> List[Student]:
        tgt = s.goal
        o = occupied.get(tgt) if tgt is not None else None
        if o is not None and o is not s and id(o) in mover_ids:
            return [o]
        return []

    order = topological_order(movers, deps)
    if order is None:
        # 互相换位成环：按距离从大到小硬排，环内允许同时换位
        order = sorted(movers, key=lambda s: (-s.distance, s.goal or (0, 0), s.name))

    for s in order:
        cells = find_path(s.start, s.goal, occupied, s, width, height)
        s.set_path(cells)
        occupied.pop(s.start, None)
        occupied[s.goal] = s
    for s in students:
        if not s.is_mover:
            s.set_path([s.start] if s.start is not None else [])
