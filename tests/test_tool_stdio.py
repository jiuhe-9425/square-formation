# -*- coding: utf-8 -*-
"""回归测试：独立工具脚本在非 UTF-8 的输出流上也不能崩（0.3.13 真机问题）。

背景：
    0.3.12 修了命令行（squareformation.cli），但 scripts/tools/ 下那几个
    独立脚本还在裸 print 中文。Windows 上 stdout 被重定向到管道或文件时，
    Python 用的不是 UTF-8，而是系统 ANSI 代码页：中文机器 cp936，
    **英文机器 cp1252**。print 一句中文就抛 UnicodeEncodeError，退出码 1。

    CI 的 "Python 3.13 / windows-latest" 作业就是这么挂的：名册同步检查
    打印「示例名册 CSV 与代码一致。」时崩在 cp1252 上；再往后一步的
    打包自检也 print 中文，是同一个雷（那次被前一步失败挡掉了，没跑到）。

    这里用 PYTHONIOENCODING=cp1252 起子进程，把那个失败现场原样复现：
    脚本必须**正常退出**，而不是死在 UnicodeEncodeError 上。

运行：
    python -m pytest tests -q
    python tests/test_tool_stdio.py
"""

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts", "tools")


def _run(script, args=(), env_extra=None):
    env = dict(os.environ)
    env.pop("PYTHONIOENCODING", None)
    env.pop("PYTHONUTF8", None)
    if env_extra:
        env.update(env_extra)
    return subprocess.run(
        [sys.executable, os.path.join(SCRIPTS, script)] + list(args),
        cwd=ROOT, env=env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def _assert_no_crash(proc):
    err = proc.stderr.decode("utf-8", "replace")
    assert "UnicodeEncodeError" not in err, err
    return err


def test_gen_demo_roster_check_survives_cp1252():
    """名册同步检查 —— CI 里就是它挂在 print 那句中文上。"""
    proc = _run("gen-demo-roster.py", ["--check"], {"PYTHONIOENCODING": "cp1252"})
    _assert_no_crash(proc)
    assert proc.returncode == 0, proc.stdout.decode("utf-8", "replace")


def test_gen_demo_roster_output_is_utf8_by_default():
    """没指定编码时，重定向出去的输出必须是 UTF-8（中文不能变成问号）。"""
    proc = _run("gen-demo-roster.py", ["--check"])
    _assert_no_crash(proc)
    assert proc.returncode == 0, proc.stdout.decode("utf-8", "replace")
    assert "示例名册" in proc.stdout.decode("utf-8", "replace")


def test_make_zip_survives_cp1252():
    """打包自检 —— CI 的 "Packaging self-check" 就是它，Windows 上同样会挂。"""
    proc = _run("make-zip.py", (), {"PYTHONIOENCODING": "cp1252"})
    _assert_no_crash(proc)
    assert proc.returncode == 0, proc.stdout.decode("utf-8", "replace")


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
