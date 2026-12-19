"""回归测试：条件核验只显示「这个队形真的要求」的条件（0.3.7 真机问题 4）。

背景：
    行优先队形（order="row"）只要求 cond1/cond2/cond3，
    cond4（整列递增）对它根本不适用。
    以前 API 把四条全返回、前端全渲染，界面上永远挂一个红叉，
    而同一份结果的 violations 明明是 0 —— 每个用户每次都会看到它。

运行：
    python -m pytest tests -q
    python tests/test_conditions_display.py
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from squareformation.assign import required_keys
from squareformation.models import Student
from squareformation.pipeline import solve_scenario
from squareformation.scenarios import single_formation_scenario
from squareformation.web.server import solve_payload


def _students(n, girls=0):
    out = []
    for i in range(n):
        g = "女" if i < girls else "男"
        out.append(Student(name="S%d" % i, height=160 + (i % 8), gender=g))
    return out


def test_required_keys_depends_on_order():
    """行优先要 cond1/2/3，列优先要 cond1/2/4。"""
    assert required_keys("row") == ["cond1", "cond2", "cond3"]
    assert required_keys("col") == ["cond1", "cond2", "cond4"]


def test_metrics_carry_required_conditions():
    sts = _students(16, girls=6)
    sc = single_formation_scenario(sts, 4, 4, gender_split="row", seed=1)
    sol = solve_scenario(sc)
    m = sol.metrics
    assert m.required_conditions == ["cond1", "cond2", "cond3"]
    # 四条条件其实都算出来了，但只有三条是要展示的
    assert set(m.conditions) == {"cond1", "cond2", "cond3", "cond4"}
    # 不适用的那条对这个队形没有意义，不该算成违规
    assert m.violations == 0


def test_api_returns_required_conditions():
    sts = _students(32, girls=12)
    payload = {
        "roster": [{"name": s.name, "height": s.height, "gender": s.gender} for s in sts],
        "mode": "two", "src_rows": 8, "src_cols": 4,
        "dst_rows": 16, "dst_cols": 2, "lang": "zh",
    }
    out = solve_payload(payload)
    assert out["required_conditions"] == ["cond1", "cond2", "cond3"]
    shown = [k for k in out["conditions"] if k in out["required_conditions"]]
    assert shown == ["cond1", "cond2", "cond3"]
    assert "cond4" not in shown
    assert out["metrics"]["violations"] == 0


def test_front_end_filters_by_required():
    """app.js 必须按 required_conditions 过滤，否则红叉又回来了。"""
    root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
    path = os.path.join(root, "src", "squareformation", "web", "static", "app.js")
    with open(path, encoding="utf-8") as fh:
        js = fh.read()
    assert "required_conditions" in js
    assert "required.indexOf(key) < 0" in js


def _run_all():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for fn in fns:
        try:
            fn()
            print("  [OK] %s" % fn.__name__)
        except Exception as exc:                       # noqa: BLE001
            failed += 1
            print("  [FAIL] %s: %s: %s" % (fn.__name__, type(exc).__name__, exc))
    print("%d/%d 通过" % (len(fns) - failed, len(fns)))
    return failed


if __name__ == "__main__":
    raise SystemExit(1 if _run_all() else 0)