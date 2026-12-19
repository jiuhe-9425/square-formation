r"""生成发布用的 zip 包（正确处理中文文件名 + 尊重 .gitignore）。

为什么不能直接用 zip 命令：
    Linux 上的 Info-ZIP 在非 UTF-8 locale 下不会给中文文件名置 UTF-8 标志位（bit 11），
    Windows 资源管理器就会按系统 ANSI 码页（中文 Windows 是 GBK）去解码这些字节，
    「启动.cmd」就会变成乱码。
    Python 的 zipfile 模块会自动置这个位，所以这里用它。

包里的路径是「扁平的」（根目录直接就是 Start.cmd / run.py / launcher/…）：
    旧版包自带一层 square-formation/，用户再解压进一个同名的 F:\square-formation\
    就套成了两层，入口文件找不着（真机上踩过）。扁平之后，
    「解压到哪里，Start.cmd 就在哪里」，不会再套层。

跳过哪些文件，以 .gitignore 为准：
    .gitignore 是「哪些东西不该进仓库」的唯一事实源。曾经这里写死了一份跳过名单，
    结果 pip install -e . 生成的 src/squareformation.egg-info/ 就被连同 zip 一起
    发给了用户、还传进了 GitHub。现在改成直接读 .gitignore。

用法：
    python scripts/tools/make-zip.py            # 生成 ../square-formation.zip
    python scripts/tools/make-zip.py --check    # 只检查现有包里的中文文件名
"""

import fnmatch
import io
import os
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(os.path.dirname(ROOT), "square-formation.zip")

# 输出流口径跟命令行统一（Windows 上 stdout 被重定向到管道时不是 UTF-8，
# 英文版是 cp1252，print 中文会抛 UnicodeEncodeError —— CI 直接挂）。
sys.path.insert(0, os.path.join(ROOT, "src"))
from squareformation.stdio import configure_stdio  # noqa: E402

# .gitignore 里没写的、但绝对不该进包的东西
EXTRA_SKIP_DIRS = {".git", "node_modules"}
EXTRA_SKIP_EXT = {".pyc", ".pyo"}


def load_ignore(root):
    """读 .gitignore，返回 (剪枝用的目录规则, 匹配文件名的规则, 匹配相对路径的规则)。

    支持最常用的一小撮语义，够用即可：
        目录规则（以 / 结尾）       -> 剪枝时按目录名匹配
        含通配的规则               -> 按文件名/目录名匹配
        普通名字（无 / 无通配）     -> 按文件名精确匹配
        带 / 的规则                -> 按相对路径匹配
    """
    dirs, names, paths = [], [], []
    gi = os.path.join(root, ".gitignore")
    if not os.path.exists(gi):
        return dirs, names, paths
    with io.open(gi, encoding="utf-8") as f:
        for raw in f:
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


def iter_files():
    dirs, names, paths = load_ignore(ROOT)
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames
                       if d not in EXTRA_SKIP_DIRS and not any_match(d, dirs)]
        for name in sorted(filenames):
            ext = os.path.splitext(name)[1].lower()
            if ext in EXTRA_SKIP_EXT:
                continue
            if any_match(name, names):
                continue
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, ROOT)
            rel_posix = rel.replace(os.sep, "/")
            if any_match(rel_posix, paths) or any_match(name, paths):
                continue
            yield full, rel


def build():
    configure_stdio()
    files = list(iter_files())
    if os.path.exists(OUT):
        os.remove(OUT)
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for full, rel in files:
            z.write(full, rel)
    # 自检：每个非 ASCII 文件名都必须带 UTF-8 标志位
    bad = []
    with zipfile.ZipFile(OUT) as z:
        for info in z.infolist():
            if any(ord(c) > 127 for c in info.filename):
                if not (info.flag_bits & 0x800):
                    bad.append(info.filename)
    print("打包完成:", OUT, "(%d 个文件, %.1f MB)" % (len(files), os.path.getsize(OUT) / 1048576.0))
    if bad:
        print("错误：以下中文文件名没有 UTF-8 标志位，Windows 解压会乱码:")
        for b in bad:
            print("   ", b)
        return 1
    print("自检通过：所有中文文件名都带 UTF-8 标志位（bit 11）")
    return 0


def check():
    configure_stdio()
    if not os.path.exists(OUT):
        print("包不存在:", OUT)
        return 1
    with zipfile.ZipFile(OUT) as z:
        names = z.namelist()
        bad = [i.filename for i in z.infolist()
               if any(ord(c) > 127 for c in i.filename) and not (i.flag_bits & 0x800)]
    print("共", len(names), "个条目")
    print("中文文件名:")
    for n in names:
        if any(ord(c) > 127 for c in n):
            print("   ", n)
    if bad:
        print("错误：缺 UTF-8 标志位:")
        for b in bad:
            print("   ", b)
        return 1
    print("检查通过")
    return 0


if __name__ == "__main__":
    if "--check" in sys.argv:
        raise SystemExit(check())
    raise SystemExit(build())
