# Quadrillion Carrots — Save Editor

A small, safe **save editor** for the Steam game **Quadrillion Carrots**. It edits your
local single‑player save file (`World.bin`) so you can give yourself money, carrots,
keys and other items, and max out upgrades — with automatic backups and an interactive
colored menu.

> It's a **save editor**, not a **trainer**. It does **not** hook, inject into, or read
> the running game's memory. It edits the save file on disk while the game is closed,
> then you relaunch and the game loads your values. (The only thing it does to the
> running process is close it so the file isn't locked.)

---

## Table of contents
- [Why a save editor (and not Cheat Engine)?](#why-a-save-editor-and-not-cheat-engine)
- [Requirements](#requirements)
- [Install & run](#install--run)
- [The menu](#the-menu)
- [Features, one by one](#features-one-by-one)
- [Command line usage](#command-line-usage)
- [Amount shorthand](#amount-shorthand)
- [Backups & restoring](#backups--restoring)
- [How it works (internals)](#how-it-works-internals)
- [Known caveats](#known-caveats)
- [Not done yet / roadmap](#not-done-yet--roadmap)
- [Troubleshooting](#troubleshooting)
- [Disclaimer](#disclaimer)

---

## Why a save editor (and not Cheat Engine)?

Quadrillion Carrots is an **IL2CPP Unity** game. The on‑screen currency isn't stored in
memory as a plain integer you can scan for — it lives as a float / packed object, which
is why a normal Cheat Engine value scan comes up empty.

The **save file**, however, stores clean, strongly‑typed fields. The save is a .NET
**`BinaryFormatter`** stream, so every value has a known type and offset. This tool reads
those fields, changes them, and writes them back — no guesswork, no memory scanning.

---

## Requirements

- **Windows** (the game and its save live under `%USERPROFILE%\AppData\LocalLow`).
- **Python 3.7+** (uses only the standard library — nothing to `pip install`).
- The game installed and run at least once (so the save file exists).

Two files make up the tool:

| File | Purpose |
|------|---------|
| `quadrillion_carrots_cheat.py` | the editor — menu + command line |
| `nrbf.py` | the `BinaryFormatter` (MS‑NRBF) parser/writer engine it relies on |

Keep both files **in the same folder**.

---

## Install & run

1. Download both `.py` files into one folder.
2. **Close the game** (the tool will also auto‑close it for you if it's open).
3. Open a terminal in that folder and run:

```bash
py quadrillion_carrots_cheat.py
```

(`python` works too if that's your launcher.)

That opens the interactive menu. The tool finds your save automatically at:

```
%USERPROFILE%\AppData\LocalLow\OWN IT SOLUTIONS\Quadrillion Carrots\Game\World.bin
```

---

## The menu

```
   ___                  _      _ _ _ _             ___                  _
  / _ \ _  _ __ _ __| |_ _(_)_ _| (_|_)___ _ _   / __|__ _ _ _ _ _ ___| |_ ___
 | (_) | || / _` / _` | '_| | | | | | / _ \ ' \ | (__/ _` | '_| '_/ _ \  _(_-<
  \__\_\\_,_\__,_\__,_|_| |_|_|_|_|_|_\___/_||_| \___\__,_|_| |_| \___/\__/__/

  save: %USERPROFILE%\AppData\LocalLow\OWN IT SOLUTIONS\Quadrillion Carrots\Game\World.bin
  ● game closed

  current values
    Money                             100.0  100
    Carrots (life)                        0  0
    Carrots (run)                         0  0
    Keys                                  0
    Mandragoras                           0
    Ultimate pts                          0
    Coins earned                        0.0  0

  menu  — currencies / items
    1  Set Money          2  Set Carrots       3  Set Coins earned
    4  Set Keys           5  Set Mandragoras   6  Set Ultimate pts
    7  Item giver  (fill Keys/Mandragoras/Ultimate + 1M money)

  upgrades
    u  Max all tool/robot upgrades

  presets
    8  Preset: 1,000,000 money + 1 quadrillion carrots
    9  Max out (money 1e9, carrots 1 quadrillion, items 9999)

  tool
    r  Refresh            b  Restore backup     0  Exit
```

The header shows whether the game is currently open. Any write first **auto‑closes the
game**, **backs up** your save, applies the change, and **verifies** it.

---

## Features, one by one

Each "current value" is read live from your save and shown both raw and in a friendly
form (e.g. `1 quadrillion`).

### 1 — Set Money
Your spendable coins. Stored as a 32‑bit float in `InventorySave.Money`. Set it to any
amount (it can even be fractional, which is how the game itself stores it).

### 2 — Set Carrots
The **lifetime carrots harvested** counter — the game's headline "quadrillion" goal.
Stored as a 64‑bit integer. This option sets **both** the lifetime total
(`StatisticsSave.CarrotsCollected`) **and** the current‑run total
(`RunStatistics.CarrotsCollected`) so the number matches everywhere.

> Reaching 1 quadrillion is the game's win condition — see [caveats](#known-caveats).

### 3 — Set Coins earned
The **lifetime coins earned** statistic (`StatisticsSave.CoinsEarned`, a 64‑bit double).
This is a stat for display/achievements — it is **not** your spendable money (that's
option 1).

### 4 — Set Keys
`InventorySave.Keys` (32‑bit int). Keys used to open gates/chests.

### 5 — Set Mandragoras
`InventorySave.Mandragoras` (32‑bit int).

### 6 — Set Ultimate pts
`InventorySave.UltimatePoints` (32‑bit int). Points used for tool "Ultimate" abilities.

### 7 — Item giver
One‑shot convenience: fills **Keys, Mandragoras and Ultimate points to 9,999** and sets
**Money to 1,000,000**. Good for a quick "give me everything" without setting each field.

### u — Max all tool/robot upgrades
Sets **every one of the 59 upgrades** in `UpgradeLevels` (a `Dictionary<string,int>`) to
a level you choose. This covers all tools and robots:

`Hands`, `Fork`, `Rake`, `Grenade`, `Vacuum`, `Boomerang`, `AirStrike`, `Beacon`,
`Collector`, `Plucker`, `Hauler`, plus `Player`, `SellPoint` and `Fountain` upgrades.

> ⚠️ **Pick a sane level.** "Ultimate" upgrades probably cap at 1, and a very high level
> can crash the game because the level indexes into a per‑level stat table. **Try 5–10
> first**, launch the game, and go higher only if it behaves. Your save is backed up, so
> you can always restore.

### 8 — Preset
Applies the classic combo in one go: **1,000,000 money + 1 quadrillion carrots**.

### 9 — Max out
The big button: **money 1,000,000,000**, **carrots 1 quadrillion**, and **Keys /
Mandragoras / Ultimate = 9,999**.

### r — Refresh
Re‑reads the save and redraws the current values.

### b — Restore backup
Restores your original save from the one‑time `World.bin.ORIGBAK` backup, undoing all
edits.

### 0 — Exit
Quit.

---

## Command line usage

Everything in the menu is also scriptable. Giving any flag skips the menu.

```bash
# set specific values (only what you pass is changed)
py quadrillion_carrots_cheat.py --money 1000000 --carrots 1e15
py quadrillion_carrots_cheat.py --keys 9999 --ultimate 500
py quadrillion_carrots_cheat.py --coins 1e9

# max every upgrade to level 8
py quadrillion_carrots_cheat.py --max-upgrades 8

# read-only: show current values, write nothing
py quadrillion_carrots_cheat.py --dry-run

# revert everything to the original backup
py quadrillion_carrots_cheat.py --restore

# point at a save in a non-default location
py quadrillion_carrots_cheat.py --path "D:\somewhere\World.bin" --money 5m
```

| Flag | Meaning |
|------|---------|
| `--money N` | set spendable money |
| `--carrots N` | set lifetime + run carrots |
| `--coins N` | set lifetime coins‑earned stat |
| `--keys N` | set keys |
| `--mandragoras N` | set mandragoras |
| `--ultimate N` | set ultimate points |
| `--max-upgrades LEVEL` | set every upgrade to `LEVEL` |
| `--path FILE` | use a specific `World.bin` |
| `--restore` | restore from `.ORIGBAK` |
| `--dry-run` | print current values, change nothing |

---

## Amount shorthand

Anywhere you type a number (menu or CLI) you can use:

| You type | Means |
|----------|-------|
| `1000000` or `1,000,000` | 1,000,000 |
| `1e15` | 1,000,000,000,000,000 |
| `500k` | 500,000 |
| `1.5m` | 1,500,000 |
| `2b` / `3t` / `1q` | billion / trillion / **quadrillion** |

---

## Backups & restoring

The tool never edits your save without a safety net:

- The **first** time it writes, it copies your untouched save to **`World.bin.ORIGBAK`**.
- **Every** write also drops a timestamped copy, e.g. `World.bin.20261216-211030.bak`.
- Menu **`b`** or `--restore` puts `World.bin.ORIGBAK` back.

All backups sit next to the real save in the game's `Game` folder.

---

## How it works (internals)

The save is a .NET **`BinaryFormatter`** (MS‑NRBF) stream. The repo includes a compact,
faithful reader/writer for that format in **`nrbf.py`**.

- For simple fields (Money, Carrots, Keys, …) the editor finds the exact byte offset of
  the field by parsing the relevant record (`InventorySave`, `StatisticsSave`,
  `RunStatistics`) and patches the value **in place** — same byte width, so the file size
  never changes and there's no chance of corrupting it.
- For the upgrades dictionary it uses the full `nrbf.py` engine to parse the whole record
  graph, change the values, and re‑serialize.

`nrbf.py` is validated by a **round‑trip test**: parse a save, write it back out, and the
bytes come out **identical** to the original. Only after that guarantee holds does the
tool trust itself to make edits. (Run `py nrbf.py <World.bin>` to see the round‑trip
check yourself.)

The record offsets are **not** hard‑coded — the tool locates records by name on every
run, so it keeps working even as your save grows during play.

---

## Known caveats

- **Steam Cloud.** If Steam Cloud syncs an older copy over your edit, your changes could
  revert on launch. If that happens, turn off Steam Cloud for the game
  (Steam → the game → *Properties* → *General* → *Steam Cloud*) and re‑apply. In practice
  the locally edited file is the newest, so it usually wins.
- **The quadrillion ending.** 1 quadrillion carrots is the game's goal, so loading in at
  exactly `1e15` may trigger the ending / win screen. If you'd rather keep playing toward
  it, set something like `999t` (999 trillion) instead.
- **Upgrade levels that are too high can crash** — see the warning under
  [option `u`](#u--max-all-toolrobot-upgrades).
- Always let the tool **close the game** (or close it yourself) before writing, or the
  game's autosave will overwrite your edit when it exits.

---



## Troubleshooting

- **`save not found`** — launch the game once so it creates `World.bin`, or pass
  `--path` to the right file.
- **"engine missing" / `--max-upgrades` fails** — make sure `nrbf.py` is in the same
  folder as `quadrillion_carrots_cheat.py`.
- **Colors/characters look wrong** — use Windows Terminal or any modern terminal; the
  tool switches the console to UTF‑8 automatically.
- **Edit didn't stick** — the game was probably open on save/exit, or Steam Cloud
  reverted it. Close the game fully and/or disable Steam Cloud, then re‑apply.

---

## Disclaimer

This is a tool for editing **your own, offline, single‑player save file**. It does not
touch any online service, server, or other player, and it does not modify or inject into
the game's executable. Use it on your own save at your own risk — that's exactly what the
automatic backups are for.

Made fully by Opus 4.8, no human touched this file.

Not affiliated with or endorsed by the game's developer or publisher.
