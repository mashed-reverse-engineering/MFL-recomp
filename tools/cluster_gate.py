#!/usr/bin/env python3
"""cluster_gate.py (V2 W17): diffemu coverage of the installed clusters (src/clusters/enabled.txt) for gate.sh kinds cluster / full.
  gen <out dir>                 names.txt   = non-root entries of every enabled cluster (line 1 '// cluster-entries:'), for the by-name step (gate.sh diffemu())
                                clusters.txt = diffemu --cluster spec of every root: file = a COPY in <out>/u/ (thunk roots: entry thunk dropped, ROOT_n -> ROOT = the pilot
                                form, gc4.py unthunk; the copy also keeps diffs/ out of src/), order = the thunk's register list, else the pilot spec's; a `ret N` thunk root stays __stdcall (CT2 P2); a copy with a pilot spec sits in u/<pilot>/ with that pilot's frame_allow.txt / keeps_regs.txt (CT2 P1); stub returns from
                                the pilot spec named on line 2 of the file ('=@' options dropped, gc4.py spec); uncovered.txt = roots with neither (rule 30: count only falls)
  run <out dir> [--jobs N] [--roots a,b] [--cached-only]
                                diffemu --cluster per root in N worker processes (default 3; one failing root does not stop the others) -> <out>/cluster_results.csv,
                                full output <out>/w<i>/log.txt; exit 1 on a DIFF or ERROR that
                                tools/cluster_gate_known.txt does not name with that verdict AND an expected-message substring found in the row's note
                                (CK1: a row without the substring, or a note that does not contain it, FAILs), or on more uncovered roots than its 'uncovered <= N' line.  INCONCLUSIVE warns.
                                --cached-only: a cl compile raises (lane runs: no VC7 container), the root counts as ERROR 'not cached'."""
import csv, glob, os, re, shutil, sys, time
T = os.path.dirname(os.path.abspath(__file__)); R = os.path.dirname(T); C = R + "/src/clusters"
THUNK = r"^/\* entry thunk at the original address of %s: register inputs \(([^)]*)\)([^\n]*)\n__declspec\(naked\) void %s\(void\)\s*\n\{\s*\n\s*__asm \{\n.*?\n    \}\n\}\n"

def pilots():
    p = {}
    for f in sorted(glob.glob(R + "/output/cluster_pilot*/clusters.txt")):
        for l in open(f):
            x = [y.strip() for y in l.split("|")]
            if not l.startswith("#") and len(x) >= 5: p.setdefault(x[0], {})[os.path.basename(os.path.dirname(f))] = x
    return p

def gen(out):
    os.makedirs(out + "/u", exist_ok=True); pil = pilots(); names, spec, unc = [], [], []
    for h in glob.glob(C + "/*.h") + glob.glob(C + "/*.inc"): shutil.copy(h, out + "/u/")
    for root in [l.strip() for l in open(C + "/enabled.txt") if l.strip() and not l.startswith("#")]:
        t = open("%s/cl_%s.c" % (C, root)).read(); ent = t.split("\n", 1)[0].split(":", 1)[1].split()
        names += [e for e in ent if e != root]
        m = re.search(THUNK % (root, root), t, flags=re.M | re.S)
        if m:
            t = re.sub(r"\b%s_n\b" % root, root, t[:m.start()] + t[m.end():]); order = m.group(1).replace(",", " ")
            rn = re.search(r"\bret (\d+)", m.group(2))      # CT2 P2: a thunk that ends `ret N` (N > 0) made the root callee-pops: keep that convention on the renamed definition
            if rn and int(rn.group(1)): t = re.sub(r"^(?!\s)([^\n(;=]*?)\b(%s\()" % root, r"\1__stdcall \2", t, flags=re.M)
        src = re.search(r"from output/(cluster_pilot\w*)/", t); pp = pil.get(root, {})
        pk = (src.group(1) if src and src.group(1) in pp else sorted(pp)[-1]) if pp else None; p = pp.get(pk)
        if not m and not p: unc.append(root + " (no thunk, no pilot spec line)"); continue
        if not m: order = p[3]
        ud = "%s/u/%s" % (out, pk) if pk else out + "/u"      # CT2 P1: the copy sits in u/<pilot>/ next to that pilot's own frame_allow.txt / keeps_regs.txt (cluster.py reads them from the dir of FILE)
        if pk and not os.path.isdir(ud):
            os.makedirs(ud)
            for h in glob.glob(C + "/*.h") + glob.glob(C + "/*.inc") + [R + "/output/%s/%s" % (pk, f) for f in ("frame_allow.txt", "keeps_regs.txt")]:
                if os.path.exists(h): shutil.copy(h, ud + "/")
        open("%s/cl_%s.c" % (ud, root), "w").write(t)
        spec.append("%s | %s/cl_%s.c | %s | %s | %s" % (root, ud, root, " ".join(ent), order, " ".join(x for x in (p[4] if p else "").split() if "=@" not in x)))
    open(out + "/names.txt", "w").write("\n".join(names) + "\n")
    open(out + "/clusters.txt", "w").write("# cluster_gate.py gen: installed files (copies in u/)\n" + "\n".join(spec) + "\n")
    open(out + "/uncovered.txt", "w").write("".join(x + "\n" for x in unc))
    print("cluster_gate: %d by-name entries, %d roots in cluster mode, uncovered %d" % (len(names), len(spec), len(unc)))

def known():
    """cluster_gate_known.txt rows: '<entry> <DIFF|ERROR> "<substring of the expected note>"  # reason' -> {entry: (verdict, substring or None)}; 'uncovered <= N'"""
    k, mx = {}, None
    for l in open(T + "/cluster_gate_known.txt"):
        if l.startswith("#") or not l.strip(): continue
        m = re.match(r'(\S+)\s+(DIFF|ERROR)\b(?:\s+"([^"]+)")?', l)      # the quoted substring is matched before the '# reason', so it may contain '#'
        if l.split()[:2] == ["uncovered", "<="]: mx = int(l.split()[2])
        elif m: k[m.group(1)] = (m.group(2), m.group(3))
    return k, mx

def worker(wd, cached):
    """rows of the roots in <wd>/clusters.txt -> <wd>/rows.csv (runs in the diffemu venv)"""
    sys.path.insert(0, T + "/diffemu"); import diffemu, subprocess
    if cached:
        _r = subprocess.run
        def guard(cmd, *a, **k):
            if cmd and str(cmd[0]).endswith("vc7.sh"): raise RuntimeError("not cached")
            return _r(cmd, *a, **k)
        subprocess.run = guard
    specf = wd + "/clusters.txt"; rows = []; import core; fa = core.frame_allow(); fa0 = set(fa) if isinstance(fa, set) else None
    for root in [l.split("|")[0].strip() for l in open(specf) if "|" in l and not l.startswith("#")]:
        t0 = time.time()
        if "cluster" in sys.modules: sys.modules["cluster"]._KEEP.clear()      # CT2 P1: each root gets only its own pilot's keeps_regs / frame_allow rows (both are process-global sets)
        if fa0 is not None: fa.clear(); fa.update(fa0)
        try:
            diffemu.cluster_main([root, "--clusters", specf]); got = list(csv.DictReader(open(wd + "/results.csv")))
        except Exception as e:
            got = [dict(cluster=root, name=root, verdict="ERROR", note=str(e)[:200])]
        for r in got: r["secs"] = "%.0f" % (time.time() - t0); rows.append(r)
        sys.stdout.flush()
    with open(wd + "/rows.csv", "w", newline="") as f:
        w = csv.DictWriter(f, ["cluster", "name", "verdict", "cases", "coverage_orig", "coverage_ours", "secs", "note"], extrasaction="ignore"); w.writeheader(); w.writerows(rows)

def run(out, roots, cached, jobs):
    import subprocess
    from collections import Counter
    lines = [l for l in open(out + "/clusters.txt") if "|" in l and not l.startswith("#") and (not roots or l.split("|")[0].strip() in roots)]
    ps = []
    for i in range(jobs):
        wd = "%s/w%d" % (out, i); os.makedirs(wd, exist_ok=True); open(wd + "/clusters.txt", "w").write("".join(lines[i::jobs]))
        ps.append(subprocess.Popen([sys.executable, os.path.abspath(__file__), "worker", wd] + (["--cached-only"] if cached else []), stdout=open(wd + "/log.txt", "w"), stderr=subprocess.STDOUT))
    rows = []; bad = sum(p.wait() != 0 for p in ps); kn, mx = known()
    if bad: print("FAIL %d worker(s) ended with an error (see %s/w*/log.txt)" % (bad, out))
    for i in range(jobs):
        p = "%s/w%d/rows.csv" % (out, i)
        if os.path.exists(p): rows += list(csv.DictReader(open(p)))
    for r in rows:
        v = r["verdict"]
        if v in ("DIFF", "ERROR"):
            kv, ks = kn.get(r["name"], (None, None)); ok = kv == v and ks is not None and ks in r["note"]; bad += not ok      # CK1: known only while the message matches
            why = "" if kv != v else " [known row has no expected-message substring]" if ks is None else " [known row expects %r]" % ks[:80]
            print("%s %s %s (cluster %s)%s" % ("known" if ok else "FAIL", v, r["name"], r["cluster"], "" if ok else why + ": " + r["note"][:120]))
        elif v != "EQUAL": print("warn %s %s (cluster %s): %s" % (v, r["name"], r["cluster"], r["note"][:120]))
    with open(out + "/cluster_results.csv", "w", newline="") as f:
        w = csv.DictWriter(f, ["cluster", "name", "verdict", "cases", "coverage_orig", "coverage_ours", "secs", "note"]); w.writeheader(); w.writerows(rows)
    done = {r["cluster"] for r in rows}
    if len(done) < len(lines): print("FAIL %d of %d roots have no row" % (len(lines) - len(done), len(lines))); bad += 1
    unc = sum(1 for l in open(out + "/uncovered.txt") if l.strip())
    print("cluster_gate run: %d roots, %d entries %s, %.0f root-s; uncovered roots %d (max %s)" % (len(done), len(rows), dict(Counter(r["verdict"] for r in rows)), sum(float(r["secs"]) for r in rows if r["name"] == r["cluster"]), unc, mx))
    if mx is not None and unc > mx: print("FAIL uncovered roots grew: %d > %d" % (unc, mx)); bad += 1
    return 1 if bad else 0

if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["gen"]: gen(os.path.abspath(a[1]))
    elif a[:1] == ["run"]:
        ro = a[a.index("--roots") + 1].split(",") if "--roots" in a else None
        sys.exit(run(os.path.abspath(a[1]), ro, "--cached-only" in a, int(a[a.index("--jobs") + 1]) if "--jobs" in a else 3))
    elif a[:1] == ["worker"]: worker(os.path.abspath(a[1]), "--cached-only" in a)
    else: sys.exit(__doc__)
