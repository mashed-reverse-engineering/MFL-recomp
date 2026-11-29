#!/usr/bin/env python3
"""diffemu.py --cluster ROOT... [--clusters SPEC]   cluster mode (tools/diffemu/cluster.py), results in output/cluster_pilot/results.csv
diffemu.py <name ...> | --all-tier2 | --candidates | --names FILE | --src FILE.c   [--cases N] [--seeds K] [--jobs 3] [--budget SEC] [--force] [--verbose]
Differential emulation: our compiled function (src/automatch_near chunk, output/tier2_candidates, tier 1 / agent sources) against the ORIGINAL bytes of MFL.exe, both in Unicorn
with identical seeded memory and stubbed callees (README "diffemu").  Verdict per function: EQUAL | DIFF | INCONCLUSIVE; output/diffemu_results.csv, cache output/diffemu_cache.csv.
Exit code 1 when a DIFF is found."""
import random
import os, sys
try: import unicorn
except ImportError:      # the packages live in a venv: python3 -m venv ~/.cache/mfl_diffemu_venv; ~/.cache/mfl_diffemu_venv/bin/pip install unicorn==2.1.4 capstone pefile
    py = os.environ.get("DIFFEMU_PY") or os.path.expanduser("~/.cache/mfl_diffemu_venv/bin/python"); os.execv(py, [py] + sys.argv)
import csv, hashlib, shutil, subprocess, tempfile, time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from multiprocessing import Pool
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))      # tools/ last (incexpand only; stdlib and diffemu/ modules win)
import core, seed, incexpand
from core import ROOT, T, sha

OUT = os.path.join(ROOT, "output")
GCC = os.environ.get("DIFFEMU_CC") == "gcc"      # W17 G-A: our side = the i686-w64-mingw32-gcc object of the CC=gcc hybrid (build_overlay.py GCC_FLAGS, mfl_tier2.h copy with float10 = float), own object keys
DOUT = os.environ.get("DIFFEMU_OUT") or (os.path.join(OUT, "diffemu_gcc") if GCC else OUT)      # DIFFEMU_OUT=<dir>: results / cache / diffs of this process go there (tools/t2_auto.py runs); the object cache (~/.cache, content addressed) stays shared; gcc rows never land in the cl results
os.makedirs(DOUT, exist_ok=True)
RESULTS, CACHE, DIFFDIR = (os.path.join(DOUT, f) for f in ("diffemu_results.csv", "diffemu_cache.csv", "diffemu_diffs"))
OBJCACHE = os.environ.get("DIFFEMU_OBJ", os.path.expanduser("~/.cache/mfl_diffemu_obj"))
FLAGS = ["/nologo", "/c", "/Gy", "/O2", "/Ob0"]      # exactly the flags build_overlay.py uses for clusters / tier 2 (it adds /Ob0 for those since 2026-10-24: the verified object is the shipped one): a callee defined in the same chunk is called (hooked at its original address like every callee), not inlined; the original calls it, and the call trace must be comparable
COLS = ["name", "va", "verdict", "cases", "coverage_orig", "coverage_ours", "note"]
TOOLHASH = sha(*[open(os.path.join(core.HERE, f), "rb").read() for f in ("core.py", "diffemu.py", "seed.py")], open(os.path.join(core.TOOLS, "cmpfn.py"), "rb").read())
def cache_key(objkey, n, cases, seeds):
    """the one cache key of a verdict (diffemu and tools/t2_auto.py, W15 F4); eax32: the full-eax compare (core.eax_readers / DIFFEMU_VOID_EAX) is part of the verdict"""
    return sha(objkey, n, cases, seeds, TOOLHASH, T().hash, "eax32" if core.eax_read(n) else "")
MIN_CASES = 20
def srcsha(src):
    """hash of what the object of a verdict is built from (C bytes + inlined .inc text + the .h files of hdrs(src), the source part of the object key); written as column src of the cache row.
    tools/tier_ledger.py (R4b) counts a diffemu row only when it equals srcsha() of the shipped owner file (index() kind tier2 / cluster) today"""
    b = open(src, "rb").read()
    if incexpand.incs(open(src, errors="replace").read()): b += incexpand.read_expanded(src).encode("utf-8")
    hs = hdrs(src); b += b"".join(open(hs[x], "rb").read() for x in sorted(hs) if x.endswith(".h"))      # R4c F1: the .h bytes of the object key (compile_obj), so a header edit or a --src stage dir with other headers changes the stamp
    return hashlib.sha1(b).hexdigest()[:12]


# ---------------------------------------------------------------------------------------------------------- sources
def index():
    """function name -> (C file, kind): tier 2 candidates < tier 1 chunks < agent files < installed tier 2 < enabled clusters (later wins, as in the shipped build)"""
    tb = T(); idx = {}
    for kind, d, pre in (("candidate", "output/tier2_candidates", "an_"), ("tier1", "src/tier1", ""), ("tier1", "src/automatch", "am_"), ("agent", "src/automatch_agent", "ag_"), ("tier2", "src/automatch_near", "an_")):
        d = os.path.join(ROOT, d)
        for f in sorted(os.listdir(d)):
            if f.startswith(pre) and f.endswith(".c") and f != "an_shadow_rt.c":
                for n in core.defs(os.path.join(d, f)):
                    if n in tb.sym: idx[n] = (os.path.join(d, f), kind)
    cd = os.path.join(ROOT, "src", "clusters")      # the shipped owner of a cluster entry (build_overlay.py --clusters, cl_strip)
    for c in [l.strip() for l in open(os.path.join(cd, "enabled.txt")) if l.strip() and not l.startswith("#")]:
        f = os.path.join(cd, "cl_%s.c" % c); ds = core.defs(f)
        for n in open(f).readline().split(":", 1)[1].split():
            if n in ds and n in tb.sym: idx[n] = (f, "cluster")
            else: idx.pop(n, None)      # naked entry thunk: not testable by name; "no source found" instead of a stripped copy
    return idx

def hdrs(src):
    """name -> path of the headers the object of src is compiled with (W14 DT = check_one.py b1fix c4f47234): src/*.h, src/tier1/*.h, then the source dir's .h / .inc (they win);
    the ag_ files include mfl_tier2.h, which is not in src/automatch_agent/.  One helper for compile_obj (object key) and srcsha (R4c F1: the src stamp covers the same .h bytes as the key)"""
    d = os.path.dirname(src); R = os.path.join(ROOT, "src"); hs = {}
    for hd in (R, os.path.join(R, "tier1"), d):
        for x in os.listdir(hd):
            if x.endswith(".h") or hd == d and x.endswith(".inc"): hs[x] = os.path.join(hd, x)
    return hs

def compile_obj(src):
    """object of a whole C file (headers as build_overlay.py sees them), cached by source + headers + flags (like build_overlay.py)"""
    hs = hdrs(src)
    h = sha(*[open(hs[x], "rb").read() for x in sorted(hs) if x.endswith(".h")])      # ponytail: every src/*.h is in every key (a header edit reruns all rows); per-file include scan if that gets costly
    gs = [] if b"compile: /GS" not in open(src, "rb").read() else ["/GS"]      # per-file opt-in for /GS stack-cookie functions (tools/gsfix.py)
    FLAGS_ = FLAGS + gs + (["/G5"] if b"compile: /G5" in open(src, "rb").read() else []) + (["/Op"] if b"compile: /Op" in open(src, "rb").read() else []) + (["/DMFL_DIFFEMU"] if b"diffemu-define: MFL_DIFFEMU" in open(src, "rb").read() else [])      # MFL_DIFFEMU: the diffemu object leaves out code that is not in MFL.exe (mflrw bind)      # VC6-built RenderWare functions (build_overlay.py)
    _m = open(src, "rb").read(); cc = "1310_3077" if b"compile: cl1310b" in _m else "1310" if b"compile: cl1310" in _m else os.environ.get("VC7_CL", "")      # compiler variant (vc7.sh VC7_CL), same rule as tools/cmpfn.py / build_overlay.py
    if incexpand.incs(open(src, errors="replace").read()): h = sha(h, incexpand.read_expanded(src).encode("utf-8"))      # an_hk_612_<grp>.inc: the inlined text joins the key (files without .inc: key unchanged)
    if GCC: return compile_gcc(src, hs, h, FLAGS_)
    key = sha(open(src, "rb").read(), h," ".join(FLAGS_) + (" cc=" + cc if cc else "")); obj = os.path.join(OBJCACHE, key + ".obj")      # variant in the key: a cl 13.00 object of a cl1310 file is never reused; default keys unchanged
    if os.path.exists(obj): return obj, key
    os.makedirs(OBJCACHE, exist_ok=True); os.makedirs(core.cmpfn.WORKROOT, exist_ok=True)
    w = tempfile.mkdtemp(prefix="dx_", dir=core.cmpfn.WORKROOT)
    try:
        for p in hs.values(): shutil.copy(p, w)
        shutil.copy(src, os.path.join(w, "f.c"))
        r = subprocess.run([core.cmpfn.VC7, w, "cl.exe"] + FLAGS_ + ["f.c"], capture_output=True, text=True, timeout=300, env=dict(os.environ, VC7_CL=cc))
        if not os.path.exists(os.path.join(w, "f.obj")): raise RuntimeError("compile error: " + (r.stdout + r.stderr)[-300:])
        shutil.copy(os.path.join(w, "f.obj"), obj + ".tmp%d" % os.getpid()); os.replace(obj + ".tmp%d" % os.getpid(), obj)      # atomic (pid-unique tmp: two workers may compile the same source)
    finally: shutil.rmtree(w, ignore_errors=True)
    return obj, key

_GF = {}
def gcc_flags():
    """GCC_FLAGS / GCC_FLOAT10 read from tools/build_overlay.py (one source of truth; the module runs main() on import) + the gcc version"""
    if not _GF:      # built aside, then published in one step: the compile threads call this at the same time
        import ast; g = {}
        for n in ast.parse(open(os.path.join(core.TOOLS, "build_overlay.py")).read()).body:
            if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and n.targets[0].id in ("GCC_FLAGS", "GCC_FLOAT10"): g[n.targets[0].id] = ast.literal_eval(n.value)
        g["ver"] = subprocess.run(["i686-w64-mingw32-gcc", "-dumpfullversion"], capture_output=True, text=True).stdout.strip()
        if not g["ver"] or len(g) != 3: raise RuntimeError("gcc flags / version not found: %r" % sorted(g))
        _GF.update(g)
    return _GF

def compile_gcc(src, hs, h, FLAGS_):
    """DIFFEMU_CC=gcc: the object build_overlay.gcc_compile makes of this file (same flags, same float10 = float header copy), cached under its own key"""
    if "/GS" in FLAGS_: raise RuntimeError("compile: /GS file stays on cl (plan D2), no gcc object")
    g = gcc_flags(); defs = ["-DMFL_DIFFEMU"] if "/DMFL_DIFFEMU" in FLAGS_ else []
    key = sha(open(src, "rb").read(), h, " ".join(g["GCC_FLAGS"] + defs), "cc=gcc " + g["ver"], "float10=float"); obj = os.path.join(OBJCACHE, key + ".obj")
    if not os.path.exists(obj):
        os.makedirs(OBJCACHE, exist_ok=True); os.makedirs(core.cmpfn.WORKROOT, exist_ok=True); w = tempfile.mkdtemp(prefix="dxg_", dir=core.cmpfn.WORKROOT)
        try:
            for p in hs.values(): shutil.copy(p, w)
            t = open(os.path.join(w, "mfl_tier2.h")).read()
            if g["GCC_FLOAT10"] not in t: raise RuntimeError("%r not in mfl_tier2.h" % g["GCC_FLOAT10"])
            open(os.path.join(w, "mfl_tier2.h"), "w").write(t.replace(g["GCC_FLOAT10"], "typedef float float10;"))
            nm = os.path.basename(src); shutil.copy(src, os.path.join(w, nm))
            r = subprocess.run(["i686-w64-mingw32-gcc"] + g["GCC_FLAGS"] + defs + ["-o", "f.obj", nm], cwd=w, capture_output=True, text=True, timeout=300)
            if r.returncode or not os.path.exists(os.path.join(w, "f.obj")): raise RuntimeError("gcc compile error: " + (r.stdout + r.stderr)[-300:])
            shutil.copy(os.path.join(w, "f.obj"), obj + ".tmp%d" % os.getpid()); os.replace(obj + ".tmp%d" % os.getpid(), obj)
        finally: shutil.rmtree(w, ignore_errors=True)
    co = COFF0(obj); n_ = Counter(sn for n, v, sn in co.syms.values() if sn > 0 and co.secs[sn - 1][4] & 0x20 and not n.startswith("."))
    if max(n_.values(), default=0) > 1: raise RuntimeError("gcc object has a code section with %d functions: gas resolves the calls between them without a relocation, so the callee hooks do not apply (GCC_FLAGS lost -ffunction-sections?)" % max(n_.values()))
    return obj, key


class GccCoff(core.Coff):
    """DIFFEMU_CC=gcc (-ffunction-sections): gas relocates a call to (or the address of) another function of the file against that function's section symbol
    `.text$callee` + 0; such a symbol is named after the one function its section defines, so core.our_code resolves it like the cl call `_callee`: the
    original address (callee hook), its own body for a recursive call, the same-object adapter for X_r.  A static function not inlined stays Unresolved."""
    def __init__(s, path):
        super().__init__(path)
        fn = {}
        for n, v, sn in s.syms.values():
            if sn > 0 and s.secs[sn - 1][4] & 0x20 and not n.startswith("."): fn.setdefault(sn, []).append((v, n))
        for i, (n, v, sn) in list(s.syms.items()):
            if n.startswith(".text") and v == 0 and len(fn.get(sn, ())) == 1 and fn[sn][0][0] == 0: s.syms[i] = (fn[sn][0][1], 0, sn)
COFF0 = core.Coff
if GCC: core.Coff = GccCoff      # core.our_code builds its Coff by this global name (core.py itself unchanged, pinned)


class NCoff(core.Coff):
    """by-name runs only (make_fn; DIFF12 2026-11-29): X_n, the natural-C body of cluster root X, DEFINED in the tested file (a src/clusters entry calling its
    own root) is a callee like any other: its symbol is made undefined, so core.our_code calls the ORIGINAL X through core.n_shim (stubbed, registers built from
    the thunk and recorded), exactly as for an X_n defined in another file.  Before, such a call was "unresolved relocation" (INCONCLUSIVE); nothing else changes.
    Cluster mode (cluster.py) places X_n itself and does not use this class."""
    def __init__(s, path):
        super().__init__(path); tb = T()
        for i, (n, v, sn) in list(s.syms.items()):
            un = core.cmpfn._undecorate(n)
            if sn > 0 and s.secs[sn - 1][4] & 0x20 and un.endswith("_n") and un not in tb.sym and "_" + un not in tb.sym and un[:-2] in tb.sym: s.syms[i] = (n, 0, 0)


# ---------------------------------------------------------------------------------------------------------- one function
def make_fn(name, src, obj):
    """-> (Fn, None) or (None, reason)"""
    tb = T(); d, m = core.defs(src)[name]
    sig, why = core.parse_sig(m, core.typedefs(os.path.dirname(src)))
    if sig is None: return None, why
    va = min(tb.sym[name])
    c0 = core.Coff; core.Coff = NCoff
    try: return core.Fn(name, va, obj, sig), None
    except core.Unresolved as e: return None, "unresolved relocation: %s" % e
    except KeyError as e: return None, str(e)
    finally: core.Coff = c0

def evaluate(fn, cases, seeds, budget=90, first_diff_stop=True):
    """run the cases of fn; -> dict(verdict, cases, skipped Counter, diff (case, descriptions), coverage)"""
    t0 = time.time(); ok = 0; skip = Counter(); diff = None
    tg = core.cmp_targets(fn); core.RETWANT.clear(); core.RETWANT.update(core.ret_wants(fn))
    G = seed.Guide(fn)      # seed.py: coverage-guided struct-shape mutation of the cases while the coverage of the original is low
    SPEC = os.environ.get("DIFFEMU_SPECIALS")      # N-verify 2026-10-23: second pass of NaN / Inf / -0 / denormal words in the pointer windows (both sides): the `<` against NaN branch form (car_damage_update: the original takes `test ah,1; jne` = skip for unordered, C `x < k` is false) shows only when random bits happen to form a NaN
    def _cases():
        base = core.gen_cases(fn.sig, cases, seeds)
        for c in base: yield c
        if SPEC:
            import copy
            for c in base:
                if not c.wins or c.seed % 3: continue
                r_ = random.Random(c.seed ^ 0x51f15e); c2 = copy.copy(c); ws = [[a_, bytearray(b_)] for a_, b_ in c.wins]
                for _ in range(r_.randint(1, 3)):
                    w_ = r_.choice(ws)
                    if len(w_[1]) >= 4:
                        o_ = r_.randrange(len(w_[1]) // 4) * 4; w_[1][o_:o_ + 4] = r_.choice((0x7fc00000, 0xffc00000, 0x7f800000, 0xff800000, 0x80000000, 0x00000001, 0x7f7fffff)).to_bytes(4, "little")
                c2.wins = [(a_, bytes(b_)) for a_, b_ in ws]; yield c2
    for c in _cases():
        if tg and c.seed % 3 == 1 and not c.patch:      # compare-guided input: some globals the original tests against immediates take those values (both sides)
            r_ = random.Random(c.seed ^ 0x9e3779b9); c.patch = {a_: v_ for a_, v_ in r_.sample(tg, min(len(tg), r_.randint(1, 3)))}
        to = core.cmp_offsets(fn)
        if to and c.wins and c.seed % 3 != 0:      # structure fields behind pointer arguments the original compares with an immediate (`cmp [esi+0x18], 2`): written into the windows (both sides)
            r_ = random.Random(c.seed ^ 0x7f4a7c15); ws = [[a_, bytearray(b_)] for a_, b_ in c.wins]
            for d_, v_, sz_ in r_.sample(to, min(len(to), r_.randint(1, 3))):
                w_ = r_.choice(ws)
                if d_ + sz_ <= len(w_[1]): w_[1][d_:d_ + sz_] = v_.to_bytes(sz_, "little")
            c.wins = [(a_, bytes(b_)) for a_, b_ in ws]
        if time.time() - t0 > budget: skip["TIME_BUDGET"] += 1; break
        c = G.prep(c); n0 = len(fn.cov_o)
        st, x = core.run_case(fn, c); G.feed(c, len(fn.cov_o) > n0)
        if st == "equal": ok += 1
        elif st == "skip": skip[x] += 1
        else:
            diff = (c, x); break
    cov = lambda hit, lead: len(hit) / len(lead) if lead else 0.0
    v = "DIFF" if diff else "EQUAL" if ok >= MIN_CASES else "INCONCLUSIVE"
    return dict(verdict=v, cases=ok, skip=skip, diff=diff, cov_o=cov(fn.cov_o, fn.leaders_o), cov_u=cov(fn.cov_u, fn.leaders_u), secs=time.time() - t0)

def row_of(name, va, r, fn=None, extra=""):
    notes = list(fn.notes) if fn else []
    if r["diff"]:
        c, d = r["diff"]; notes.append("first diff %s: %s" % (c.describe()[:120], " | ".join(d)[:260]))
    if fn and getattr(fn, "patched", 0): notes.append("%d cases with loop-bound patch (large dwords the original reads set to 0/1/2/4 on both sides)" % fn.patched)
    if r["skip"]: notes.append("skipped %d: %s" % (sum(r["skip"].values()), ", ".join("%s %d" % kv for kv in r["skip"].most_common(4))))
    if r["verdict"] == "EQUAL" and r["cov_o"] < 0.6: notes.append("LOW COVERAGE of the original")
    if extra: notes.insert(0, extra)
    return dict(name=name, va="%08x" % va, verdict=r["verdict"], cases=r["cases"], coverage_orig="%.2f" % r["cov_o"], coverage_ours="%.2f" % r["cov_u"], note="; ".join(notes))

def job(a):
    name, src, obj, cases, seeds, budget = a
    va = min(T().sym[name]); t0 = time.time()
    try:
        fn, why = make_fn(name, src, obj)
        if fn is None: return dict(name=name, va="%08x" % va, verdict="INCONCLUSIVE", cases=0, coverage_orig="0.00", coverage_ours="0.00", note=why)
        r = evaluate(fn, cases, seeds, budget)
        row = row_of(name, va, r, fn)
        if r["diff"]:
            os.makedirs(DIFFDIR, exist_ok=True)
            open(os.path.join(DIFFDIR, name + ".txt"), "w").write("%s %08x\nfirst diverging case: %s\n%s\n" % (name, va, r["diff"][0].describe(), "\n".join(r["diff"][1])))
        elif os.path.exists(os.path.join(DIFFDIR, name + ".txt")): os.remove(os.path.join(DIFFDIR, name + ".txt"))      # no stale diff text of an earlier verdict
        row["secs"] = "%.1f" % (time.time() - t0); return row
    except Exception as e:
        import traceback; return dict(name=name, va="%08x" % va, verdict="INCONCLUSIVE", cases=0, coverage_orig="0.00", coverage_ours="0.00", note="harness error: %s %s" % (type(e).__name__, str(e)[:150]))


# ---------------------------------------------------------------------------------------------------------- cache / driver
def load_cache():
    if not os.path.exists(CACHE): return {}
    return {r["name"]: r for r in csv.DictReader(open(CACHE))}

def save(cache):
    rows = sorted(cache.values(), key=lambda r: r["va"])
    for path, cols in ((CACHE, ["key"] + COLS + ["src"]), (RESULTS, COLS)):      # R4b: src = srcsha() of the file the row was tested from ("" = unknown: tier_ledger treats it as STALE)
        with open(path + ".tmp", "w", newline="") as f:
            w = csv.DictWriter(f, cols, extrasaction="ignore"); w.writeheader(); w.writerows(rows)
        os.replace(path + ".tmp", path)

def cluster_main(a):
    """--cluster ROOT [--clusters SPEC] [--cases N] [--seeds K]: cluster mode (cluster.py), verdict per entry point, output/cluster_pilot/results.csv"""
    import cluster
    def opt(n, d, t=int):
        if n in a: i = a.index(n); v = t(a[i + 1]); del a[i:i + 2]; return v
        return d
    cases, seeds, budget, specf = opt("--cases", 100), opt("--seeds", 2), opt("--budget", 90), opt("--clusters", cluster.SPEC, str)
    roots = [x for x in a if not x.startswith("--") and x != "cluster"]; a.clear(); spec = cluster.load_spec(specf); rows = []; bad = 0
    for root in (roots or list(spec)):
        sp = spec[root]; obj, _ = compile_obj(sp["file"]); td = core.typedefs(os.path.dirname(sp["file"])); dfs = core.defs(sp["file"])
        cl = cluster.Cluster(sp, obj, dfs); t0 = time.time(); res = []
        for n in sp["entries"]:
            sig, why = core.parse_sig(dfs[n][1], td)
            if sig is None: res.append((n, dict(verdict="INCONCLUSIVE", cases=0, cov_o=0, cov_u=0, skip=Counter(), diff=None), why)); continue
            fn = cl.entry(n, sig); r = evaluate(fn, cases, seeds, budget); res.append((n, r, ""))
            if r["diff"]:
                os.makedirs(os.path.join(os.path.dirname(sp["file"]), "diffs"), exist_ok=True)
                open(os.path.join(os.path.dirname(sp["file"]), "diffs", n + ".txt"), "w").write("%s (cluster %s)\nfirst diverging case: %s\n%s\n" % (n, root, r["diff"][0].describe(), "\n".join(r["diff"][1])))
            else:
                old = os.path.join(os.path.dirname(sp["file"]), "diffs", n + ".txt")
                if os.path.exists(old): os.remove(old)      # no stale diff text of an earlier verdict
        for n, r, why in res:
            row = row_of(n, cl.vas[n], r, None, why); row["cluster"] = root; rows.append(row); bad += r["verdict"] == "DIFF"
            print("%-12s %-12s %-34s cases %3s cov %s/%s %s" % (root, r["verdict"], n, r["cases"], row["coverage_orig"], row["coverage_ours"], row["note"][:200] if (r["verdict"] != "EQUAL" or os.environ.get("DX_NOTE")) else ""))
        print("cluster %s: %s  (%.0fs)" % (root, ", ".join("%s %s" % (n, r["verdict"]) for n, r, _ in res), time.time() - t0)); sys.stdout.flush()
    out = os.path.join(os.path.dirname(specf), "results.csv")
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, ["cluster"] + COLS, extrasaction="ignore"); w.writeheader(); w.writerows(rows)
    return 1 if bad else 0

def main():
    a = sys.argv[1:]
    if "--cluster" in a: a.remove("--cluster"); return cluster_main(a)
    def opt(n, d, t=int):
        if n in a: i = a.index(n); v = t(a[i + 1]); del a[i:i + 2]; return v
        return d
    cases, seeds, jobs, budget = opt("--cases", 100), opt("--seeds", 2), opt("--jobs", 3), opt("--budget", 90)
    names_file, src_file = opt("--names", None, str), opt("--src", None, str)
    force = "--force" in a; verbose = "--verbose" in a; allt2 = "--all-tier2" in a; cand = "--candidates" in a
    names = [x for x in a if not x.startswith("--")]
    idx = index()
    if allt2: names += [l.split()[1] for l in open(os.path.join(ROOT, "src", "automatch_near_names.txt")) if len(l.split()) >= 2]
    if cand: names += [n for n, (p, k) in idx.items() if k == "candidate"]
    if names_file: names += open(names_file).read().split()
    if src_file: names += list(core.defs(src_file).keys()); idx.update({n: (os.path.abspath(src_file), "file") for n in core.defs(src_file) if n in T().sym})
    names = list(dict.fromkeys(names))
    if not names: print(__doc__); return 2
    unk = [n for n in names if n not in idx]
    if unk: print("no source found for: " + " ".join(unk)); names = [n for n in names if n in idx]
    cache = load_cache(); todo = []; t0 = time.time(); srcs = {}
    for n in names: srcs.setdefault(idx[n][0], None)
    fs0 = {s: srcsha(s) for s in srcs}
    with ThreadPoolExecutor(3) as ex:      # one compile per chunk (the object cache makes reruns free)
        futs = {s: ex.submit(compile_obj, s) for s in srcs}
        for s, f in futs.items():
            try: srcs[s] = f.result()
            except Exception as e: srcs[s] = e
    fs = {s: h if srcsha(s) == h else "" for s, h in fs0.items()}      # R4b: a file edited while it compiled gets no src stamp (the object may be of either text)
    res = {}
    for n in names:
        o = srcs[idx[n][0]]
        if isinstance(o, Exception):
            res[n] = dict(name=n, va="%08x" % min(T().sym[n]), verdict="INCONCLUSIVE", cases=0, coverage_orig="0.00", coverage_ours="0.00", note=str(o)[:200]); continue
        key = cache_key(o[1], n, cases, seeds)
        if not force and n in cache and cache[n]["key"] == key: res[n] = cache[n]; res[n]["cached"] = 1; res[n]["src"] = fs[idx[n][0]]      # same key = same file bytes (+ .inc) as the run that made the row, so the row did test this text
        else: todo.append((n, idx[n][0], o[0], cases, seeds, budget)); res.setdefault(n, None); keys = None
    keyof = {n: cache_key(srcs[idx[n][0]][1], n, cases, seeds) for n in names if not isinstance(srcs[idx[n][0]], Exception)}
    print("%d functions, %d to run (%d cached), compile %.0fs" % (len(names), len(todo), len(names) - len(todo), time.time() - t0)); sys.stdout.flush()
    with Pool(min(jobs, max(1, len(todo)))) as p:
        for row in p.imap_unordered(job, todo):
            res[row["name"]] = row
            if row["name"] in keyof: row["key"] = keyof[row["name"]]; row["src"] = fs[idx[row["name"]][0]]; cache[row["name"]] = row; save(cache)
            print("%-9s %-40s cases %3s cov %s/%s %s%s" % (row["verdict"], row["name"], row["cases"], row["coverage_orig"], row["coverage_ours"], row["note"][:160] if row["verdict"] != "EQUAL" else "", "" if row["verdict"] != "DIFF" or not verbose else "\n" + open(os.path.join(DIFFDIR, row["name"] + ".txt")).read()))
            sys.stdout.flush()
    for n in names:
        if res.get(n) and n not in cache and n in keyof: cache[n] = dict(res[n], key=keyof[n])
    save(cache)
    c = Counter(res[n]["verdict"] for n in names if res.get(n))
    print("summary: " + ", ".join("%s %d" % kv for kv in sorted(c.items())) + "  (%.0fs wall)" % (time.time() - t0))
    return 1 if c.get("DIFF") else 0


if __name__ == "__main__":
    sys.exit(main())
