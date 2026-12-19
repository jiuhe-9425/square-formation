"""场景预设：把常见的变阵任务封装成现成的 Scenario。

目前内置
--------
* **双队形互换**：两个队形摆在同一块场地上（例如 10 排 8 列 -> 20 排 4 列），
  两个队形一起优化，尽量让多的人原地不动。
"""

from __future__ import annotations

from typing import List, Optional, Tuple

from ..i18n import domain
from ..models import Formation, Student
from ..pipeline import Scenario


def two_formation_scenario(roster: List[Student],
                            src_rows: int, src_cols: int,
                            dst_rows: int, dst_cols: int,
                            src_step: Tuple[int, int] = (1, 2),
                            dst_step: Tuple[int, int] = (2, 1),
                            name: Optional[str] = None,
                            tol: int = 2,
                            seed: int = 0,
                            optimize_source: bool = True,
                            with_schedule: bool = True,
                            lang: str = "zh") -> Scenario:
    """
    两个队形摆在同一块场地上，从源队形变到目标队形。

    src_step / dst_step 是 (列间距, 排间距)：间距大于 1 时队形之间会留出空行空道，
    这正是两个队形能共处一块场地的原因。
    """
    src = Formation(name=domain("formation_1", lang), rows=src_rows, cols=src_cols,
                    step_x=src_step[0], step_y=src_step[1],
                    order="row", gender_split="row", girls_first=True)
    dst = Formation(name=domain("formation_2", lang), rows=dst_rows, cols=dst_cols,
                    step_x=dst_step[0], step_y=dst_step[1],
                    order="row", gender_split="row", girls_first=True)
    return Scenario(name=name or domain("scenario_two", lang), roster=list(roster),
                    target=dst, source=src, optimize_source=optimize_source,
                    tol=tol, seed=seed, with_schedule=with_schedule, lang=lang)


def single_formation_scenario(roster: List[Student],
                              rows: int, cols: int,
                              name: Optional[str] = None,
                              gender_split: str = "none",
                              girls_first: bool = True,
                              split: Optional[int] = None,
                              tol: int = 2,
                              seed: int = 0,
                              with_schedule: bool = True,
                            lang: str = "zh") -> Scenario:
    """只排一个方阵（没有现状约束时的通用场景）。"""
    f = Formation(name=name or domain("scenario_single", lang), rows=rows, cols=cols, order="row",
                  gender_split=gender_split, girls_first=girls_first, split=split)
    return Scenario(name=name or domain("scenario_single", lang), roster=list(roster),
                    target=f, tol=tol, seed=seed, with_schedule=with_schedule, lang=lang)
