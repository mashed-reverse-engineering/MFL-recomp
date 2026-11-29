#!/usr/bin/env python3
"""tier_ledger.py: one line per replaced function with the evidence behind it (idea from REA's obligation ledgers: a claim closes only with a verifier of comparable authority).
output/tier_ledger.csv: name, va, tier (hand / bridge / tier1 / agent / tier2), evidence list.
Evidence tokens: bytes (byte identical, relocation checked by overlay.py), manifest-<status>, shadow-OK / shadow-DIFF / shadow-CALLED / shadow-never (output/shadow_t2.txt, tier 2 only),
authority (bytes-reloc > diffemu > shadow > static > none) is the strongest evidence that is still valid; src_hash = sha1 of the definition (cluster entries: of the whole src/clusters file that ships them, owner from diffemu.index()), hdr_hash = ghidra_types.h copies + output/decls.h, harness_hash = diffemu tool files;
diffemu evidence counts only when its cache row (verdict, cases, coverage and src from the same row, R4c) has src (diffemu.srcsha: C + .inc + headers of the object it tested, R4b / R4c) equal to srcsha of the shipped owner file (diffemu.index() kind tier2 / cluster); a row with a diffemu result but no source by name in index() is diffemu-untestable-by-name (never evidence, not STALE); shadow_t2 evidence recorded for another src_hash (output/ledger_state.csv), with no record, or for a source without a hash is STALE and the row drops to static; FAIL / DIFF / INCONCLUSIVE / unknown never count.  validated (tier 2) = diffemu EQUAL >= 20 cases, both coverages >= 0.8, shadow OK; or shadow CALLED + a passed infra/milestone gate.
--retag writes `/* TIER2: ... */` above each tier 2 function (a drift warning is printed otherwise); tools/status.sh summarises the csv.
sweep (all tiers run through the 15 course union sweep as a set; per function execution counts come from the coverage runs)."""
import re, csv, datetime, glob, hashlib, os, re, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import shadow_cache
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "diffemu")); import diffemu      # V1 tl1: diffemu.index() names the shipped owner of a cluster entry; without unicorn diffemu.py re-execs this script in the diffemu venv, so the import stays before any work
HERE = os.path.dirname(os.path.abspath(__file__)); R = os.path.join(HERE, "..", "src")
sym = {}
for f_ in ("symbols.txt", "aliases.txt"):      # aliases: SDK / library names of rewritten RenderWare functions (tools/rw_tier1.py)
    for l in open(os.path.join(R, f_)):
        p = l.split()
        if len(p) == 2 and not l.startswith("#"): sym.setdefault(p[0], p[1])
fnva = {l.split()[0]: l.split()[1] for l in open(os.path.join(HERE, "..", "output", "fnsizes.txt")) if len(l.split()) >= 3}      # VA -> name; a name that carries its own VA suffix and sits there wins over the first-wins symbols.txt line (controller_present_004a70c0: two functions, 0x4a5b20 and 0x4a70c0)
rows = {}
def add(n, tier, ev):
    rows[n] = (tier, ev)
mstat = {}      # cmpfn.py --manifest (cached): MATCH / EFFECTIVE / NEAR per function
try:
    out = subprocess.run([sys.executable, os.path.join(HERE, "cmpfn.py"), "--manifest", os.path.join(R, "manifest.txt")], capture_output=True, text=True, timeout=900).stdout
    for l in out.splitlines():
        q = l.split()
        if len(q) >= 2 and q[0] in ("MATCH", "EFFECTIVE", "NEAR"): mstat[q[1]] = q[0]
except Exception as e: print("manifest status unavailable:", e)
for l in open(os.path.join(R, "manifest.txt")):
    p = l.split()
    if len(p) > 3 and p[0] != "#" and p[0] != "(none)":
        add(p[1], "hand", [{"MATCH": "bytes", "EFFECTIVE": "registers-only", "NEAR": "near-regress-only"}.get(mstat.get(p[1]), "manifest-unchecked")])
for n in open(os.path.join(R, "bridges", "enabled.txt")):
    if n.strip(): add(n.strip(), "bridge", ["enabled-list (game + shadow test results not recorded per function)"])
def defs(path):
    out = []
    for f in glob.glob(path):
        out += re.findall(r"^(?:[A-Za-z_][\w \*]*?\b)?(\w+)\([^;{]*\)\s*(?:/\*.*?\*/)?\s*\n\s*\{", open(f, errors="replace").read(), re.M)
    return out
for n in defs(os.path.join(R, "automatch", "*.c")) + defs(os.path.join(R, "tier1", "*.c")):
    if n in sym or fnva.get(n[-8:]) == n or re.search(r"_[0-9a-f]{8}$", n): rows.setdefault(n, ("tier1", ["bytes"]))      # no address = not an original function (static helper or our own code): no byte-identical claim
av = {}
ap = os.path.join(HERE, "..", "output", "agent_verify.txt")
if os.path.exists(ap):
    for l in open(ap):
        q = l.split()
        if len(q) == 3: av[q[0]] = (q[1], q[2])
for n in defs(os.path.join(R, "automatch_agent", "*.c")):
    if n in rows and rows[n][0] != "agent": rows[n + "@agent-duplicate"] = ("agent", ["DUPLICATE of " + rows[n][0]]); continue
    r_, h_ = av.get(n, ("unverified", ""))
    rows[n] = ("agent", ["bytes-standalone" if r_ == "MATCH" else "NOT-VERIFIED:" + r_, h_])
OUT = os.path.join(HERE, "..", "output"); NEAR = os.path.join(R, "automatch_near")
def sha(*b): return hashlib.sha1(b"".join(b)).hexdigest()[:12]
def rd(p): return open(p, "rb").read() if os.path.exists(p) else b""
hdr_hash = sha(*[rd(f) for f in sorted(glob.glob(os.path.join(R, "*", "ghidra_types.h")))], rd(os.path.join(OUT, "decls.h")))
harness_hash = sha(*[rd(os.path.join(HERE, "diffemu", f)) for f in ("core.py", "diffemu.py")]) if os.path.exists(os.path.join(HERE, "diffemu", "diffemu.py")) else "none"
srch = {}
for d in ("automatch", "tier1", "automatch_agent", "automatch_near"): srch.update(shadow_cache.hashes(os.path.join(R, d)))
idx = diffemu.index(); clown = {n: f for n, (f, k) in idx.items() if k == "cluster"}      # V1 tl1: a cluster entry ships from src/clusters (cl_strip drops its near copy); the whole file is hashed (statics / neighbours are part of its object), so any edit of it stales the entry's evidence
for n, f in clown.items(): srch[n] = sha(rd(f))
ownh = {f: diffemu.srcsha(f) for f, k in set(idx.values()) if k in ("tier2", "cluster")}      # R4b: hash of the shipped owner file, compared with the src a diffemu run recorded
# ---- recorded evidence: a result only counts for the source it was produced from
statep = os.path.join(OUT, "ledger_state.csv"); state = {}
if os.path.exists(statep):
    for r_ in csv.reader(open(statep)):
        if len(r_) == 4: state[(r_[0], r_[1])] = r_[2:]
nearsrc = {}      # name -> mtime of the file defining it
for f in glob.glob(os.path.join(NEAR, "*.c")):
    for n_ in set(re.findall(r"^[A-Za-z_][\w \*]*?\b(\w+)\(", open(f, errors="replace").read(), re.M)): nearsrc[n_] = max(nearsrc.get(n_, 0), os.path.getmtime(f))
for n_, f in clown.items(): nearsrc[n_] = os.path.getmtime(f)      # V1 tl1: the owner's mtime (the near copy does not ship)
def fresh(n, kind, digest, resfile):
    """True when the recorded result belongs to the current source of n (R4 F4: bound to the hash, never adopted by mtime alone).
    No source hash ("-") = never fresh.  No record (new row, state reset) = STALE; the result is noted as seen under hash "-".
    A changed digest is adopted for the current hash unless the source is newer than the result file.  Used for shadow_t2.txt only (diffemu rows: R4b src stamp)."""
    cur = srch.get(n, "-"); rec = state.get((n, kind))
    if cur == "-": return False
    if rec and rec[0] == cur: state[(n, kind)] = [cur, digest]; return True
    if not rec: state[(n, kind)] = ["-", digest]; return False
    if rec[1] != digest and nearsrc.get(n, 0) <= os.path.getmtime(resfile): state[(n, kind)] = [cur, digest]; return True
    return False
dc, dres = (os.path.join(OUT, f) for f in ("diffemu_cache.csv", "diffemu_results.csv")); dp = dc if os.path.exists(dc) else dres
dfe = {r_["name"]: r_ for r_ in csv.DictReader(open(dp))} if os.path.exists(dp) else {}      # R4c F2: verdict, cases, coverage and src from ONE cache row (results.csv, which has no src column, only when the cache is missing: then every row reads STALE)
shadow = {}; sp = os.path.join(OUT, "shadow_t2.txt")
if os.path.exists(sp):
    for l in open(sp):
        p = l.split()
        if len(p) > 1: shadow[p[0]] = p[1]
scache = shadow_cache.load()      # name -> (src hash, result); carries its own hash
sweep_clean = any("PASSED" in open(f, errors="replace").read() for f in glob.glob(os.path.join(OUT, "gate", "*_infra", "gate.log")) + glob.glob(os.path.join(OUT, "gate", "*_milestone", "gate.log")))
auth = {}; untest = 0      # name -> (authority, cases, cov, stale, validated); untest: R4c rows with a diffemu result that cannot be rerun by name
for l in open(os.path.join(R, "automatch_near_names.txt")):
    p_ = l.split(); n = p_[1] if len(p_) >= 2 else l.strip()      # automatch_near_names.txt: va name chunk
    if not n or n in rows: continue
    ev = ["compiled"]; a = "static"; cases = 0; cov = 0.0; stale = 0; dok = sok = scalled = False
    d = dfe.get(n)
    if d:
        good = d["verdict"] == "EQUAL"
        if n not in idx: ev.append("diffemu-untestable-by-name"); untest += 1      # R4c: no source by name in diffemu.index() (naked cluster entry thunk, unresolved lib row): a rerun cannot stamp it, so not STALE (not in the rerun queue) and never evidence
        elif idx[n][0] in ownh and d.get("src") == ownh[idx[n][0]]:      # R4b: tested object source (C + .inc + .h, R4c F1) == shipped one (no stamp = STALE)
            ev.append("diffemu-" + d["verdict"]); cases = int(d["cases"] or 0); cov = min(float(d["coverage_orig"] or 0), float(d["coverage_ours"] or 0))
            if good and cases >= 20: a = "diffemu"; dok = cov >= 0.8
        elif good or d["verdict"] == "DIFF": stale = 1; ev.append("diffemu-STALE")
    sc = scache.get(n)
    if sc: sres = sc[1]; sfresh = sc[0] == srch.get(n)
    elif shadow.get(n, "UNTESTED") != "UNTESTED": sres = shadow[n]; sfresh = fresh(n, "shadow", sres, sp)
    else: sres = None; sfresh = False
    if sres:
        if sfresh:
            ev.append("shadow-" + sres); sok = sres == "OK"; scalled = sres == "CALLED"
            if a == "static" and sres in ("OK", "CALLED"): a = "shadow"
        else: stale = 1; ev.append("shadow-STALE")
    else: ev.append("shadow-never")
    rows[n] = ("tier2", ev); auth[n] = (a, cases, cov, stale, (a == "diffemu" and dok and sok) or (scalled and sweep_clean))
with open(statep, "w") as o:
    for (n, k), v in sorted(state.items()):
        if k != "diffemu": o.write("%s,%s,%s,%s\n" % (n, k, v[0], v[1]))
def authority(n, t, ev):
    if n in auth: return auth[n]
    return ("bytes-reloc" if any(e in ("bytes", "bytes-standalone") for e in ev) else "none" if t in ("bridge", "agent") else "static", 0, 0.0, 0, False)
TAG = re.compile(r"^/\* TIER2: (\w+) (?:(\d{4}-\d\d-\d\d) )?authority=(\S+) \*/$")      # W15 F2: the date is optional (tools/codfh_loop.py writes `/* TIER2: unvalidated authority=diffemu */`)
def carry_stamp(was, now):
    """retag() rewrites tag comment lines only, so a diffemu result stamped for the file as it was holds for the rewritten file: move that stamp (else the new tag stales the row it reports and --retag oscillates).
    A row whose stamp did not match before the rewrite is not touched."""
    dc = os.path.join(OUT, "diffemu_cache.csv")
    if was == now or not os.path.exists(dc): return
    with open(dc, newline="") as h: rd_ = csv.DictReader(h); cols = rd_.fieldnames; rs = list(rd_)
    hit = [r_ for r_ in rs if r_.get("src") == was]
    if not hit: return
    for r_ in hit: r_["src"] = now
    with open(dc, "w", newline="") as h: w = csv.DictWriter(h, cols); w.writeheader(); w.writerows(rs)
def retag(write, downgrade=False):
    """tier 2 functions get ONE `/* TIER2: unvalidated|validated YYYY-MM-DD authority=... */` line above the signature (date kept while status + authority are unchanged);
    every tag line stacked above it (dated or not) is folded into that one line.  A validated -> unvalidated change is written only with --downgrade
    (W15 F3: rerun the evidence first); without it the old tag stays and the row is listed.  -> number of drifted tags"""
    drift = 0; today = datetime.date.today().isoformat()
    for f in sorted(glob.glob(os.path.join(NEAR, "an_*.c"))):
        L = open(f, errors="surrogateescape").read().split("\n"); out = []; ch = False
        for i, l in enumerate(L):
            m = shadow_cache.DEF.match(l)
            if m and i + 1 < len(L) and L[i + 1].startswith("{") and m.group(2) in auth:
                a = auth[m.group(2)]; st = "validated" if a[4] else "unvalidated"
                k = len(out)
                while k and TAG.match(out[k - 1]): k -= 1
                olds = out[k:]; old = TAG.match(olds[-1]) if olds else None      # the line next to the signature is the current tag
                held = old and old.group(1) == "validated" and st == "unvalidated" and not downgrade
                if held or old and old.group(1) == st and old.group(3) == a[0] and old.group(2): tag = olds[-1]
                else: tag = "/* TIER2: %s %s authority=%s */" % (st, today, a[0])
                if held:      # still a drift (the warning stays); only a stack above it is folded
                    drift += 1
                    if write: print("downgrade NOT written (--downgrade): %s %s" % (m.group(2), os.path.basename(f)))
                elif olds != [tag]: drift += 1
                if olds != [tag]: ch = True; out[k:] = [tag]
            out.append(l)
        if ch and write:
            was = diffemu.srcsha(f); open(f, "w", errors="surrogateescape").write("\n".join(out)); carry_stamp(was, diffemu.srcsha(f))
    return drift
if "--retag" in sys.argv: print("retag: %d drifted tag(s) handled (withheld downgrades listed above)" % retag(True, "--downgrade" in sys.argv))
else:
    d = retag(False)
    if d: print("WARNING tier 2 source tags drifted: %d (python3 tools/tier_ledger.py --retag)" % d)
with open(os.path.join(OUT, "tier_ledger.csv"), "w") as o:
    o.write("name,va,tier,evidence,authority,src_hash,hdr_hash,harness_hash,cases,cov,stale,validated\n")
    for n, (t, ev) in sorted(rows.items()):
        a, c, cv, st, v = authority(n, t, ev)
        o.write("%s,%s,%s,%s,%s,%s,%s,%s,%d,%.2f,%d,%d\n" % (n, (n[-8:] if fnva.get(n[-8:]) == n else sym.get(n)) or (n[-8:] if re.search(r"_[0-9a-f]{8}$", n) else "?"), t, "+".join(ev), a, srch.get(n.split("@")[0], "-"), hdr_hash, harness_hash, c, cv, st, int(v)))
import collections
print(dict(collections.Counter(t for t, _ in rows.values())), "->", "output/tier_ledger.csv")
print("diffemu-untestable-by-name: %d tier 2 ledger rows (diffemu result on file, no source by name in diffemu.index(); not verified, not STALE, not in the rerun queue)" % untest)
