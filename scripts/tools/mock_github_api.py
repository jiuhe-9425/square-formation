"""GitHub API 的本地 mock，用来给上传脚本做端到端自测。

    python3 scripts/tools/mock-github-api.mjs   # Node 版
    python3 scripts/tools/mock_github_api.py    # Python 版（本文件）

支持：
    GET    /user
    POST   /user/repos
    GET    /repos/{o}/{r}
    POST   /repos/{o}/{r}/git/blobs
    POST   /repos/{o}/{r}/git/trees
    POST   /repos/{o}/{r}/git/commits
    GET    /repos/{o}/{r}/git/ref/heads/{b}
    PATCH  /repos/{o}/{r}/git/refs/heads/{b}
    POST   /repos/{o}/{r}/git/refs
    GET    /repos/{o}/{r}/contents/{path}
"""
import base64
import hashlib
import json
import os
import sys
import urllib.parse
from urllib.parse import unquote
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("PORT", "8788"))
# 前 N 个请求返回 504，用来验证上传脚本的重试退避
FAIL_TIMES = int(os.environ.get("MOCK_FAIL_TIMES", "0"))
REQUEST_COUNT = [0]
REPOS = {}          # full_name -> {default_branch, private}
BLOBS = {}          # sha -> content bytes
REFS = {}           # (owner, repo, branch) -> sha
TREES = {}
COMMITS = {}
CONTENT_SHA = {}    # path -> sha
TAGS = {}            # tag -> sha
RELEASES = {}         # tag_name -> release dict
RELEASE_SEQ = [0]
ASSETS = []           # 上传过的附件
BRANCH_PROTECTION = {}  # branch -> settings


def blob_sha(buf: bytes) -> str:
    h = hashlib.sha1()
    h.update(b"blob " + str(len(buf)).encode() + b"\x00")
    h.update(buf)
    return h.hexdigest()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        n = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(n) if n else b"{}"
        self._raw = raw
        try:
            return json.loads(raw.decode())
        except Exception:
            return {}

    def _maybe_fail(self):
        """前 FAIL_TIMES 个请求返回 504（模拟网关超时）。"""
        if FAIL_TIMES > 0 and REQUEST_COUNT[0] < FAIL_TIMES:
            REQUEST_COUNT[0] += 1
            self._json({"message": "We couldn't respond to your request in time"}, 504)
            return True
        return False

    def do_GET(self):
        if self._maybe_fail():
            return
        p = self.path.split("?")[0]
        if p == "/user":
            return self._json({"login": "mockuser"})
        parts = p.strip("/").split("/")
        if len(parts) >= 5 and parts[0] == "repos" and parts[3] == "contents":
            # 真实 GitHub 会解码百分号编码，这里也要���应（路径里可能有中文）
            path = "/".join(unquote(x) for x in parts[4:])
            sha = CONTENT_SHA.get(path)
            if not sha:
                return self._json({"message": "Not Found"}, 404)
            return self._json({"path": path, "sha": sha, "encoding": "base64",
                               "content": ""})
        if len(parts) == 6 and parts[3] == "git" and parts[4] == "commits":
            sha = parts[5]
            body = COMMITS.get(sha)
            if not body:
                return self._json({"message": "Not Found"}, 404)
            return self._json({"sha": sha, "tree": {"sha": body.get("tree")}})
        if len(parts) >= 6 and parts[3] == "git" and parts[4] == "ref":
            name = "/".join(parts[5:])
            if name.startswith("heads/"):
                name = name[6:]
            key = (parts[1], parts[2], name)
            sha = REFS.get(key)
            if not sha:
                return self._json({"message": "Not Found"}, 404)
            return self._json({"object": {"sha": sha}, "ref": "refs/heads/" + key[2]})
        if len(parts) == 6 and parts[0] == "repos" and parts[3] == "releases" and parts[4] == "tags":
            rel = RELEASES.get("/".join(parts[5:]))
            if not rel:
                return self._json({"message": "Not Found"}, 404)
            return self._json(rel)
        if len(parts) == 3 and parts[0] == "repos":
            full = parts[1] + "/" + parts[2]
            if full in REPOS:
                return self._json({"full_name": full,
                                   "default_branch": REPOS[full]["default_branch"],
                                   "private": REPOS[full]["private"]})
            return self._json({"message": "Not Found"}, 404)
        return self._json({"message": "Not Found"}, 404)

    def do_POST(self):
        if self._maybe_fail():
            return
        p = self.path.split("?")[0]
        body = self._body()
        if p == "/user/repos":
            full = "mockuser/" + body["name"]
            REPOS[full] = {"default_branch": "main", "private": body.get("private", True)}
            # 模拟 GitHub 的 auto_init：先落一个初始提交，main 指向它
            init_sha = hashlib.sha1(json.dumps({"init": body["name"]},
                                    sort_keys=True).encode()).hexdigest()
            tree_sha = hashlib.sha1(b"mock-empty-tree").hexdigest()
            TREES[tree_sha] = []
            COMMITS[init_sha] = {"tree": tree_sha, "message": "init",
                                 "parents": []}
            REFS[("mockuser", body["name"], "main")] = init_sha
            return self._json({"full_name": full, "private": body.get("private", True),
                               "default_branch": "main"})
        parts = p.strip("/").split("/")
        if len(parts) == 4 and parts[0] == "repos" and parts[3] == "releases":
            if body.get("tag_name") in RELEASES:
                return self._json({"message": "Release already exists"}, 422)
            RELEASE_SEQ[0] += 1
            rel = {"id": RELEASE_SEQ[0],
                   "tag_name": body.get("tag_name", ""),
                   "name": body.get("name", ""),
                   "body": body.get("body", ""),
                   "html_url": "https://github.example/mockuser/releases/%d" % RELEASE_SEQ[0]}
            RELEASES[rel["tag_name"]] = rel
            return self._json(rel)
        if (len(parts) == 6 and parts[0] == "repos" and parts[3] == "releases"
                and parts[5] == "assets"):
            RELEASE_SEQ[0] += 1
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            name = (q.get("name") or ["asset.bin"])[0]
            raw = getattr(self, "_raw", b"")
            ASSETS.append({"name": name, "size": len(raw)})
            return self._json({"id": RELEASE_SEQ[0], "name": name,
                               "size": len(raw), "state": "uploaded"})
        if len(parts) >= 5 and parts[3] == "git":
            kind = parts[4]
            if kind == "blobs":
                raw = base64.b64decode(body["content"])
                sha = blob_sha(raw)
                BLOBS[sha] = raw
                return self._json({"sha": sha})
            if kind == "trees":
                sha = hashlib.sha1(json.dumps(body, sort_keys=True).encode()).hexdigest()
                TREES[sha] = body["tree"]
                for item in body["tree"]:
                    CONTENT_SHA[item["path"]] = item["sha"]
                return self._json({"sha": sha})
            if kind == "tags":
                if body.get("tag") in TAGS:
                    return self._json({"message": "Tag already exists"}, 422)
                sha = hashlib.sha1(json.dumps(body, sort_keys=True).encode()).hexdigest()
                TAGS[body.get("tag", "")] = sha
                return self._json({"sha": sha, "tag": body.get("tag", ""),
                                   "object": {"sha": body.get("object", "")},
                                   "message": body.get("message", "")})
            if kind == "commits":
                sha = hashlib.sha1(json.dumps(body, sort_keys=True).encode()).hexdigest()
                COMMITS[sha] = body
                return self._json({"sha": sha})
            if kind == "refs":
                name = str(body.get("ref", "")).split("refs/heads/")[-1]
                REFS[(parts[1], parts[2], name)] = body["sha"]
                return self._json({"ref": "refs/heads/" + name,
                                   "object": {"sha": body["sha"]}})
        return self._json({"message": "Not Found"}, 404)

    def do_PUT(self):
        p = self.path.split("?")[0]
        body = self._body()
        parts = p.strip("/").split("/")
        if (len(parts) >= 5 and parts[0] == "repos" and parts[3] == "branches"
                and parts[-1] == "protection"):
            BRANCH_PROTECTION["/".join(parts[4:-1])] = body
            return self._json({"url": p, "enabled": True, "settings": body})
        return self._json({"message": "Not Found"}, 404)

    def do_PATCH(self):
        p = self.path.split("?")[0]
        body = self._body()
        parts = p.strip("/").split("/")
        if len(parts) >= 6 and parts[3] == "git" and parts[4] == "refs":
            name = "/".join(parts[5:])
            if name.startswith("heads/"):
                name = name[6:]
            REFS[(parts[1], parts[2], name)] = body["sha"]
            return self._json({"ref": "refs/heads/" + name,
                               "object": {"sha": body["sha"]}})
        return self._json({"message": "Not Found"}, 404)


if __name__ == "__main__":
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print("mock GitHub API: http://127.0.0.1:%d" % PORT)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
