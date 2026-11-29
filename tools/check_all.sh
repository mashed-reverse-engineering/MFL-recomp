#!/bin/bash
# check_all.sh [work dir]: the static gate (no game run): hand written manifest compare, strict relocation-checked builds of every tier combination, tier ledger.  Exit 1 on the first failure.
# Order (window 5 A2, plan_speedup_2026-11-03 item 2): the static FAIL classes first (cheatgrep, floating Wine tag, declcheck, portcheck, aliascheck, defectlint class 10/14/15, stack_lint A/C), then manifest, sse_align and negtest (its fast part
# includes the trapcheck selftest), then the largest strict build (b<N>) + objscan + trapcheck on it, then the other builds, the ledgers last.  Same verdicts as before, only the order changed.
# Strict builds: BUILD_PAR=1 serial, otherwise (default 4) all side by side (the object cache writes are atomic since 2026-11-03).  They are skipped when tools/strict_key.py equals
# output/gate/strict_ok.key (written after all builds passed; objscan / trapcheck then use the stored object list output/gate/strict_ok.objs.txt); FORCE_STRICT=1 always builds.
# negtest's DLL groups (docker, ~30 min) are skipped when tools/negtest_key.py equals output/gate/negtest_ok.key (written after all groups passed; log line `negtest: cache HIT|MISS key=<8 hex>`);
# FORCE_NEGTEST=1 always runs them (gate.sh exports it for kind full only at the freeze (GATE_FREEZE=1), on a key file older than 7 days, or when set by hand); any error in the key tool is a MISS.
# --store also writes output/gate/negtest_ok.dir (the check dir of the run that proved the key); the HIT line names it.
# The game gates are separate: tools/wine-run/courses.sh (union sweep), DRIVE=31 crash check, shadow sweep.
T=$(dirname "$(readlink -f "$0")"); W=${1:-$(mktemp -d)}; mkdir -p $W
# W13 C6 (harness review finding 23): every output line gets a [HH:MM:SS] prefix (the step was one opaque block of up to 70 min in gate.log).
# At exit an end marker line ends the filter, then check_all waits for it, so gate.sh's tail of gate.log (the failing check's reason) sees the
# last line.  Not EOF: any child that inherited stdout and outlives check_all would keep the pipe open.  The G1+G3 hang (1116_2329, exit 124
# after trapcheck) was a bare `wait` below (strict builds): bash 5.2 also waits for this process substitution there - jobs are waited by pid.
TSMARK="__check_all_end_$$__"
exec > >(while IFS= read -r l; do [ "$l" = "$TSMARK" ] && break; printf '[%(%H:%M:%S)T] %s\n' -1 "$l"; done) 2>&1; TSPID=$!
trap 'kill $(jobs -p) 2>/dev/null; echo "$TSMARK"; exec >&- 2>&-; wait $TSPID 2>/dev/null' EXIT      # a failing check leaves no strict build running
$T/provenance.sh $W
# ---- seconds-long checks, static FAIL classes first
python3 $T/cheatgrep.py | tail -5; [ ${PIPESTATUS[0]} -eq 0 ] || { echo "cheatgrep: forbidden constructs (src/cheat_allow.txt for legitimate ones)"; exit 1; }
# W11 B5: MFL_FIX_* switches: included header, only names it defines, `#if` not #ifdef, equal header copies (tools/fixlint.py)
python3 $T/fixlint.py | tail -4; [ ${PIPESTATUS[0]} -eq 0 ] || { echo "fixlint: MFL_FIX_ switch misuse (src/mfl_fix.h)"; exit 1; }
# bind tables (W6 T6): no 0 slot in a mflrw.dll bind table of an_hk_612.c / an_hk_612_*.inc unless src/automatch_near/bind_zero_allow.txt lists it with a reason (a trap row's slot is its trap stub)
python3 $T/bindzero.py | tail -6; [ ${PIPESTATUS[0]} -eq 0 ] || { echo "bindzero: a bind table slot is 0 (tools/bindzero.py)"; exit 1; }
# W7 T8: every bind / LIB_RW export the exe asks for is in the pinned DLL, every installed tier 2 / LIB_RW row has an fnsizes row (tools/rowcheck_allow.txt for exceptions)
python3 $T/rowcheck.py | tail -8; [ ${PIPESTATUS[0]} -eq 0 ] || { echo "rowcheck: missing DLL export or fnsizes row (tools/rowcheck.py)"; exit 1; }
# W8 T15b: the four mfl_tier2.h copies (src/, tier1/, automatch_near/, clusters/) are identical (no symlinks: the docker compiler sees each directory alone)
for h in tier1 automatch_near clusters; do cmp -s $T/../src/mfl_tier2.h $T/../src/$h/mfl_tier2.h || { echo "mfl_tier2.h: src/$h/mfl_tier2.h differs from src/mfl_tier2.h (copy the edited one to all four)"; exit 1; }; done
# the Wine image is pinned by digest / local tag (tools/pin_wine_image.py): a floating tag lets a docker pull change every Wine verdict unnoticed
python3 $T/pin_wine_image.py --check || { echo "pin: a tools/ script names the floating Wine image tag (python3 tools/pin_wine_image.py <reference>)"; exit 1; }
python3 $T/declcheck.py > $W/declcheck.txt; [ $? -eq 0 ] || { grep HARD $W/declcheck.txt; echo "declcheck: hard mismatches"; exit 1; }
echo "declcheck clean"
# portability gate v0 (AArch64 LP64 / Switch): pointer<->int casts, x87 / asm, strides; fails only when a class count grows past output/portcheck_baseline.txt (`portcheck.py --update-baseline` is the only writer)
python3 $T/portcheck.py --quiet 2>&1 | tail -2 | sed 's/^/WARNING /'; [ ${PIPESTATUS[0]} -eq 0 ] || { echo "portcheck: a class grew past the baseline (output/portcheck.csv, README 'Portability gate')"; exit 1; }
# W11 PP (report only, never fails; csv in /tmp, not the tracked one): portcheck over the clusters + bridges too (about 100 s), and the mingw -DNOASM syntax run over the link's source set (about 25 s, needs batch pp3's tools/portsyntax.py)
python3 $T/portcheck.py --quiet --extended 2>&1 | tail -2 | sed 's/^/REPORT /'
python3 $T/portsyntax.py 2>&1 | tail -1 | sed 's/^/REPORT /'
# aliascheck (2026-11-03): an alias that gives a lib_names/symbols name another address moves the library forwarder jmp (RwFclose 005bfbf0 hung the standalone exe on an uninitialised lock)
python3 $T/aliascheck.py | tail -6; [ ${PIPESTATUS[0]} -eq 0 ] || { echo "aliascheck: an alias shadows a library name (src/aliascheck_known.txt for deliberate ones)"; exit 1; }
# W17 DET (plan W17 4.8 / 4.9): the RET and TAIL detectors' planted-bug selftests, then the TAIL scan (~5 s): an original tail call after an argument-slot store whose recomp body
# passes fewer arguments (pre-pse1 gap_5da500 freed the wave: 0xc0000374 on Windows).  The RET scan itself needs a v143 link: gate.sh standalone / full (tools/gate/v143_ret.sh)
python3 -I $T/gate/ret_scan.py --selftest && python3 -I $T/gate/tailarg_scan.py --selftest || { echo "DET selftest: a planted RET / TAIL bug is no longer flagged (tools/gate/)"; exit 1; }
python3 -I $T/gate/tailarg_scan.py --out $W/tailarg.txt | tail -2; [ ${PIPESTATUS[0]} -eq 0 ] || { echo "tailarg_scan: a recomp body drops the rewritten argument of an original tail call ($W/tailarg.txt)"; exit 1; }
# ---- lints (before the strict builds since window 5: their FAIL classes are cheaper than a build); stack_lint (~60 s) runs beside rawaddr + defectlint (~90 s)
# stack / call-boundary blind spots of diffemu (frame overflow by a callee's store extent, stack address in a value slot, calls with fewer arguments than the callee's original reads, interior register callees, float literals, cluster register+stack arity): installed code only, warning (output/stack_lint.csv, README 'stack_lint')
python3 $T/stack_lint.py --csv $W/stack_lint.csv src/automatch_near src/clusters src/bridges src/tier1 > $W/stack_lint.txt 2>&1 & SLP=$!
# raw image data addresses in the C (`return 0x68b028;`) break in a linked build (tools/delink/link_ours.sh): warn only until all are rewritten (tools/rawaddr.py --rewrite --check)
python3 $T/rawaddr.py --quiet 2>&1 | tail -1 | sed 's/^/WARNING /'
# readability ratchet (W5/W6 report-only; binding since W7 T7, bind tables an_hk_612_*.inc exempt). Baseline output/readability_baseline.txt, only `readability_ratchet.py --update-baseline` writes it (M, at the freeze)
python3 $T/readability_ratchet.py --quiet 2>&1 | tail -2; [ ${PIPESTATUS[0]} -eq 0 ] || { echo "readability ratchet: a tier/class count grew past output/readability_baseline.txt (rename the Ghidra / generic tokens)"; exit 1; }
# diffemu defect classes (unsigned compare of undefined4, float/int bit confusion, _ftol() without argument, wrong prototypes) in installed tier 2 / enabled bridges / candidates: warning only (output/defectlint.csv)
python3 $T/defectlint.py --quiet 2>&1 | grep "^defectlint:" | sed 's/^/WARNING /'
wait $SLP; grep -E "^stack_lint:|^recomp.*: [A-H][0-9]? \(" $W/stack_lint.txt | head -12 | sed 's/^/WARNING /'
# defectlint class 10 (any: definition arity T-L3, call arity) in installed non-identical code is a FAIL; originally on a CALL ("is called with N arguments, its original body reads M stack slots") in installed non-identical code is a FAIL as well (typed or `()` declaration alike; the same lost-argument bug as below, an_hk_1036 -> 56e990/56e9b0)
python3 - $T/../output/defectlint.csv <<'PY' || { echo "defectlint: class 10 call-arity / class 14-15 (implicit float call, float/double constant width) findings in installed code (src/defectlint_allow.txt for checked false positives)"; exit 1; }
import csv, sys
bad = [r for r in csv.DictReader(open(sys.argv[1])) if r["enabled"] == "yes" and r["byte_identical"] == "no" and (r["cls"] in ("10", "14", "15") or r["tier"] == "cluster" and r["cls"] not in ("21", "22"))]      # 14/15 (T-L1), every class in an enabled cluster (T-L2: triaged to zero 2026-10-29): float argument to an undeclared callee / float-vs-double constant width: the T-H2 defects.  21 argkind / 22 retwidth (2026-11-03): warning only until their first triage
for r in bad[:5]: print("%s:%s %s" % (r["file"], r["line"], r["note"][:150]))
sys.exit(1 if bad else 0)
PY
# class C (callarity) is a FAIL: a call with fewer arguments than the callee's original reads hands it stack garbage (course_superg_cb4_sub_45c1f0 -> 45c140: NULL matrix, course 7 crash, 2026-10-22); diffemu cannot see it.  Suppress a checked false positive in src/stacklint_allow.txt
! grep -qE "^stack_lint: [^ ]+: [A-Za-z]+(Error|Exception) " $W/stack_lint.txt || { grep -E "^stack_lint: [^ ]+: [A-Za-z]+(Error|Exception) " $W/stack_lint.txt | head -5; echo "stack_lint: crashed on a file (exception = FAIL)"; exit 1; }
grep -E "^recomp.*: C \(" $W/stack_lint.txt | head -5; ! grep -qE "^recomp.*: C \(" $W/stack_lint.txt || { echo "stack_lint: callarity (class C) findings in installed code"; exit 1; }
# class A (frameoverflow) is a FAIL too: a callee that stores more bytes through a pointer into our frame than the frame struct has left smashes the neighbour (return address / saved registers).  diffemu cannot see it unless its spec writes the whole record (course_world_ray_hit_light_sample: RtBaryGetTransform 64 bytes into 60, course 14 never froze, 2026-10-22).  Suppress a checked false positive in src/stacklint_allow.txt WITH a reason
grep -E "^recomp.*: A \(" $W/stack_lint.txt | head -5; ! grep -qE "^recomp.*: A \(" $W/stack_lint.txt || { echo "stack_lint: frameoverflow (class A) findings in installed code"; exit 1; }
# ---- the rest of the seconds-long checks
echo "manifest:"; python3 $T/cmpfn.py --manifest $T/../src/manifest.txt > $W/manifest.txt 2>&1; rc=$?      # (was `| tail -2 || exit 1`: no pipefail, the exit status was tail's, a hand function that stopped matching passed, found 2026-11-03)
grep -E "^DIFFER|compile error" $W/manifest.txt | head -8; tail -2 $W/manifest.txt; [ $rc -eq 0 ] || { echo "manifest: a hand function no longer matches ($W/manifest.txt)"; exit 1; }
# sse_align (2026-11-05): no aligned SSE memory operand (movaps / mulps / addps xmmword ptr [esp+x] ...) in a pinned-DLL function that does not realign the stack (`and esp,-16`); the exe calls the DLL with a 4 byte aligned stack (sseMany: every sweep row crashed, gate 1105_0841).  Verified exceptions: tools/delink/sse_align_allow.txt
SAPY=~/.cache/mfl_diffemu_venv/bin/python; [ -x $SAPY ] || { echo "sse_align: diffemu venv $SAPY missing (capstone / pefile)"; exit 1; }
$SAPY $T/delink/sse_align_check.py || { echo "sse_align: aligned SSE operand in a DLL function without stack realign (force_align_arg_pointer, or tools/delink/sse_align_allow.txt with a reason)"; exit 1; }
# negative fixtures (plan_testing item 2): every defectlint class, stack_lint, the harness drift lint, trapcheck and the whole-program oracles (.data length, drawcmp, scenario verdict) must still FAIL on their stored bad inputs (tools/negtests, tools/d3dtrace/ref/neg_*): the fast part ~5 s always runs;
# the DLL groups after it (docker, ~30 min) only on a cache MISS (tools/negtest_key.py: the DLL, the exe, negtest.sh, every rw_*_check.sh + the harness sources they compile, the fixtures, the pinned image, the host compiler)
NR=$(python3 $T/negtest_key.py --check 2>/dev/null) || NR="MISS error"; NS=${NR%% *}; NKEY=${NR#* }      # fail-open: any error is a MISS
[ "${FORCE_NEGTEST:-0}" = 1 ] && NS=MISS
NP=$(python3 $T/negtest_key.py --proof 2>/dev/null); NP=${NP:-? unknown}      # W16 GATE (user decision A): a HIT names the run that proved the key and the key file's age
echo "negtest: cache $NS key=${NKEY:0:8}$([ "${FORCE_NEGTEST:-0}" = 1 ] && echo ' (FORCE_NEGTEST=1)')$([ $NS = HIT ] && echo " (DLL groups not run: proved by ${NP#* }, key file ${NP%% *} days old)")"
if [ $NS = HIT ]; then export NEGTEST_SKIP_DLL=1; else unset NEGTEST_SKIP_DLL; fi
$T/delink/negtest.sh > $W/negtest.txt 2>&1 || { grep -E "FAIL" $W/negtest.txt | head -8; echo "negtest: an oracle no longer fires on its negative fixture ($W/negtest.txt)"; exit 1; }
echo "negtest: $(grep -c '^negtest ok' $W/negtest.txt) negative / positive fixtures behave"
# all groups passed on a MISS: record the key (computed again: an edit during the run must not be recorded as passed)
[ $NS = HIT ] || { NK2=$(python3 $T/negtest_key.py --key 2>/dev/null); [ -n "$NK2" ] && [ "$NK2" = "$NKEY" ] && python3 $T/negtest_key.py --store $NK2 "$(readlink -f $W)"; }
# ---- strict builds (independent of each other; compile jobs inside build_overlay are parallel as well)
FL=("" "--automatch --bridges")      # 2026-11-29: "--automatch --automatch-near --bridges" (no --clusters, never shipped) dropped: near files call helpers that exist only in the cluster files
[ -s $T/../src/clusters/enabled.txt ] && FL+=("--automatch --automatch-near --bridges --clusters")      # installed clusters (tools/cluster_install.py): the shipped combination, only when some are enabled
N=${#FL[@]}; KF=$T/../output/gate/strict_ok.key; KO=$T/../output/gate/strict_ok.objs.txt
KEY=$(python3 $T/strict_key.py "${FL[@]}"); SKIP=
if [ "${FORCE_STRICT:-0}" != 1 ] && [ "$KEY" = "$(cat $KF 2>/dev/null)" ] && [ -s $KO ] && python3 -I $T/strict_key.py --objs-exist $KO; then
  SKIP=1; mkdir -p $W/b$N; cp $KO $W/b$N/objs.txt; echo "strict builds: skipped, inputs equal to the last pass ($KF; FORCE_STRICT=1 rebuilds)"
fi
build() {      # build <i> <flags>
  mkdir -p $W/b$1
  ( echo "build [$2]:"; OBJLIST=$W/b$1/objs.txt python3 $T/build_overlay.py $W/b$1/b.exe $2 2>&1 | grep -E "relocation check|RELCHECK|rror|more than one" | cut -c1-160; [ ${PIPESTATUS[0]} -eq 0 ] || echo "FAILED build $1" ) > $W/b$1.log 2>&1
}
BG=; [ "${BUILD_PAR:-4}" != 1 ] && BG=1
if [ -z "$SKIP" ]; then
  build $N "${FL[$((N-1))]}" & BP=$!
  [ -n "$BG" ] && for ((i=1; i<N; i++)); do build $i "${FL[$((i-1))]}" & done
  wait $BP; cat $W/b$N.log; grep -q "^FAILED" $W/b$N.log && { echo FAILED; exit 1; }
fi
# object-level raw image data addresses (unrelocated operands in the compiled objects of the largest build): a linked build (tools/delink/link_ours.sh) reads / writes the wrong memory there (boot crash 2026-10-30).  Masks: tools/objscan.py, checked false positives: src/objscan_allow.txt
python3 $T/objscan.py $W/b$N/objs.txt | tail -8; [ ${PIPESTATUS[0]} -eq 0 ] || { echo "objscan: raw image data addresses in compiled objects (use &symbol, see tools/objscan.py)"; exit 1; }
# trapcheck (2026-11-03): no installed C may reference original code that the standalone link fills with int3 (rw_trap, rw_dead, dshow_dead, dead_tables); RtDictDestroy / RpSplineDestroy and 8 more were trapped while live
python3 $T/trapcheck.py --objs $W/b$N/objs.txt --list $T/delink/rw_trap.txt --list $T/delink/rw_dead.txt --list $T/delink/dshow_dead.txt --list $T/delink/dead_tables.txt > $W/trapcheck.txt; rc=$?; tail -1 $W/trapcheck.txt; [ $rc -eq 0 ] || { grep VIOLATION $W/trapcheck.txt | head -8; echo "trapcheck: installed C references int3-filled original code ($W/trapcheck.txt)"; exit 1; }
[ -z "$SKIP" ] && [ -z "$BG" ] && for ((i=1; i<N; i++)); do build $i "${FL[$((i-1))]}"; done
# ---- the other strict builds' verdicts; the key of a full pass (computed again: an edit during the builds must not be recorded as passed)
if [ -z "$SKIP" ]; then
  # W13 C6: not a bare `wait`: bash 5.2 then also waits for the prefix filter (process substitution, ends only at EOF of check_all's own stdout) = the 1116_2329 hang after trapcheck
  for j in $(jobs -p); do wait $j; done; for ((i=1; i<N; i++)); do cat $W/b$i.log; done
  grep -q "^FAILED" $W/b?.log && { echo FAILED; exit 1; }      # 2026-11-29: this verdict had slipped into the comment above (a failed smaller build never failed the gate)
  [ "$(python3 $T/strict_key.py "${FL[@]}")" = "$KEY" ] && { mkdir -p $(dirname $KF); cp $W/b$N/objs.txt $KO; echo $KEY > $KF; }
fi
# ---- ledgers
python3 $T/agent_verify.py > $W/agent_verify.txt 2>&1; tail -1 $W/agent_verify.txt      # before the ledger: the ledger reads its evidence
python3 $T/tier_ledger.py
python3 $T/evidence_ledger.py
