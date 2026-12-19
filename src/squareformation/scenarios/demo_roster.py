"""演示名册：完全是**虚构**的人，不对应任何真实个人。

为什么放在包里面：Web 前端的「载入示例名册」按钮和 examples/roster_demo.csv
以前各存一份，改了一边另一边没改（两份的顺序还不一样），迟早漂移。
现在这里是唯一事实源：

* src/squareformation/web/server.py  直接 import
* examples/roster_demo.csv            由 scripts/tools/gen-demo-roster.py 生成
* tests/test_demo_roster.py           断言两边一致、且姓名必须是虚构的

姓名统一叫「学员NN」：一眼就知道是演示数据，不会被误当成真人，
也不会在公开仓库里暴露任何真实个人信息。
"""

from __future__ import annotations

from typing import Dict, List

DEMO_ROSTER: List[Dict[str, object]] = [
    {"name": "学员01", "height": 158, "gender": "女"},
    {"name": "学员02", "height": 160, "gender": "女"},
    {"name": "学员03", "height": 170, "gender": "男"},
    {"name": "学员04", "height": 180, "gender": "男"},
    {"name": "学员05", "height": 180, "gender": "男"},
    {"name": "学员06", "height": 167, "gender": "男"},
    {"name": "学员07", "height": 175, "gender": "男"},
    {"name": "学员08", "height": 165, "gender": "女"},
    {"name": "学员09", "height": 175, "gender": "男"},
    {"name": "学员10", "height": 180, "gender": "男"},
    {"name": "学员11", "height": 170, "gender": "男"},
    {"name": "学员12", "height": 175, "gender": "男"},
    {"name": "学员13", "height": 161, "gender": "女"},
    {"name": "学员14", "height": 170, "gender": "男"},
    {"name": "学员15", "height": 166, "gender": "女"},
    {"name": "学员16", "height": 162, "gender": "女"},
    {"name": "学员17", "height": 170, "gender": "男"},
    {"name": "学员18", "height": 178, "gender": "男"},
    {"name": "学员19", "height": 168, "gender": "男"},
    {"name": "学员20", "height": 178, "gender": "男"},
    {"name": "学员21", "height": 163, "gender": "女"},
    {"name": "学员22", "height": 159, "gender": "女"},
    {"name": "学员23", "height": 174, "gender": "男"},
    {"name": "学员24", "height": 163, "gender": "女"},
    {"name": "学员25", "height": 164, "gender": "女"},
    {"name": "学员26", "height": 165, "gender": "女"},
    {"name": "学员27", "height": 169, "gender": "男"},
    {"name": "学员28", "height": 174, "gender": "男"},
    {"name": "学员29", "height": 170, "gender": "男"},
    {"name": "学员30", "height": 180, "gender": "男"},
    {"name": "学员31", "height": 180, "gender": "男"},
    {"name": "学员32", "height": 156, "gender": "女"},
]


def demo_students():
    """转成 Student 列表（供脚本、测试使用）。"""
    from ..models import Student

    return [Student(name=str(r["name"]), height=int(r["height"]),
                  gender=str(r["gender"])) for r in DEMO_ROSTER]
