#!/usr/bin/env python3
"""把仓库发布到 GitHub —— 只用标准库，不需要装 Git，也不需要 Node。

用法（Windows PowerShell）：
    $env:GITHUB_TOKEN = "ghp_xxx"
    python scripts/tools/upload-to-github.py --repo square-formation --create-repo --public --verify

用法（macOS / Linux）：
    export GITHUB_TOKEN=ghp_xxx
    python3 scripts/tools/upload-to-github.py --repo square-formation --create-repo --public --verify

选项：
    --repo <name>      仓库名（必填）
    --owner <owner>    仓库归属（默认取 token 对应的账号）
    --desc <text>      仓库描述（配合 --create-repo）
    --public           建公开库（默认先建私有库）
    --create-repo      库不存在时自动创建
    --verify           上传后逐文件回读，用 git blob sha 比对字节
    --dry-run          只列出要上传的文件，不实际上传
    --branch <name>    分支名（默认 main）
    --message <text>   提交说明（默认「发布 v<版本号>」）

安全：token 只从环境变量读，不写文件、不打印。

设计说明：走 Git Data API（blob -> tree -> commit -> ref），一次请求一个文件，
不需要本地 git 仓库；重试退避 2/4/8/16/30 秒，只对 429 与 5xx 以及网络错误重试；
提交前先比对远端 HEAD 的 tree，内容没变就不新建提交（重跑不会把历史刷脏）。
"""

from __future__ import annotations

import argparse
import base64
import fnmatch
import hashlib
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
API = os.environ.get("GITHUB_API_BASE") or "https://api.github.com"
# Release 附件走另一个域名（真实环境是 uploads.github.com）
UPLOAD_API = os.environ.get("GITHUB_UPLOAD_BASE") or "https://uploads.github.com"

RETRY_DELAYS = [2, 4, 8, 16, 30]        # 秒
REQUEST_TIMEOUT = 45                     # 秒

EXTRA_SKIP_DIRS = {".git", "node_modules"}
EXTRA_SKIP_EXT = {".pyc", ".pyo"}


class ApiError(Exception):
    def __init__(self, message, status=0):
        super().__init__(message)
        self.status = status


def get_token() -> str:
    tok = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not tok:
        print("找不到 GITHUB_TOKEN 环境变量。", file=sys.stderr)
        print("  Windows PowerShell : $env:GITHUB_TOKEN = \"ghp_xxx\"", file=sys.stderr)
        print("  macOS / Linux      : export GITHUB_TOKEN=ghp_xxx", file=sys.stderr)
        print("  token 需要 repo 权限（classic token 勾 public_repo / repo 即可）。",
              file=sys.stderr)
        raise SystemExit(2)
    return tok


def api(path: str, method: str = "GET", body=None):
    """调一次 GitHub API，瞬时错误自动退避重试。"""
    token = get_token()
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
    url = API + path
    last = None
    for attempt in range(len(RETRY_DELAYS) + 1):
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Authorization", "Bearer " + token)
        req.add_header("Accept", "application/vnd.github+json")
        req.add_header("X-GitHub-Api-Version", "2022-11-28")
        req.add_header("User-Agent", "squareformation-uploader")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as resp:
                raw = resp.read()
            return json.loads(raw.decode("utf-8")) if raw else None
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            try:
                payload = json.loads(raw.decode("utf-8"))
            except Exception:
                payload = {}
            msg = "%s %s -> %s %s" % (method, path, exc.code, payload.get("message", ""))
            transient = exc.code == 429 or exc.code >= 500
            if not transient or attempt >= len(RETRY_DELAYS):
                raise ApiError(msg, exc.code) from None
            last = ApiError(msg, exc.code)
            wait = RETRY_DELAYS[attempt]
            print("  HTTP %s（第 %d 次）：%s，%d 秒后重试"
                  % (exc.code, attempt + 1, payload.get("message", ""), wait))
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            msg = "%s %s -> 网络错误: %s" % (method, path, exc)
            if attempt >= len(RETRY_DELAYS):
                raise ApiError(msg) from None
            last = ApiError(msg)
            wait = RETRY_DELAYS[attempt]
            print("  网络错误（第 %d 次）：%s，%d 秒后重试" % (attempt + 1, msg, wait))
        time.sleep(wait)
    raise last or ApiError("%s %s 失败" % (method, path))


def load_ignore(root):
    """读 .gitignore：返回 (目录规则, 文件名规则, 相对路径规则)。"""
    dirs, names, paths = [], [], []
    gi = os.path.join(root, ".gitignore")
    if not os.path.exists(gi):
        return dirs, names, paths
    with io.open(gi, encoding="utf-8") as fh:
        for raw in fh:
            line = raw.strip()
            if not line or line.startswith("#") or line.startswith("!"):
                continue
            is_dir = line.endswith("/")
            pat = line.rstrip("/")
            if not pat:
                continue
            if "/" in pat:
                paths.append(pat)
            else:
                names.append(pat)
                if is_dir or any(c in pat for c in "*?["):
                    dirs.append(pat)
    return dirs, names, paths


def any_match(value, patterns):
    return any(fnmatch.fnmatch(value, p) for p in patterns)


def blob_sha(data: bytes) -> str:
    h = hashlib.sha1()
    h.update(b"blob " + str(len(data)).encode("ascii") + b"\x00")
    h.update(data)
    return h.hexdigest()


def collect():
    """按 .gitignore 收集要上传的文件。"""
    ignore = load_ignore(ROOT)
    out = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames
                       if d not in EXTRA_SKIP_DIRS and not any_match(d, ignore[0])]
        for name in sorted(filenames):
            ext = os.path.splitext(name)[1].lower()
            if ext in EXTRA_SKIP_EXT:
                continue
            if any_match(name, ignore[1]):
                continue
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, ROOT).replace(os.sep, "/")
            if any_match(rel, ignore[2]) or any_match(name, ignore[2]):
                continue
            # 仓库根目录下的上传器副本不要（避免仓库里出现重复文件）
            if "/" not in rel and rel in ("upload-to-github.py", "upload-to-github.mjs"):
                continue
            with open(full, "rb") as fh:
                buf = fh.read()
            out.append({"path": rel, "buf": buf, "sha": blob_sha(buf)})
    out.sort(key=lambda f: f["path"])
    return out


def ensure_repo(args, owner):
    try:
        repo = api("/repos/%s/%s" % (owner, args.repo))
        print("仓库已存在: " + repo.get("full_name", ""))
        return repo
    except ApiError as exc:
        if exc.status != 404:
            raise
    if not args.create_repo:
        raise SystemExit("仓库 %s/%s 不存在，加 --create-repo 自动创建" % (owner, args.repo))
    body = {
        "name": args.repo,
        "description": args.desc or "方阵变阵求解与错峰出发调度引擎",
        "private": not args.public,
        "auto_init": True,
    }
    repo = api("/user/repos", "POST", body)
    print("已创建仓库: " + repo.get("full_name", "")
          + ("（私有）" if repo.get("private") else "（公开）"))
    return repo


def current_head(owner, repo, branch):
    try:
        ref = api("/repos/%s/%s/git/ref/heads/%s" % (owner, repo, branch))
        return ref["object"]["sha"]
    except ApiError as exc:
        if exc.status == 404:
            return None
        raise


def default_message():
    """提交说明：默认带上仓库里的版本号。"""
    ver = ""
    init = os.path.join(ROOT, "src", "squareformation", "__init__.py")
    try:
        with io.open(init, encoding="utf-8") as fh:
            m = re.search(r'__version__\s*=\s*"([^"]+)"', fh.read())
            if m:
                ver = m.group(1)
    except OSError:
        pass
    return ("发布 v" + ver) if ver else "发布"


def changelog_section(version):
    """从 CHANGELOG.md 里取出某个版本那一节，用作 Release 说明。"""
    path = os.path.join(ROOT, "CHANGELOG.md")
    if not os.path.exists(path):
        return ""
    with io.open(path, encoding="utf-8") as fh:
        text = fh.read()
    want = version[1:] if version.startswith("v") else version
    m = re.search(r"^##\s*" + re.escape(want) + r"[^\n]*\n(.*?)(?=^##\s|\Z)",
                  text, re.S | re.M)
    return m.group(1).strip() if m else ""


def create_tag(owner, repo, tag, sha, message, who):
    """建一个附注标签（annotated tag），指向某个提交。"""
    body = {
        "tag": tag,
        "message": message or tag,
        "object": sha,
        "type": "commit",
        "tagger": {
            "name": who.get("name") or who.get("login") or "squareformation",
            "email": who.get("email") or "noreply@github.com",
            "date": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        },
    }
    try:
        obj = api("/repos/%s/%s/git/tags" % (owner, repo), "POST", body)
        print("已打标签 %s -> %s" % (tag, obj.get("sha", "")))
        return obj
    except ApiError as exc:
        if exc.status == 422:
            print("标签 %s 已存在，跳过。" % tag)
            return None
        raise


def create_release(owner, repo, tag, name, body, sha):
    """为标签建一个 Release；已经存在就取回原来的（好继续挂附件）。"""
    payload = {
        "tag_name": tag,
        "name": name or tag,
        "body": body or "",
        "draft": False,
        "prerelease": False,
    }
    if sha:
        payload["target_commitish"] = sha
    try:
        rel = api("/repos/%s/%s/releases" % (owner, repo), "POST", payload)
        print("已发布 Release %s（id=%s）" % (tag, rel.get("id", "")))
        return rel
    except ApiError as exc:
        if exc.status not in (422, 400):
            raise
        print("Release %s 已存在，沿用它。" % tag)
        return api("/repos/%s/%s/releases/tags/%s"
                   % (owner, repo, urllib.parse.quote(tag, safe="")))


def upload_asset(owner, repo, release_id, path):
    """把一个文件作为 Release 附件上传（multipart/form-data）。"""
    if not os.path.exists(path):
        print("跳过不存在的附件: " + path)
        return None
    fname = os.path.basename(path)
    with open(path, "rb") as fh:
        data = fh.read()
    boundary = "----squareformation" + hashlib.sha1(fname.encode("utf-8")).hexdigest()[:16]
    body = b""
    body += ("--%s\r\n" % boundary).encode("ascii")
    body += ('Content-Disposition: form-data; name="file"; filename="'
             + fname + '"\r\n').encode("utf-8")
    body += b"Content-Type: application/octet-stream\r\n\r\n"
    body += data + b"\r\n"
    body += ("--%s--\r\n" % boundary).encode("ascii")
    url = ("%s/repos/%s/%s/releases/%s/assets?name=%s"
           % (UPLOAD_API, owner, repo, release_id, urllib.parse.quote(fname)))
    req = urllib.request.Request(url, data=body, method="POST")
    req.add_header("Authorization", "Bearer " + get_token())
    req.add_header("Content-Type", "multipart/form-data; boundary=" + boundary)
    req.add_header("User-Agent", "squareformation-uploader")
    try:
        with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as resp:
            obj = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise ApiError("上传附件 %s 失败: %s %s"
                       % (fname, exc.code, exc.read().decode("utf-8", "replace")[:200]),
                       exc.code) from None
    print("已上传附件 %s（%d 字节）" % (fname, len(data)))
    return obj


def protect_branch(owner, repo, branch):
    """给主分支上保护：禁止强推、禁止删分支、要求线性历史。

    注意：这里**不**要求 PR 审核、**不**要求 CI 通过，
    所以仓库主人自己照样能直接推送，不会把自己锁在门外；
    别人想强推、想删分支、想塞进一段分叉历史都会被挡下。
    """
    body = {
        "required_status_checks": None,
        "enforce_admins": False,
        "required_pull_request_reviews": None,
        "restrictions": None,
        "required_linear_history": True,
        "allow_force_pushes": False,
        "allow_deletions": False,
        "block_creations": False,
        "required_conversation_resolution": True,
        "lock_branch": False,
        "allow_fork_syncing": True,
    }
    try:
        api("/repos/%s/%s/branches/%s/protection" % (owner, repo, branch),
            "PUT", body)
        print("已给分支 %s 上保护：禁止强推 / 禁止删分支 / 要求线性历史" % branch)
        return True
    except ApiError as exc:
        print("分支保护没设上（%s）。公开库可以自己到页面开：" % exc)
        print("  Settings -> Branches -> Add branch protection rule")
        return False


def main(argv=None):
    p = argparse.ArgumentParser(add_help=True, description="把仓库发布到 GitHub")
    p.add_argument("--repo", required=True, help="仓库名")
    p.add_argument("--owner", default="", help="仓库归属（默认取 token 对应的账号）")
    p.add_argument("--desc", default="", help="仓库描述")
    p.add_argument("--public", action="store_true", help="建公开库（默认先建私有库）")
    p.add_argument("--create-repo", action="store_true", help="库不存在时自动创建")
    p.add_argument("--verify", action="store_true", help="上传后逐文件回读校验")
    p.add_argument("--dry-run", action="store_true", help="只列出要上传的文件")
    p.add_argument("--branch", default="main", help="分支名")
    p.add_argument("--message", default="", help="提交说明（默认自动生成）")
    p.add_argument("--tag", default="", help="打一个附注标签，例如 v0.3.11")
    p.add_argument("--release", action="store_true", help="为 --tag 发一个 Release")
    p.add_argument("--release-name", default="", help="Release 标题（默认用标签名）")
    p.add_argument("--asset", action="append", default=[],
                   help="作为 Release 附件上传的文件，可重复指定")
    p.add_argument("--protect", action="store_true",
                   help="给分支上保护（禁强推、禁删分支、要求线性历史；不影响自己推送）")
    args = p.parse_args(argv)

    files = collect()
    print("待上传文件 %d 个，根目录: %s" % (len(files), ROOT))
    if args.dry_run:
        for f in files:
            print("  %s  %d B" % (f["path"], len(f["buf"])))
        return 0

    me = api("/user")
    owner = args.owner or me.get("login", "")
    print("账号: " + owner)

    if args.release and not args.tag:
        raise SystemExit("--release 需要配合 --tag 使用")

    repo = ensure_repo(args, owner)
    branch = repo.get("default_branch") or args.branch
    head = current_head(owner, args.repo, branch)
    final_sha = head

    tree = []
    for f in files:
        blob = api("/repos/%s/%s/git/blobs" % (owner, args.repo), "POST", {
            "content": base64.b64encode(f["buf"]).decode("ascii"),
            "encoding": "base64",
        })
        if blob.get("sha") != f["sha"]:
            raise SystemExit("blob sha 不一致: " + f["path"])
        tree.append({"path": f["path"], "mode": "100644", "type": "blob", "sha": blob["sha"]})
    print("blob 全部上传完成。")

    tree_obj = api("/repos/%s/%s/git/trees" % (owner, args.repo), "POST", {"tree": tree})

    # 幂等：HEAD 的 tree 和新 tree 一样，说明内容一个字节都没变，
    # 这时不再新建提交（否则重跑一次就会多一条内容相同的提交，把历史刷脏）。
    head_tree = None
    if head:
        try:
            head_commit = api("/repos/%s/%s/git/commits/%s" % (owner, args.repo, head))
            head_tree = (head_commit or {}).get("tree", {}).get("sha")
        except ApiError as exc:
            if exc.status != 404:
                raise
            head_tree = None
    if head_tree and head_tree == tree_obj.get("sha"):
        print("内容与远端完全一致（tree sha 相同），没有新建提交。")
    else:
        commit_body = {"message": args.message or default_message(),
                       "tree": tree_obj["sha"]}
        if head:
            commit_body["parents"] = [head]
        commit = api("/repos/%s/%s/git/commits" % (owner, args.repo), "POST", commit_body)
        final_sha = commit.get("sha")
        print("commit: " + commit.get("sha", ""))
        try:
            api("/repos/%s/%s/git/refs/heads/%s" % (owner, args.repo, branch),
                "PATCH", {"sha": commit["sha"]})
        except ApiError as exc:
            if exc.status != 422:
                raise
            api("/repos/%s/%s/git/refs" % (owner, args.repo), "POST",
                {"ref": "refs/heads/" + branch, "sha": commit["sha"]})
        print("已推送到分支 " + branch)

    if args.verify:
        bad = 0
        for f in files:
            enc = "/".join(urllib.parse.quote(seg, safe="") for seg in f["path"].split("/"))
            got = api("/repos/%s/%s/contents/%s?ref=%s"
                      % (owner, args.repo, enc, urllib.parse.quote(branch, safe="")))
            if got.get("sha") != f["sha"]:
                print("  不一致: %s 本地 %s 远端 %s"
                      % (f["path"], f["sha"], got.get("sha")))
                bad += 1
        if bad:
            print("回读校验失败：%d 个文件不一致。" % bad)
            return 1
        print("回读校验通过：%d 个文件字节完全一致。" % len(files))

    if args.protect:
        protect_branch(owner, args.repo, branch)

    if args.tag:
        notes = changelog_section(args.tag)
        create_tag(owner, args.repo, args.tag, final_sha,
                   args.tag + " - " + default_message(), me)
        if args.release:
            rel = create_release(owner, args.repo, args.tag,
                                 args.release_name or args.tag, notes, final_sha)
            for path in args.asset:
                upload_asset(owner, args.repo, rel.get("id"), path)

    print("完成: https://github.com/%s/%s" % (owner, args.repo))
    return 0


if __name__ == "__main__":
    try:
        _code = main()
    except BrokenPipeError:
        _code = 0
    except ApiError as exc:
        print("上传失败: " + str(exc), file=sys.stderr)
        _code = 1
    raise SystemExit(_code)