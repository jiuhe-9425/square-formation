"""几何工具：物理场地上的路径生成、绕行规划、路线文本化。

这里的所有函数都只认**物理格** (x, y)，与队形无关，
所以同一套逻辑既能服务「一个方阵内部换位」，也能服务「两块场地上的两个队形互换」。
"""

from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Set, Tuple

from .models import Cell, Segment, DOWN, LEFT, RIGHT, UP, path_dirs


def manhattan(a: Cell, b: Cell) -> int:
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def l_path(a: Cell, b: Cell, order: str = "hv") -> List[Cell]:
    """两点之间的 L 形路径。order='hv' 先横后竖，'vh' 先竖后横。"""
    if a == b:
        return [a]
    ax, ay = a
    bx, by = b
    cells: List[Cell] = []
    if order == "hv":
        sx = 1 if bx > ax else -1
        for x in range(ax, bx + sx, sx):
            cells.append((x, ay))
        sy = 1 if by > ay else -1
        for y in range(ay + sy, by + sy, sy):
            cells.append((bx, y))
    else:
        sy = 1 if by > ay else -1
        for y in range(ay, by + sy, sy):
            cells.append((ax, y))
        sx = 1 if bx > ax else -1
        for x in range(ax + sx, bx + sx, sx):
            cells.append((x, by))
    return cells


def plan_path(start: Cell, goal: Cell, blocked: Set[Cell],
              width: int, height: int) -> List[Cell]:
    """
    在网格上规划一条绕开 blocked 的路径：步数最少，步数相同时转弯最少。

    找不到路时返回空列表。
    """
    if start == goal:
        return [start]
    dirs = [(RIGHT, 1, 0), (LEFT, -1, 0), (DOWN, 0, 1), (UP, 0, -1)]
    best: Dict[Tuple[int, int, str], Tuple[float, float]] = {}
    prev: Dict[Tuple[int, int, str], Tuple[int, int, str]] = {}
    start_state = (start[0], start[1], "")
    best[start_state] = (0.0, 0.0)
    queue = [(0.0, 0.0, start_state)]
    goal_state = None
    while queue:
        queue.sort(key=lambda t: (t[0], t[1]))
        steps, turns, st = queue.pop(0)
        if best.get(st, (1e18,))[0] < steps - 1e-9:
            continue
        x, y, d = st
        if (x, y) == goal:
            goal_state = st
            break
        for name, dx, dy in dirs:
            nx, ny = x + dx, y + dy
            if not (0 <= nx < width and 0 <= ny < height):
                continue
            if (nx, ny) != goal and (nx, ny) in blocked:
                continue
            if (nx, ny) == start and (x, y) != start:
                continue                      # 不走回头路
            ns = (nx, ny, name)
            nsteps = steps + 1
            nturns = turns + (1 if d and d != name else 0)
            if ns not in best or (nsteps, nturns) < best[ns]:
                best[ns] = (nsteps, nturns)
                prev[ns] = st
                queue.append((nsteps, nturns, ns))
    if goal_state is None:
        return []
    path: List[Cell] = []
    st = goal_state
    while True:
        path.append((st[0], st[1]))
        if st == start_state:
            break
        st = prev[st]
    path.reverse()
    return path


def apply_sidesteps(base: List[Cell], sidesteps: List[Tuple[int, Cell]]) -> List[Cell]:
    """
    在基础路径上叠加「侧身让行」：把第 idx 格到第 idx+1 格这一步绕成
    a -> a+d -> b+d -> b（多走 2 格，横向让开 1 格）。

    注意：这是「绕一下再回来」，并不把那一格从路径上移除；
    真正绕开某个人要用 plan_path。
    """
    cells = list(base)
    for idx, d in sorted(sidesteps, key=lambda t: -t[0]):
        if idx + 1 >= len(cells):
            continue
        a, b = cells[idx], cells[idx + 1]
        cells = (cells[:idx + 1]
                 + [(a[0] + d[0], a[1] + d[1]), (b[0] + d[0], b[1] + d[1])]
                 + cells[idx + 1:])
    return cells


def segments_of(cells: Sequence[Cell]) -> List[Segment]:
    """把路径压成「方向 + 格数」的连续段：左3格 -> 下1格。"""
    segs: List[Segment] = []
    for k in range(1, len(cells)):
        a, b = cells[k - 1], cells[k]
        if b[0] > a[0]:
            d = RIGHT
        elif b[0] < a[0]:
            d = LEFT
        elif b[1] > a[1]:
            d = DOWN
        else:
            d = UP
        if segs and segs[-1][0] == d:
            segs[-1] = (d, segs[-1][1] + 1)
        else:
            segs.append((d, 1))
    return segs


def route_text(cells: Sequence[Cell]) -> str:
    """路径 -> 「下1格 -> 左5格」；原地不动返回空串。"""
    segs = segments_of(cells)
    return " / ".join(f"{d}{n}格" for d, n in segs)


def path_cells_from_segments(start: Cell, segs: Sequence[Segment]) -> List[Cell]:
    """「方向+格数」还原成逐格路径。"""
    x, y = start
    cells = [start]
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
