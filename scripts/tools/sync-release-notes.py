# -*- coding: utf-8 -*-
"""把 GitHub Release 的说明同步成 CHANGELOG.md 里对应版本的那一节。

发布说明的事实源是 CHANGELOG.md —— 页面上那份是发布时从 CHANGELOG 抄过去的。
发布之后再回头改 CHANGELOG（补一句实测数字、改个笔误）时，页面上那份就跟着旧了，
读者看到的是两个互相矛盾的版本。这个脚本把页面拉回 CHANGELOG 的内容。

用法：
    python scripts/tools/sync-release-notes.py --repo square-formation --tag v0.3.13

注意：
    * 需要 GITHUB_TOKEN 环境变量（repo 权限）；
    * 页面上手改过的说明会被 CHANGELOG 覆盖 —— 这是有意的，
      仓库里的 CHANGELOG 才是唯一事实源。
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import sys
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOLS = os.path.join(ROOT, "scripts", "tools")

sys.path.insert(0, os.path.join(ROOT, "src"))
from squareformation.stdio import configure_stdio  # noqa: E402


def _load_uploader():
    """复用 upload-to-github.py 里的 api() / changelog_section()。

    那个文件名带 '-', 不能直接 import, 只能用 importlib 按路径加载。
    """
    path = os.path.join(TOOLS, "upload-to-github.py")
    spec = importlib.util.spec_from_file_location("upload_to_github", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main(argv=None):
    configure_stdio()

    p = argparse.ArgumentParser(description="把 Release 说明同步成 CHANGELOG 的内容")
    p.add_argument("--repo", default="square-formation", help="仓库名")
    p.add_argument("--owner", default="", help="仓库归属（默认取 token 对应的账号）")
    p.add_argument("--tag", required=True, help="标签，例如 v0.3.13")
    args = p.parse_args(argv)

    up = _load_uploader()
    body = up.changelog_section(args.tag)
    if not body.strip():
        print("CHANGELOG 里找不到 %s 那一节，没法同步。" % args.tag)
        return 1

    me = up.api("/user")
    owner = args.owner or me.get("login", "")
    rel = up.api("/repos/%s/%s/releases/tags/%s"
                 % (owner, args.repo, urllib.parse.quote(args.tag, safe="")))
    if not rel.get("id"):
        print("找不到 Release %s，先发一个再说。" % args.tag)
        return 1

    old = rel.get("body") or ""
    if old.strip() == body.strip():
        print("Release %s 的说明已经和 CHANGELOG 一致，不用改。" % args.tag)
        return 0

    up.api("/repos/%s/%s/releases/%s" % (owner, args.repo, rel.get("id")),
           "PATCH", {"body": body})
    print("Release %s 的说明已按 CHANGELOG 更新。" % args.tag)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
