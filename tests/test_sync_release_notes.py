# -*- coding: utf-8 -*-
"""发布说明必须和 CHANGELOG 一致（0.3.13）。

发布页上那份说明，是发布时从 CHANGELOG 抄过去的。发布之后再回头改 CHANGELOG
（补一句实测数字、改个笔误），页面上那份就旧了 —— 读者看到的是两个互相矛盾
的版本。`scripts/tools/sync-release-notes.py` 负责把页面拉回 CHANGELOG。

这里不发真实请求：把 api() 换成假的，只验两件事 ——
  1. 要写进页面的正文，就是 CHANGELOG 里对应版本的那一节；
  2. 已经一致的时候，不去动它。

运行：
    python -m pytest tests -q
    python tests/test_sync_release_notes.py
"""

import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _sync_mod():
    return _load(os.path.join(ROOT, "scripts", "tools", "sync-release-notes.py"),
                 "sync_release_notes")


def _fake(mod, body):
    """把 api() 换成假的，记下所有调用。返回 (uploader, calls)。"""
    up = mod._load_uploader()
    calls = []

    def fake_api(path, method="GET", payload=None):
        calls.append((path, method, payload))
        if method == "GET":
            if path == "/user":
                return {"login": "jiuhe-9425"}
            return {"id": 123, "body": body}
        return {"id": 123}

    up.api = fake_api
    mod._load_uploader = lambda: up
    return up, calls


def test_release_body_becomes_the_changelog_section():
    mod = _sync_mod()
    up = mod._load_uploader()
    section = up.changelog_section("v0.3.13")
    assert section.strip(), "CHANGELOG 里应该有 0.3.13 那一节"

    _, calls = _fake(mod, "旧说明")
    assert mod.main(["--repo", "square-formation", "--tag", "v0.3.13"]) == 0

    patches = [c for c in calls if c[1] == "PATCH"]
    assert len(patches) == 1, calls
    assert patches[0][2]["body"].strip() == section.strip()


def test_a_release_that_is_already_in_sync_is_left_alone():
    mod = _sync_mod()
    up = mod._load_uploader()
    section = up.changelog_section("v0.3.13")

    _, calls = _fake(mod, section)
    assert mod.main(["--repo", "square-formation", "--tag", "v0.3.13"]) == 0
    assert not [c for c in calls if c[1] == "PATCH"], calls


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
