"""回归测试：命令行在非 UTF-8 的输出流上也不能崩（0.3.12 真机问题）。

背景：
    Windows 上 stdout 被重定向到管道或文件时，Python 用的不是 UTF-8，
    而是系统 ANSI 代码页：中文机器 cp936，**英文机器 cp1252**。
    内置示例的姓名是中文（学员01 这种），print 一下就抛 UnicodeEncodeError，
    整条命令挂掉，退出码 1 —— GitHub 的 Windows runner 就是 cp1252，
    CI 的 "Python 3.13 / windows-latest" 作业就是这么挂的。

运行：
    python -m pytest tests -q
    python tests/test_cli_stdio.py
"""

import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src")


def _run_demo(env_extra):
    env = dict(os.environ)
    env["PYTHONPATH"] = SRC
    env.pop("PYTHONIOENCODING", None)
    env.update(env_extra)
    tmp = tempfile.mkdtemp(prefix="sf-stdio-")
    proc = subprocess.run(
        [sys.executable, "-m", "squareformation", "demo", "--src", "6x8", "--lang", "en"],
        env=env, cwd=tmp,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return proc


def test_demo_survives_a_cp1252_output_stream():
    """最贴近 CI 的那个失败：输出流被指定成 cp1252（英文版 Windows）。"""
    proc = _run_demo({"PYTHONIOENCODING": "cp1252"})
    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")


def test_demo_output_is_utf8_by_default():
    """没指定编码时，重定向出去的输出必须是 UTF-8（中文不能变成问号）。"""
    proc = _run_demo({})
    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")
    text = proc.stdout.decode("utf-8", "replace")
    assert "学员" in text


def test_force_utf8_converts_a_cp1252_stream():
    """单测：换一个 cp1252 的流，写中文不再抛异常。"""
    from squareformation.cli import _force_utf8
    saved = os.environ.pop("PYTHONIOENCODING", None)
    try:
        with tempfile.TemporaryFile("w+", encoding="cp1252") as fh:
            assert _force_utf8(fh) is True
            fh.write("学员01\n")
            fh.flush()
            fh.seek(0)
            assert fh.read() == "学员01\n"
    finally:
        if saved is not None:
            os.environ["PYTHONIOENCODING"] = saved


def test_force_utf8_leaves_a_utf8_stream_alone():
    """已经是 UTF-8 的流不要乱动。"""
    from squareformation.cli import _force_utf8
    saved = os.environ.pop("PYTHONIOENCODING", None)
    try:
        with tempfile.TemporaryFile("w+", encoding="utf-8") as fh:
            assert _force_utf8(fh) is False
            fh.write("学员01\n")
            fh.flush()
            fh.seek(0)
            assert fh.read() == "学员01\n"
    finally:
        if saved is not None:
            os.environ["PYTHONIOENCODING"] = saved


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
