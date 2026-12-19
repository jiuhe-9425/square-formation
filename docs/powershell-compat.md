# PowerShell 双版本验收清单（5.1 与 7）

微软正在逐步用 **PowerShell 7（pwsh）** 替换 Windows 自带的 **Windows PowerShell 5.1**。
这套启动向导两种版本都要能跑，所以专门写一份清单：改完代码照着走一遍。

## 一、两个版本上有什么不一样

| 项目 | Windows PowerShell 5.1 | PowerShell 7（pwsh） |
|---|---|---|
| 是不是系统自带 | 是（Windows 10/11 自带） | 否，要自己装（微软安装包或 Microsoft Store） |
| .NET 运行时 | .NET Framework 4.x | .NET 8/9 |
| 脚本编码 | 没有 BOM 就按 ANSI(936) 读，中文会乱码 | 默认 UTF-8 |
| 线程公寓 | STA | STA（默认就是） |
| 裸词 UTF8 | 能跑（回退成字符串） | **直接报错** |
| GUI 程序集 | `System.Drawing` / `System.Windows.Forms` 在 GAC 里，**不会自动加载**，用之前必须 `Add-Type` | 类型本来就在运行时里（`System.Drawing.Primitives`），显式 `Add-Type` 可能找不到程序集（没关系，类型照样能解析） |
| 三元 ? :、??、?.、&& | 不支持 | 支持（但本项目一律不用，保证 5.1 也能跑） |

向导已经做到的事：

- **优先找 pwsh 7，找不到才用 5.1**（`Resolve-PowerShellHost`）。
  桌面快捷方式、切换界面语言后重启自己，都走这一个函数；
  没有任何地方把 5.1 的路径写死 —— 将来系统里只剩 7 也不会起不来。
- **图形界面这段起不来时，自动改用 5.1 再来一次**（0.3.12 加的）。
  图形界面只在本机的 5.1 上验过；换个宿主（pwsh 7、或者被裁剪过的运行环境）
  起不来的时候，现象是「双击后窗口一闪就没了」。现在失败的那一刻会自动用
  系统自带的 5.1 重来一次（子进程带 `SF_HOST_FALLBACK` 标记，不会无限套娃）。
  回退发生在写 `wizard-err.flag` **之前**，所以两个进程写的标记不会抢跑。
- 入口脚本 `Start.cmd` / `启动.cmd` 同样是先找 `pwsh.exe`，再回退 `powershell.exe`。
- 脚本里不写任何 5.1 以外才有的语法；交付门禁逐条检查（A8 那组规则）。
- **GUI 程序集在脚本最开头就加载**（`Add-Type -AssemblyName System.Windows.Forms`
  与 `System.Drawing`），并且脚本里**没有任何顶层的类型字面量**（颜色改成惰性求值）。
  5.1 上少了这一步，脚本会在加载期直接崩（`Unable to find type [System.Drawing.Color]`），
  GUI 根本起不来 —— 这是 0.3.7 修掉的真机阻断 1。
- 门禁另外管住两条跟双版本相关的：
  - `powershell.exe` / `pwsh.exe` 只能出现在 `Resolve-PowerShellHost` 里（HOST-001）；
  - 括号里的换行必须把运算符留在上一行行尾（A14）。

### 0.3.12 补的一条：图形界面的真机验收

0.3.11 公开之后 CI 第一次真的跑起来了，才暴露出**图形界面从来没在 pwsh 7 上验过**
这件事（本机没装 pwsh，所以作者这边一直走的是 5.1 那条路）。

现在：

- `-SelfTestGuiFail` 开关可以故意让图形界面失败一次，用来验证回退链路；
- CI 的 `launcher` 作业里加了一步专门盯这条链路（pwsh 故意失败 → 必须由 5.1 把窗口拉起来）。

本地也能自己验：

~~~powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\launcher\Bootstrap.ps1 -Lang en -SelfTestGuiFail
~~~

预期：`startup.log` 里出现「第 N 行: self-test: 模拟图形界面起不来」，
`wizard.log` 里出现 `form shown (the GUI is up)`，而且**没有** `wizard-err.flag`。


## 二、怎么测（Windows）

### 先进入软件所在的文件夹（不要手敲路径）

软件放在哪个盘都行，下面用 F 盘举例。三种办法任选其一：

1. 资源管理器里打开软件文件夹 → 点地址栏 → 复制路径 →
   `cd "F:\square-formation"`
2. 在资源管理器里把软件文件夹**拖进** PowerShell 窗口，路径自动填上；
3. 在软件文件夹空白处右键 →「在终端中打开」。

进入之后，后面的命令都在这个目录下执行。

### 测 5.1（系统自带，人人都有）

**1. 语法能过**

~~~powershell
powershell -NoProfile -ExecutionPolicy Bypass -Command "$e=$null;$t=$null;[System.Management.Automation.Language.Parser]::ParseFile((Join-Path $PWD 'launcher\Bootstrap.ps1'),[ref]$t,[ref]$e); if($e.Count){$e|ForEach-Object{Write-Host $_.Message};exit 1}else{Write-Host '5.1 syntax OK'}"
~~~

**2. 无界面跑一遍检测**

~~~powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\launcher\Bootstrap.ps1 -NoGui -Lang zh
~~~

**预期**：打印「检测 Python 环境（lang=zh）...」，然后是

~~~
FoundAny=True VerOk=True Version=3.13 Path=D:\somewhere\python.exe
  可用: D:\somewhere\python.exe (PATH)
  可用: C:\Users\...\runtime\python.exe (portable)
~~~

- `可用:` 是它挨个试过的候选（能启动的），`Path=` 是最终选中的那个；
- `不可用:` 那几行是**存在但跑不起来**的（比如被安全软件拦了）；
- 退出码 0 = 找到了能用的 Python，2 = 没找到。

**3. 双击入口**

双击 `启动.cmd`，向导窗口应该自己弹出来。
窗口里「详细过程」区的第一行写着当前版本，形如：

~~~
PowerShell 5.1.20348.2402 (Desktop)  host=C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe  apartment=STA
~~~

### 测 7（要先装）

装 PowerShell 7：微软安装包 <https://github.com/PowerShell/PowerShell/releases>（选 windows-x64.msi），
或在 Microsoft Store 里搜 "PowerShell"。

装完在命令提示符里敲：

~~~powershell
pwsh -NoProfile -ExecutionPolicy Bypass -File .\launcher\Bootstrap.ps1 -NoGui -Lang en
~~~

**预期**：同样打印 `FoundAny=...`；开图形界面时第一行显示 `PowerShell 7.x.x (Core)`。

### 想指定用哪个 Python

机器上已经有 D 盘 / E 盘的 Python（尤其是 Anaconda）时，可以直接指定：

~~~powershell
# 只用这个解释器，不自动挑
powershell -NoProfile -ExecutionPolicy Bypass -File .\launcher\Bootstrap.ps1 -PythonExe "D:\路径\python.exe"

# 强制只用软件目录里的便携版，完全不碰系统里已有的 Python
powershell -NoProfile -ExecutionPolicy Bypass -File .\launcher\Bootstrap.ps1 -ForcePortable
~~~

环境变量 `SF_PYTHON` 等价于 `-PythonExe`。

> 为什么不默认挑便携版：便携版要多下载 25 MB，而且它只解决「读 .xlsx 名册」
> 这一个问题。本工具只用标准库，用系统里已有的 Python 完全够用，
> 也不会往那个环境里装任何东西。

## 三、双版本验收清单

两个版本上各勾一遍：

- [ ] 语法检查通过（上面第 1 步）
- [ ] `-NoGui` 能跑完并给出检测结果
- [ ] 双击 `启动.cmd` 能弹出向导窗口
- [ ] 向导能区分「找到可用的 Python / 没找到 / 装了但跑不起来」三种情况
- [ ] 缺 Python 时能走「便携版」把 Python 装进 `runtime/`
- [ ] 能建桌面快捷方式，且快捷方式双击能打开
- [ ] 切换界面语言后窗口自动重启并换成新语言
- [ ] 英文界面里没有混进中文（正文、提示都要是英文）
- [ ] 行优先队形的条件核验只显示 3 条，没有那条固定的红叉
- [ ] 「版本太旧」页面点「先试试看」能真的启动，而不是跳回「没装 Python」
- [ ] 全部就绪后浏览器自动打开工作台

## 四、出问题了怎么查

**第一步永远是跑体检脚本**（它会一次查完所有环节）：

~~~powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\diagnose\check-local.ps1
~~~

带 `[!!]` 的行就是问题所在。工作台启动后的输出在软件目录的
`workbench.log` 里，页面打不开时先看它。



1. 向导「详细过程」区第一行写着当前 PowerShell 版本、宿主路径和线程公寓；
2. 手动跑一次无界面模式看控制台输出：
   `powershell -NoProfile -ExecutionPolicy Bypass -File launcher\Bootstrap.ps1 -NoGui`
3. 本地门禁（不需要 Windows）：
   `python scripts/tools/check-ps1.py --self-test`（验证规则本身能抓坏代码）
   `python scripts/tools/check-ps1.py`（检查真实文件）
4. `docs/publish.md` 里有发布前的完整自检清单。

## 五、已知限制

- 沙箱是 Linux，只装了 pwsh 7，**Windows PowerShell 5.1 的行为没法在这里完全验证**；
  5.1 这边靠静态检查 + CI（GitHub Actions 的 `launcher-ps51` 作业用真正的 5.1 跑）。
- **CI 的绿不等于真机能用**：0.3.7 之前，`launcher-ps51` 作业跑 `-NoGui` 时确实会碰到
  GUI 程序集那段代码，但 GitHub 的 runner 上 `System.Drawing` 恰好能解析，所以一直是绿的；
  用户那台裸 5.1 却会当场崩。**「环境恰好不炸」的绿不能当证据** —— 现在门禁加了 `ASM`
  规则静态挡住这类问题，但 5.1 真机上的行为仍然值得人工确认一次。
- 0.3.12 补上了一条：图形界面**从来没在 pwsh 7 上验过**（本机没装 pwsh），
  CI 第一次真跑就暴露了。现在起不来会自动换 5.1，但**pwsh 7 下到底为什么起不来，
  到现在也没定位到具体那一行** —— 只知道「一进图形界面那段就崩」。
  换句话说：现在的做法是**兜底**，不是**根因修复**。
  如果你在 pwsh 7 上双击 `启动.cmd` 还是起不来，看 `startup.log` 里的行号，
  把那一行贴给作者，就能把兜底换成真修。
- 图形界面（WinForms）在 Linux/macOS 上跑不了，只能在 Windows 上验。
- CI 的 `ubuntu-latest` 已经变成 **26.04**，3.8 / 3.9 在它上面没有预编译包了，
  所以这两个老版本和门禁作业都钉在 `ubuntu-24.04` 上。


## 六、被安全策略拦住时的分级处理

双击 `启动.cmd` 被拦，有三种可能，处理方式不一样：

| 现象 | 原因 | 怎么办 |
|---|---|---|
| 双击后闪一下就没了，或提示「已被阻止」 | 文件带着「来自互联网」标记（Zone.Identifier），公司策略 / SmartScreen 拦 .cmd | `Get-ChildItem -Path "<解压目录>" -Recurse -File | Unblock-File`，然后再双击 |
| 双击弹出「Windows 保护你的电脑」 | 同样是标记 + 信誉检查 | 先 Unblock-File；仍然被拦就用命令行启动 |
| PowerShell 报「无法加载文件…因为在此系统上禁止运行脚本」 | 执行策略是 Restricted | 在同一个窗口执行 `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`（只对这个窗口有效） |

命令行启动（5.1 和 7 都适用）：

~~~powershell
cd "<解压出来的 square-formation 文件夹>"
powershell -NoProfile -ExecutionPolicy Bypass -File .\launcher\Bootstrap.ps1 -Lang zh
```

装了 PowerShell 7 就把 `powershell` 换成 `pwsh`。

> 向导本身不需要管理员权限，也**不要**用「以管理员身份运行」——
> 它只往软件自己的 `runtime\` 文件夹里装便携版 Python。
> 如果策略是公司统一部署的（AppLocker / WDAC），请找 IT 放行，不要自己绕。
