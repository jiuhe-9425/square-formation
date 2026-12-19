"""回归测试：用真实活动的数据验证引擎行为。

数据：2026-10-21 的 80 人方阵活动（10 排 8 列 -> 20 排 4 列）。
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from squareformation.io.roster import parse_docx
from squareformation.scenarios import two_formation_scenario
from squareformation.pipeline import solve_scenario

# 真实名册不在仓库里（里面是真实姓名，不适合公开）。
# 想跑这个回归，把 SF_ROSTER 指向一份 .docx 名册即可；
# 没有名册时整个测试跳过 —— 绝不能让 CI 因为找不到外部文件而变红。
ROSTER = os.environ.get(
    "SF_ROSTER",
    "/workspace/attachments/925cd0351150f3f0/填写记录_男女身高统计名册.docx")


def roster_path():
    if ROSTER and os.path.exists(ROSTER):
        return ROSTER
    return None


def build_roster(path):
    students = parse_docx(path)
    # 名册 78 人（女 34 / 男 44），队列需要 80 人 -> 按男生众数补 2 人
    have = len(students)
    need = 80 - have
    if need > 0:
        boys = [s for s in students if s.gender == "男"]
        from squareformation.io.roster import fill_missing_males
        for name, h in fill_missing_males([(s.name, s.height) for s in boys], need):
            students.append(type(students[0])(name=name, height=h, gender="男"))
    return students


def test_real_reshape():
    path = roster_path()
    if not path:
        pytest.skip("没有真实名册文件：设 SF_ROSTER 环境变量指向 .docx 名册后重跑")
    students = build_roster(path)
    assert len(students) == 80, f"人数应为 80, 实际 {len(students)}"
    sc = two_formation_scenario(students, 10, 8, 20, 4, seed=0)
    sol = solve_scenario(sc)
    m = sol.metrics
    print(f"    原地不动 {m.stay} / 需要移动 {m.move} / 总位移 {m.distance} 格")
    print(f"    最大段数 {m.max_segments} / 错峰总用时 {m.makespan} 秒 "
          f"(逐个走 {m.serial_seconds} 秒)")
    print(f"    条件核验: {m.conditions}")
    assert m.violations == 0, "条件核验未通过"
    assert m.total == 80
    assert m.stay + m.move == 80
    assert m.max_segments <= 3, "路线超过 3 段"
    assert m.makespan <= m.serial_seconds
    return sol


if __name__ == "__main__":
    sol = test_real_reshape()
    print("✅ 真实数据回归通过")
