#!/usr/bin/env python3
"""fpsjudge.py <runs dir> <t1|t2|t3|t3c|t3c2|t3i|t3k|t2k|t2r|e7>: PASS (exit 0) / FAIL (1) / UNCHECKED (2) of one fpsgrid.sh test (lane FPS2-H W17, plan_fps_2026-11-28_v2.md section 3).
Compare = statecmp.compare(1/60 s control, other grid, --tick g_tick_number --ftol 0, ptr / mask / env / sound lists) over the RACE WINDOW only
(FPS2-PROOF W17): from the record where g_tick_number is reset (race start) to the last record before race phase 7; the records before
the reset are frontend / loading frames (frame-counted menus, wall clock: they differ by grid by design) and phase 7 is the results / cup scene.
The window is written as <run>/win.bin (first record = full image).  Full report in
<runs>/<test>.cmp.txt.  A differing word is GAMEPLAY (fails) when it lies in statecmp.DENY_RANGES (cars, vehicles, aibots) or its symbol matches
statecmp.DENY_NAME or GAME below, unless it is a CLOCK word: one that also differs between fg_t1a and fg_t3c (same steps, only the grid clock
differs: the race camera sway reads g_last_frame_ticks, cl_camera_update.c:674; trigger / fx timers; original behaviour, wall clock).
The clock control is REFUSED (every test FAILs, nothing waived) unless every Present of its race window in BOTH runs is exactly 1 step
(FPS4 W17: the old 59.94 Hz fg_t3c had a 2-step frame, so its words could be step effects).
A car / vehicle / aibot word (DENY_RANGES) is never waived: any gameplay effect of a clock word shows there.
THREE CLASSES (lane R1 W17, plan_repair_2026-11-29_v2 R1, user decision D1): GAMEPLAY = DENY_RANGES, GAME_RANGES (exact stats / score / ranking /
trigger / event-log extents), DENY_NAME or GAME by name (g_sound* names skip the name rule: "car" in g_sound_car_* is not a car); INFO = exact lists
only: NOPLAY, INPUTS, the clock set, data/state_sound.txt (statecmp puts those on its SOUND line, they never reach the word rows); UNCLASSIFIED =
every other differing word.  Verdict: a failed structural check or gameplay > 0 = FAIL (exit 1); else unclassified > 0 = UNCHECKED (exit 2, the
count per symbol largest first, rows in <runs>/<test>.unclassified.txt); else PASS (exit 0).  UNCHECKED is not a pass.
NOPLAY = exact words (not symbols, not ranges) whose every reader is shown to be frontend / audio only (FPS7 + FPS8 W17): they are INFO.
Steps per Present come from g_tick_number (+1 per step).  --selftest checks the step and word rules on made-up values.
t2r (lane FPS19 W17): the window is ROUND 2 (win2.bin: the first record after the round-1 phase-7 stay to the next phase >= 7), and both runs must
stay > 120 ticks in phase 7 with the cup scene on (g_cup_scene_64cbdc = 1), leave it, and the 1/30 s run present one tick parity there.
e7: prints TK7 for fpsgrid.sh t2r from fg_t1 (same script up to the round end).
RNG PROBE (lane FPS21 W17): with SA_EXE / SA_DELTA set and runs recorded with SH_END past freeze.c's sh_rng_probe, every test (also
`fpsjudge.py <runs> probe`) prints the first g_tick_number (from the race start on, both rounds) where the RpRandom fingerprint differs, for the
frame start probe (after the frame's steps, before its render) and the frame end probe (after the render), with the race phase of each side.
WINDOW KINDS (lane R3 W17, plan_repair_2026-11-29_v2 R3; report only, the default windows and their verdicts are unchanged): an optional third
argument `fpsjudge.py <runs> <test> race|r2|p7` picks the compared window: race (default; t2r defaults to r2) = race start .. last record before
phase 7; r2 = round 2 (win2.bin); p7 = the round-1 phase-7 stay (win_p7.bin: first record with phase >= 7 .. last phase-7 record, i.e. up to the
step after the phase-7 tkey press that leaves the standings).  Same three classes and the same structural checks; reports <test>_<kind>.cmp.txt.
Every verdict line names its window and the steps each run made inside it.  Extra report lines: ALIGN = compared frames whose race phase differs
and frames whose racef differs (two numbers; statecmp prints only their union), cross-checked against statecmp's union count; FIRST DIFF = the
first divergent compared frame with its g_tick_number, both phases and its rows by class; STEPS = steps per Present per race phase, whole run
(the structural checks still use phase 6 only).  FPSJ_OUT=<dir>: reports and window files go there instead of <runs> / <run> (re-judges of
another lane's saved runs leave its files untouched)."""
import io, os, re, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import statecmp

TICK = 0x7ef804      # g_tick_number
CUP = 0x64cbdc       # g_cup_scene_64cbdc: 1 once cup_scene_place_object ran (an_ok_002.c)
GAME = re.compile(r"fx|effect|partic|weapon|mine|player|score|course|spline|hud", re.I)
INPUTS = (0x7EF820, 0x7EF820 + 24 * 0x4C)     # g_player_inputs[12] + g_player_inputs_previous[12]: the frame's records, not state (a tap of a stepless frame sits in the skipped Present)
# FPS8 W17: words proven unable to affect play (readers named); the other fields of the same records stay gameplay
NOPLAY = frozenset([0x8C80A0 + 0x34 * i + 0x8 for i in range(30)]      # g_menu_item_anims[30] field +0x8 = ITEM_FADE: menu_items_animate_update writes / reads it, nothing else
                   + [0x89DE00]                                       # g_gfx_89de00 wipe alpha: only ui_draw_curved_wipe (an_hk_586 uses its address as a loop bound)
                   + [0x8BDCC0]                                       # voice queue count of table 3 (voice_queue_select_tables): voice_queue_* / sound only
                   + [0x8BE800 + 0x28 * i + o for i in range(32) for o in (0x8, 0x10)]    # its 32 entries: +0x8 player, +0x10 elapsed (voice_queue_add / advance_timers)
# FJ1 W17 (agents/fj1_w17/notes.md: every row with its readers; user rule 2026-11-29: exact words / exact struct fields, visual / sound / frontend only)
                   # render: g_vehicle_render_660570[4][3] (last tyre-mark query position) + TyreMarkSet g_game_6605a0[4] (stride 0xf54) .mark[64] (+0..+0xf00)
                   # and .count (+0xf40): written / read only by vehicle_tyre_marks_collect_triangles and vehicle_tyre_marks_render (both from vehicle_render)
                   + [0x660570 + 4 * i for i in range(12)]
                   + [0x6605A0 + 0xF54 * v + o for v in range(4) for o in list(range(0, 0xF00, 4)) + [0xF40]]
                   # frontend: g_menu_item_anims[30].state (+0x4): menu_items_animate_update / menu_update (menu input and fade), frontend_draw, mfl_settings_menu
                   + [0x8C80A0 + 0x34 * i + 0x4 for i in range(30)]
                   # sound: g_car_6aaf64[4] voice idle counters (player_voice_counter_increment -> voice_queue_player_update) + g_weapon_6aaf74 (sound_tick_counter_increment)
                   + [0x6AAF64, 0x6AAF68, 0x6AAF6C, 0x6AAF70, 0x6AAF74]
                   # sound: the 4 voice queue tables (32 entries x 0x28, voice_queue_select_tables): read only by voice_queue_* / player_voice_counter_increment
                   + [t + 4 * i for t in (0x8BD7C0, 0x8BDCE0, 0x8BE220, 0x8BE800) for i in range(32 * 10)]
                   # render: particles_add emitter staging (size 6c50c8, vec2 6c50cc/d0, position 6c5118..20): only reader particles_add -> ParticlePool -> particles_flush (PTank)
                   + [0x6C50C8, 0x6C50CC, 0x6C50D0, 0x6C5118, 0x6C511C, 0x6C5120]
                   # render: FxTrailSystem g_particles_7519e4[4] (stride 0x1e8) history / active / age / lifetime / fade / part (+0x4..+0x1e0; not .batch, not +0x1e0):
                   # fx_trail_batches_update, fx_explosion_spawn (own guard), effects reset / init
                   + [0x7519E4 + 0x1E8 * s + o for s in range(4) for o in range(0x4, 0x1E0, 4)]
                   # render: particle batch records 0 / 3 (0x759708 + n * 0x68) +0xc strip count: particle_batch_*, fx_system_flush, fx_ribbon_flush_spline
                   + [0x759714, 0x75984C]
                   # render: trail quad words of trail_particle_add_n (RwIm2D buffer 0x843ea0, drawn by trail_particles_render_setup).  The buffer is also the physics
                   # ContactTriangle scratch (0x90 each): these 5 words are its gaps (+0x54 / 58 / 60 / 64 of triangle 0, +0x38 of triangle 1) that no physics reader reads
                   + [0x843EF4, 0x843EF8, 0x843F00, 0x843F04, 0x843F68]
                   # FPS18 (agents/fps3_w17/FPS18.md, user-approved): render counter with no reader (vehicle_skidmarks_render and the flamethrower callback only ++ it)
                   + [0x7EF74C]
                   # render: the effect trail slot bitmap word that the render frees off screen (effect_trails_render_all); the handles only feed effect functions
                   + [0x6F1E20]
                   # render: 16 Im2D quad words in the physics triangle scratch; physics rewrites every word it reads in the same query (car_wheel_contact_update_cb_477170)
                   + [b + o for b in (0x8448B0, 0x8448CC, 0x8448E8, 0x844904) for o in (0x0, 0x4, 0x8, 0xC)])
# R1 W17: exact gameplay extents (addresses from src/symbols.txt and the extern comments in src/; review F1).  Waived only by the clock set,
# like the name rule (g_event_log_time holds timestamps that differ between fg_t1a and fg_t3c); never by NOPLAY (no overlap, selftest)
GAME_RANGES = [(0x8C8AE0, 0x8C8AE0 + 4 * 0x138, "g_player_stats_race[4] (PlayerStatRecord 0x138)"),
               (0x8D8B40, 0x8D8B40 + 4 * 4, "player_points[4]"),
               (0x8C7E30, 0x8C7E34, "leader_index"), (0x8C7E40, 0x8C7E50, "distance_to_leader[4] (= g_distances_update_8c7e44..4c)"),
               (0x8C7E60, 0x8C7E64, "g_distances_8c7e60"),
               (0x7106E0, 0x7106E0 + 300 * 0x8C, "g_triggers[300] (Trigger 0x8c)"), (0x71AAF4, 0x71AAF8, "g_trigger_count"),
               (0x8BD74C, 0x8BD750, "g_collision_triangle_count"),
               (0x7E7F60, 0x7EAB64 + 256 * 0x40, "g_event_log_head / _type[256] / _time[256] / _param[256] / _args[256] (0x20) / _data[256] (0x40)")]
ROW = re.compile(r"^  ([0-9a-f]{8}) (\S+)\s+(\d+)\s+(\d+) ([0-9a-f]{8}) ([0-9a-f]{8}) writes (\d+) maxulp (\S+)")
D = os.path.join(HERE, "data")
LISTS = dict(ptr=D + "/state_ptrwords.txt", mask=D + "/state_mask.txt", env=D + "/state_env.txt", sound=D + "/state_sound.txt")


def car(va):
    return any(lo <= va < hi for lo, hi, _ in statecmp.DENY_RANGES)


def wclass(va, sym, clock=()):
    """gameplay / clock / info / unclassified of one differing word (R1 W17, D1)"""
    if car(va):
        return "gameplay"
    if va in clock:
        return "clock"
    if va in NOPLAY or INPUTS[0] <= va < INPUTS[1]:
        return "info"
    if any(lo <= va < hi for lo, hi, _ in GAME_RANGES):
        return "gameplay"
    if not sym.startswith("g_sound") and (statecmp.DENY_NAME.search(sym) or GAME.search(sym)):     # "car" in g_sound_car_* is not a car: such words stay unclassified
        return "gameplay"
    return "unclassified"


def gameplay(va, sym):
    return wclass(va, sym) == "gameplay"


def steps(path):
    """[(phase, steps of the frame)] per Present after the first (pages that did not change carry their value)"""
    out, last, cur = [], None, None
    for h, regs, pages in statecmp.records(path):
        p = (TICK - h["base"]) // statecmp.PAGE
        if p in pages:
            cur = struct.unpack_from("<I", pages[p], (TICK - h["base"]) % statecmp.PAGE)[0]
        if last is not None and cur is not None:
            out.append((h["phase"], (cur - last) & 0xffffffff))
        last = cur
    return out


def wsteps(path):
    """[(phase, steps)] of each race-window Present after the window's first record (same bounds as window(): g_tick_number reset .. phase 7)"""
    tp, cur = [], None
    for h, regs, pages in statecmp.records(path):
        p = (TICK - h["base"]) // statecmp.PAGE
        if p in pages:
            cur = struct.unpack_from("<I", pages[p], (TICK - h["base"]) % statecmp.PAGE)[0]
        tp.append((h["phase"], cur))
    s = next((i for i in range(1, len(tp)) if tp[i][1] < tp[i - 1][1]), 0)
    e = next((i for i in range(s, len(tp)) if tp[i][0] >= 7), len(tp))
    return [(tp[i][0], (tp[i][1] - tp[i - 1][1]) & 0xffffffff) for i in range(s + 1, e)]


def one_step(path):
    """(ok, {steps: Presents}) over the whole race window: ok = at least 100 Presents, every one exactly 1 step"""
    h = {}
    for _, s in wsteps(path):
        h[s] = h.get(s, 0) + 1
    return set(h) == {1} and h[1] >= 100, h


WINS = dict(race="win.bin", r2="win2.bin", p7="win_p7.bin")


def outdir(d):
    """FPSJ_OUT (R3 W17) or d"""
    return os.environ.get("FPSJ_OUT") or d


def window(path, r2=False, kind=None):
    """<run>/win.bin: the records from the g_tick_number reset to the last one before phase 7, the first one as a full image (r2: win2.bin, round 2;
    kind p7: win_p7.bin, the round-1 phase-7 stay).  With FPSJ_OUT the file is <FPSJ_OUT>/<run name>.<win file>"""
    kind = kind or ("r2" if r2 else "race")
    out = os.path.join(os.environ["FPSJ_OUT"], os.path.basename(os.path.dirname(path)) + "." + WINS[kind]) if os.environ.get("FPSJ_OUT") else os.path.join(os.path.dirname(path), WINS[kind])
    ticks, phases, mem = [], [], None
    for h, regs, pages in statecmp.records(path):
        if mem is None:
            mem = bytearray(statecmp.PAGE * len(pages))
        for i, d in pages.items():
            mem[i * statecmp.PAGE:(i + 1) * statecmp.PAGE] = d
        ticks.append(struct.unpack_from("<I", mem, TICK - h["base"])[0]); phases.append(h["phase"])
    s = next((i for i in range(1, len(ticks)) if ticks[i] < ticks[i - 1]), 0)
    mem = bytearray(len(mem))
    e = next((i for i in range(s, len(ticks)) if phases[i] >= 7), len(ticks))
    if kind == "p7":        # R3: round-1 phase-7 stay (the standings / cup scene up to the step after the tkey press that leaves it)
        s, e = e, next((i for i in range(e, len(ticks)) if phases[i] != 7), len(ticks))
    if kind == "r2":      # round 2: after the round-1 phase >= 7 stay up to the next one (ticks run on: scen_flags 4096)
        s = next((i for i in range(e, len(ticks)) if phases[i] < 7), len(ticks))
        e = next((i for i in range(s, len(ticks)) if phases[i] >= 7), len(ticks))
    with open(out, "wb") as f:
        for n, (h, regs, pages) in enumerate(statecmp.records(path)):
            if n < s:
                for i, d in pages.items():
                    mem[i * statecmp.PAGE:(i + 1) * statecmp.PAGE] = d
                continue
            if n >= e:
                break
            if n == s:
                for i, d in pages.items():
                    mem[i * statecmp.PAGE:(i + 1) * statecmp.PAGE] = d
                pages = {i: bytes(mem[i * statecmp.PAGE:(i + 1) * statecmp.PAGE]) for i in range(len(mem) // statecmp.PAGE)}
            f.write(struct.pack("<10I", 0x31464853, h["frame"], h["phase"], h["racef"], len(pages), len(regs), h["img"][0], h["img"][1] - h["img"][0], h["base"], h["delta"]))
            f.write(b"".join(struct.pack("<2I", lo, hi - lo) for lo, hi in regs))
            f.write(b"".join(struct.pack("<I", i) + d for i, d in pages.items()))
    return out


def pairs(fa, fb, tick=True):
    """[(g_tick_number, phase A, phase B, racef A, racef B)] per compared frame, paired exactly like statecmp.compare (by g_tick_number, else by index)"""
    out, gs, mem = [], (statecmp.records(fa), statecmp.records(fb)), [None, None]
    def rd(s, r):
        h, _, pg = r
        if mem[s] is None:
            mem[s] = bytearray(statecmp.PAGE * len(pg))
        for i, d in pg.items():
            mem[s][i * statecmp.PAGE:(i + 1) * statecmp.PAGE] = d
        return h
    tk = lambda s: struct.unpack_from("<I", mem[s], TICK - base)[0]
    while True:
        try:
            ra, rb = next(gs[0]), next(gs[1])
        except StopIteration:
            break
        ha, hb = rd(0, ra), rd(1, rb)
        base = ha["base"]
        if tick:
            try:
                while tk(0) != tk(1):
                    s = 0 if tk(0) < tk(1) else 1
                    h = rd(s, next(gs[s]))
                    ha, hb = (h, hb) if s == 0 else (ha, h)
            except StopIteration:
                break
        out.append((tk(0), ha["phase"], hb["phase"], ha["racef"], hb["racef"]))
    return out


def phist(st):
    """{phase: {steps: Presents}} (R3: every phase, not phase 6 only)"""
    h = {}
    for ph, s in st:
        h.setdefault(ph, {}); h[ph][s] = h[ph].get(s, 0) + 1
    return dict(sorted(h.items()))


def compare(a, b, rep, tick=True, clock=(), hard_only=False, r2=False, kind=None):
    buf = io.StringIO()
    kind = (kind or ("r2" if r2 else "race")) if tick else "whole run"
    if tick:
        a, b = window(a, r2, kind), window(b, r2, kind)
    statecmp.compare(a, b, out=buf, show=100000, ftol="0", tick="%x" % TICK if tick else None, **LISTS)
    t = buf.getvalue(); open(rep, "w").write(t)
    rows = [m for m in map(ROW.match, t.splitlines()) if m]
    words = {int(m.group(1), 16): m for m in rows}
    # hard_only (t3c = the clock control itself, the clock set, the t3i input check): only car / vehicle / aibot words fail, every other word is a clock word
    cls = lambda va, sym: ("gameplay" if car(va) else "clock") if hard_only else wclass(va, sym, clock)
    by = {k: [] for k in ("gameplay", "clock", "info", "unclassified")}
    for va, m in sorted(words.items()):
        by[cls(va, m.group(2))].append(m)
    unc = by["unclassified"]; urep = rep[:-len(".cmp.txt")] + ".unclassified.txt" if rep.endswith(".cmp.txt") else rep + ".unclassified.txt"
    if not hard_only:
        open(urep, "w").write("".join(m.group(0) + "\n" for m in unc))
    v = re.search(r"^VERDICT: (\S+)", t, re.M); n = re.search(r"^compared (\d+) frames", t, re.M)
    # R3 report only: window steps, phase / racef mismatches as two numbers, the first divergent frame's tick and rows
    pr = pairs(a, b, tick)
    mu = re.search(r"^compared \d+ frames .*, (\d+) frames with a different phase/racef", t, re.M)
    fd = re.search(r"^first divergent frame (\d+) ", t, re.M)
    cof = {va: k for k in by for va in (int(m.group(1), 16) for m in by[k])}
    f = int(fd.group(1)) if fd else None
    g = min((int(m.group(3)) for m in by["gameplay"]), default=None)        # first compared frame where a gameplay word differs
    return dict(verdict=v.group(1) if v else "NONE", frames=int(n.group(1)) if n else 0, gp=by["gameplay"], info=by["info"], clk=by["clock"], unc=unc,
                usym=per_symbol(unc), urep=urep, words=set(words), rep=rep, kind=kind,
                wsteps=(sum(s for _, s in steps(a)), sum(s for _, s in steps(b))),
                phmis=sum(1 for x in pr if x[1] != x[2]), rfmis=sum(1 for x in pr if x[3] != x[4]),
                bothmis=sum(1 for x in pr if (x[1], x[3]) != (x[2], x[4])), scmis=int(mu.group(1)) if mu else 0, npairs=len(pr),
                first=(f, pr[f] if f is not None and f < len(pr) else None, [(m.group(1), m.group(2), cof[int(m.group(1), 16)]) for m in rows if int(m.group(3)) == f]),
                gfirst=(g, pr[g] if g is not None and g < len(pr) else None, [(m.group(1), m.group(2)) for m in by["gameplay"] if int(m.group(3)) == g]))


def per_symbol(ms):
    """[(symbol without +0x.., words)] largest first (an array = one row)"""
    h = {}
    for m in ms:
        k = m.group(2).split("+")[0]
        h[k] = h.get(k, 0) + 1
    return sorted(h.items(), key=lambda x: (-x[1], x[0]))


def verdict(ok, c):
    """(word, exit code): FAIL 1 = a structural check failed or a gameplay word differs; UNCHECKED 2 = only unclassified words keep it from PASS 0"""
    if not ok or c["gp"]:
        return "FAIL", 1
    return ("UNCHECKED", 2) if c["unc"] else ("PASS", 0)


def show(tag, word, c, extra):
    print("%s %s: %s; %s window %d Presents (steps in the window: control %d, other %d), VERDICT %s, gameplay words %d, unclassified words %d, clock words %d, info words %d (%s)" % (tag, word, extra, c["kind"], c["frames"], c["wsteps"][0], c["wsteps"][1], c["verdict"], len(c["gp"]), len(c["unc"]), len(c["clk"]), len(c["info"]), c["rep"]))
    print("  ALIGN %s window: %d compared frames, phase mismatches %d, racef mismatches %d (union %d; statecmp union %d%s)" % (c["kind"], c["npairs"], c["phmis"], c["rfmis"], c["bothmis"], c["scmis"],
          "" if (c["bothmis"], c["npairs"]) == (c["scmis"], c["frames"]) else ": ALIGN CHECK MISMATCH, pairing differs from statecmp"))
    f, p, rows = c["first"]
    if f is not None:
        print("  FIRST DIFF %s window: frame %d, g_tick_number %s, phase A %s B %s, racef A %s B %s, %d rows start there: %s" % (c["kind"], f, p and p[0], p and p[1], p and p[2], p and p[3], p and p[4], len(rows),
              ", ".join("%s %s %s" % r for r in rows[:8])))
    g, p, rows = c["gfirst"]
    if g is not None:
        print("  FIRST GAMEPLAY %s window: frame %d, g_tick_number %s, phase A %s B %s, %d gameplay rows start there: %s" % (c["kind"], g, p and p[0], p and p[1], p and p[2], len(rows), ", ".join("%s %s" % r for r in rows[:8])))
    if c["unc"]:
        print("  UNCLASSIFIED %d words in %d symbols (rows: %s), largest first: %s" % (len(c["unc"]), len(c["usym"]), c["urep"], ", ".join("%s %d" % x for x in c["usym"][:20])))
    for m in c["gp"][:12]:
        print("  GAMEPLAY %s %-40s first %s frames %s A %s B %s maxulp %s" % (m.group(1), m.group(2), m.group(3), m.group(4), m.group(5), m.group(6), m.group(8)))
    for m in c["clk"][:6]:
        print("  clock    %s %-40s first %s frames %s maxulp %s" % (m.group(1), m.group(2), m.group(3), m.group(4), m.group(8)))
    for m in c["info"][:12]:
        print("  info     %s %-40s first %s frames %s" % (m.group(1), m.group(2), m.group(3), m.group(4)))


def ph7(path):
    """round-1 phase-7 stay: (first tick, last tick, g_cup_scene_64cbdc at its end, {tick % 2 of the Presents after the first}, left phase 7) or None"""
    w, cur = [], [None, None]
    for h, regs, pages in statecmp.records(path):
        for k, va in enumerate((TICK, CUP)):
            p = (va - h["base"]) // statecmp.PAGE
            if p in pages:
                cur[k] = struct.unpack_from("<I", pages[p], (va - h["base"]) % statecmp.PAGE)[0]
        w.append((h["phase"], list(cur)))
    i = next((i for i, (ph, _) in enumerate(w) if ph == 7), None)
    if i is None:
        return None
    j = next((j for j in range(i, len(w)) if w[j][0] != 7), len(w))
    return w[i][1][0], w[j - 1][1][0], w[j - 1][1][1], {v[0] % 2 for _, v in w[i + 1:j]}, j < len(w)


def taps(run):
    t = os.path.join(run, "trace.raw")
    return [int(x) for x in re.findall(r"^TKEY tap rel=-?\d+ steps=(\d+)", open(t, errors="replace").read(), re.M)] if os.path.exists(t) else None


def hist(st, phase=6):
    h = {}
    for ph, s in st:
        if ph == phase:
            h[s] = h.get(s, 0) + 1
    return h


def probe_va():
    """original VA of freeze.c's sh_rng_probe (ours.map of SA_EXE minus SA_DELTA) or None"""
    exe, d = os.environ.get("SA_EXE"), os.environ.get("SA_DELTA")
    if not exe or not d or not os.path.exists(exe[:-4] + ".map"):
        return None
    for l in open(exe[:-4] + ".map", errors="replace"):
        f = l.split()
        if len(f) >= 3 and f[1] == "_sh_rng_probe":
            return int(f[2], 16) - int(d, 16)
    return None


def probes(path, va):
    """({tick: (hash, phase)} frame start, {tick: (hash, phase)} frame end) from the race start (first g_tick_number reset) on; None if not recorded"""
    st, en, cur, seen, tk, n = {}, {}, {}, False, None, 0
    for h, regs, pages in statecmp.records(path):
        for va_, k in ((TICK, "t"), (va, "p")):
            p = (va_ - h["base"]) // statecmp.PAGE
            if p in pages:
                cur[k] = pages[p][(va_ - h["base"]) % statecmp.PAGE:][:24 if k == "p" else 4]
        if "p" not in cur:
            continue
        t = struct.unpack("<I", cur["t"])[0] if "t" in cur else None
        n += 1
        if tk is not None and t is not None and t < tk and not seen:
            seen = n      # the race-start reset
        tk = t
        if not seen:
            continue
        b0, t0, p0, b1, t1, p1 = struct.unpack("<6I", cur["p"])
        if p0 >= 5:
            st.setdefault(t0, (b0, p0))
        if n > seen and p1 >= 5:
            en.setdefault(t1, (b1, p1))
    return (st, en) if n else None


def probe_report(a, b):
    va = probe_va()
    if va is None:
        print("RNG PROBE: no _sh_rng_probe in the map of SA_EXE (set SA_EXE / SA_DELTA of an fs17 harness link)"); return
    pa, pb = probes(a, va), probes(b, va)
    if not pa or not pb:
        print("RNG PROBE: sh_rng_probe (orig VA %x) not in the recorded pages (rerun with SH_END past it)" % va); return
    for k, what in ((0, "frame start (after the steps, before the render)"), (1, "frame end (after the render)")):
        A, B = pa[k], pb[k]
        com = sorted(set(A) & set(B))
        bad = [t for t in com if A[t][0] != B[t][0]]
        if not bad:
            print("RNG PROBE %s: %d common ticks, no difference" % (what, len(com))); continue
        t = bad[0]; ok = [u for u in com if u < t]
        print("RNG PROBE %s: %d common ticks, %d differ; FIRST tick %d phase A %d B %d (hash A %08x B %08x); last equal tick %s phase %s"
              % (what, len(com), len(bad), t, A[t][1], B[t][1], A[t][0], B[t][0], ok[-1] if ok else None, A[ok[-1]][1] if ok else None))


def judge(runs, test, kind=None):
    bin_ = lambda tag: os.path.join(runs, tag, "statehash.bin")
    if test == "e7":      # TK7 = ~5 s into the round-1 standings, odd (the 1/30 s run presents odd ticks in phase 7)
        p = ph7(bin_("fg_t1")) if os.path.exists(bin_("fg_t1")) else None
        if not p:
            print("E7 FAIL: no phase-7 record in %s (run fpsgrid.sh t1 first)" % bin_("fg_t1")); return 1
        print("E7: fg_t1 enters phase 7 at tick %d; TK7=%d" % (p[0], p[0] + 301 - (p[0] + 300) % 2)); return 0
    need = {"t1": ["fg_t1", "fg_t1b"], "t3i": ["fg_t1i", "fg_t3i"], "t3c": ["fg_t1a", "fg_t3c"], "t3c2": ["fg_t1a", "fg_t3c2"], "t3k": ["fg_t1k", "fg_t3k"], "t2k": ["fg_t1k", "fg_t2k"], "t2r": ["fg_t1r", "fg_t2r"], "probe": ["fg_t1r", "fg_t2r"]}.get(test, ["fg_t1", "fg_" + test])
    miss = [t for t in need if not os.path.exists(bin_(t))]
    if miss:
        print("%s FAIL: missing run(s) %s under %s" % (test.upper(), " ".join(miss), runs)); return 1
    a, b = need
    if test == "probe":
        probe_report(bin_(a), bin_(b)); return 0
    sa, sb = steps(bin_(a)), steps(bin_(b))
    ha, hb = hist(sa), hist(sb)
    print("STEPS per Present per race phase (whole run; report only): %s %s, %s %s" % (a, phist(sa), b, phist(sb)))
    od = outdir(runs); sfx = "_" + kind if kind else ""
    ok_a = set(ha) <= {1}
    if test == "t1":
        c = compare(bin_(a), bin_(b), os.path.join(od, "t1.cmp.txt"), tick=False)
        tk = "TKEY t0" in open(os.path.join(runs, a, "trace.raw"), errors="replace").read()
        ok = c["verdict"] == "IDENTICAL" and ok_a and set(hb) <= {1} and tk and c["frames"] >= 100
        word, code = verdict(ok, c)
        show("T1", word, c, "phase-6 steps per Present %s / %s, keyboard script active %s" % (ha, hb, tk))
        if c["unc"]:      # plan R1 negative 5: identical runs must not differ; such words are run-to-run noise (rule 24: no mask without the user)
            print("  T1 RUN-TO-RUN NOISE: %d unclassified words differ between two identical runs: report, do not mask" % len(c["unc"]))
        return code
    want = {"t2": lambda h: set(h) <= {1, 2} and h.get(2, 0) > 10 * h.get(1, 0),
            "t2k": lambda h: set(h) <= {1, 2} and h.get(2, 0) > 10 * h.get(1, 0),
            "t2r": lambda h: set(h) <= {1, 2} and h.get(2, 0) > 10 * h.get(1, 0),
            "t3": lambda h: set(h) <= {0, 1} and h.get(0, 0) * 3 > h.get(1, 0),
            "t3c": lambda h: set(h) == {1},
            "t3c2": lambda h: set(h) <= {0, 1, 2} and h.get(2, 0) + h.get(0, 0) >= 1,
            "t3i": lambda h: set(h) <= {0, 1} and h.get(0, 0) * 3 > h.get(1, 0),
            "t3k": lambda h: set(h) <= {0, 1} and h.get(0, 0) * 3 > h.get(1, 0)}[test]
    clock, cnote = set(), "clock control fg_t1a / fg_t3c missing: no word waived"
    if os.path.exists(bin_("fg_t1a")) and os.path.exists(bin_("fg_t3c")):
        (o1, w1), (o3, w3) = one_step(bin_("fg_t1a")), one_step(bin_("fg_t3c"))
        if not (o1 and o3):
            print("%s FAIL: clock control REFUSED: race-window steps per Present fg_t1a %s, fg_t3c %s (each run needs >= 100 Presents, all exactly 1 step;"
                  " a 0- or 2-step frame lets the clock set hide a step effect); rerun fpsgrid.sh t3c with a fresh fg_t1a / fg_t3c" % (test.upper(), w1, w3))
            return 1
        cnote = "clock control race-window steps fg_t1a %s fg_t3c %s" % (w1, w3)
    if test != "t3c" and cnote.startswith("clock control race"):
        clock = compare(bin_("fg_t1a"), bin_("fg_t3c"), os.path.join(od, "clock.cmp.txt"), hard_only=True)["words"]
        cnote = "%s, %d words" % (cnote, len(clock))
    c = compare(bin_(a), bin_(b), os.path.join(od, test + sfx + ".cmp.txt"), clock=clock, hard_only=test == "t3c", r2=test == "t2r", kind=kind)
    ok = not c["gp"] and c["verdict"] != "UNJUDGED" and c["frames"] >= 100 and ok_a and want(hb)
    extra = "phase-6 steps per Present control %s, %s %s; %s" % (ha, b, hb, "t3c = the clock control: only car / vehicle / aibot words fail; " + cnote if test == "t3c" else cnote)
    if test == "t2r":      # fs14 proof: > 2 s of cup scene in both runs, both leave phase 7, one tick parity at 1/30 s (a press both grids see)
        pa, pb = ph7(bin_(a)), ph7(bin_(b))
        ok = ok and bool(pa and pb) and pa[1] - pa[0] > 120 and pa[2] == 1 == pb[2] and pa[4] and pb[4] and len(pb[3]) == 1
        extra += "; ROUND 2 window (win2.bin); phase-7 stay (first tick, last tick, cup scene, parities, left) control %s, %s %s" % (pa, b, pb)
    if test == "t3i":
        ta, tb = taps(os.path.join(runs, a)), taps(os.path.join(runs, b))
        tap_ok = bool(ta) and set(ta) == {1} and bool(tb) and 0 in tb
        extra += "; taps (steps of the tap frame) 1/60 %s, 1/120 %s" % (ta, tb)
        if os.path.exists(bin_("fg_t1")):
            d = compare(bin_("fg_t1"), bin_(a), os.path.join(od, "t3i_input.cmp.txt"), hard_only=True)
            tap_ok = tap_ok and d["verdict"] == "DIVERGENT"
            extra += "; fg_t1 vs fg_t1i %s (must be DIVERGENT: the taps reached the game)" % d["verdict"]
        else:
            extra += "; fg_t1 missing: input reach not checked"
        ok = ok and tap_ok
    word, code = verdict(ok, c)
    show(test.upper(), word, c, extra)
    probe_report(bin_(a), bin_(b))
    return code


def selftest():
    assert gameplay(0x8B06E0 + 0x40, "player_car+0x40") and gameplay(0x600000, "g_effects_update_6af870") and gameplay(0x600000, "g_camera_7ef7d8")
    assert not gameplay(0x6ad40c, "g_sound_car_6ad230+0x1dc") and gameplay(0x600000, "g_vehicle_render_660578")
    assert not gameplay(0x600000, "g_data_7dab90") and not gameplay(0x600000, "frames_total") and not gameplay(0x7EF824, "g_player_inputs+0x4")
    assert not gameplay(0x8C827C, "g_hud_menu_8c81cc+0xb0") and not gameplay(0x8C8278, "g_hud_menu_8c81cc+0xac") and gameplay(0x8C8280, "g_hud_menu_8c81cc+0xb4")
    assert not gameplay(0x8BE838, "g_weapon_ai_8be800+0x38") and not gameplay(0x8BE834, "g_weapon_ai_8be800+0x34") and gameplay(0x8BDCC4, "g_weapon_ai_8bdcc4")
    assert not gameplay(0x89DE00, "g_gfx_89de00") and len(NOPLAY) == 5710          # 96 (FPS8) + 5660 (FJ1) - 64 (FJ1 voice tables hold the FPS8 entry words) + 18 (FPS18)
    # FJ1: one new word per group is info, and the planted gameplay neighbour of each group still fails (agents/fj1_w17/notes.md)
    fj1 = [((0x6605A8, "g_vehicle_render_6605a8"), (0x6614EC, "g_vehicle_render_6614ec")),        # tyre marks: .lift of record 0 stays gameplay
           ((0x8C8278, "g_hud_menu_8c81cc+0xac"), (0x8C8274, "g_hud_menu_8c81cc+0xa8")),          # menu .state / .item_id
           ((0x6AAF74, "g_weapon_6aaf74"), (0x6AAF78, "g_weapon_6aaf74+0x4")),                    # sound tick counter / next word
           ((0x8BD7E8, "g_weapon_ai_8bd7c0+0x28"), (0x8BDCC4, "g_weapon_ai_8bdcc4")),            # voice table 0 / word after it
           ((0x6C50D0, "g_particles_6c50d0"), (0x6C5124, "g_particles_6c5124")),                  # emitter vec2 / emitter block
           ((0x751B4C, "g_effects_update_751b40+0xc"), (0x7519E4, "g_particles_7519e4")),         # trail active[5] / .batch
           ((0x75984C, "g_particles_7597cc+0x80"), (0x759850, "g_particles_7597cc+0x84")),        # batch 3 +0xc / +0x10
           ((0x843F68, "g_trail_particle_843f0c+0x5c"), (0x843F0C, "g_trail_particle_843f0c"))]   # triangle gap / triangle 0 edge normal (physics reads it)
    fj1 += [((0x7EF74C, "g_vehicle_render_7ef74c"), (0x7EF750, "g_vehicle_render_7ef750")),         # FPS18: render counter / segment count
            ((0x6F1E20, "g_gfx_6f1e20"), (0x6F1E24, "g_gfx_6f1e20+0x4")),                           # FPS18: slot bitmap word 0 / word 1
            ((0x8448BC, "g_trail_particle_843f0c+0x9b0"), (0x8448C0, "g_trail_particle_843f0c+0x9b4"))]   # FPS18: quad word / next word (not in the list)
    for (va, sym), (pva, psym) in fj1:
        assert not gameplay(va, sym) and gameplay(pva, psym), (hex(va), hex(pva))
    # R1 W17 (plan_repair_2026-11-29_v2 R1 negatives 1-4): three classes, exact lists only for INFO
    assert wclass(0x8C8D14, "g_game_8c8d14") == "gameplay"                       # neg 1: g_player_stats_race[1].turbo_used (sh20 t2r) by range, not by name
    assert wclass(0x7DAB90, "g_data_7dab90") == "unclassified" and wclass(0x600000, "g_data_xxxxxx") == "unclassified"     # neg 2
    assert wclass(0x843ED8, "g_trail_843ed8") == "unclassified" and wclass(0x843EFC, "g_trail_843efc") == "unclassified"   # neg 3 (sh20 t2)
    assert wclass(0x843F0C, "g_trail_particle_843f0c") == "gameplay" and wclass(0x843F0C, "g_trail_843f0c") == "unclassified"   # neg 4 (F7): neither name passes
    assert wclass(0x6AD40C, "g_sound_car_6ad230+0x1dc") == "unclassified" and wclass(0x6AD1EC, "g_sound_frame_6ad1ec") == "unclassified"   # prefix rule gone
    assert wclass(0x7EF824, "g_player_inputs+0x4") == "info" and wclass(0x89DE00, "g_gfx_89de00") == "info"            # exact lists
    assert wclass(0x600000, "frames_total", {0x600000}) == "clock" and wclass(0x8B06E0, "player_car", {0x8B06E0}) == "gameplay"   # car never waived
    assert wclass(0x7E8364, "g_event_log_time", {0x7E8364}) == "clock" and wclass(0x7E8364, "g_event_log_time") == "gameplay"     # range: clock waives it
    for lo, hi, nm in GAME_RANGES:
        assert wclass(lo, "g_x") == wclass(hi - 4, "g_x") == "gameplay" and wclass(hi, "g_x") != "gameplay", nm      # exact extents, the next word is outside
        assert not any(lo <= va < hi for va in NOPLAY), nm
    assert wclass(0x8C8AE0 + 4 * 0x138, "g_player_stats_result") == "gameplay" and wclass(0x8C8FC4, "g_x") == "unclassified"   # result array: name only
    fake = lambda va, sym: ROW.match("  %08x %-44s   12   40 3f800000 3f800001 writes 30 maxulp 1" % (va, sym))
    c0 = dict(gp=[], unc=[]); c1 = dict(gp=[], unc=[fake(0x600000, "g_data_xxxxxx")]); c2 = dict(gp=[fake(0x8C8D14, "g_game_8c8d14")], unc=c1["unc"])
    assert verdict(True, c0) == ("PASS", 0) and verdict(True, c1) == ("UNCHECKED", 2) and verdict(True, c2) == ("FAIL", 1) and verdict(False, c0) == ("FAIL", 1)
    assert per_symbol(c1["unc"] + [fake(0x600004, "g_data_xxxxxx+0x4"), fake(0x843ED8, "g_trail_843ed8")]) == [("g_data_xxxxxx", 2), ("g_trail_843ed8", 1)]
    m = ROW.match("  008b1038 player_car+0x958                              12   40 3f800000 3f800001 writes 30 maxulp 1")
    assert m and m.group(2) == "player_car+0x958" and m.group(8) == "1"
    assert hist([(5, 1), (6, 2), (6, 2), (6, 1), (7, 3)]) == {2: 2, 1: 1}
    import tempfile
    d = tempfile.mkdtemp(); p = os.path.join(d, "statehash.bin"); base = TICK & ~0xFFF        # one page holding g_tick_number + a page that changes once
    def rec(ph, tick, pages):
        b = struct.pack("<10I", 0x31464853, 0, ph, 0, len(pages), 0, 0, 0, base, 0)
        for i, v in pages:
            pg = bytearray(4096); struct.pack_into("<I", pg, TICK - base, tick); pg[0] = v
            b += struct.pack("<I", i) + bytes(pg)
        return b
    open(p, "wb").write(rec(5, 9, [(0, 1), (1, 7)]) + rec(5, 0, [(0, 2)]) + rec(6, 1, [(0, 3)]) + rec(7, 2, [(0, 4)]))
    w = list(statecmp.records(window(p)))
    assert [h["phase"] for h, _, _ in w] == [5, 6] and sorted(w[0][2]) == [0, 1] and w[0][2][1][0] == 7 and w[0][2][0][0] == 2 and list(w[1][2]) == [0]
    assert wsteps(p) == [(6, 1)] and one_step(p) == (False, {1: 1})        # 1 step each, but under 100 Presents: refused
    open(p, "wb").write(rec(5, 9, [(0, 1)]) + rec(5, 0, [(0, 2)]) + rec(6, 1, [(0, 3)]) + rec(7, 2, [(0, 4)]) + rec(7, 3, [(0, 5)]) + rec(5, 4, [(0, 6)]) + rec(6, 5, [(0, 7)]) + rec(7, 6, [(0, 8)]))
    w = list(statecmp.records(window(p, r2=True)))      # FPS19 t2r: round 2 = the records between the two phase-7 stays
    assert [h["phase"] for h, _, _ in w] == [5, 6] and w[0][2][0][0] == 6 and ph7(p) == (2, 3, None, {1}, True)
    ok = rec(5, 9, [(0, 1)]) + rec(5, 0, [(0, 2)]) + b"".join(rec(6, t, [(0, 3)]) for t in range(1, 121)) + rec(7, 121, [(0, 4)])
    open(p, "wb").write(ok); assert one_step(p) == (True, {1: 120})
    slip = rec(5, 9, [(0, 1)]) + rec(5, 0, [(0, 2)]) + b"".join(rec(6, t + (t > 60), [(0, 3)]) for t in range(1, 121)) + rec(7, 122, [(0, 4)])
    open(p, "wb").write(slip); assert one_step(p) == (False, {1: 119, 2: 1})       # one 2-step frame (the fg_t3c slip): refused
    def prec(ph, tick, pv):       # FPS21: page 0 = g_tick_number, page 1 = sh_rng_probe at +0x100
        pg = bytearray(4096); struct.pack_into("<I", pg, TICK - base, tick); pr = bytearray(4096); struct.pack_into("<6I", pr, 0x100, *pv)
        return struct.pack("<10I", 0x31464853, 0, ph, 0, 2, 0, 0, 0, base, 0) + struct.pack("<I", 0) + bytes(pg) + struct.pack("<I", 1) + bytes(pr)
    open(p, "wb").write(prec(3, 9, (7, 9, 3, 7, 8, 3)) + prec(5, 0, (1, 0, 5, 7, 9, 3)) + prec(6, 1, (2, 1, 6, 1, 0, 5)))
    assert probes(p, base + 0x1100) == ({0: (1, 5), 1: (2, 6)}, {0: (1, 5)})
    # R3 W17 (plan_repair_2026-11-29_v2 R3): p7 window bounds, per-phase steps, ALIGN as two numbers, FIRST DIFF tick; negatives 1 and 2
    open(p, "wb").write(rec(5, 9, [(0, 1)]) + rec(5, 0, [(0, 2)]) + rec(6, 1, [(0, 3)]) + rec(7, 2, [(0, 4)]) + rec(7, 3, [(0, 5)]) + rec(5, 4, [(0, 6)]) + rec(6, 5, [(0, 7)]) + rec(7, 6, [(0, 8)]))
    w = list(statecmp.records(window(p, kind="p7")))        # p7 = the round-1 phase-7 stay only
    assert [h["phase"] for h, _, _ in w] == [7, 7] and w[0][2][0][0] == 4 and os.path.exists(os.path.join(d, "win_p7.bin"))
    assert [h["phase"] for h, _, _ in statecmp.records(window(p, r2=True))] == [5, 6] == [h["phase"] for h, _, _ in statecmp.records(window(p, kind="r2"))]
    assert phist([(5, 1), (6, 2), (6, 2), (7, 0), (7, 1), (8, 3)]) == {5: {1: 1}, 6: {2: 2}, 7: {0: 1, 1: 1}, 8: {3: 1}}
    carva = 0x8B06E0 + 0x40; cp = (carva - base) // statecmp.PAGE           # a car word (DENY_RANGES): gameplay whatever its name
    assert car(carva)
    def crec(ph, tick, cv=None, full=False, rf=0):
        pg = bytearray(4096); struct.pack_into("<I", pg, TICK - base, tick); pgs = [(0, bytes(pg))]
        if full or cv is not None:
            cpg = bytearray(4096); struct.pack_into("<I", cpg, (carva - base) % statecmp.PAGE, cv or 0); pgs.append((cp, bytes(cpg)))
        if full:
            pgs += [(i, bytes(4096)) for i in range(1, cp)]
        return struct.pack("<10I", 0x31464853, 0, ph, rf, len(pgs), 0, 0, 0, base, 0) + b"".join(struct.pack("<I", i) + x for i, x in pgs)
    def crun(tag, p7car=None, shift=False):
        os.makedirs(os.path.join(d, tag), exist_ok=True); q = os.path.join(d, tag, "statehash.bin")
        open(q, "wb").write(crec(5, 9, 0, True) + crec(5, 0) + b"".join(crec(5 if shift and t == 60 else 6, t, rf=1 if shift and t == 61 else 0) for t in range(1, 121))
                            + b"".join(crec(7, t, p7car if t == 121 else None) for t in range(121, 131)) + crec(8, 131))
        return q
    qa, qb, qc = crun("A"), crun("B", p7car=1), crun("C", shift=True)
    r7, rr = compare(qa, qb, os.path.join(d, "p7.cmp.txt"), kind="p7"), compare(qa, qb, os.path.join(d, "race.cmp.txt"))
    assert verdict(True, r7)[0] == "FAIL" and [m.group(1) for m in r7["gp"]] == ["%08x" % carva] and r7["kind"] == "p7" and r7["frames"] == 10   # neg 1: FAIL in p7
    assert r7["gfirst"][:2] == (0, r7["first"][1]) and rr["gfirst"][0] is None and r7["first"][0] == 0 and r7["first"][1][:3] == (121, 7, 7) and r7["first"][2] == [("%08x" % carva, r7["gp"][0].group(2), "gameplay")]
    assert verdict(True, rr) == ("PASS", 0) and rr["kind"] == "race" and rr["frames"] == 121 and rr["wsteps"] == (120, 120) and rr["first"][0] is None   # ... PASS in race
    assert (rr["phmis"], rr["rfmis"], rr["scmis"]) == (0, 0, 0) and (r7["phmis"], r7["rfmis"]) == (0, 0)
    rc = compare(qa, qc, os.path.join(d, "shift.cmp.txt"))      # neg 2: one Present with phase 5 for 6 (tick 60), one with racef 1 (tick 61)
    assert (rc["phmis"], rc["rfmis"], rc["bothmis"], rc["scmis"], rc["npairs"]) == (1, 1, 2, 2, rc["frames"]) and verdict(True, rc) == ("PASS", 0), rc
    print("fpsjudge selftest OK")


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        selftest(); sys.exit(0)
    if len(sys.argv) not in (3, 4) or sys.argv[3:] and (sys.argv[3] not in WINS or sys.argv[2] in ("t1", "e7", "probe")):
        sys.exit(__doc__)
    sys.exit(judge(sys.argv[1], sys.argv[2], sys.argv[3] if sys.argv[3:] else None))
