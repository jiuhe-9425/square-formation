# 发布到 GitHub（不用装 Git）

本仓库自带一键上传脚本，走 GitHub 的 Git Data API，
**不需要安装 Git**，也不会污染你的 PATH。

---

## 一、准备一个 Token

1. 浏览器打开 <https://github.com/settings/tokens/new>
2. Note 填 squareformation，Expiration 选 90 days
3. 勾选权限：**repo**（私有库要）+ **workflow**（以后要跑 Actions 才勾）
4. Generate token，复制那串 ghp_...（**只显示一次**）

在 PowerShell 里放进环境变量（只对当前窗口有效，**不会写进任何文件**）：

~~~powershell
$env:GITHUB_TOKEN = "ghp_你的token"
~~~

## 二、先测连通性

~~~powershell
powershell -ExecutionPolicy Bypass -File scripts/diagnose/check-github-access.ps1
~~~

> 实测 github.com 首页要 20 多秒、api.github.com 只要 1 秒 ——
> 网页超时不代表网络断了。脚本每个地址会试 2 遍再下结论。

## 三、上传

用仓库自带的 **Python 版**（只用标准库：**不用装 Git，也不用装 Node**）：

~~~powershell
python scripts/tools/upload-to-github.py --repo square-formation --create-repo --public --verify
~~~

> 仓库还没建过，`--create-repo` 会自动建一个；`--public` 直接建成公开库。
> 想先私有、确认内容无误再转公开，就把 `--public` 去掉，传完到 GitHub 页面
> Settings -> General -> Danger Zone -> Change visibility 改。
>
> 不想用 Python 版的话，Node 版也还在，语义完全一样：
> `node scripts/tools/upload-to-github.mjs --repo square-formation --create-repo --public --verify`

Windows 上还有个**一键版**（`scripts/tools/upload-to-github.ps1`）：
token 用交互式方式读取，不回显、不写进任何文件、不进 PowerShell 历史，
只在这一次上传的环境里存在，脚本结束就消失：

~~~powershell
powershell -ExecutionPolicy Bypass -File scripts\tools\upload-to-github.ps1 -Public -Protect -Tag v0.3.12 -Release
~~~

| 参数 | 作用 |
|---|---|
| -Repo <名> | 仓库名（默认 square-formation） |
| -Public | 建公开库 |
| -Protect | 给 main 分支上保护 |
| -Tag v0.3.12 | 建一个附注标签 |
| -Release | 发一个 Release |
| -Asset 路径 | Release 附件，可重复指定 |
| -Root 路径 | 仓库根目录（默认自动找脚本上两级，找不到才退回 F:\square-formation） |

它跟 Python 版做的是同一件事，只是 token 的读取方式不同（不落盘、更安全）。

参数：

| 参数 | 作用 |
|---|---|
| --repo <名> | 仓库名（必填） |
| --desc "..." | 仓库描述 |
| --public | 建公开库（默认先建私有库，确认没问题再加这个） |
| --create-repo | 库不存在时自动创建 |
| --verify | 上传后逐文件回读，用 git blob sha 比对字节 |
| --dry-run | 只列清单，不实际上传 |
| --branch <名> | 分支名（默认 main） |
| --message "..." | 提交说明（默认自动取仓库里的版本号） |

流程固定四步（建库也算一步）：

    POST /git/blobs        -> 每个文件一个 blob
    POST /git/trees        -> 一次提交全部条目
    POST /git/commits      -> 生成 commit
    PATCH|POST /git/refs   -> 推进分支

**为什么用 API 而不是网页拖拽**：网页拖拽时嵌套目录可能整个丢失、
隐藏文件（.gitignore / .gitattributes）默认看不见，
而且你这台机器到 github.com 的线路很慢，前端容易超时。

## 四、打标签 + 发 Release（可选，但建议）

想让别人拿到一个**固定、可用、可校验**的版本（而不是会随时变的 main 分支），
就把上面那条命令再加上 `--tag` 和 `--release`：

~~~powershell
python scripts/tools/upload-to-github.py --repo square-formation --create-repo --public --verify `
    --tag v0.3.12 --release --asset ..\square-formation.zip
~~~

| 参数 | 作用 |
|---|---|
| --tag v0.3.12 | 建一个**附注标签**，指向这次推送的提交 |
| --release | 给这个标签发一个 Release |
| --release-name "..." | Release 标题（默认用标签名） |
| --asset 路径 | 作为 Release 附件上传，可重复指定 |
| --protect | 给分支上保护（禁强推 / 禁删分支 / 要求线性历史） |

再加一个 `--protect`：给 main 分支上保护（禁止强推、禁止删分支、要求线性历史）。
它**不**要求 PR 审核、**不**要求 CI 通过 —— 所以你自己照样能直接推送，
不会被锁在门外；但别人想强推、想删分支、想往历史里塞一段分叉，都会被挡下。

Release 的说明文字**自动取 CHANGELOG.md 里对应版本那一节**，不用再写一遍。
重复执行同一条命令是安全的：GitHub 对已存在的标签/Release 返回 422，
脚本会跳过并沿用原来的那个，不会把历史搞乱。

> 附件路径写相对路径时，**以你运行命令时所在的目录为准**，
> 所以通常写成 `..\square-formation.zip`（包在仓库目录的上一层）。

## 五、校验

--verify 会把每个文件从 GitHub 读回来，比对 **git blob sha**：

    sha1("blob " + 字节数 + "\0" + 文件内容)

本地算的 sha 和远端返回的 sha 相等 = 传上去的字节和你本地**一模一样**。
这是把「我传上去了」变成「我证明了传对了」的唯一办法。

## 六、发布前自检清单

- [ ] python tests/test_core.py 全绿
- [ ] 真实名册回归（**名册不在仓库里**，要用环境变量指过去）：
      `set SF_ROSTER=C:\path\名册.docx && python -m pytest tests -q`
      没设 `SF_ROSTER` 时这个测试会自动 skip（不会让 CI 变红）
- [ ] README 里的数字和实际跑出来的一致
- [ ] 中英文案对得上：`python -m squareformation demo --lang en` 和
      `--lang zh` 各跑一遍，界面上没有漏翻的 key
- [ ] 启动向导语法没问题（Windows 上跑一下）：
      `powershell -ExecutionPolicy Bypass -File launcher/Bootstrap.ps1 -NoGui`
- [ ] 仓库名是 `square-formation`，README 里的链接指向 jiuhe-9425
- [ ] README.md 与 README.en.md 结构一致（都是完整版本，不是附属摘要）
- [ ] 交付门禁跑通：`python scripts/tools/check-ps1.py --self-test`
      （反向测试：造坏样本确认规则真能拦下）
      然后 `python scripts/tools/check-ps1.py` 检查真实文件
- [ ] i18n 模板一致性跑通：`python scripts/tools/check-i18n-templates.py --self-test`
      然后 `python scripts/tools/check-i18n-templates.py` 检查真实文件
- [ ] 仓库里没有本机路径、用户名、token（截图里的路径也要看一眼）
- [ ] 示例名册是虚构的：`python scripts/tools/gen-demo-roster.py --check`
- [ ] 演示名册里没有真实个人信息：`python tests/test_demo_roster.py`
- [ ] 仓库里没有 __pycache__、.venv、*.pyc（.gitignore 已挡）
- [ ] 打包用 §scripts/tools/make-zip.py§（不要直接用 zip 命令）：
      zip 命令不会给中文文件名置 UTF-8 标志位，Windows 解压后
      「启动.cmd」会变成乱码。脚本会自动自检这一点。
- [ ] 根目录没有 uploader 脚本的重复副本（脚本会自动跳过）

## 七、常见问题

**403 / 超时**：先跑诊断脚本。API 通网页不通是最常见的情况，
脚本路线不受影响。

**422**：仓库已存在 —— 去掉 --create-repo 直接传即可。

**分支不匹配**：脚本会读仓库的 default_branch，
用 --branch 可以强制指定。

**想先私有后公开**：先不带 --public 上传，确认内容无误后
在 GitHub 页面点 Settings -> General -> Danger Zone -> Change visibility。
