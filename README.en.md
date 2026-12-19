# Formation Planner · squareformation

[![CI](https://github.com/jiuhe-9425/square-formation/actions/workflows/ci.yml/badge.svg)](https://github.com/jiuhe-9425/square-formation/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.8%2B-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

> **In one sentence**: give it a roster (name + height + gender) and it gives you back
> the standing table for the new formation, the route each person walks, and **the
> exact second each of them steps off** — so the whole group moves at once, nobody
> collides, and nobody has to wait for the person in front.

![Web UI (English)](docs/images/web-ui-en.png)

> The interface and all output terms are available in **English and Chinese**.
> Use the 中文 / EN switch in the top-right corner, or open `?lang=en` directly.
> **[中文版 README](README.md) 是同一份文档的中文版，内容完全对应。**

---

## Contents

- [When it is useful](#when-it-is-useful)
- [Three-minute start](#three-minute-start)
- [Writing the roster](#writing-the-roster)
- [Reading the result](#reading-the-result)
- [Running it on the day](#running-it-on-the-day)
- [Parameter reference](#parameter-reference)
- [FAQ](#faq)
- [Glossary](#glossary)
- [For developers](#for-developers)

---

## When it is useful

Any occasion where a group has to re-form into a new arrangement:

| Occasion | Typical change |
|---|---|
| Sports day, opening ceremony | 10 rows x 8 columns -> 20 rows x 4 columns |
| Class photo, club photo | scattered -> one block, boys and girls separated |
| Choir, morning exercises | sort into rows by height |
| Drill team, school trip meet-up | loose group -> ordered rows |

Arranging the formation is rarely the hard part — **the movement** is:

- everybody moves at once and it turns into a pile-up;
- one at a time works, but takes minutes;
- deciding who goes first on the fly usually goes wrong.

This tool computes **who steps off on which second**. Real case: 80 people,
10x8 -> 20x4, **everybody in position after 3 seconds**, zero collisions.

---

## Three-minute start

### The easy way: just double-click (recommended)

**Windows users: unzip it and double-click `Start.cmd` (`启动.cmd` on a Chinese system). That is all.**

> **Wherever you unzip it, `Start.cmd` is right there.** Unzip the **whole** package into
> an empty folder you create yourself (for example `F:\Formation Planner`), and you will
> see `Start.cmd`, `run.py` and the `launcher` folder side by side. **Do not wrap it in
> another folder with the same name** — two nested folders hide the entry point (this
> really happened on a test machine in 0.3.6; the 0.3.7 package is flat and cannot nest).

The wizard does this for you:

1. it checks whether Python is on this computer, in the background (the window never freezes);
2. it opens a small graphical window and tells you the result in plain words;
3. if Python is missing or too old, it **asks whether you want it to install one** for you
   (the portable version is the default: it unpacks into the tool own folder, touches no
   registry and needs no administrator rights);
4. it asks whether you want a **shortcut on your desktop** so you can open it next time;
5. once everything is ready it starts the planner and opens your browser.

**You never have to touch PowerShell or type a single command.**

> **Which PowerShell does it use?** Both work: the built-in Windows PowerShell 5.1
> and the newer PowerShell 7. The wizard **prefers PowerShell 7** and only falls back
> to 5.1 when 7 is not installed, so it keeps working after Microsoft replaces the
> built-in 5.1. To see which one you are on, look at the first line of the "Details" area.

![Setup wizard (mock-up)](docs/images/wizard.png)

*(The picture is a mock-up; the real window shows the actual result on your computer.)*

> Prefer to do it yourself? Every step in the wizard offers an "I will do it myself"
> button that prints the exact instructions for you.

### Blocked from double-clicking? Start it from the command line

Some work machines and security software block `.cmd` files (usually because they
still carry the "downloaded from the internet" mark). Open a **PowerShell window**,
get into the folder the tool is in, then paste the last line.

**Way 1: let File Explorer find the path for you**

Open the folder in File Explorer, click the address bar, copy the path, then run:

~~~powershell
cd "F:\square-formation"
~~~

**Way 2: drag the folder into the terminal**

Drag the tool folder from File Explorer into the PowerShell window - the path is
filled in for you. Press Enter.

**Way 3: open a terminal right there**

Right-click an empty spot inside the tool folder and choose
"Open in Terminal" (built into Windows 11).

**Then start it:**

~~~powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\launcher\Bootstrap.ps1 -Lang en
~~~

- use `-Lang zh` for the Chinese interface and `-Lang en` for English;
- if you have PowerShell 7 installed, replace `powershell` with `pwsh`;
- if PowerShell says scripts are blocked, run
  `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` in the **same window**
  first (it only applies to that window and changes nothing system-wide).

**To fix it once so double-clicking works again**, remove the "downloaded from the
internet" mark from the extracted files:

~~~powershell
Get-ChildItem -Path "F:\square-formation" -Recurse -File | Unblock-File
~~~

After that, double-clicking `Start.cmd` normally works again.

### It does not open? Run the check-up first

Rather than guessing where the problem is, the tool ships with a check-up script.
It goes through the environment, the files, the script syntax, the Python
interpreter, whether the workbench starts, and whether the port answers - in one go:

~~~powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\diagnose\check-local.ps1
~~~

The lines marked `[!!]` are the problem; paste them to the developer and it
can be pinned down. The workbench also writes its output to `workbench.log` in
the tool folder, so you can read that file when the page will not come up.

### The tool lives on F:, and the machine already has other Pythons?

**The tool can live on any drive.** The portable Python is unpacked into the tool's
own `runtime\` folder and the download temp files sit next to it - both on F:,
so nothing lands on C:. Only the "official installer" option writes to
`%LOCALAPPDATA%` on C: (about 25 MB).

**What about a Python you already have on D: or E: (Anaconda in particular)?**
The wizard picks a working one by default (the highest version that is at least 3.8).
This tool **uses only the Python standard library and installs nothing into your
Python**, so using the Anaconda one is safe - it just usually has no `openpyxl`,
so .xlsx rosters will not load (.csv / .txt / .docx all work).

To choose yourself, two switches:

~~~powershell
# use this python.exe and no other
powershell -NoProfile -ExecutionPolicy Bypass -File .\launcher\Bootstrap.ps1 -PythonExe "D:\some\path\python.exe"

# use only the portable copy inside the tool folder, ignore every system Python
powershell -NoProfile -ExecutionPolicy Bypass -File .\launcher\Bootstrap.ps1 -ForcePortable
~~~

(the `SF_PYTHON` environment variable does the same thing)

**To see what it picked**, add `-NoGui` once: it lists every candidate it tried:

~~~powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\launcher\Bootstrap.ps1 -NoGui -Lang en
~~~

`usable:` lines are the candidates, `Path=` is the one that was chosen.

### Doing it by hand (step 1)

Open a command prompt (on Windows press `Win + R`, type `cmd`, press Enter) and type:

```
python --version
```

Anything like `Python 3.11.4` is fine.
If Windows says "not recognised", install it from <https://www.python.org/downloads/>
and **tick "Add Python to PATH" during setup**.

### Step 2: get the code

Download the ZIP from GitHub (green `Code` button -> `Download ZIP`) and unzip it
anywhere. Or, if you use Git:

```
git clone https://github.com/jiuhe-9425/square-formation.git
```

### Step 3: start it

Inside the unzipped folder, **hold Shift and right-click -> "Open PowerShell window here"**,
then type:

```
python run.py
```

### Step 4: fill in the roster, press Solve

There is a big text box on the left. Paste the roster into it:

```
Alice 172 F
Blair 165 F
Chris 168 F
Dave 175 M
```

One person per line, order does not matter. When it is filled in, press **Solve** and
the result appears on the right.

> To see it working first, press **Load sample roster** and then **Solve**.
> The sample roster is **fictional data** (everyone is called "Trainee 01"..."Trainee 32"), so it involves no real person.

### Step 5: print it and take it to the assembly

The result contains two tables:

- **Standing tables** — where everyone ends up (which row, which column);
- **Routes and departure times** — where each person starts, which way they walk,
  and on which second they take their first step.

Press `Ctrl + P` in the browser to print or save as PDF.

---

## Writing the roster

### Format

One person per line, separated by spaces or commas:

```
name height gender
```

**Height** is a plain number in centimetres. **Gender** is `M` or `F`
(`male`/`female`, `男`/`女` and `m`/`f` are all accepted too) — or leave it blank.

### Or upload a file

If the roster is already in a spreadsheet, use **Upload file** on the left. Supported:

There is also a ready-made English sample: [examples/roster_demo_en.csv](examples/roster_demo_en.csv) (fictional data as well).

| Format | Notes |
|---|---|
| `.csv` | comma separated; the first row may be a header |
| `.txt` | one `name height gender` per line |
| `.docx` | a three-column table (name / height / gender) in a Word document |
| `.xlsx` | an Excel sheet |

### Common mistakes

- **Height written as "172cm"** -> not recognised, that line is skipped. **Numbers only.**
- **Gender written as "Male"** -> not recognised, treated as blank. **Use `M` or `F`.**
- **A space inside a name** -> the name gets split. Use names without spaces.
- **Two people with the same name** -> the program cannot tell them apart. Add a suffix,
  e.g. `Alice(1)` and `Alice(2)`.
- **A few people missing** -> no error, but the formation size will not match and the
  program will tell you.

---

## Reading the result

### 1. Key figures (the boxes at the top)

| Figure | Meaning |
|---|---|
| **People** | total number of people in the formation |
| **Stayed put** | people whose position does not change at all — more is better |
| **Need to move** | people who have to walk |
| **Total distance** | total number of cells everybody walks |
| **Most turns** | the largest number of turns one person makes (3 or less is simple) |
| **All in place after** | **how many seconds from the whistle until everyone is in position** |
| **One at a time** | how many seconds it would take if people went one after another |

The gap between the last two is the point: in the real case it was **3 s vs 82 s**.

![Key figures](docs/images/cards-en.png)

> How small the staggered-departure time can get depends on whether the scheduler can
> interleave the start times so nobody blocks anybody. If all the routes deadlock
> with each other, people have to go one at a time - and the time is then simply
> the sum of everybody's steps. That is why the planner does not stop at a single
> standing layout: it tries several of them, schedules each one for real, and keeps
> the one that is **fast and keeps more people standing still**.

### 2. Condition check

A green tick means the requirement is met, a red cross means it is not.

- Cond 1/2/3/4 are the ordering rules of the formation itself (increasing down each
  column, along each row, row by row, column by column);
- **Only the rules that apply to this formation are shown**: a row-first formation only
  needs Cond 1/2/3, and "every column right of the previous" does not apply to it, so
  it is left out (0.3.6 always painted a red cross there, which looked like a broken
  result even though the violation count was 0 — fixed in 0.3.7);
- **The gender split is a hard requirement** and outranks everything else, so the one
  line right at the boundary shows up in red — that is expected, because heights are
  allowed to "invert" there.

### 3. Standing tables

What the final formation looks like. The header reads "Row \ Col", every cell holds a
name, pink background is female, blue background is male.

![Standing tables](docs/images/standing-en.png)

### 4. Routes and departure times

This is the table you use on the ground. It is sorted by departure time:

| Column | Meaning |
|---|---|
| Name / Gender / Height | who |
| From / To | floor coordinates `(col, row)`, counted from 0 |
| **Route** | how to walk, e.g. "down 1 / left 5" = walk one square down, then five left |
| Turns | how many corners are involved |
| **Start (s)** | how many seconds after the whistle before the first step |
| **Arrive (s)** | the second they are standing on their target |

![Routes and departure times](docs/images/moves-table-en.png)

---

## Running it on the day

This is the single most important section of the whole guide.

Once you have the timetable, **follow this procedure and the group cannot collide**.

### Before you start

1. Print the **standing tables** and put one on the side of the ground (or project it)
   so everyone can see where to stand;
2. Print the **routes and departure times** and **keep one yourself** (or give one to
   two class leaders);
3. Check that the starting formation on the ground matches what the roster assumes —
   if people are already scattered, have them form up according to "Formation 1" first.

### The moment you whistle

1. **Call "go"** and start the timer at the same time;
2. **Everyone with Start (s) = 0 steps off immediately** and follows their own route,
   then stands still at the end;
3. **Everyone with Start (s) = 3 waits three seconds** before moving (count 0, 1, 2, 3);
4. At the "All in place after" figure, **the whole group is in position**.

> Why does somebody have to wait? Because their target square is exactly on somebody
> else's route, so they must let that person pass first. This is not a bug — it is the
> optimal arrangement that was computed. Waiting 3 seconds beats a 3-minute pile-up.

### You do not need to call "one, two, go"

The program guarantees that at no moment do two people occupy the same square, so
**no shared marching rhythm is needed** — everybody walking at their own pace is
faster. Each person only needs to follow their own row of the table.

### If it goes wrong on the day

- Someone walks the wrong way: send them back to their start square and let them
  restart;
- Two people bump into each other: **stop**, let the one who arrived first stand on the
  target, and let the other one go after 1 second. For the square they collided on,
  simply swap the order of those two (as long as they never share it at the same time).

---## Parameter reference

Every field on the left-hand panel:

| Parameter | Default | When to change it |
|---|---|---|
| **Scenario** | Swap two formations | pick "Single formation" when you only arrange one block |
| **Formation 1 / 2 rows x cols** | empty (filled in from the headcount) | the shape you want. **A mismatch with the headcount is reported and fixed automatically** |
| **Row pitch / Column pitch** | 2 / 1 | used when the two formations share **one piece of ground**. A pitch of 2 leaves an empty row or lane between them |
| **Gender split** | Front / back | pick "Left / right" to put boys on the left, "No split" to mix them |
| **Girls come first** | ticked | untick for boys first |
| **Height tolerance (cm)** | 2 | how much a height "inversion" inside the formation is allowed. **Setting it to 0 makes more people have to move**; 3-4 makes a neat formation easier to achieve |
| **Optimise for** | Fewest people moving | pick "Fewest total steps" if you care more about total distance |
| **Random seed** | 0 | a different number gives a different (equally good) solution. **Change it by one and try again if you are not happy with the result** |
| **Optimise formation 1 too** | ticked | keeps as many people as possible where they already stand |

> **The easy way to tune it**: run once with the defaults and look at the "Stayed put"
> figure. If you are not happy, **add 1 to the random seed** and run again — that
> usually produces a different arrangement. Only touch the tolerance if that still does
> not help.

---

## FAQ

**Q: It says the headcount does not match the formation?**
A: The number of squares (rows x columns) must equal the number of people. The rows and
columns boxes **start empty** and are filled in from the headcount when you press
Solve. The program
fixes it for you, but if you want to choose, set the two numbers yourself. 80 people can
be 10x8, 16x5, 20x4, ...

**Q: Why is there a red cross in the condition check?**
A: Look at which one is red. If it is the one at the gender boundary -> that is normal
(the split has the highest priority). If other conditions are red too, the tolerance is
too small — move "Height tolerance" from 2 to 3 and try again.

**Q: The condition check shows only 3 rules, not 4?**
A: That is correct. A row-first formation only needs Cond 1/2/3; "every column right of the
previous" does not apply to it, so it is not shown.

**Q: I double-click `Start.cmd` and the window flashes and disappears, nothing shows up?**
A: Since 0.3.7 this cannot fail silently any more: if the wizard cannot start it shows
the error and writes `startup.log` next to the tool (with the line number and the reason).
If you still see nothing, read the last line of `startup.log`, or start it from the
command line (see "Blocked from double-clicking?" above).

**Q: I unzipped it and got two nested folders, no `Start.cmd`?**
A: Move the contents of the inner folder up one level (or unzip it again into an empty
folder). `Start.cmd` sits in the outermost one. The 0.3.7 package is flat and cannot nest.

**Q: The routes look long and twisty.**
A: Routes with more than 3 turns are rare. It usually means the two formations are
too close together with no empty lane between them — increase the row / column pitch.

**Q: Can I export to Excel for the school?**
A: Yes, from the command line:

```
python -m squareformation solve roster.csv --mode two --src 10x8 --dst 20x4 --csv routes.csv --json result.json
```

(run `pip install -e .` once first). Add `--lang en` for English output.

**Q: How long does a class of 80 take?**
A: Anywhere from a few seconds to a minute, depending on the size and the seed. The
screen shows "Working..." while it runs.

**Q: Do I need an internet connection?**
A: No. Close the command window when you are done.

**Q: Can I switch the interface to Chinese or English?**
A: Yes — the top-right corner has a 中文 / EN switch, and `http://127.0.0.1:8765/?lang=en`
opens directly in English. The command line takes `--lang zh|en` as well.

**Q: Does the setup wizard mess with my computer?**
A: Not with the default choice. The portable version only unpacks Python into the
tool own `runtime` folder: no registry, no change to your system PATH, nothing
installed. Uninstalling is deleting that folder. If you pick the official installer,
it behaves like a normal Python install (and does add itself to PATH) — the wizard
tells you that first and only does it after you confirm.

**Q: The wizard says it cannot find Python, but I know I installed it.**
A: Usually it is installed but not on the system PATH. The wizard also checks the
registry and the usual install folders, so it usually finds it anyway. If not, pick
"I will do it myself" and it prints the exact steps for you (including the
"Add Python to PATH" tick box people forget).

**Q: Can I skip the desktop shortcut?**
A: Yes — just untick that box in the wizard. Nothing else changes.

**Q: The installer says the digital signature is not from Python?**
A: The wizard checks that the installer it downloaded was signed by Python and refuses
to run it otherwise — that check is the only defence against a hijacked mirror.
If you are sure the source is trustworthy (an internal company mirror, say), run
`$env:SF_ALLOW_UNVERIFIED = "1"` once in the launch window before starting the
wizard. It only applies to that window and changes nothing system-wide.

## Glossary

| Term | Meaning |
|---|---|
| **Formation** | a group standing in rows and columns, e.g. 10 rows x 8 columns = 80 people |
| **Row / Column** | a row is counted front to back, a column is counted left to right |
| **Cell (square)** | one person's position on the floor; the space between two neighbours is one cell |
| **Tolerance** | how large a height inversion is allowed inside a formation (tolerance 2 allows a person 2 cm taller to stand in front of someone 2 cm shorter) |
| **Stayed put** | people whose physical position is unchanged before and after |
| **Staggered departure** | nobody waits for the person in front; everyone has their own start second |
| **Turns** | how many corners a route has. "left 1 / down 2" is 2 turns |
| **Total distance** | the number of cells everybody walks, added up |

---

## For developers

This part is for people who want to extend the tool or integrate it into their own
project.

### Install

Core library and web app use **only the Python standard library** (3.8+). Nothing to
install.

```bash
git clone https://github.com/jiuhe-9425/square-formation.git
cd square-formation
python run.py                    # web app
pip install -e .                # or install the CLI
```

After installing as a CLI:

```bash
squareformation web             # web app
squareformation demo            # built-in example
squareformation solve roster.csv --mode two --src 10x8 --dst 20x4
```

Every subcommand takes `--lang zh|en` to localise its output.

### Use as a library

```python
from squareformation.io.roster import load_roster
from squareformation.scenarios import two_formation_scenario
from squareformation.pipeline import solve_scenario

roster = load_roster("roster.csv")
sc = two_formation_scenario(roster, src_rows=10, src_cols=8,
                            dst_rows=20, dst_cols=4,
                            src_step=(1, 2), dst_step=(2, 1),
                            lang="en")
sol = solve_scenario(sc)

print(sol.metrics.stay, "stayed put;", sol.metrics.makespan, "s to get everyone in place")
for s in sorted(sol.roster, key=lambda x: (x.depart or 0, x.name)):
    if s.is_mover:
        print(f"{s.name}  starts at second {s.depart:.0f}  ->  {s.goal}")
```

### Internationalisation

The design keeps the **algorithm language-free** and translates only at the edges:

- the core produces language-neutral data — condition keys `cond1`..`cond4`, numeric
  metrics, and direction symbols (`right` / `left` / `down` / `up` as single Chinese
  characters internally);
- `src/squareformation/i18n.py` is the **single source of truth** for every piece of
  user-facing text, in both languages;
- the web front end fetches the very same table from `GET /api/i18n?lang=xx`, so the
  browser and the backend can never drift apart;
- `format_route(cells, lang)` turns a path into `down 1 / left 5` or `下1格 / 左5格`.

To add a third language, extend the tables in `i18n.py` and add the code to `LANGS`.

### Algorithm notes

**Two coordinate systems.** A *logical cell* (row, column) lives inside one formation
and carries the height and gender constraints. A *physical cell* (x, y) is a square on
the floor and carries movement, collisions and timing. A formation maps between them
with a row and column pitch, which is how two formations of different shapes share one
floor.

**Placement.** The gender partition is a hard constraint (the boundary is exempt from
the height check). Students within the tolerance of each other form a *cluster*; a
Hungarian assignment picks the best cell inside each cluster, then a hill climb with
incremental legality checks refines it.

**Joint optimisation.** With two formations on one floor, optimising them independently
wastes movement. Optimising both at once against `(violations, minus stayers,
distance)` — via hill climbing plus simulated annealing — keeps far more people where
they already stand.

**Staggered departures.** Once the paths are fixed, the departure times are a system
of difference constraints `s_j - s_i >= w(i,j)`. The earliest feasible schedule is the
**longest path** in that constraint graph (Bellman-Ford), and the makespan is
`max_i(s_i + d_i)`. Four constraint kinds are required: start-occupancy,
goal-occupancy, same-direction following, and crossing/head-on — plus an escalation
chain for deadlocks: change route, BFS re-plan around the blocker, sidestep.

Full write-up: [docs/algorithm.md](docs/algorithm.md).

### Layout

```
src/squareformation/
  models.py       data model (dual coordinates, formations, solutions)
  geometry.py     path generation and detours on the physical floor
  hungarian.py    minimum-cost perfect matching
  assign.py       placement: partition / height tolerance / hill climbing
  joint.py        multi-formation joint optimisation
  routing.py      routes: 3 straight segments max + yield dependencies
  schedule.py     staggered-departure scheduling
  pipeline.py     roster to standing tables + routes + schedule
  i18n.py         bilingual text tables (single source of truth)
  scenarios/      ready-made scenarios
  io/             roster parsing (csv/txt/docx/xlsx)
  web/            local web app (stdlib http.server + vanilla frontend)
  cli.py          command line
tests/            unit tests + real-data regression
docs/algorithm.md algorithm details
docs/publish.md   how to publish to GitHub
docs/pitfalls.md  pitfalls of the Windows launcher & packaging
```

### Tests

```bash
python -m pytest tests -q
python tests/test_core.py            # works without pytest
python tests/test_i18n.py            # i18n: table parity, neutral keys, both languages
python tests/test_regression_real.py # real 80-person roster regression
```

### Publishing

See [docs/publish.md](docs/publish.md) (uses the GitHub API — no Git needed).

### Pitfalls

Everything that broke on a real machine while building the Windows launcher
(cmd.exe parsing, PS 5.1 assemblies, a timer that was never started, zips with a
nested folder, ...) is written up with "how to prove it" and the matching gate
rule: [docs/pitfalls.md](docs/pitfalls.md).

### License

MIT — see [LICENSE](LICENSE).

---

The Chinese version of this document is [README.md](README.md); the two are kept in
step with each other.