#!/usr/bin/env python3
"""
Quadrillion Carrots save editor  --  interactive menu + CLI.

Edits the Steam game's BinaryFormatter save (World.bin) in place:
  - Money            (spendable coins, float)
  - CarrotsCollected (lifetime + current-run, the "quadrillion" counter, int64)
  - CoinsEarned      (lifetime coins stat, double)

The game is IL2CPP Unity, so the live value is a float/packed object and RAM
scans fail; the save stores plain typed fields that can be patched surgically
(same byte width = zero corruption). CLOSE THE GAME before writing or its
autosave will clobber the edit.

Run with no arguments for the menu.  CLI:
  py quadrillion_carrots_cheat.py --money 1000000 --carrots 1e15
  py quadrillion_carrots_cheat.py --dry-run
  py quadrillion_carrots_cheat.py --restore
"""
import argparse
import os
import shutil
import struct
import subprocess
import sys
import time

try:
    import nrbf                 # sibling module: NRBF read/modify/reserialize engine
    HAVE_NRBF = True
except Exception:
    HAVE_NRBF = False

GAME_IMAGE = "Quadrillion_Carrots.exe"

MONEY_DEFAULT   = 1_000_000
CARROTS_DEFAULT = 1_000_000_000_000_000  # 1 quadrillion (the game's goal)

# ---------------------------------------------------------------- colors ----
class C:
    R = "\033[0m";  B = "\033[1m";  DIM = "\033[2m"
    ORANGE = "\033[38;5;214m"; GREEN = "\033[38;5;46m"; CYAN = "\033[38;5;51m"
    YEL = "\033[38;5;226m"; RED = "\033[38;5;196m"; GREY = "\033[38;5;245m"
    MAG = "\033[38;5;201m"

def enable_ansi():
    try:                      # make the console UTF-8 so colors/glyphs work
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    if os.name == "nt":
        try:
            import ctypes
            k = ctypes.windll.kernel32
            k.SetConsoleMode(k.GetStdHandle(-11), 7)  # ENABLE_VIRTUAL_TERMINAL_PROCESSING
        except Exception:
            pass

def clear():
    os.system("cls" if os.name == "nt" else "clear")

# ------------------------------------------------------------- save paths ----
def save_path():
    base = os.environ.get("USERPROFILE") or os.path.expanduser("~")
    return os.path.join(base, "AppData", "LocalLow", "OWN IT SOLUTIONS",
                        "Quadrillion Carrots", "Game", "World.bin")

def redact(p):
    """Hide the user name: replace the home dir with %USERPROFILE%."""
    home = os.environ.get("USERPROFILE") or os.path.expanduser("~")
    try:
        if home and p.lower().startswith(home.lower()):
            return "%USERPROFILE%" + p[len(home):]
    except Exception:
        pass
    return p

# ------------------------------------------- BinaryFormatter primitive map ----
PRIM = {1:("?",1),2:("B",1),3:("B",1),6:("<d",8),7:("<h",2),8:("<i",4),
        9:("<q",8),10:("b",1),11:("<f",4),14:("<H",2),15:("<I",4),16:("<Q",8)}

class Save:
    def __init__(self, data: bytearray):
        self.d = data; self.p = 0

    def _read_len(self):
        v = sh = 0
        while True:
            x = self.d[self.p]; self.p += 1
            v |= (x & 0x7F) << sh
            if not (x & 0x80): return v
            sh += 7

    def _read_str(self):
        n = self._read_len()
        s = self.d[self.p:self.p+n].decode("ascii","replace"); self.p += n
        return s

    def find_all(self, needle):
        out, i = [], 0
        while True:
            i = self.d.find(needle, i)
            if i < 0: return out
            out.append(i); i += 1

    def parse_record(self, class_name, first_field):
        name = class_name.encode("ascii"); want = first_field.encode("ascii")
        for pos in self.find_all(name):
            q = pos + len(name)
            if q + 6 > len(self.d): continue
            mc = struct.unpack_from("<i", self.d, q)[0]
            if not (1 <= mc <= 64): continue
            ln = self.d[q+4]
            if ln != len(want) or self.d[q+5:q+5+ln] != want: continue
            return self._parse_from(pos + len(name))
        raise RuntimeError(f"record not found: {class_name} (first field {first_field})")

    def _parse_from(self, p):
        self.p = p
        mc = struct.unpack_from("<i", self.d, self.p)[0]; self.p += 4
        members = [self._read_str() for _ in range(mc)]
        enums = list(self.d[self.p:self.p+mc]); self.p += mc
        info = []
        for e in enums:
            if e in (0,7): info.append(self.d[self.p]); self.p += 1
            elif e == 3:   self._read_str(); info.append(None)
            elif e == 4:   self._read_str(); self.p += 4; info.append(None)
            else:          info.append(None)
        self.p += 4  # LibraryId
        fields = {}
        for i in range(mc):
            name, en, pt = members[i], enums[i], info[i]
            if en == 0:
                fmt, w = PRIM.get(pt, (None,4))
                fields[name] = {"off": self.p, "prim": pt, "enum": en}; self.p += w
            else:
                rt = self.d[self.p]
                fields[name] = {"off": self.p, "prim": None, "enum": en}
                if rt == 0x09:   self.p += 5
                elif rt == 0x0A: self.p += 1
                elif rt == 0x08: self.p += 2 + PRIM[self.d[self.p+1]][1]
                elif rt == 0x06: self.p += 5; self._read_str()
                else: raise RuntimeError(f"unexpected record 0x{rt:02x} at '{name}'")
        return fields

    def read(self, f):  return struct.unpack_from(PRIM[f["prim"]][0], self.d, f["off"])[0]
    def write(self, f, v): struct.pack_into(PRIM[f["prim"]][0], self.d, f["off"], v)

# --------------------------------------------------------------- helpers ----
def load_fields(path):
    data = bytearray(open(path, "rb").read())
    s = Save(data)
    inv  = s.parse_record("QuadrillionCarrots.InventorySave",  "Carrots")
    stat = s.parse_record("QuadrillionCarrots.StatisticsSave", "CarrotsCollected")
    run  = s.parse_record("QuadrillionCarrots.RunStatistics",  "CarrotsCollected")
    f = {
        "Money":   inv["Money"],
        "Keys":    inv["Keys"],
        "Mandragoras": inv["Mandragoras"],
        "UltimatePoints": inv["UltimatePoints"],
        "Carrots": stat["CarrotsCollected"],
        "Run":     run["CarrotsCollected"],
        "CoinsEarned": stat["CoinsEarned"],
    }
    return s, f

_SCALE = {"k":1e3,"m":1e6,"b":1e9,"t":1e12,"q":1e15,"Q":1e15}
def parse_amount(txt):
    """Accept 1000000, 1,000,000, 1e15, 1.5m, 500k, 1q ..."""
    t = txt.strip().replace(",", "").replace("_", "")
    if not t: raise ValueError("empty")
    if t[-1] in _SCALE:
        return int(float(t[:-1]) * _SCALE[t[-1]])
    return int(float(t))

_NAMES = [(1e15,"quadrillion"),(1e12,"trillion"),(1e9,"billion"),(1e6,"million"),(1e3,"thousand")]
def humanize(n):
    try: n = float(n)
    except Exception: return str(n)
    for v, name in _NAMES:
        if abs(n) >= v:
            q = n / v
            return f"{q:.3g} {name}"
    return f"{n:,.0f}" if n == int(n) else f"{n:,.2f}"

def _game_images_running():
    """Return running image names that look like the game (excludes crash handler)."""
    try:
        out = subprocess.run(["tasklist", "/fo", "csv", "/nh"],
                             capture_output=True, text=True).stdout
    except Exception:
        return []
    imgs = []
    for line in out.splitlines():
        low = line.lower()
        if "arrot" in low and "crashhandler" not in low:
            imgs.append(line.split('","')[0].strip('"'))
    return imgs

def game_open(path):
    return os.path.exists(path + ".lock") or bool(_game_images_running())

def close_game(path):
    """Force-close the game, wait for exit, and clear the stale lock so the next
    launch loads World.bin instead of a crash-recovery backup. Returns True if it
    killed a process."""
    imgs = _game_images_running() or [GAME_IMAGE]
    killed = False
    for img in set(imgs):
        r = subprocess.run(["taskkill", "/F", "/IM", img],
                           capture_output=True, text=True)
        if r.returncode == 0:
            killed = True
    for _ in range(40):                       # wait up to ~4s for it to exit
        if not _game_images_running():
            break
        time.sleep(0.1)
    lock = path + ".lock"
    if os.path.exists(lock):
        try: os.remove(lock)
        except Exception: pass
    return killed

def ensure_closed(path):
    """Auto-close the game if it's running, before any write."""
    if game_open(path):
        print(f"  {C.YEL}game is open — closing it...{C.R}")
        close_game(path)
        print(f"  {C.GREEN}game closed.{C.R}")
    return True

def backup(path):
    orig = path + ".ORIGBAK"
    if not os.path.exists(orig):
        shutil.copy2(path, orig); return f"original -> {os.path.basename(orig)}"
    shutil.copy2(path, f"{path}.{time.strftime('%Y%m%d-%H%M%S')}.bak")
    return "timestamped .bak made"

def apply(path, money=None, carrots=None, coins=None,
          keys=None, mandragoras=None, ultimate=None):
    data = bytearray(open(path, "rb").read())
    s = Save(data)
    inv  = s.parse_record("QuadrillionCarrots.InventorySave",  "Carrots")
    stat = s.parse_record("QuadrillionCarrots.StatisticsSave", "CarrotsCollected")
    run  = s.parse_record("QuadrillionCarrots.RunStatistics",  "CarrotsCollected")
    if money   is not None: s.write(inv["Money"], float(money))
    if keys        is not None: s.write(inv["Keys"], int(keys))
    if mandragoras is not None: s.write(inv["Mandragoras"], int(mandragoras))
    if ultimate    is not None: s.write(inv["UltimatePoints"], int(ultimate))
    if carrots is not None:
        s.write(stat["CarrotsCollected"], int(carrots))
        s.write(run["CarrotsCollected"],  int(carrots))
    if coins   is not None: s.write(stat["CoinsEarned"], float(coins))
    open(path, "wb").write(data)

# ---- collection edits (via the NRBF engine) --------------------------------
def _resolve(idx, v):
    return idx.get(v["ref"]) if isinstance(v, dict) and v.get("t") == 9 else v

def _world_index(nb):
    idx = {}
    def walk(r):
        if not isinstance(r, dict): return
        if "oid" in r: idx[r["oid"]] = r
        for v in r.get("vals", []):  walk(v)
        for it in r.get("items", []): walk(it)
        for it in r.get("elems", []): walk(it)
    for r in nb.records: walk(r)
    world = None
    for r in nb.records:
        if r.get("name", "").startswith("QuadrillionCarrots.WorldSave"): world = r; break
        for v in r.get("vals", []):
            rv = _resolve(idx, v)
            if isinstance(rv, dict) and rv.get("name","").startswith("QuadrillionCarrots.WorldSave"):
                world = rv
    return world, idx

def _members(nb, obj):
    names = nb.classes[obj["mid"]]["mnames"] if obj["t"] == 1 else obj["mnames"]
    return names, obj["vals"]

def max_upgrades(path, level):
    """Set every entry of UpgradeLevels (Dictionary<string,int>) to `level`.
    In-place int edits (same width) via the engine; returns how many were set."""
    data = bytearray(open(path, "rb").read())
    nb = nrbf.NRBF().parse(data)
    world, idx = _world_index(nb)
    mp = dict(zip(world["mnames"], world["vals"]))
    dic = _resolve(idx, mp["UpgradeLevels"])
    dn, dv = _members(nb, dic)
    kvp = _resolve(idx, dv[dn.index("KeyValuePairs")])
    cnt = 0
    for e in kvp["elems"]:
        e = _resolve(idx, e)
        en, ev = _members(nb, e)
        vi = en.index("value"); _, pt, _ = ev[vi]
        ev[vi] = ("prim", pt, struct.pack("<i", int(level)))
        cnt += 1
    open(path, "wb").write(nb.write())
    return cnt

# ----------------------------------------------------------------- menu -----
BANNER = r"""
   ___                  _      _ _ _ _             ___                  _
  / _ \ _  _ __ _ __| |_ _(_)_ _| (_|_)___ _ _   / __|__ _ _ _ _ _ ___| |_ ___
 | (_) | || / _` / _` | '_| | | | | | / _ \ ' \ | (__/ _` | '_| '_/ _ \  _(_-<
  \__\_\\_,_\__,_\__,_|_| |_|_|_|_|_|_\___/_||_| \___\__,_|_| |_| \___/\__/__/
"""

def pause():
    input(f"\n{C.GREY}  press Enter...{C.R}")

def show(path):
    clear()
    print(C.ORANGE + C.B + BANNER + C.R)
    print(f"  {C.GREY}save: {redact(path)}{C.R}")
    if not os.path.exists(path):
        print(f"\n  {C.RED}save not found — launch the game once to create it.{C.R}")
        return None, None
    s, f = load_fields(path)
    v = {k: s.read(f[k]) for k in f}
    lock = game_open(path)
    status = f"{C.RED}● GAME OPEN (auto-closed on write){C.R}" if lock else f"{C.GREEN}● game closed{C.R}"
    print(f"  {status}\n")
    print(f"  {C.B}current values{C.R}")
    print(f"    {C.YEL}Money{C.R}            {C.CYAN}{v['Money']:>22,.1f}{C.R}  {C.DIM}{humanize(v['Money'])}{C.R}")
    print(f"    {C.YEL}Carrots (life){C.R}   {C.CYAN}{v['Carrots']:>22,}{C.R}  {C.DIM}{humanize(v['Carrots'])}{C.R}")
    print(f"    {C.YEL}Carrots (run){C.R}    {C.CYAN}{v['Run']:>22,}{C.R}  {C.DIM}{humanize(v['Run'])}{C.R}")
    print(f"    {C.YEL}Keys{C.R}             {C.CYAN}{v['Keys']:>22,}{C.R}")
    print(f"    {C.YEL}Mandragoras{C.R}      {C.CYAN}{v['Mandragoras']:>22,}{C.R}")
    print(f"    {C.YEL}Ultimate pts{C.R}     {C.CYAN}{v['UltimatePoints']:>22,}{C.R}")
    print(f"    {C.YEL}Coins earned{C.R}     {C.CYAN}{v['CoinsEarned']:>22,.1f}{C.R}  {C.DIM}{humanize(v['CoinsEarned'])}{C.R}")
    return path, v

def ask_amount(label, current):
    print(f"\n  {C.B}{label}{C.R}  {C.DIM}(now {humanize(current)}) "
          f"— accepts 1000000, 1e15, 1.5m, 500k, 1q{C.R}")
    raw = input(f"  {C.ORANGE}new value > {C.R}").strip()
    if not raw: return None
    try: return parse_amount(raw)
    except Exception: print(f"  {C.RED}couldn't parse that.{C.R}"); return None

def confirm_write(path):
    return ensure_closed(path)   # auto-closes the game before writing

def menu():
    enable_ansi()
    path = save_path()
    while True:
        p, vals = show(path)
        if p is None: pause(); return
        def do_set(label, kwarg, current):
            val = ask_amount(label, current)
            if val is not None and confirm_write(path):
                print(f"  {C.DIM}{backup(path)}{C.R}"); apply(path, **{kwarg: val})
                print(f"  {C.GREEN}{label} set to {val:,}{C.R}")
            pause()

        print(f"\n  {C.B}menu{C.R}  {C.DIM}— currencies / items{C.R}")
        print(f"    {C.GREEN}1{C.R}  Set Money          {C.GREEN}2{C.R}  Set Carrots       {C.GREEN}3{C.R}  Set Coins earned")
        print(f"    {C.GREEN}4{C.R}  Set Keys           {C.GREEN}5{C.R}  Set Mandragoras   {C.GREEN}6{C.R}  Set Ultimate pts")
        print(f"    {C.CYAN}7{C.R}  Item giver  {C.DIM}(fill Keys/Mandragoras/Ultimate + 1M money){C.R}")
        upg = "  (engine missing: put nrbf.py beside this script)" if not HAVE_NRBF else ""
        print(f"\n  {C.B}upgrades{C.R}")
        print(f"    {C.CYAN}u{C.R}  Max all tool/robot upgrades{C.DIM}{upg}{C.R}")
        print(f"\n  {C.B}presets{C.R}")
        print(f"    {C.MAG}8{C.R}  Preset: 1,000,000 money + 1 quadrillion carrots")
        print(f"    {C.MAG}9{C.R}  Max out (money 1e9, carrots 1 quadrillion, items 9999)")
        print(f"\n  {C.B}tool{C.R}")
        print(f"    {C.CYAN}r{C.R}  Refresh            {C.YEL}b{C.R}  Restore backup     {C.RED}0{C.R}  Exit")
        ch = input(f"\n  {C.ORANGE}> {C.R}").strip().lower()

        if   ch == "1": do_set("Money", "money", v["Money"])
        elif ch == "2": do_set("Carrots", "carrots", v["Carrots"])
        elif ch == "3": do_set("Coins earned", "coins", v["CoinsEarned"])
        elif ch == "4": do_set("Keys", "keys", v["Keys"])
        elif ch == "5": do_set("Mandragoras", "mandragoras", v["Mandragoras"])
        elif ch == "6": do_set("Ultimate pts", "ultimate", v["UltimatePoints"])
        elif ch == "7":
            if confirm_write(path):
                print(f"  {C.DIM}{backup(path)}{C.R}")
                apply(path, money=MONEY_DEFAULT, keys=9999, mandragoras=9999, ultimate=9999)
                print(f"  {C.GREEN}items given (Keys/Mandragoras/Ultimate = 9999, money = 1,000,000).{C.R}")
            pause()
        elif ch == "8":
            if confirm_write(path):
                print(f"  {C.DIM}{backup(path)}{C.R}")
                apply(path, money=MONEY_DEFAULT, carrots=CARROTS_DEFAULT)
                print(f"  {C.GREEN}preset applied.{C.R}")
            pause()
        elif ch == "9":
            if confirm_write(path):
                print(f"  {C.DIM}{backup(path)}{C.R}")
                apply(path, money=1_000_000_000, carrots=CARROTS_DEFAULT,
                      keys=9999, mandragoras=9999, ultimate=9999)
                print(f"  {C.GREEN}maxed.{C.R}")
            pause()
        elif ch == "u":
            if not HAVE_NRBF:
                print(f"  {C.RED}nrbf.py not found next to this script.{C.R}"); pause(); continue
            print(f"\n  {C.B}Max upgrades{C.R}  {C.DIM}sets all 59 tool/robot upgrades to a level.")
            print(f"  Note: 'Ultimate' upgrades likely cap at 1, and a very high level can")
            print(f"  crash the game (level indexes a stat table). Try 5–10 first.{C.R}")
            raw = input(f"  {C.ORANGE}level [10] > {C.R}").strip() or "10"
            try: lvl = int(raw)
            except Exception: print(f"  {C.RED}not a number.{C.R}"); pause(); continue
            if confirm_write(path):
                print(f"  {C.DIM}{backup(path)}{C.R}")
                cnt = max_upgrades(path, lvl)
                print(f"  {C.GREEN}set {cnt} upgrades to level {lvl}.{C.R}")
            pause()
        elif ch == "r":
            continue
        elif ch == "b":
            orig = path + ".ORIGBAK"
            if os.path.exists(orig):
                shutil.copy2(orig, path); print(f"  {C.GREEN}restored original.{C.R}")
            else:
                print(f"  {C.RED}no .ORIGBAK backup found.{C.R}")
            pause()
        elif ch == "0":
            print(f"  {C.GREY}bye.{C.R}"); return

# ------------------------------------------------------------------ cli -----
def main():
    ap = argparse.ArgumentParser(description="Quadrillion Carrots save editor")
    ap.add_argument("--money", type=parse_amount)
    ap.add_argument("--carrots", type=parse_amount)
    ap.add_argument("--coins", type=parse_amount)
    ap.add_argument("--keys", type=parse_amount)
    ap.add_argument("--mandragoras", type=parse_amount)
    ap.add_argument("--ultimate", type=parse_amount)
    ap.add_argument("--max-upgrades", type=int, metavar="LEVEL",
                    help="set every tool/robot upgrade to LEVEL")
    ap.add_argument("--path")
    ap.add_argument("--restore", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    # no flags -> interactive menu
    if not any([args.money, args.carrots, args.coins, args.keys, args.mandragoras,
                args.ultimate, args.max_upgrades is not None, args.restore, args.dry_run]):
        menu(); return

    enable_ansi()
    path = args.path or save_path()
    orig = path + ".ORIGBAK"

    if args.restore:
        if not os.path.exists(orig): sys.exit(f"[!] no backup: {redact(orig)}")
        shutil.copy2(orig, path); print(f"[+] restored from {redact(orig)}"); return
    if not os.path.exists(path): sys.exit(f"[!] save not found: {redact(path)}")

    if not args.dry_run and game_open(path):
        print("[*] game is open — closing it..."); close_game(path)

    s, f = load_fields(path)
    print(f"current: Money={s.read(f['Money'])}  Carrots={s.read(f['Carrots'])}  "
          f"CoinsEarned={s.read(f['CoinsEarned'])}")
    if args.dry_run: print("[dry-run] nothing written."); return
    print(f"[+] {backup(path)}")
    apply(path, money=args.money, carrots=args.carrots, coins=args.coins,
          keys=args.keys, mandragoras=args.mandragoras, ultimate=args.ultimate)
    changed = {k: getattr(args, k) for k in
               ("money","carrots","coins","keys","mandragoras","ultimate")
               if getattr(args, k) is not None}
    if changed:
        print("[+] set " + ", ".join(f"{k}={val:,}" for k, val in changed.items()))
    if args.max_upgrades is not None:
        if not HAVE_NRBF: sys.exit("[!] nrbf.py not found next to this script.")
        cnt = max_upgrades(path, args.max_upgrades)
        print(f"[+] set {cnt} upgrades to level {args.max_upgrades}")
    print("[+] done. Launch the game and check once (watch for Steam Cloud revert).")


if __name__ == "__main__":
    main()
