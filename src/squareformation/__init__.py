"""squareformation —— 方阵变换与错峰调度引擎。

核心能力：
* 按男女分区 + 身高容差把名册排进任意方阵/队形；
* 规划每人的移动路线（尽量少段、尽量短）；
* 计算错峰出发时刻，让全队同时开动且互不碰撞。
"""

from .models import (Cell, Formation, Layout, LogicalCell, Metrics, Segment,
                     Solution, Student)

__version__ = "0.3.12"
__all__ = ["Cell", "Formation", "Layout", "LogicalCell", "Metrics",
           "Segment", "Solution", "Student"]
