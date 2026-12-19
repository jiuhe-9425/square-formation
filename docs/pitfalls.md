# 踩坑手册：Windows 启动器与打包分发

> 这一组全是 square-formation 在**真机**上踩出来的坑，主题只有一个：
> **怎么让一个「双击就能用」的 Windows 程序可靠地跑起来。**
>
> 核心结论一句话：**启动器是独立的软件，它有自己的语法（cmd.exe）、自己的运行时（.NET 程序集加载时机）、
> 自己的分发格式（zip 目录层级）。把这三样当成「附属品」来写，出问题的一定是这三样。**
>
> 每一条都配了「怎么自证」。大部分坑已经固化成门禁规则（`scripts/tools/check-ps1.py`、
`scripts/tools/check-i18n-templates.py`），原则是**只增不松**：坏样本必须命中，好样本必须放行。

## 目录

| # | 坑 | 对应门禁规则 |
|---|---|---|
| H1 | PS 5.1 里 `System.Drawing` / `System.Windows.Forms` 不自动加载 | `ASM-001` / `ASM-002` |
| H2 | cmd.exe 的 `if ( ... )` 块里裸的 `)` 提前闭合代码块 | `CMD-PAREN` |
| H3 | `set "VAR=""` 把值设成一个引号字符，不是空 | `CMD-SET` |
| H4 | `ProcessStartInfo.Arguments` 里 6 个双引号 = 2 个引号字符 | `ARGQ-001` |
| H5 | WinForms `Timer` 不 Start 就永远不会触发 | `TIMER-001` |
| H6 | CI 跑的是旁路模式，绿了也证明不了 GUI 能用 | CI 真跑 `.cmd` |
| H7 | 压缩包自带一层目录 + 解压进同名目录 = 入口套两层 | `make-zip.py` 扁平结构 |
| H8 | `.gitignore` 必须是唯一事实源 | 打包与上传都读它 |
| H9 | 测试里写死绝对路径，CI 必红 | `SF_ROSTER` 环境变量 + skip |
| H10 | 「不适用」的条件也画成红叉 | `DETECT-001` + `required_conditions` |
| H11 | i18n 函数少传语言参数会静默回退成中文 | `I18N-001` |
| H12 | 启动失败必须留痕，否则「一闪而过」没法查 | `startup.log` / `wizard.log` / flag 文件 |
| H13 | 模板字面量 + 常量实参 = 「Python Python」 | `TPL-003` |

---

## H1. PS 5.1 里 `System.Drawing` / `System.Windows.Forms` 不会自动加载

**现象**：GUI 启动器**一闪而过**，命令行里只剩一行
`Unable to find type [System.Drawing.Color].`，退出码 1。

**真因**：Windows PowerShell 5.1（.NET Framework）把这两个程序集放在 GAC 里，**不自动加载**。
脚本顶层写了 `$clrNavy = [System.Drawing.Color]::FromArgb(...)`，脚本**一加载就崩**。
而 `Add-Type -AssemblyName System.Drawing` 藏在 `New-WizardForm` 里面——
那个函数要等向导被调用才执行，**比顶层晚了一步**。

**解法**

```powershell
# 必须是脚本的早期动作，排在任何 [System.Drawing.*] / [System.Windows.Forms.*] 之前
try { Add-Type -AssemblyName System.Windows.Forms -ErrorAction Stop } catch { }
try { Add-Type -AssemblyName System.Drawing    -ErrorAction Stop } catch { }
try { $null = [System.Reflection.Assembly]::LoadWithPartialName("System.Drawing") } catch { }
```

再把颜色改成**惰性求值**（放进 `Get-UiPalette` 这样的函数里，等程序集就绪才算），
脚本顶层就不该出现任何类型字面量。

**怎么自证**

1. 裸 PS 5.1 里试 `[System.Drawing.Color]::FromArgb(1,2,3)` —— 报 TypeNotFound 就是会中招的机器
2. CI 里必须用 `shell: powershell`（真 5.1）跑，**不能只用 pwsh**
   （PS 7 里 `System.Drawing.Primitives` 本来就在运行时里，测不出来）

---

## H2. cmd.exe 的 `if ( ... )` 块里，裸的 `)` 会提前闭合代码块

**现象**：双击 `.cmd`，黑窗一闪，屏幕上只留下一句
`nor was unexpected at this time.`，退出码 255，**后面的命令一条都没执行**。

**真因**：

```cmd
if not defined PSEXE (
  echo [ERROR] Neither PowerShell 7 (pwsh) nor Windows PowerShell 5.1 was found.
)
```

`(pwsh)` 的右括号把代码块**提前关掉了**。cmd.exe 解析这条复合语句时就把错误报出来——
**跟条件成不成立无关**，哪怕 `PSEXE` 定义得好好的也一样炸。
报错信息里的 `nor` 就是那个括号后面的半句被当成了命令。

**解法**：块内要打印括号就转义 `^(pwsh^)`；或者干脆不用括号（写成 `pwsh -`）。

**怎么自证**

1. `cmd /c xxx.cmd` 看**退出码**（255 = 解析失败，不是业务失败）
2. 门禁里给 `.cmd` 加一条**括号配对计数**规则（允许 `^` 转义）
3. 注意：`rem` 注释行里的括号在块**外**无害，但在块**内**同样会提前闭合

---

## H3. `set "VAR=""`（3 个引号）把值设成一个引号字符，不是空

**现象**：`if not defined PSEXE` 永远为假，回退分支永远不执行；
`start "" "%PSEXE%" ...` 报 `The system cannot find the file`。

**真因**：cmd 的 `set "名=值"` 写法会剥掉**首尾**两个引号。
`set "PSEXE=""`（3 个引号）剥掉首尾之后剩下 `PSEXE="` —— 值是**一个引号字符**，不是空字符串。
于是「未定义」这个判断永远不成立。

**解法**：清空变量就写 `set "VAR="`（**2 个引号**）。

**怎么自证**

```cmd
cmd /c 'set "V="" & if defined V (echo DEFINED) else (echo UNDEFINED)'   :: DEFINED   <- 错
cmd /c 'set "V="  & if defined V (echo DEFINED) else (echo UNDEFINED)'   :: UNDEFINED <- 对
```

---

## H4. `ProcessStartInfo.Arguments` 里 6 个双引号 = 2 个引号字符

**现象**：向导点了「打开」，python 报
`can't open file 'C:/.../run.py 8799'` —— **路径和端口被粘成了一个文件名**，退出码 2。

**真因**：

```powershell
# 错：开头是 6 个引号（= 2 个引号字符），结尾是 4 个（= 1 个），引号不配对
$psi.Arguments = """""" + $runPy + """" + " " + $port
```

PowerShell 里 4 个双引号 = **1 个**引号字符，6 个 = **2 个**。
所以实际拼出来的是 `""C:/.../run.py" 8799` —— 开头多一个引号，
路径和端口就并成了一个参数。

**解法**

```powershell
$psi.Arguments = '"' + $runPy + '" ' + $port            # 对
```

**怎么自证**：**别只看拼出来的字符串**——真的起一个进程，把 argv 打出来：

```powershell
python -c "import sys;print(sys.argv)"   # 看清楚到底切成了几个参数
```

---

## H5. WinForms `Timer` 不 Start 就永远不会触发

**现象**：窗口正常弹出来，**不报错、不闪退**，但界面永远停在「正在检查 Python…」，
用户等一分钟也不动，只能自己关掉。

**真因**：GUI 的心跳是 `$timer.Add_Tick({ On-Tick })`；`On-Tick` 负责
「问后台任务好了没 → 拿到结果 → 刷新界面」。计时器被创建、被 `Stop()`，
**从头到尾没有 `Start()`** —— 于是这段逻辑一次都没跑过。
脚本语法完全合法，CI 也绿（见 H6）。

**解法**

```powershell
$timer.Start()        # 放在 [void]$form.ShowDialog() 之前
```

**怎么自证**：**别看代码，看日志**。让脚本在**每个状态转换处**写一行日志：

```
20:48:37  wizard start
20:48:38  form shown (the GUI is up)
20:48:38  detect done: VerOk=True Path=C:/Python/python.exe
```

卡死的脚本，日志会**停在某一行不动**；正常推进的脚本，日志会一行行往下走。
这一行日志比任何静态检查都值钱。

---

## H6. CI 跑的是「旁路模式」，绿了也证明不了 GUI 能用

**现象**：CI 全绿，用户电脑上 GUI 永远转圈。

**真因**：CI 跑的是 `-NoGui` 分支，它自己 `while (-not $job.Handle.IsCompleted)` 轮询，
**根本不经过 GUI 那套 Timer**；另一边，GitHub runner 上 `System.Drawing` 能解析，
用户机器上不能（见 H1）。两头一凑，就出现「CI 绿 / 用户机器死」。

**解法**：CI 里加一条**真跑**入口脚本的作业（`shell: cmd` 真的执行 `Start.cmd`），
并断言退出码；再加一条**真跑 GUI 路径**的断言。

**怎么自证**：加完这条 CI 之后，**故意制造一次故障**（把 `Start()` 删掉）跑一次 CI，
确认它**会红**。不红就说明这条 CI 没测到你以为的那一段。

---

## H7. 压缩包自带一层目录 + 解压进同名目录 = 入口套两层

**现象**：用户说「PowerShell 找不到对应文件」「环境套了太多层」。

**真因**：zip 内部是 `square-formation/...`，用户又把它解压进一个同名的目录，
结果变成 `square-formation/square-formation/`，入口文件（`Start.cmd`）藏到了第二层。

**解法**：二选一——

1. 包做**扁平**（zip 根目录直接是 `Start.cmd` / `run.py` / `launcher`）
2. 保持分层，但在 README 和 `.cmd` 里写清「解压到哪里，入口就在哪里」，
   并在 `.cmd` 里做一层兜底查找（先找 `./launcher/`，再找 `./square-formation/launcher/`）

本项目两个都做了：包是扁平的，`.cmd` 里也有兜底查找。

**怎么自证**：把包解压到**空目录**里跑一遍，看 `Start.cmd` 在不在第一层。

---

## H8. `.gitignore` 必须是唯一事实源

**现象**：`pip install -e .` 生成的 `src/*.egg-info/` 被打进了给用户的 zip，
还**传进了 GitHub 仓库**。

**真因**：打包脚本和上传脚本各自写死了一份「跳过名单」，
跟 `.gitignore` 越走越远，`.gitignore` 里新加的规则它们根本不知道。

**解法**：两个脚本都**直接解析 `.gitignore`**（目录规则 / 文件名通配 / 相对路径三类分开处理）。

**怎么自证**：往副本里**故意注入** `egg-info/`、`runtime/`、`env/`、`.coverage`、
`__pycache__/`，跑一次打包，断言包内一个都没有。

---

## H9. 测试里写死绝对路径，CI 必红

**现象**：本地全绿，CI 挂在「找不到文件」。

**真因**：测试指向作者自己机器上的绝对路径，仓库里没有这个文件，也没有兜底。

**解法**：外部文件一律走**环境变量**（本项目用 `SF_ROSTER`），
并且**拿不到就 `skip`**，绝不能让 CI 因为缺外部依赖变红。

**怎么自证**：不设环境变量跑一遍 pytest，应该看到 `skipped` 而不是 `failed`。

---

## H10. 「不适用」的条件也画成红叉，用户以为算错了

**现象**：条件核验区永远挂着一个红叉「条件 4 整列递增」，
而同一份结果的 `violations` 明明是 **0**。

**真因**：后端返回了**全部**检查项，前端全部渲染；
可这个队形的排列方式根本不需要那一条（`required_keys(order)` 决定哪几条才算数）。
用户看到红叉，第一反应是「这软件算错了」。

**解法**：后端多返回一个 `required_conditions` 列表，前端只渲染这几条：

```javascript
const required = data.required_conditions || null;
Object.entries(data.conditions || {}).forEach(([key, ok]) => {
  if (required && required.indexOf(key) < 0) { return; }
  // ...
});
```

**怎么自证**：在浏览器里真跑一次计算，看条件区还有没有多余的叉。

---

## H11. i18n 函数少传语言参数会静默回退成中文

**现象**：英文界面里混进中文句子——标题是英文，正文是中文。

**真因**：`Get-Text "block_hint"` 少了 `-Lang`；取不到语言时它**默认回退中文表**，
而且**不报错**。`Get-Text "btn_self" $Lang`（传了）和 `Get-Text "pick_manual"`（没传）
挨在一起，肉眼很难发现。

**解法**：语言参数一律显式传；门禁加规则，检查 `Get-Text` / `Format-Text` 的调用。

**怎么自证**：切成英文，把每个页面都走一遍。

---

## H12. 启动失败必须留痕，否则「一闪而过」没法查

**现象**：双击启动器，什么都没发生，用户只能描述一句「运行不了」。

**真因**：脚本在加载期就退出，而控制台被 `-WindowStyle Hidden` 关掉了，
屏幕上什么都不剩 —— **连报错都没有，更没有日志可查**。

**解法**

1. 脚本顶层加 `trap`：任何没被接住的错误都写 `startup.log`（**第几行 + 什么错**）
2. 同时写一个失败标记文件（`wizard-err.flag`）；`.cmd` 等这个文件，失败就把日志**显示出来**
3. 成功也写一个标记（`wizard-ok.flag`），`.cmd` 据此判断「向导起来了」
4. `.cmd` 等待要有**上限**（本项目 30 次约 30 秒），超时要当失败处理，别静默退出 0

**怎么自证**：故意让脚本在第 N 行抛异常，跑 `.cmd`，看它是否把 `startup.log` 打出来。

---

## H13. 模板字面量 + 常量实参 =「Python Python」

**现象**：向导的「环境没问题」卡片上写着
「找到了 **Python Python**（版本 3.13.1）。」

**真因**：模板里已经写了字面量 `Python`，调用点又传了一个字面量 `"Python"`：

```powershell
found_h = "找到了 Python {0}（版本 {1}）。"
...
Format-Text "found_h" $script:Lang @("Python", $Version)
```

拼起来就是 `Python` + `Python`。语法完全合法，CI 也绿，只有用户看得见。

**解法**：模板和实参**只能有一个地方写这个词**。本项目把模板改成
「找到了 {0}（版本 {1}）。」，让实参去填具体内容。

**怎么自证**：`scripts/tools/check-i18n-templates.py` 会把「模板 + 调用点」当成一个整体查：

- `TPL-001` 模板占位符个数 != 实参数个数
- `TPL-002` 调用了不存在的 key（`Get-Text` 拼错会静默回退成中文）
- `TPL-003` 模板字面量里出现了与常量实参相同的词 —— 就是这条抓住了 `Python Python`
- `TPL-004` 模板内部相邻同词重复
- `TPL-005` 同一个 key 在中英文表里的占位符个数不一致
- `TPL-006` `Get-Text` 取了带占位符的模板（会原样露出 `{0}`）

跑 `python scripts/tools/check-i18n-templates.py --self-test` 可以看反向自测：
坏样本必须命中，好样本必须放行。
