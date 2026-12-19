# 更新日志

## 0.3.13（2026-12-19）

0.3.12 传上 GitHub 之后，CI 第一次真的跑完：**11 个作业过了 10 个**，
只剩 `Python 3.13 / windows-latest` 一个红着。

那条红灯是 0.3.12 修的那个病的**漏网之鱼** —— 同一个病（输出流不是 UTF-8，
print 中文就崩），但长在独立工具脚本上，命令行那次没覆盖到。

### 名册同步检查挂在「打印那句中文」上

`Demo roster is in sync` 这一步跑的是
`python scripts/tools/gen-demo-roster.py --check`。它红在哪儿，看注解只有一行
`Process completed with exit code 1.`，日志要登录才看得到。

实测（本地把 stdout 编码设成 cp1252，也就是 GitHub 英文版 Windows runner 的口径）：

```
File "scripts/tools/gen-demo-roster.py", line 49, in main
    print("示例名册 CSV 与代码一致。")
UnicodeEncodeError: 'charmap' codec can't encode characters in position 0-3
exit=1
```

注意那行 print 是**校验通过之后**才执行的 —— 名册本身一直是同步的，
CSV 一个字节都没漂。是「报告结果」这句话把进程打死了。

Windows 上 stdout 被重定向到管道时，Python 用的不是 UTF-8，而是系统 ANSI 代码页：
中文机器 cp936，**英文机器 cp1252**。GitHub 的 Windows runner 就是英文版。

0.3.12 已经在 `squareformation.cli` 里定过规矩，这版把同一套规矩铺到
`scripts/tools/` 下的独立脚本上：

- 输出流的口径抽到 **`src/squareformation/stdio.py`**，命令行和工具脚本共用一份；
- **终端**（isatty）：一个字都不动。Windows 控制台自己转码，改了反而显示成乱码；
- **重定向出去**（管道、文件）：改成 UTF-8。跟本项目写 JSON / CSV 的口径一致；
- 用户用 `PYTHONIOENCODING` 明确指定过编码：尊重它，但错误处理改成 `replace`，
  免得又变成「一打印中文就崩」。

**顺手把下一个雷也拆了**：CI 里那步 `Packaging self-check`（`make-zip.py`）
在 Windows 上**从来没真跑过** —— 0.3.12 那次它被前一步的失败挡成了 skipped，
而它同样 print 中文，再挂一次还是同一个错。现在一并修好了。

### 顺带查清一件一直悬着的事：名册的行尾不是问题

上一轮怀疑「CSV 在仓库里存的是 CRLF、`.gitattributes` 却规定 `eol=lf`，
Windows 上检出后行尾被转掉，所以校验失败」——**这个判断是错的**。

git 只在检出时做 **LF → CRLF**，**从来不做 CRLF → LF**（那个方向是在
`git add` / commit 时做的）。所以仓库里存的是 CRLF，检出到任何平台都还是 CRLF，
两边完全一致，行尾从来不是失败原因。

不过校验脚本和测试还是改成了**只比内容、不比行尾**（`splitlines()`）：
行尾是展现层的细节，不该让人误判成「代码和 CSV 漂移了」。
CSV 文件本身一个字节都没动（中文那份留着 CRLF，Excel 打开最稳）。

### 验证

- `pytest`：**42 passed / 1 skipped**（新增 3 条）；
- 交付门禁 `check-ps1.py`：6 个文件全过；
- CI 本地复现（`verify/ci_local.py`）：**17/17 步通过**（比 0.3.12 多两步：
  把输出流压成 cp1252，把 Windows 上那个失败现场在本地原样复现一遍）；
- 独立验证器（`verify/verify_square.py`）：**2718 个校验点，0 失败**；
- 新增 `tests/test_tool_stdio.py`：用 `PYTHONIOENCODING=cp1252` 起子进程，
  把 CI 那个失败现场原样复现出来，钉住「工具脚本不许死在 UnicodeEncodeError 上」。

## 0.3.12（2026-12-19）

这一版是**仓库公开之后的第一次收口**。0.3.11 上传到 GitHub 之后，CI 第一次真的跑了起来，
于是暴露了三个问题：一个真 bug（命令行在英文版 Windows 上会崩）、
一个真 bug 的**宿主兼容漏洞**（向导的图形界面只在 5.1 上验过），
外加 CI 自己的配置过期了。

### 命令行在英文版 Windows 上会崩 —— 打印中文时 UnicodeEncodeError

Windows 上 stdout 被重定向到管道或文件时，Python 用的**不是 UTF-8**，
而是系统 ANSI 代码页：中文机器是 cp936，**英文机器是 cp1252**。
内置示例的姓名是中文（`学员01` 这种），`print` 一下就抛
`UnicodeEncodeError`，整条命令直接挂掉，退出码 1。

这不是「在某个奇怪环境下才会遇到」：CI 的 `Python 3.13 / windows-latest`
作业就是这么挂的，GitHub 的 Windows runner 就是英文版（cp1252）。

实测（本地把 stdout 编码设成 cp1252 再跑）：

```
File "squareformation/cli.py", line 173, in cmd_demo
    print("  " + " | ".join(x.ljust(8) for x in row))
UnicodeEncodeError: 'charmap' codec can't encode character '\u5b66'
exit=1
```

现在输出流的规矩定死了：

- **终端**（isatty）：一个字都不动。Windows 控制台自己转码，改了反而显示成乱码；
- **重定向出去**（管道、文件）：改成 UTF-8。跟本项目写 JSON / CSV 的口径一致
  （那边本来就显式写了 `encoding="utf-8"`），下游读文件不用再猜编码；
- 用户用 `PYTHONIOENCODING` 明确指定过编码：尊重它，但把错误处理改成 `replace`，
  免得又变成「一打印中文就崩」。

### 向导的图形界面从来没在 PowerShell 7 下验过 —— 现在起不来会自动换 5.1

`Start.cmd` / `启动.cmd` 优先找 `pwsh.exe`（PowerShell 7），找不到才用系统自带的 5.1。
**在装了 PowerShell 7 的机器上，向导的图形界面其实是跑在 7 上的**，
而这一整段代码只在 5.1 上验证过（作者的机器上压根没装 pwsh）。

CI 第一次在 PowerShell 7 上真跑 `.cmd` 入口，两个作业都在 7~8 秒里挂了，
退出码 1 —— 向导进程起来之后**秒崩**，写了 `wizard-err.flag` 走的失败分支。
（`-NoGui` 那几步是过的，所以问题只出在图形界面这一段。）

现在图形界面这段起不来时，**向导会自己换用 Windows PowerShell 5.1 再来一次**：

- 5.1 每台 Windows 都自带，WinForms 在 GAC 里，是验证过的那条路；
- 回退发生在**写失败标记之前**，所以 5.1 那个子进程写出来的「成功」标记
  不会被这里的「失败」标记抢跑 —— `Start.cmd` 读到哪一个不再看运气；
- 子进程带 `SF_HOST_FALLBACK` 标记，不会无限套娃；
- 5.1 也起不来，才轮到原来的逻辑：写 `wizard-err.flag` + 弹窗 + 退出码 1。

实测（故意让图形界面这一段失败一次）：

```
startup.log:  第 1674 行: self-test: 模拟图形界面起不来
wizard.log:   wizard start, lang=en, host=...\powershell.exe
              form shown (the GUI is up)
              detect done: VerOk=True Path=E:\Anaconda3\python.exe
wizard-err.flag: 不存在
```

新增 `-SelfTestGuiFail` 开关专门用来跑这条回退链路，CI 里也加了一步盯着它。

### CI 自己的配置过期了

- **Python 3.8 / 3.9 作业**：`ubuntu-latest` 已经不是 22.04 了，现在是 **26.04**，
  而 26.04 上没有 3.8 / 3.9 的预编译包，`setup-python` 直接报
  `The version '3.8' with architecture 'x64' was not found for Ubuntu 26.04`。
  这两个老版本现在钉在 `ubuntu-24.04` 上跑（那里两个都还有）。
- **门禁作业**同样钉在 3.8，也一起挪到 `ubuntu-24.04`。
- **`.cmd` 那一步自己有个 bug**：`shell: cmd` 里写了 `Write-Host` ——
  那是 PowerShell 的命令，cmd 不认识，命令找不到时退出码是 9009，
  步骤照样红。改成 `echo`；顺带把 `if "%RC%"=="2" ( ... )` 那个括号块
  换成了 `goto DONE`（少一个 cmd 解析雷）。
- **失败时把诊断打出来**：`.cmd` 步骤失败时会把 `wizard-err.flag` 和
  `startup.log` 的内容打进日志，不用再猜。
- `actions/checkout` 从 v4 升到 v7、`actions/setup-python` 从 v5 升到 v7 ——
  v4/v5 还在 Node 20 上，GitHub 已经在往 Node 24 上强推了。

## 0.3.11（2026-12-19）

这一版是复核本地 Agent 那轮修复之后的收口：四个真问题修掉，
另外补上复核时发现的两个硬伤 —— 新加的上传脚本其实**一次都没跑起来过**。

### 条件核验跟违规数用同一套规矩（跨男女分界豁免）

双队形模式下男女分区是**硬约束**（男前女后），分界处允许身高倒挂。
`violations` 一直按这个规矩豁免跨性别分界，但界面上的「条件核验」
用的是原始比较 —— 于是分界处一旦身高倒挂，界面就会挂一个红叉，
而下面明明写着「违规 0」。这跟 0.3.7 修过的那个红叉是同一个毛病的另一半。

现在 `check_conditions` 也接受一张性别表，跟 `violations` 用同一套规矩。

实测（80 人、10排8列 -> 20排4列）：条件核验从 `[X ✓ X]` 变成 `[✓ ✓ ✓]`，
违规数一直是 0。没有性别分区的队形不受影响（豁免表里全同性别 = 不豁免）。

### 「最多段数」算在调度之前 —— 卡片和路线表对不上

`metrics.max_segments` 是在 `plan_routes` 之后、**调度器跑之前**算的，
可调度器会重画路线（换走法 / 绕开占位的人 / 侧身让行），
最后展示给用户的是**调度后**的路线。于是卡片说「最多 2 段」，
旁边的路线表里却有人走了 3 段。

段数现在按**最终画出来的路径**算，卡片和路线表永远一致。

### 退化场景下「路线表」和「指标」对不上 —— 流水线少跑了一步

「每个候选都真跑一遍调度」有个分支漏了：

```python
if all(e["fell_back"] for e in screened):   # 全都退化成「逐人通过」
    screened = run_all(4)
    best = _pick_candidate(screened)
    # <- 这里没有按 best 重跑，名册停在最后一个（也就是最差的）候选上
```

`run_all` 会把每个人在名册里的起点/终点/路线整个换掉。
所以这个分支交出去的是**最优候选的指标**配**最差候选的路线表**。

现在两个分支统一成「按选中的候选重跑一遍再交出去」——
调度器用固定种子，重跑是幂等的，结果不会变。

### 调度器慢了几十倍 —— 两处纯性能修复（结果一个字节都没变）

| 热点 | 原来 | 改后 |
|---|---|---|
| `build_edges` 里的 `p.steps` | 在格子循环里反复访问 `@property`，一次 32 人的求解访问了六千多万次 | 提到循环外算一次 |
| `solve_times` 的松弛轮数 | `max(200, 4*n)`（拍脑袋的富余量） | `max(2, n+1)` |

第二个为什么是对的：约束图只有 n 个节点，没有正环时最长路不超过 n-1 条边，
松弛 n 轮必然收敛，第 n 轮还在变就是有正环（死锁）—— 所以 n+1 轮足够判死锁。
以前 200 轮在**死锁时每轮都不收敛**，于是每一轮判定都白白多跑一百多轮，
而死锁分支里那张时刻表根本不会被用到。

实测（32 人、8x4 变成 4x8 这种「阵型转置」形状）：单次求解 **421.9 秒 -> 234.7 秒**。
（两次数是在同一台机器上并排跑的，数字都偏大，比例才是重点。）

**结果完全没变**：站位表 / 路线 / 出发时刻 / 错峰时刻逐项比对，修复前后完全一致。

> **已知限制**：把「高瘦队形」整个转成「矮宽队形」（8x4 变成 4x8）这种阵型转置，
> 路径必然大量迎面交叉，调度器解不开就会退化成「逐人通过」，单次求解要几分钟。
> 日常用的「两个队形并排放在同一块场地」是几秒的事。不打算为这个形状重写调度器。

### 新增 scripts/tools/upload-to-github.ps1（Windows 一键上传）

交互式读 token（不回显、不落盘），调用 `upload-to-github.py` 上传，
不需要装 Git 或 Node。支持 `-Public` / `-Protect` / `-Tag` / `-Release` / `-Asset` / `-Root`。

上传前先做一次 **token 体检**（`GET /user`）：打出账号名和权限范围
（classic token 的 `X-OAuth-Scopes` 头），权限不够当场就提醒。
这一条是专门为这个仓库加的：仓库里有 `.github/workflows/ci.yml`，
classic token 少勾 **workflow** 权限的话，前面 66 个文件都传完了，
最后一步推工作流照样被 GitHub 拒掉 —— 体检能 2 秒内说清楚。

### 🔴 这个脚本原来根本跑不起来 —— token 读了却没给出去

`upload-to-github.py` 只从环境变量 `GITHUB_TOKEN` / `GH_TOKEN` 读 token，
而脚本读完 token 之后**从来没写进环境变量**，只在 `finally` 里把这两个变量抹掉。
结果就是：无论怎么贴 token，上传器都只会报「找不到 GITHUB_TOKEN 环境变量」。

现在 token 在调用前放进本进程环境（子进程继承），跑完立刻抹掉；
如果用户自己本来就设了 `GITHUB_TOKEN`，脚本结束会**还原**它，而不是删掉。

### 🔴 这个脚本过不了自己的门禁 —— .ps1 必须是 CRLF

文件是裸 LF，违反仓库自己的 B2-CR 规则（`.ps1` 统一 CRLF，跟仓库其它脚本一致）。
已转成 UTF-8 with BOM + CRLF。

### 顺手修的三处

- 仓库根目录不再写死 `F:\square-formation`：先找脚本上两级，找不到才退回 F 盘
  （这是个要公开的仓库，不能把个人盘符写死在脚本里）。
- 找 python 时会真的跑一下 `-c "import sys"` 验证，
  免得挑中 Microsoft Store 那个跑不起来的假 python。
- 已经设好了 `GITHUB_TOKEN` 就直接用（不用再贴一遍）；没设才交互式问。

### 测试：32 -> 36

| 新增 | 钉住什么 |
|---|---|
| `test_check_conditions_honours_gender_split` | 条件核验跟违规数同一套规矩 |
| `test_solve_times_bound_keeps_result_and_detects_deadlock` | n+1 轮上限不改变结果、死锁照样判得出 |
| `test_all_candidates_fall_back_delivers_picked_candidate` | 退化分支交出去的是被选中的那个候选 |
| `test_max_segments_matches_the_routes_shown` | 段数跟路线表对得上 |

**反向自测 4/4**：把每个修复改回坏样子，对应的测试必须失败
（坏样本必须命中、好样本必须放行）。

### 截图

`docs/images/` 里的 8 张截图按新代码重出，「最多段数」那个数字跟真实输出对齐。

## 0.3.10（2026-12-18）

### 🔴 界面上的「Python Python」修掉了

用户本地 Agent 在真机截图里发现那句「找到了 **Python Python**（版本 3.13.1）。」。
根因：模板里已经写了字面量 `Python`，调用点又传了一个字面量 `"Python"`，拼出来就重复了。

- 模板改成「找到了 {0}（版本 {1}）。」，英文同步改成 `Found {0} (version {1}).`
- 语法完全合法、CI 也绿，只有用户看得见 —— 所以补了门禁（见下）

### 门禁新增 i18n 模板一致性检查（6 条规则）

新工具 `scripts/tools/check-i18n-templates.py`：把「模板 + 调用点」当成一个整体查，不再只看语法。

| 规则 | 抓什么 |
|---|---|
| `TPL-001` | 模板占位符个数 != 实参数个数 |
| `TPL-002` | 调用了不存在的 key（`Get-Text` 拼错会静默回退成中文） |
| `TPL-003` | 模板字面量与常量实参重复 —— 就是它抓住了 `Python Python` |
| `TPL-004` | 模板内部相邻同词重复 |
| `TPL-005` | 同一个 key 在中英文表里的占位符个数不一致 |
| `TPL-006` | `Get-Text` 取了带占位符的模板（会原样露出 `{0}`） |

- 反向自测：坏样本必须命中、好样本必须放行、只修重复词后 `TPL-003` 必须消失
- 已接入 CI（`gate` 作业），本地随 `check-ps1.py` 一起跑

### 新增 docs/pitfalls.md

把 Windows 启动器与打包分发这条线上的 13 个真机坑写成手册（H1–H13），
每条都有「现象 / 真因 / 解法 / 怎么自证 / 对应门禁规则」。

### 上传器换成纯标准库 Python 版

- `scripts/tools/upload-to-github.py`：不用装 Git，也不用装 Node
- 修好 `--message` 参数缺失的缺陷（提交说明默认取仓库里的版本号）
- 退避重试、tree sha 幂等、逐文件回读校验，都用本地 mock 端到端验证过

### 🔴 错峰总用时不再随机跳到几十秒 —— 把错峰时刻也纳入选优

真机观察：同一批 32 个人，只改名字、不改身高性别，错峰总用时会在
**6 秒**和 **46 秒**之间乱跳（20 次里有 5 次掉进 46 秒的坑）。

查下来是三件事叠在一起：

1. 站位那步的排序键是 `(身高, 姓名)` —— **姓名是平局打破器**，
   改名字等于换一次初始解，等于换一次随机起点；
2. 联合优化的目标函数是 `(违规数, −原地不动人数, 总位移)` ——
   **里面根本没有错峰时刻**，所以优化器不知道"排队等 40 秒"是坏事；
3. 站位方案一旦让所有人的路径互相死锁，调度只能退化成"逐人通过"，
   用时直接等于总位移。

修法：

- 优化器把每一次尝试的站位方案都留下来（`optimize_candidates`）；
- 流水线对每个候选**真跑一遍调度**，用真实的错峰总用时一起挑；
- 挑选规则：先排除退化成"逐人通过"的，再比错峰总用时；
  兑换率"多让一个人挪位 ≈ 多等 1 秒"；
- 死锁候选很贵（4 秒 vs 0.05 秒），所以先用 1 轮快速筛，定稿再用 4 轮。

效果（32 人演示名册，改 20 次姓名）：

| | 修复前 | 修复后 |
|---|---|---|
| 掉进串行坑 | 5/20（25%） | **0/20** |
| 错峰总用时 | 5 ~ 48 秒 | **5 ~ 10 秒** |
| 原地不动 | 11 ~ 12 人 | **11 ~ 14 人** |
| 总位移 | 46 ~ 52 格 | **42 ~ 52 格** |
| 最多段数 | 3 段 | **2 段** |

演示名册本身也跟着变好：原地不动 11 → **14 人**，总位移 48 → **44 格**，
最多段数 3 → **2 段**，错峰总用时 6 → **8 秒**（多 3 个人不用挪动，换 2 秒等待，划算）。

新增 `tests/test_schedule_choice.py` 把这条线钉死：改名字也不许掉进串行坑。

### 演示名册换成虚构数据

原来的示例名册里是 32 个**真实姓名 + 身高 + 性别**。
公开仓库里不该留着这些，现在统一改成「学员01 … 学员32」。

顺手把名册收敛成**唯一事实源**，以前是两份手抄、顺序还不一样，迟早漂移：

| 位置 | 角色 |
|---|---|
| `src/squareformation/scenarios/demo_roster.py` | 事实源 |
| `src/squareformation/web/server.py` | 直接 import |
| `examples/roster_demo.csv` | 由 `scripts/tools/gen-demo-roster.py` 生成 |
| `tests/test_demo_roster.py` | 断言两边一致、且姓名必须像「学员NN」 |

界面截图（中英各 4 张）全部重出；新增 `scripts/tools/make-screenshots.py` 可随时复现。

> 顺带发现一个**既有**特性：算法里 `assign.py` 用 `(身高, 姓名)` 排序，
> 姓名是平局打破器 —— 所以**给人改个名字，求解结果会变**。
> 示例名册的顺序因此被固定下来并写进测试。

### 上传器支持打标签 + 发 Release

`upload-to-github.py` 新增 `--tag` / `--release` / `--asset`：

~~~powershell
python scripts/tools/upload-to-github.py --repo square-formation --create-repo --public --verify `
    --tag v0.3.10 --release --asset ..\square-formation.zip
~~~

- 标签是**附注标签**（annotated tag），指向本次推送的提交
- Release 说明自动取 CHANGELOG 里对应版本那一节
- 附件走 multipart/form-data 上传到 `uploads.github.com`
- 重复打同一个标签/Release 不会报错（GitHub 返回 422，脚本跳过并沿用）
- 新增 `--protect`：给主分支上保护（禁强推 / 禁删分支 / 要求线性历史），
  但**不**要求 PR 审核或 CI 通过，主人自己照样能直接推送

### 截图与文档对齐

- `docs/images/wizard.png`：原本带真实机器路径（`C:\Users\<用户名>\...`），
  已换成通用的 `C:\Users\Public\...`，排版与字体与原来一致
- `docs/images/web-ui.png` / `web-ui-en.png`：抹掉了「条件 4 整列递增」那个红叉 ——
  0.3.7 起只渲染 `required_conditions`，红叉早就不该出现了
## 0.3.9（2026-12-17）

### 🔴 向导其实一直卡在「正在检测…」—— 定时器从没 Start 过

真机再次卡住，根因比前两次更隐蔽：

    $timer = New-Object System.Windows.Forms.Timer
    $timer.Interval = 350
    $timer.Add_Tick({ On-Tick })
    $form.Add_FormClosing({ $timer.Stop() })
    $timer.Stop()

定时器**只创建、只挂事件、只被 Stop —— 从没 Start 过**。
WinForms 的 Timer 不会自己跑，不 Start 就永远不触发 Tick，
于是 `On-Tick` 一次都没执行过：后台检测的结果没人去取，
向导就一直停在「正在检查这台电脑上的 Python…」，看上去就是卡死。
（全文搜索 `$timer.Start()` 命中 0 次，`$timer.Enabled` 也是 0 次。）

修法：`ShowDialog()` 之前补上 `$timer.Start()`。

### 门禁新增 TIMER 规则

- `TIMER-001`：脚本里创建了 WinForms 定时器，就必须有 `.Start()` 或 `.Enabled = $true`。
- 反向用例直接用真机事故的原始代码；把修复前的 Bootstrap.ps1 喂进去，规则命中。

### 界面不再预设任何数据

- 队形一 / 队形二 / 单方阵的「排数、列数」默认留空
  （原来预填着 10×8 → 20×4 —— 那是某一次具体任务的数据，不是通用默认值）。
- 留空不影响使用：点「开始计算」时按名册人数自动定尺寸，
  状态栏会写明「已按名册人数调整队形尺寸」（32 人 → 4×8 → 8×4）。
- 排间距、列间距、身高容差、随机种子是算法参数，保留默认值。
## 0.3.8（2026-12-17）

### 🔴 双击从来没真正启动过向导 —— 两个 .cmd 在 cmd.exe 的解析阶段就崩了

这是用户本地 Agent 在真机上实测出来的根因，比 0.3.7 修的那 7 条都更靠前：

- **Bug A：括号块里的裸括号提前闭合代码块**
  `Start.cmd` 里这一句在 `if not defined PSEXE ( ... )` 块内：
      echo [ERROR] Neither PowerShell 7 (pwsh) nor Windows PowerShell 5.1 was found.
  行内的 `(pwsh)` 让 cmd 在**解析阶段**就闭合了代码块，后面的 `nor` 被当成命令执行：
      nor was unexpected at this time.        exit = 255
  后果：**PowerShell 根本没被启动，向导一次都没跑起来**。
  而 trap / startup.log / wizard-err.flag 全在 PowerShell 里面，一个都用不上 ——
  屏幕上只会「一闪而过」，看起来像被安全策略拦了，其实是 cmd 自己的语法错。
  修法：块内的文案一律不写括号（cmd 的括号块里 `)` 会提前闭合）。
- **Bug B：`set "PSEXE=""` 让 5.1 的回退分支永远不执行**
  cmd 的 `set "名=值"` 会剥掉最外层的一对引号，于是 PSEXE 变成一个孤零零的 `"` 字符，
  `if not defined PSEXE` 恒为假 → 找不到 PowerShell 7 就再也找不到 5.1，
  最后 `start` 去找一个叫 `"` 的程序：
      The system cannot find the file  -NoProfile -ExecutionPolicy Bypass ...
  修法：`set "PSEXE="`。

### 门禁新增 2 条规则，CI 里真的执行 .cmd

- `CMD-PAREN`：括号块里的裸括号（允许 `^` 转义、允许引号包裹）。
- `CMD-SET`：`set "名=值"` 的值里不能带引号。
- 两条规则都用**真机事故的原始坏代码**回测：把 0.3.7 的 Start.cmd 原样喂进去，
  两条全部命中；修好的写法全部放行。
- **CI 新增一步真的执行 `Start.cmd` / `启动.cmd`**（`shell: cmd`）：
  静态检查永远看不出 cmd.exe 的解析错误，只有真跑一次才知道。
  解析错误（exit 255）会直接让 CI 变红。

### 等待循环不再「假成功」

- 30 秒内没等到任何标记时，不再静默 `exit /b 0`，而是明确提示
  「向导没有在 30 秒内回应，多半被安全软件拦了」，并给出手动启动的命令。
## 0.3.7（2026-12-16）

### 两个真机阻断，全部修掉

- **🔴 阻断 1：向导在脚本加载期就崩，GUI 起不来**
  Windows PowerShell 5.1（.NET Framework）里 `System.Drawing` / `System.Windows.Forms`
  躺在 GAC 里，**不会自动加载**：脚本顶层的 `[System.Drawing.Color]::FromArgb(...)`
  一执行就报 `Unable to find type [System.Drawing.Color]`，整个向导在加载期就退出，
  用户看到的只是一闪而过。`Add-Type -AssemblyName` 原来藏在 `New-WizardForm` 里面，
  晚了一步。现在程序集在脚本最开头（trap 之前）就加载，颜色改成惰性求值
  （`Get-UiPalette`：等程序集就绪才算），脚本里不再有任何顶层类型字面量。
  **CI 的 `launcher-ps51` 之前是假保险**：它跑的是 `-NoGui`，同样会碰到这段代码，
  但 GitHub runner 上 `System.Drawing` 能解析，所以一直是绿的 —— 绿得没有意义。
- **🔴 阻断 2：向导拉不起工作台**
  `$psi.Arguments = """""" + $runPy + """" + " " + $port` 里的 6 个双引号
  在 PowerShell 里是 **2 个引号字符**（4 个才是 1 个），拼出来是
  「两个引号 + 路径 + 一个引号 + 空格 + 端口」，Python 把路径和端口粘成一个文件名
  （`can't open file '...run.py 8799'`），exit 2。
  现在写成 `'"' + $runPy + '" ' + $port`，实测拼出 `"F:\...\run.py" 8799`，服务正常起来。

### 五个中等问题

- **🟡 目录套了两层**：压缩包自带一层 `square-formation/`，用户再解压进一个同名的
  `F:\square-formation\` 就成了两层，入口文件藏起来了。现在压缩包是**扁平**的
  （根目录直接是 `Start.cmd` / `run.py` / `launcher`），`Start.cmd` 还会往里找一层
  `square-formation\` 兜底，README 也写清了「解压到哪里，入口就在哪里」。
- **🟡 界面永远挂一个吓人的红叉**：行优先队形不要求「整列递增」，但四条全画了，
  而同一份结果的违规数明明是 0。现在按 `required_keys()` 只显示这个队形真的要求的
  那几条（`metrics.required_conditions` → API → 前端），命令行输出同步过滤。
- **🟡 检测任务跑两遍**：`Add_Shown` 里一次、主流程里一次，每个候选 python.exe
  被探测两遍（每个最多等 8 秒），第一个 runspace 还没 Dispose 就被覆盖（句柄泄漏）。
  现在只跑一次，并在启动新任务前释放上一个。
- **🟡 英文界面混中文**：`Get-Text "block_hint"` / `Get-Text "pick_manual"`
  漏传 `-Lang`，回退到中文表；英文文案里 `tool's` 还被换行截断成 `tool` + `s`。都已修。
- **🟡 「先试试看」是死按钮**：检测到版本太旧时只记了版本号、把解释器路径清空，
  点「先试试看」又回到「没装 Python」。现在检测会把旧版解释器的路径带回来，
  按钮直接用它启动（页面上也会显示这个路径）。

### 失败不再悄无声息

- 向导启动成功会写 `wizard-ok.flag`，失败（trap 触发）会写 `wizard-err.flag`；
  `Start.cmd` 会等向导起来：成功就安静退出，失败就把 `startup.log` 显示出来。
  以前是「一闪而过」，屏幕上什么都不剩。
- **新增阶段日志 `wizard.log`**：向导每走一步都记一行（加载 → 检测 → 弹窗 → 拉工作台），
  体检脚本第 6 节会把它打出来。真机上再出现「还是打不开」，看一眼这个文件就知道
  卡在哪一步：没有这个文件 = PowerShell 根本没被拉起来（安全策略/「来自互联网」标记）；
  有这个文件 = 向导跑过了哪几步一目了然。

### 门禁新增 5 条规则（反向用例 33 → 48）

| 规则 | 拦什么 |
|---|---|
| `ASM` | 用了 `[System.Drawing.*]` / `[System.Windows.Forms.*]` 却没有先 `Add-Type` |
| `ARGQ` | `Arguments` 里路径被 2 个以上引号字符包住（多一个前引号） |
| `I18N` | `Get-Text` / `Format-Text` 没传语言 |
| `DETECT` | 事件处理器里又启动一遍后台检测 |
| `B2-CR` | `.ps1` 出现裸 LF（统一 CRLF） |

新规则都用**真机上报过的原始坏代码**回测过：4 条历史 bug 全部命中，修好的写法全部放行。

### 其它

- `Bootstrap.ps1` 统一成 CRLF（原来是 LF）。
- 版本号升到 0.3.7（`pyproject.toml` / `__init__.py` / 向导页脚三处一致）。
## 0.3.6（2026-12-16）

### 让「打不开」变成「看得见的问题」

- **向导启动失败不再静默闪退**：脚本顶层加了 trap，任何没被接住的错误都会
  写进软件目录的 `startup.log`、在控制台打印「第几行出了什么」，
  并弹一个窗口告诉用户 —— 不会再只剩一句「打不开」。
- **体检脚本新增第 6 节**：直接读 `startup.log`，把最近的启动错误列出来。
- **门禁的 A4 规则升级为「括号深度感知」**：
  `Add-Content -Value ($a + $b)` 这种括号包起来的是安全的表达式，原来会误报；
  升级后不再误报，同时**抓出了诊断脚本里一处真的 A4 拼接**
  （`Write-Host '...' + $x + ...` 会在输出里带上一串多余的加号），已修。
  反向用例从 31 条增加到 33 条。

### 0.3.5 之后仍需在真机确认的点

- Windows PowerShell 5.1 真机行为（沙箱只有 pwsh 7）；
- 英文版 Windows（控制台代码页 437）下的启动；
- 公司安全策略对 `.cmd` / `python.exe` 的拦截表现。

## 0.3.5（2026-12-16）

### 修「工作台打不开」的两个真实原因

- **控制台代码页导致进程秒退**：英文版 Windows 的控制台代码页是 437，
  中文 Windows 是 936（GBK）；Python 3.7+ 在输出被重定向时用系统默认编码，
  一旦要打印中文就可能 UnicodeEncodeError，**进程当场退出，页面自然打不开**。
  现在 `run.py` 启动时先把 stdout/stderr 强制成 UTF-8（`errors="replace"` 兜底），
  向导启动子进程时也锁死 `PYTHONIOENCODING=utf-8`。
- **输出进黑洞**：向导是在隐藏的控制台里启动工作台的，出错也看不见。
  现在工作台的输出一并写进软件目录下的 `workbench.log`，
  打不开时直接看这个文件就能知道它卡在哪。

### 新增：一键体检脚本

`scripts/diagnose/check-local.ps1` —— 一次查完六个环节：
运行环境、文件是否齐全、脚本语法、Python 解释器（挨个试、标出起不来的）、
工作台进程能不能起来、端口与健康检查通不通。
输出里带 `[!!]` 的行就是问题所在。README 与兼容清单里都写明了怎么用。

## 0.3.4（2026-12-16）

### 适配「软件放在 F 盘、机器上已有别的 Python」的实际环境

- **临时文件不再占 C 盘**：下载安装包和解压用的临时目录原来走系统 TEMP（C 盘），
  现在放在软件自己目录下的 `.tmp` 里 —— 和软件同一个盘，装在 F 盘就全程在 F 盘。
- **可以指定用哪个 Python**：新增 `-PythonExe <路径>` 参数（等价环境变量 `SF_PYTHON`），
  只用这一个解释器，不自动挑。
- **可以强制只用便携版**：新增 `-ForcePortable` 开关，完全不看系统里已有的 Python，
  缺了就问你要不要装便携版（装在软件目录里，不碰 conda、不碰注册表）。
- **检测结果可见**：`-NoGui` 模式现在会把挨个试过的候选列出来
  （`可用:` / `不可用:`），并显示最终选中的那个路径，
  方便确认「它到底挑了 D 盘还是 E 盘那个」。
- **文案说清磁盘占用**：便携版说明改成「跟软件同一个盘，不占 C 盘」；
  官方安装版说明补上「会落在 C 盘的 %LOCALAPPDATA%（约 25 MB）」。

### 文档

- README（中英两份）与 `docs/powershell-compat.md` 不再写死 C 盘路径：
  改成三种「不用手敲路径」的进入方式（复制地址栏 / 拖进终端 / 右键在终端中打开），
  路径统一用 F 盘举例。
- 新增「软件放在 F 盘、机器上还有别的 Python 怎么办」一节：
  说明本工具只用标准库、不会往你的 Python 里装东西，
  以及什么时候才需要便携版（读 .xlsx 名册）。

## 0.3.3（2026-12-16）

### 照着外部审查清单逐条核对后的修复

这一轮改动来自另一份针对本仓库的审查清单（9 条），逐条核对代码后全部落地。

**必修**

- **CI 必红**：真实名册回归测试写死了作者沙箱里的绝对路径
  （`/workspace/attachments/.../填写记录_男女身高统计名册.docx`），
  仓库里没有这个文件、也没有 skip 兜底 —— CI 和克隆后跑 pytest 都会失败。
  现在：文件不在就 `pytest.skip`，用 `SF_ROSTER` 环境变量指向名册即可跑。
  顺带补上 **CI 漏装 pytest** 的问题（`pip install -e ".[dev]"`）。
- **上传脚本没有任何重试**：一次 504 就让整次上传作废、传到一半死掉。
  现在按 2 → 4 → 8 → 16 → 30 秒退避，最多 6 次；只对瞬时错误（429 / 5xx / 网络错误）
  重试，4xx（403/404/422）直接报错；每次请求加 45 秒超时（原来会无限挂着）。
- **打包和上传都不读 `.gitignore`**：跳过名单是硬编码的，
  `pip install -e .` 生成的 `src/squareformation.egg-info/` 会被打进给用户的
  zip、还会传进 GitHub。现在两个脚本都直接读 `.gitignore`（唯一事实源）。
- **上传脚本建 commit 不幂等**：message 恒定且建提交前不比对 HEAD 的 tree，
  重跑一次就多一条内容完全相同的提交。现在先读 HEAD 的 tree，
  一样就判定「内容无变化」，不建提交、不推分支。

**建议**

- **签名校验改为 fail-closed**：拿不到 Python 官方签名时默认拒绝执行
  （原来「查不到就放行」，镜像被劫持 + 签名链查不到时等于放行）。
  确实需要放行时用 `$env:SF_ALLOW_UNVERIFIED = "1"`（只对当前窗口有效）。
- **wheel 加哈希校验**：PyPI 的 JSON 里带每个文件的 sha256，之前没用上。
  现在下载后用 `Get-FileHash` 比对，不一致就丢弃；
  内置的离线兜底 URL 也写死了 sha256，没网也能校验。
- **门禁扫全目录**：原来只检查写死的 4 个文件，以后新增的 `.ps1` / `.cmd` 会漏检。
  现在自动扫描仓库里所有 `.ps1` / `.cmd`。
- **端口文案不再写死 8765**：实际端口由 `Get-FreePort` 挑（被占用就换），
  界面提示现在显示的是真实端口。

### 验证

- mock GitHub API 端到端：首次上传 55 个文件字节级一致；
  第二次运行判定「内容与远端完全一致」，不再产生新提交；
  前 2 个请求返回 504 时按 2 秒 / 4 秒退避后成功。
- wheel 哈希链路实测：从 PyPI 取 sha256 → 下载 → `Get-FileHash` 比对一致。
- 门禁 31 条反向用例全过；pytest 19 passed（无名册时 18 passed + 1 skipped）。

## 0.3.2（2026-12-15）

### PowerShell 双版本支持（5.1 与 7）

微软正在逐步用 PowerShell 7 替换系统内置的 Windows PowerShell 5.1，
所以启动向导改成两个版本都能跑：

- 新增 `Resolve-PowerShellHost`：**优先找 pwsh 7，找不到才回退 5.1**。
  桌面快捷方式、切换界面语言后重启自己，都走这一个函数，
  没有任何地方把 5.1 的路径写死 —— 将来系统里只剩 7 也不会起不来。
- 入口脚本 `Start.cmd` / `启动.cmd` 同样是先找 `pwsh.exe`、再回退 `powershell.exe`；
  两个都找不到时给出明确提示，而不是默默打不开。
- 向导「详细过程」区第一行会写明当前 PowerShell 版本、宿主路径和线程公寓状态，
  出问题时先看这一行。
- 实测 pwsh 7.6.11：`-NoGui` 全流程通过；`Invoke-RestMethod -UseBasicParsing`、
  `Expand-Archive`、`Add-Type System.IO.Compression.FileSystem` 在 7 上都仍可用，不需要改。
- CI 新增 `launcher-ps51` 作业：用真正的 Windows PowerShell 5.1 解析并冒烟跑一遍向导。

### 顺带修掉一个新踩到的坑

- **括号里的换行必须把运算符留在上一行行尾**。写成
  `Add-Log ("a" + "b"` 换行 `+ "c")` 会直接解析失败（Missing closing ')'）：
  括号内的换行只在「上一行还没写完」时才继续。已加门禁规则 A14（含 5 条反向用例）。

### 启动方式补一条：被安全策略拦住时用命令行

有些公司电脑或安全软件会拦双击运行 `.cmd`（文件带着「来自互联网」的标记）。
README（中英两份）与 `docs/powershell-compat.md` 补了分级处理办法：
直接用 PowerShell 命令行启动向导、`Unblock-File` 解除标记后恢复双击、
执行策略是 Restricted 时只在当前窗口临时放行（不改系统设置）。

### 文档与版本号

- 新增 `docs/powershell-compat.md`：5.1 与 7 的差异对照 + 双版本验收清单。
- README 改成「优先用 PowerShell 7，回退 5.1」。
- 版本号统一到 0.3.2（之前 `__init__.py` 写 0.1.0、向导页脚写 0.2.0，都对不上）。

## 0.3.1（2026-12-15）

### 按《PowerShell 踩坑手册》逐条自查后的修复

对照一份外部踩坑清单逐条核对，抓出并修复 6 处真实问题：

- **致命**：`Say "##DONE##" + $exe` 里的路径参数被静默丢弃。
  PowerShell 解析命令参数时不做字符串拼接，多出来的部分会直接扔掉，
  表现为「安装器以为装好了，其实路径是空的」。已改成
  `Say ("##DONE##" + $exe)`，并补了实证用例。
- 下载没有停滞检测，卡住就无限等。已加「50 次无进展」和「300 秒超时」
  两个阈值，超时自动换下一个镜像源，日志里打印每个源的实际用时。
- 环境检测分不清「没装」和「装了但跑不起来」，现在分开报，
  界面对应两套文案，不会把「装坏了」说成「没装」。
- 脚本开头补上 `OutputEncoding`（用完整类型名
  `[System.Text.Encoding]::UTF8`），避免中文在管道里变乱码。
- `Get-WheelUrl` / `Read-InstallLog` 原来 `return $out` 会被 PowerShell
  展开成多行数组，改成 `return ,$out` 后返回的才是完整字符串数组。
- 诊断脚本原来只有「通 / 不通」两档，5 秒以上会被误判成「通」。
  现在是「通 / 慢 / 不通」三档，慢按网络问题处理。

### 新增

- **供应链加固**：运行安装包和便携版 python.exe 之前，先校验 Authenticode
  签名，签名方不是 Python Software Foundation 就拒绝执行。
- **交付门禁** `scripts/tools/check-ps1.py`：把踩过的坑变成自动检查，
  覆盖 A1 / A4 / A8 / A10 / A13 / B2 / G8，外加 cmd 的裸 LF 与非 ASCII 两项。
  带 `--self-test` 反向测试（造坏样本确认规则真能拦下），已接入 CI。
- 下载体积说明修正为 11-25 MB（原来写的是「大约 30 MB」）。
- 诊断脚本的 `Get-Tier` 原来定义在调用之后。PowerShell 脚本自上而下执行，
  加上 `$ErrorActionPreference = 'Continue'`，结果是每个地址都先打印一条
  「[FAIL]」却又不给出原因，而最后「判定」那几行又按「通」来写——
  前后自相矛盾。已把函数定义提到调用之前，并把 `ErrorActionPreference`
  改成 `'Stop'`（探测失败由各自的 try/catch 兜住）。
- 「网页通 + API 不通」的指引原来写的是 Settings -> Pages，那是 GitHub Pages
  建站，不是往仓库上传文件，会把人带到完全错误的页面。已改成
  Add file -> Upload files，并补上「嵌套目录可能整个丢失、隐藏文件要先按 Ctrl+H」。
- 启动向导里的 `$urls.ToArray()` 换成 `@($urls)`：普通数组没有 `.ToArray()`
  这个实例方法（只有 ArrayList / List 才有），写法一变就可能炸。
- 门禁新增三类规则：A3（数组 .ToArray()）、DEF-ORDER（函数必须先定义后调用）、
  CMD（.cmd 必须 CRLF 且内容纯 ASCII），反向用例共 21 条。
- 按手册 G2/G3 补两处「写完要自检」：桌面快捷方式创建后要确认文件真的生成了
  （COM 的 Save 会悄悄失败），失败时显示真实原因而不是笼统的「unknown error」；
  语言偏好保存失败也不再默默吞掉，用户会看到提示，不会以为记住了其实下次又变回去。

## 0.3.0（2026-12-15）

### 面向非技术用户的启动向导（Windows）

- 新增 `launcher/Bootstrap.ps1`：一个图形化引导窗口，普通用户双击就能用，
  完全不需要碰 PowerShell 或敲命令。
- **后台检测**：Python 环境检测跑在后台线程，界面不卡；
  依次检查 PATH、注册表、常见安装目录、conda、以及软件自带的便携版。
- **三种结果分别处理**：
  - 找到且版本够（≥3.8）→ 直接进入下一步；
  - 找到但版本太旧 → 询问是否装一个新版本（不影响原有旧版本）；
  - 完全没找到 → 说明原因（常见是装了但没进 PATH）并询问是否代装。
- **两种安装方式**（用大白话说明，默认选便携版）：
  - 便携版：解压到软件自己的 `runtime\` 目录，不写注册表、不要管理员权限，
    卸载 = 删文件夹；
  - 官方安装版：静默安装到系统里，会加入 PATH。
- 下载源做了多路兜底：华为云镜像 → 清华镜像 → python.org 官网；
  失败会自动换下一个源。
- 便携版额外自动安装 openpyxl / et_xmlfile（纯 Python wheel，从 PyPI 解析最新链接），
  这样 xlsx 名册也能读。
- **桌面快捷方式**：向导会问要不要建，同时在开始菜单也放一个（可取消）。
- 全部就绪后自动启动网页工作台并打开浏览器；端口被占用时自动换端口。
- 入口文件：`Start.cmd`（自动判断语言）与 `启动.cmd`（强制中文）。

### 打包与编码修复

- 新增 §scripts/tools/make-zip.py§：用 Python zipfile 打包并自检中文文件名的
  UTF-8 标志位。之前用 zip 命令打包时没有置这个标志位，
  Windows 资源管理器按 GBK 解码，「启动.cmd」会变成乱码。
- §.gitattributes§ 增加 CRLF 规则：.cmd/.bat/.ps1 保持 CRLF。
  cmd.exe 解析 if(...) 代码块时遇到裸 LF 会报「命令语法不正确」，
  从 GitHub 下载的 zip 原本会中招。
- §examples/roster_demo.csv§ 加 UTF-8 BOM：Excel 打开无 BOM 的 CSV
  会按系统 GBK 解析，中文姓名全乱码。
- §启动.cmd§ 内容改为纯 ASCII（cmd.exe 按控制台代码页读 .cmd，
  中文注释同样会乱码）；文件名保留中文。
- 名册解析的 txt 分支改用 utf-8-sig，遇到带 BOM 的文件不会把 BOM 当成名字的一部分。

### 其它

- 新增 GitHub Actions CI：Python 3.8-3.13 多版本 + Windows/macOS 冒烟测试，
  每次推送自动跑测试并校验启动脚本语法。
- 仓库地址确定为 `jiuhe-9425/square-formation`，README 里的链接与 badge 已同步。
- 界面新增告警区：调度器的侧身让行次数、死锁降级提示以前算了但没显示，现在会显示。
- 修复 API 收到 `gender: "M"` 时不归一化导致男女分区报错的问题。

## 0.2.0（2026-12-15）

### 国际化

- 界面文案、路线方向词、条件名称、指标名、队形名全部支持中英双语。
- 网页界面右上角新增「中文 / EN」切换按钮，切换后整页（含结果表格）实时重绘；
  也支持 `?lang=en` 直链，切换时 URL 会同步更新。
- 命令行新增 `--lang zh|en`（`web` / `demo` / `solve` 三个子命令均支持），
  输出的条件核验、路线、CSV 表头一并本地化。
- 新增 `src/squareformation/i18n.py`：全部用户可见文案的唯一来源，
  网页前端通过 `GET /api/i18n?lang=xx` 取同一份文案表。
- 条件键由中文字符串改为语言无关的编号 `cond1`..`cond4`，展示时再翻译。
- README 拆为中英两个并列版本，内容一一对应；新增英文界面截图。

## 0.1.0（2026-12-15）

### 核心

- 双坐标系数据模型：逻辑格（队形内排/列）与物理格（场地 x/y）分离，
  队形用行/列间距把两者映射起来，多个队形可共处同一块场地。
- 指派求解器：男女分区硬约束（边界豁免身高检查）、身高容差下的
  同高簇匈牙利指派、两两交换爬山精修（增量合法性校验）。
- 多队形联合优化：目标函数 (违规数, -原地不动人数, 总位移)，
  爬山 + 模拟退火，让尽量多的人物理位置不变。
- 路线规划：优先 2 段 L 型，被挡则 3 段绕行；让位依赖用拓扑排序处理。
- 错峰调度：把出发时刻建模成差分约束，用 Bellman-Ford 求最长路得到
  最早可行时刻；四类约束（起点驻留 / 终点驻留 / 同向跟随 / 对向与交叉）；
  死锁升级链路（换走法 -> BFS 重规划 -> 侧身让行）。
- 流水线：名册 -> 站位表 + 移动路线 + 出发时刻表。

### 工具

- 本地网页应用（标准库 http.server + 原生前端，零依赖）。
- 命令行：solve / demo / web。
- 名册读取：csv / txt / docx / xlsx。

### 文档

- README 面向使用者：五分钟上手、名册格式、结果逐列解释、
  **现场执行手册**、参数说明、常见问题、术语表；
  技术细节单独放在「给开发者」一节。
- docs/algorithm.md 算法推导；docs/publish.md 发布步骤。

### 验证

- 真实活动数据回归：80 人 10 排 8 列 -> 20 排 4 列，
  39 人原地不动、82 格总位移、3 秒全部就位、零违规。
