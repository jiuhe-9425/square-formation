"""数据模型：整个引擎只依赖这里的类型定义。

坐标系约定
----------
* **物理格** ``Cell = (x, y)``：场地上的真实格子，x 向右增大、y 向下增大。
  所有移动、碰撞、时刻调度都在物理格上进行。
* **逻辑格** ``LogicalCell = (r, c)``：某个队形内部的「第 r 排第 c 列」。
  身高排序、男女分区这类约束在逻辑格上表达。

一个队形 ``Formation`` 负责把逻辑格映射到物理格（通过排间距 / 列间距），
这样「10 排 8 列」和「20 排 4 列」两个队形可以摆在同一块场地上。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

Cell = Tuple[int, int]           # 物理格 (x, y)
LogicalCell = Tuple[int, int]    # 队形内 (排 r, 列 c)
Segment = Tuple[str, int]        # (方向, 格数)，方向 ∈ 右/左/下/上

RIGHT, LEFT, DOWN, UP = "右", "左", "下", "上"

MALE_KEYS = {"男", "男生", "m", "male", "boy", "boys", "1"}
FEMALE_KEYS = {"女", "女生", "f", "female", "girl", "girls", "0"}


def path_dirs(cells: List[Cell]) -> List[str]:
    """路径每一格的"进入方向"；cells[0] 的方向为空串。"""
    dirs: List[str] = []
    for i in range(len(cells)):
        if i == 0:
            dirs.append("")
            continue
        ax, ay = cells[i - 1]
        bx, by = cells[i]
        if bx > ax:
            dirs.append(RIGHT)
        elif bx < ax:
            dirs.append(LEFT)
        elif by > ay:
            dirs.append(DOWN)
        else:
            dirs.append(UP)
    return dirs


@dataclass
class Student:
    """一名同学。``cells`` 是他在物理场上的实际行走路径（含首尾）。"""

    name: str
    height: int
    gender: str = ""                       # "男" / "女" / ""
    start: Optional[Cell] = None           # 起点（物理格）
    goal: Optional[Cell] = None            # 终点（物理格）
    cells: List[Cell] = field(default_factory=list)
    dirs: List[str] = field(default_factory=list)
    depart: Optional[float] = None         # 出发时刻（秒）
    arrive: Optional[float] = None         # 到达时刻（秒）
    segments: List[Segment] = field(default_factory=list)   # 路线分段（人话版）

    def set_path(self, cells: List[Cell]) -> None:
        self.cells = list(cells)
        self.dirs = path_dirs(self.cells)

    @property
    def steps(self) -> int:
        return max(0, len(self.cells) - 1)

    @property
    def is_mover(self) -> bool:
        return self.start is not None and self.goal is not None and self.start != self.goal

    @property
    def distance(self) -> int:
        """起终点之间的曼哈顿距离。"""
        if self.start is None or self.goal is None:
            return 0
        return abs(self.start[0] - self.goal[0]) + abs(self.start[1] - self.goal[1])


@dataclass
class Formation:
    """
    一个队形（方阵）。

    逻辑格 (r, c) → 物理格 ``(origin_x + c*step_x, origin_y + r*step_y)``。
    排间距 ``step_y`` / 列间距 ``step_x`` 大于 1 时，队形之间会留出空行空道，
    这正是「10 排 8 列」和「20 排 4 列」能共处一块场地的原因。
    """

    name: str = "队形"
    rows: int = 0
    cols: int = 0
    origin_x: int = 0
    origin_y: int = 0
    step_x: int = 1
    step_y: int = 1
    order: str = "row"            # 填充顺序：row 行优先 / col 列优先（转体队形）
    gender_split: str = "none"    # none / col（男左女右）/ row（男前女后）
    split: Optional[int] = None   # 手动指定分界（男区占前几个单位）
    girls_first: bool = True      # 分区时女生是否排在前面（reshape 场景：女生在前）

    # ---- 几何 ---------------------------------------------------------- #
    def logical_cells(self) -> List[LogicalCell]:
        return [(r, c) for r in range(self.rows) for c in range(self.cols)]

    def to_phys(self, lc: LogicalCell) -> Cell:
        r, c = lc
        return (self.origin_x + c * self.step_x, self.origin_y + r * self.step_y)

    def phys_cells(self) -> List[Cell]:
        return [self.to_phys(lc) for lc in self.logical_cells()]

    def to_logical(self, p: Cell) -> Optional[LogicalCell]:
        dx, dy = p[0] - self.origin_x, p[1] - self.origin_y
        if dx % self.step_x or dy % self.step_y:
            return None
        c, r = dx // self.step_x, dy // self.step_y
        if 0 <= r < self.rows and 0 <= c < self.cols:
            return (r, c)
        return None

    def field_size(self) -> Tuple[int, int]:
        """这块队形需要多大的物理场地（宽, 高）。"""
        w = self.origin_x + (self.cols - 1) * self.step_x + 1 if self.cols else 0
        h = self.origin_y + (self.rows - 1) * self.step_y + 1 if self.rows else 0
        return (w, h)

    @property
    def size(self) -> int:
        return self.rows * self.cols

    def label(self, lc: LogicalCell) -> str:
        """逻辑格的队形内名称：「第 r 排第 c 列」。"""
        return f"第{lc[0]+1}排第{lc[1]+1}列"

    def order_key(self):
        """队形填充顺序的排序键：row 行优先 / col 列优先。"""
        return (lambda p: (p[0], p[1])) if self.order == "row" else (lambda p: (p[1], p[0]))


@dataclass
class Layout:
    """一个队形的一次具体安排：逻辑格 → 人。"""

    formation: Formation
    assign: Dict[LogicalCell, Student] = field(default_factory=dict)

    @property
    def phys_assign(self) -> Dict[Cell, Student]:
        return {self.formation.to_phys(lc): st for lc, st in self.assign.items()}

    def pos_of(self, st: Student) -> Optional[LogicalCell]:
        for lc, s in self.assign.items():
            if s is st:
                return lc
        return None

    def heights(self) -> Dict[LogicalCell, int]:
        return {lc: st.height for lc, st in self.assign.items()}

    def by_name(self) -> Dict[str, LogicalCell]:
        return {st.name: lc for lc, st in self.assign.items()}


@dataclass
class Metrics:
    """方案的关键指标。"""

    total: int = 0
    girls: int = 0
    boys: int = 0
    stay: int = 0            # 原地不动
    move: int = 0            # 需要移动
    distance: int = 0        # 总位移（格）
    max_segments: int = 0    # 单人最多段数
    detour: int = 0          # 需要绕行（>2 段）的人数
    serial_seconds: int = 0  # 逐个走需要的总秒数
    makespan: float = 0.0    # 错峰并行后的总用时（秒）
    violations: int = 0      # 未满足的条件数
    conditions: Dict[str, bool] = field(default_factory=dict)
    # 这个队形"真的要求"的条件键：行优先只要 cond1/2/3，列优先要 cond1/2/4。
    # 展示时只显示这些，不适用的条件不该摆出一个吓人的红叉。
    required_conditions: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)


@dataclass
class Solution:
    """一次求解的完整结果。"""

    scenario_name: str
    roster: List[Student]
    source: Optional[Layout]
    target: Layout
    metrics: Metrics
    schedules: Dict[str, float] = field(default_factory=dict)   # 姓名 → 出发时刻

    def standing(self, layout: Layout) -> List[List[str]]:
        """按排优先输出站位表（每排一串）。"""
        f = layout.formation
        grid = [["" for _ in range(f.cols)] for _ in range(f.rows)]
        for lc, st in layout.assign.items():
            grid[lc[0]][lc[1]] = st.name
        return grid