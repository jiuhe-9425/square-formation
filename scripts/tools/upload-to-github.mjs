#!/usr/bin/env node
/**
 * 一键把仓库发布到 GitHub（走 API，不需要装 Git）。
 *
 * 用法：
 *   export GITHUB_TOKEN=ghp_xxx        # Windows: $env:GITHUB_TOKEN="ghp_xxx"
 *   node scripts/tools/upload-to-github.mjs --repo square-formation --create-repo --verify
 *
 * 选项：
 *   --repo <name>      仓库名（必填）
 *   --owner <owner>    仓库归属（默认取 token 对应的账号）
 *   --desc <text>      仓库描述（配合 --create-repo）
 *   --public           建公开库（默认先建私有库）
 *   --create-repo      库不存在时自动创建
 *   --verify           上传后逐文件回读，用 git blob sha 比对字节
 *   --dry-run          只列出要上传的文件，不实际上传
 *   --branch <name>    分支名（默认 main）
 *
 * 安全：token 只从环境变量读，不写文件、不打印。
 */

import { createHash } from "node:crypto";
import { readFile, readdir, stat } from "node:fs/promises";
import { readFileSync } from "node:fs";
import { dirname, join, relative, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = resolve(HERE, "..", "..");

// 允许用 GITHUB_API_BASE 指向 mock 服务做自测
const API = process.env.GITHUB_API_BASE || "https://api.github.com";
// 跳过哪些文件以 .gitignore 为准 —— 它是「哪些东西不该进仓库」的唯一事实源。
// 以前这里写死了一份名单，结果 pip install -e . 生成的
// src/squareformation.egg-info/ 就被连同 zip 一起发给了用户、还传进了 GitHub。
const EXTRA_SKIP_DIRS = new Set([".git", "node_modules"]);
const EXTRA_SKIP_EXT = new Set([".pyc", ".pyo"]);

function globToRegExp(pat) {
  let re = "";
  for (let i = 0; i < pat.length; i++) {
    const ch = pat[i];
    if (ch === "*") { re += ".*"; continue; }
    if (ch === "?") { re += "."; continue; }
    if (ch === "[") {
      const close = pat.indexOf("]", i + 1);
      if (close > i) {
        re += "[" + pat.slice(i + 1, close) + "]";
        i = close;
        continue;
      }
      re += "\\[";
      continue;
    }
    re += ch.replace(/[.*+?^$()|[\]\\]/g, "\\$&");
  }
  // Windows 上文件名大小写不敏感，所以匹配也不区分大小写
  return new RegExp("^" + re + "$", "i");
}

function loadGitignore(root) {
  const dirs = [], names = [], paths = [];
  let text = "";
  try { text = readFileSync(join(root, ".gitignore"), "utf8"); } catch { return { dirs, names, paths }; }
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trim();
    if (!line || line.startsWith("#") || line.startsWith("!")) continue;
    const isDir = line.endsWith("/");
    const pat = line.replace(/\/+$/, "");
    if (!pat) continue;
    if (pat.includes("/")) { paths.push(pat); continue; }
    names.push(pat);
    if (isDir || /[*?[]/.test(pat)) dirs.push(pat);
  }
  return { dirs, names, paths };
}

function anyMatch(value, patterns) {
  return patterns.some((p) => globToRegExp(p).test(value));
}


function parseArgs(argv) {
  const out = { branch: "main", verify: false, dryRun: false, createRepo: false,
    public: false };
  for (let i = 2; i < argv.length; i++) {
    const a = argv[i];
    if (a === "--repo") out.repo = argv[++i];
    else if (a === "--owner") out.owner = argv[++i];
    else if (a === "--desc") out.desc = argv[++i];
    else if (a === "--branch") out.branch = argv[++i];
    else if (a === "--create-repo") out.createRepo = true;
    else if (a === "--verify") out.verify = true;
    else if (a === "--dry-run") out.dryRun = true;
    else if (a === "--public") out.public = true;
    else throw new Error("未知参数: " + a);
  }
  if (!out.repo) throw new Error("必须给 --repo <name>");
  return out;
}

function token() {
  const t = process.env.GITHUB_TOKEN || process.env.GH_TOKEN;
  if (!t) {
    console.error("找不到 GITHUB_TOKEN 环境变量。");
    console.error("  macOS/Linux: export GITHUB_TOKEN=ghp_xxx");
    console.error("  Windows    : $env:GITHUB_TOKEN=\"ghp_xxx\"");
    process.exit(2);
  }
  return t;
}

// 重试退避：2 -> 4 -> 8 -> 16 -> 30 秒，最多 6 次。
// 国内到 api.github.com 的线路经常 504 或超时，一次失败就整个上传作废太亏。
const RETRY_DELAYS = [2000, 4000, 8000, 16000, 30000];
const REQUEST_TIMEOUT_MS = 45000;

function sleep(ms) { return new Promise((r) => setTimeout(r, ms)); }

async function fetchWithTimeout(url, options, timeoutMs) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetch(url, { ...options, signal: controller.signal });
  } finally {
    clearTimeout(timer);
  }
}

async function api(path, method = "GET", body) {
  let lastError = null;
  for (let attempt = 0; attempt <= RETRY_DELAYS.length; attempt++) {
    let res;
    try {
      res = await fetchWithTimeout(API + path, {
        method,
        headers: {
          "Authorization": "Bearer " + token(),
          "Accept": "application/vnd.github+json",
          "X-GitHub-Api-Version": "2022-11-28",
          "User-Agent": "squareformation-uploader",
          ...(body ? { "Content-Type": "application/json" } : {}),
        },
        body: body ? JSON.stringify(body) : undefined,
      }, REQUEST_TIMEOUT_MS);
    } catch (e) {
      lastError = new Error(method + " " + path + " -> 网络错误: " + (e && e.message ? e.message : e));
      lastError.transient = true;
      if (attempt >= RETRY_DELAYS.length) break;
      const wait = RETRY_DELAYS[attempt] / 1000;
      console.log("  网络错误（第 " + (attempt + 1) + " 次）：" + lastError.message +
        "，" + wait + " 秒后重试");
      await sleep(RETRY_DELAYS[attempt]);
      continue;
    }
    const text = await res.text();
    let data = null;
    try { data = text ? JSON.parse(text) : null; } catch { data = { raw: text }; }
    if (!res.ok) {
      const err = new Error(method + " " + path + " -> " + res.status +
        (data && data.message ? " " + data.message : ""));
      err.status = res.status;
      err.data = data;
      // 只对瞬时错误重试：429（限流）和 5xx（服务端/网关故障）值得再试；
      // 4xx 是请求本身有问题（403 权限、404 不存在、422 冲突），重试没有意义。
      const transient = res.status === 429 || res.status >= 500;
      if (!transient || attempt >= RETRY_DELAYS.length) throw err;
      lastError = err;
      const wait = RETRY_DELAYS[attempt] / 1000;
      console.log("  HTTP " + res.status + "（第 " + (attempt + 1) + " 次）：" +
        (data && data.message ? data.message : "") + "，" + wait + " 秒后重试");
      await sleep(RETRY_DELAYS[attempt]);
      continue;
    }
    return data;
  }
  throw lastError || new Error(method + " " + path + " 失败");
}

async function walk(dir, acc, ignore) {
  for (const entry of await readdir(dir, { withFileTypes: true })) {
    if (entry.name === ".DS_Store" || entry.name === "Thumbs.db") continue;
    const full = join(dir, entry.name);
    if (entry.isDirectory()) {
      if (EXTRA_SKIP_DIRS.has(entry.name)) continue;
      if (anyMatch(entry.name, ignore.dirs)) continue;
      await walk(full, acc, ignore);
    } else if (entry.isFile()) {
      const ext = entry.name.slice(entry.name.lastIndexOf("."));
      if (EXTRA_SKIP_EXT.has(ext)) continue;
      if (anyMatch(entry.name, ignore.names)) continue;
      const rel = relative(ROOT, full).split(sep).join("/");
      if (anyMatch(rel, ignore.paths) || anyMatch(entry.name, ignore.paths)) continue;
      acc.push(full);
    }
  }
  return acc;
}

function blobSha(buf) {
  const h = createHash("sha1");
  h.update(Buffer.from("blob " + buf.length + "\0", "utf8"));
  h.update(buf);
  return h.digest("hex");
}

async function collect() {
  const ignore = loadGitignore(ROOT);
  const files = await walk(ROOT, [], ignore);
  const out = [];
  for (const full of files) {
    const rel = relative(ROOT, full).split(sep).join("/");
    // 跳过仓库根目录下的 uploader 自身副本（避免仓库里出现重复文件）
    if (!rel.includes("/") && /upload-to-github\.mjs$/.test(rel)) continue;
    const buf = await readFile(full);
    out.push({ path: rel, buf, sha: blobSha(buf) });
  }
  return out.sort((a, b) => (a.path < b.path ? -1 : 1));
}

async function ensureRepo(args, owner) {
  try {
    const repo = await api("/repos/" + owner + "/" + args.repo);
    console.log("仓库已存在: " + repo.full_name);
    return repo;
  } catch (e) {
    if (e.status !== 404) throw e;
  }
  if (!args.createRepo) {
    throw new Error("仓库 " + owner + "/" + args.repo + " 不存在，加 --create-repo 自动创建");
  }
  const body = {
    name: args.repo,
    description: args.desc || "方阵变阵求解与错峰出发调度引擎",
    private: !args.public,
    auto_init: true,
  };
  const repo = await api("/user/repos", "POST", body);
  console.log("已创建仓库: " + repo.full_name + (repo.private ? "（私有）" : "（公开）"));
  return repo;
}

async function currentHead(owner, repo, branch) {
  try {
    const ref = await api("/repos/" + owner + "/" + repo + "/git/ref/heads/" + branch);
    return ref.object.sha;
  } catch (e) {
    if (e.status === 404) return null;
    throw e;
  }
}

async function main() {
  const args = parseArgs(process.argv);

  // 先收集文件: --dry-run 不需要 token
  const files = await collect();
  console.log("待上传文件 " + files.length + " 个，根目录: " + ROOT);
  if (args.dryRun) {
    for (const f of files) console.log("  " + f.path + "  " + f.buf.length + " B");
    return;
  }

  const me = await api("/user");
  const owner = args.owner || me.login;
  console.log("账号: " + owner);

  const repo = await ensureRepo(args, owner);
  const branch = repo.default_branch || args.branch;
  const head = await currentHead(owner, args.repo, branch);

  const tree = [];
  for (const f of files) {
    const blob = await api("/repos/" + owner + "/" + args.repo + "/git/blobs", "POST", {
      content: f.buf.toString("base64"),
      encoding: "base64",
    });
    if (blob.sha !== f.sha) {
      throw new Error("blob sha 不一致: " + f.path);
    }
    tree.push({ path: f.path, mode: "100644", type: "blob", sha: blob.sha });
  }
  console.log("blob 全部上传完成。");

  const treeObj = await api("/repos/" + owner + "/" + args.repo + "/git/trees", "POST", {
    tree,
  });
  // 幂等：HEAD 的 tree 和新 tree 一样，说明内容一个字节都没变。
  // GitHub 的 commit sha 里含自己的时间戳，所以不判断 tree 的话，
  // 重跑一次就会多一条内容完全相同的提交，把历史刷脏。
  let headTree = null;
  if (head) {
    try {
      const headCommit = await api("/repos/" + owner + "/" + args.repo + "/git/commits/" + head);
      headTree = headCommit && headCommit.tree ? headCommit.tree.sha : null;
    } catch (e) {
      if (e.status !== 404) throw e;   // 404 = 拿不到这个提交，按「没有」处理
      headTree = null;
    }
  }
  if (headTree && headTree === treeObj.sha) {
    console.log("内容与远端完全一致（tree sha 相同），没有新建提交。");
  } else {
    const commitBody = { message: "chore: 更新 squareformation", tree: treeObj.sha };
    if (head) commitBody.parents = [head];
    const commit = await api("/repos/" + owner + "/" + args.repo + "/git/commits", "POST",
      commitBody);
    console.log("commit: " + commit.sha);

    try {
      await api("/repos/" + owner + "/" + args.repo + "/git/refs/heads/" + branch, "PATCH",
        { sha: commit.sha });
    } catch (e) {
      if (e.status !== 422) throw e;
      await api("/repos/" + owner + "/" + args.repo + "/git/refs", "POST",
        { ref: "refs/heads/" + branch, sha: commit.sha });
    }
    console.log("已推送到分支 " + branch);
  }

  if (args.verify) {
    let bad = 0;
    for (const f of files) {
      // 路径里可能有中文/空格，必须逐段编码，否则 GitHub 会 404
      const encPath = f.path.split("/").map(encodeURIComponent).join("/");
      const got = await api("/repos/" + owner + "/" + args.repo + "/contents/" +
        encPath + "?ref=" + encodeURIComponent(branch));
      if (got.sha !== f.sha) {
        console.log("  不一致: " + f.path + " 本地 " + f.sha + " 远端 " + got.sha);
        bad++;
      }
    }
    console.log(bad === 0
      ? "回读校验通过：" + files.length + " 个文件字节完全一致。"
      : "回读校验失败：" + bad + " 个文件不一致。");
    if (bad) process.exit(1);
  }
  console.log("完成: https://github.com/" + owner + "/" + args.repo);
}

main().catch((e) => {
  console.error("失败: " + (e && e.message ? e.message : e));
  process.exit(1);
});
