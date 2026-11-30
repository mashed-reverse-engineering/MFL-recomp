#!/bin/bash
# gate.sh [--dry-run] <kind> [names...]   the checks of ROADMAP "When to run which game check", nothing more.
#   kind: readability | tier1 | header | infra | tier2 | bridge | cluster | milestone | standalone | full
#   names: functions touched (tier2 / bridge / tier1; cluster: ignored, all enabled clusters are always gated); tier2 without names = the functions tools/shadow_cache.py says changed. '@file' = names from a file.
#   readability  check_all.sh
#   tier1        check_all + course 0 crash smoke
#   header       check_all + course 0 smoke (a full sweep only when tier 2 build bytes changed: run `gate.sh infra` then)
#   infra        check_all + union sweep, 15 courses (courses_par, P=2 x PAR=2 = 4 games; every game start takes one of 4 global slots, tools/wine-run/gameslot.sh; an INVALID course is repeated once with PAR=1; timeouts scale with load/4) + DRIVE=31 on courses 0,3
#   tier2        check_all + diffemu of the names (when tools/diffemu/diffemu.py exists; DIFF fails, INCONCLUSIVE warns) + targeted courses (tools/fn_courses.py) + DRIVE=31 courses 0,3 + shadow of the names (race, targeted courses; recorded in the shadow cache) + EARLY shadow, course 0
#   bridge       check_all + shadow of the bridges (BRIDGE_ENABLED=names, --shadow, course 0 + targeted courses) + targeted courses
#   cluster      check_all (4th strict build with --clusters) + targeted courses + DRIVE=31 courses 0,3 of a build with --clusters (names = cluster names = roots; none = all enabled in src/clusters/enabled.txt); no shadow (a cluster has no original-vs-C shadow), diffemu --cluster is the conformance proof
#   milestone    check_all + full sweep RUNS=2 with --count (refreshes output/fn_courses.csv) + DRIVE=31 sweep + win/lose (DRIVE=33 / 65) crash-only + full tier 2 shadow
#   standalone   the per-commit standard tier (plan_speedup_2026-11-03 section 3, ~20 min): classify guard + fresh MKRANGE GEN_DATA IMPLIBS HARNESS link (target config LIB_LUA/QHULL/ZLIB=src LIB_CRT=libcmt by default (the DirectShow drop is always on),
#                =orig / 0 for A/B; DELTA from output/gate/standalone_delta.txt, retried up to 4 links until stable; started in the background beside check_all when the 1-minute load is below 8, the gate fails
#                when either fails) + origbytes vs output/zero_original_baseline.txt (a layer that GROWS fails; GATE_BASELINE_WRITE=1 writes the baseline) + DRIVE=31 course 0 state compare (cars / vehicles masked
#                diff <= max(control noise, baseline 'state' rows)) + statehash compare of the stored course-0 pair (report only, tools/statehash/gatestep.py) + whole-program oracles (tools/delink/sa_oracles.sh): .data length 00052000H (in origcheck), mini course sweep through the menus (arcade + cup
#                rows 0-14, DRIVE=31, black-frame check), d3dtrace render compare of course:0 only (ours vs cached control + ours vs ours2), scenario smoke, training lessons 0 and 3 to the end (tt_check).  No 15-course crash sweep (the mini sweep covers all courses).
#                + RET scan (W17 DET): v143 FIXES=all link (background after the harness link) + tools/gate/ret_scan.py vs the original (allow-list tools/gate/ret_allow.txt); W17 GATEFAST E: the scan step runs after the Wine steps, just before V8 (the link overlaps the first sweeps)
#                W17 GATEFAST (analysis_gate_speed_2026-11-20 C+D): kind full links the V7 release in the background after the v143 link (v7bg / v7wait; the V7 Wine part stays last and alone), crash sweep P=4.
#   full         standalone + crash-only 15 courses on the linked exe + render of all tools/d3dtrace/render_limits.txt targets (course:0 course:7 course:12 title) + training lessons 0 2 3 + lesson 5 crash-only + V8 (tools/wine-run/release_v8.sh: play smoke of the RET step's v143 link = MFLng.exe under WINEDEBUG warn+heap) + V7 last (tools/wine-run/release_v7.sh: release link, smoke title + race, no trap log, pcm_check2).  Nightly and before tools/publish.sh
#                (publish.sh refuses unless the newest full gate in output/gate/ passed on the same tree hash).
# Game checks are crash-only (RUNS=1, SHOTS_RUNS=0, THRESH=100000: a run that does not freeze at the race frame / a stall / crash fails). Refuses to start at load > LOADMAX (default 6),
# every step has a hard timeout (STEP_TIMEOUT minutes, default 3x the estimate), one progress line per course, results in $GATE_DIR (default output/gate/<time>_<kind>).
# Tree guard (W10, agent_rules 17): HEAD or a tracked file outside output/ changing during the gate prints TREE CHANGED; kind full then FAILS, others warn.
# --dry-run prints the plan with the estimated minutes (rough: check_all 4, course 0.5 incl. cached control, sweep of 15 on P=2 about 6).  Exit 0 = all steps passed.
export LC_ALL=C
export MFL_IN_GATE=1   # tools/d3dtrace/run.sh refuses to start while a gate holds gate.lock, unless it is called by the gate itself
T=$(dirname "$(readlink -f "$0")"); R=$T/..; W=$T/wine-run
. $W/loadscale.sh      # W13 C4: lscale / loadnow, the one load rule (courses WALL, step timeouts)
DRY=; [ "$1" = --dry-run ] && { DRY=1; shift; }
KIND=$1; shift; NAMES=(); for x in "$@"; do [ "${x:0:1}" = @ ] && NAMES+=($(cat "${x:1}")) || NAMES+=("$x"); done
case $KIND in readability|tier1|header|infra|tier2|bridge|cluster|milestone|standalone|full) ;; *) sed -n 2,3p "$0"; exit 2;; esac
SA=; [ $KIND = standalone -o $KIND = full ] && SA=1
[ -n "$SA" ] && : ${STEP_TIMEOUT:=60}      # a cold-delta link (up to 4 links of the DELTA retry) outlasts the 3x estimate
# W7 T-STEP: a negtest key MISS (or `MISS error`) means check_all runs the docker negtest groups (~30+ min), and so does FORCE_NEGTEST: step limit at least 90 min then
NK=$(python3 $T/negtest_key.py --check 2>/dev/null); NK=${NK:-MISS error}
# W16 GATE (user decision A, 2026-11-20): kind full honours the negtest key HIT (the fast negative fixtures run every time).  It forces the DLL groups only at the freeze
# (GATE_FREEZE=1), when the key file is older than 7 days or names no proving run, or by hand (FORCE_NEGTEST=1).  The reason is printed in gate.log (rule 30).
NP=$(python3 $T/negtest_key.py --proof 2>/dev/null); NP=${NP:-none -}; NF_WHY=
if [ $KIND = full ]; then
  [ "${FORCE_NEGTEST:-0}" = 1 ] && NF_WHY="FORCE_NEGTEST=1 set by hand"
  [ "${GATE_FREEZE:-0}" = 1 ] && NF_WHY="freeze gate (GATE_FREEZE=1)"
  [ "${NK%% *}" = HIT ] && [ -z "$NF_WHY" ] && { [ "${NP#* }" = unknown ] || [ "${NP#* }" = - ]; } && NF_WHY="key file names no proving run"
  [ "${NK%% *}" = HIT ] && [ -z "$NF_WHY" ] && awk "BEGIN{exit !(${NP%% *} > 7)}" 2>/dev/null && NF_WHY="key file ${NP%% *} days old (> 7)"
  [ -n "$NF_WHY" ] && export FORCE_NEGTEST=1
  NFLINE="negtest DLL groups (kind full): $([ -n "$NF_WHY" ] && echo "FORCED ($NF_WHY)" || { [ "${NK%% *}" = HIT ] && echo "key HIT, not rerun: proved by ${NP#* }, key file ${NP%% *} days old" || echo "key ${NK%% *}: run"; })"
fi
# W9 T-STEP2: the limit then follows the timed scratch MISS run of the same key (negtest_key.py --store-time / --miss-limit: x 1.3, floor 90; no timing: 120)
NW=
if [ "${NK%% *}" != HIT ] || [ "${FORCE_NEGTEST:-0}" = 1 ]; then NL=$(python3 $T/negtest_key.py --miss-limit "${NK#* }" 2>/dev/null) || NL="120 negtest_key --miss-limit failed"; NL=${NL:-120 no output}
  [ "${STEP_TIMEOUT:-0}" -lt "${NL%% *}" ] && STEP_TIMEOUT=${NL%% *}; NW=" (MISS limit ${NL})"; fi
TOLINE="negtest key ${NK:0:14}, kind $KIND -> step limit ${STEP_TIMEOUT:-3x estimate + 5} min (x load/4, 1..${LOADCAP:-3}: wine-run/loadscale.sh)$NW"
[ -n "$NFLINE" ] && TOLINE="$TOLINE"$'\n'"$NFLINE"
D=${GATE_DIR:-$R/output/gate/$(date +%m%d_%H%M)_$KIND}
EXTRA="--automatch --automatch-near --bridges"
[ $KIND != cluster ] && [ -s $R/src/clusters/enabled.txt ] && EXTRA="$EXTRA --clusters"      # the shipped configuration: installed clusters own their entries (the older tier 2 definitions of the same functions are only stripped when --clusters is on); without it these gates tested a build nobody ships (2026-10-18)
CRASH="RUNS=1 SHOTS_RUNS=0 THRESH=100000 COUNT= COURSE_TIMEOUT=300"      # COUNT= : no coverage counters unless a step wants them
declare -a PLAN; est=0
step() { local c=$3; [ -n "$4" ] && c=$(ihw ${4%%:*} ${4#*:} "$3"); PLAN+=("$1|$2|$c"); est=$(awk "BEGIN{print $est+$2}"); }      # label | minutes | command (run with eval) [| <inherit id>:<key parts>]
# W17 GATEFAST B: output-keyed inheritance of the Wine steps of kind full (tools/gate_inherit.py; ids sweep15 minisweep state render scen training v7).  SHADOW FIRST.
# Before such a step, gate_inherit.py keys this gate's link (+ release link for v7) and the harness tools; when the newest passed full gate that really ran the step
# (<= 7 days, its inherit_ran.txt lists the id) has the same key it prints `WOULD INHERIT from <gate dir> (key <hash>; shadow mode ...)` and the step RUNS.  Only with GATE_INHERIT=1
# AND at least 5 clean earlier gates (passed full gates whose inherit_ran.txt lists all 7 ids, i.e. keyed and run under this code) it prints `INHERITED from <gate dir> (key <hash>)` and the
# step is skipped.  Never at the freeze (GATE_FREEZE=1); GATE_NOINHERIT=1 forces real runs.  A step that really ran and passed appends its id to $D/inherit_ran.txt (only those make a gate
# a donor: no inheritance chains).  V8 (v143 link) and the static steps are never inherited.
ihw() { [ $KIND = full ] || { echo "$3"; return; }; echo "if python3 $T/gate_inherit.py step $D $1 $2; then :; else { $3; } && echo $1 >> $D/inherit_ran.txt; fi"; }
if [ $KIND = full ]; then
  if [ "${GATE_FREEZE:-0}" = 1 ]; then IH="off (freeze gate, GATE_FREEZE=1)"; elif [ "${GATE_NOINHERIT:-0}" = 1 ]; then IH="off (GATE_NOINHERIT=1)"
  elif [ "${GATE_INHERIT:-0}" = 1 ]; then IH="ON (GATE_INHERIT=1, needs 5 clean earlier gates): a step whose key equals the newest passed full gate that really ran it (<= 7 days) prints INHERITED from <gate dir> instead of running"
  else IH="shadow (WOULD INHERIT lines only, every step runs; GATE_INHERIT=1 enables after 5 clean gates)"; fi
  TOLINE="$TOLINE"$'\n'"Wine-step inheritance (crash sweep, mini sweep, state, render, scenarios, training, V7): $IH"
fi
load1() { python3 -c 'import os; print(int(os.getloadavg()[0]))'; }
PARLINK=; [ -n "$SA" ] && { L1=$(load1); [ "$L1" -lt 8 ] && PARLINK=1; }      # standalone / full: the link runs beside check_all unless the machine is busy (plan_speedup item 5)
[ $KIND = bridge ] && [ ${#NAMES[@]} = 0 ] && { echo "bridge needs the bridge names"; exit 2; }
# ---- course lists
if [ $KIND = cluster ]; then      # names = cluster roots; the course lists use their entries; only those clusters are built in
  [ ${#NAMES[@]} -gt 0 ] && echo "note: cluster names ignored ('${NAMES[*]}'): a cluster whose callee is another installed cluster crashes when built alone; always gating ALL enabled clusters" && NAMES=()
  NAMES=($(grep -v '^#' $R/src/clusters/enabled.txt)); [ ${#NAMES[@]} = 0 ] && { echo "cluster: nothing enabled / no names"; exit 2; }
  export CLUSTER_ENABLED=$(IFS=,; echo "${NAMES[*]}"); EXTRA="$EXTRA --clusters"; ENT=($(python3 $T/cluster_install.py --entries "${NAMES[@]}")) || exit 2
  CL=$(python3 $T/fn_courses.py "${ENT[@]}" 2>/dev/null || echo "0 3"); [ -n "$CL" ] || CL="0 3"
  [ -n "${CLUSTER_COURSES:-}" ] && CL="$CLUSTER_COURSES"      # e.g. CLUSTER_COURSES="$(seq -s' ' 0 14)": the entries of most clusters run in few courses (fn_courses.csv is missing, the default is 0 3)
  [ -n "${CLUSTER_COUNT:-}" ] && CRASH="${CRASH/COUNT= /COUNT=--count }"      # CLUSTER_COUNT=1: coverage counters, never_executed.txt of the targeted step lists the entries no course ran
fi
if [ $KIND = tier2 -o $KIND = bridge ]; then
  if [ ${#NAMES[@]} = 0 -a $KIND = tier2 ]; then NAMES=($(python3 $T/shadow_cache.py changed)); echo "no names given: ${#NAMES[@]} tier 2 functions changed since the shadow cache"; fi
  CL=$(python3 $T/fn_courses.py "${NAMES[@]}" || echo "0 3"); [ -n "$CL" ] || CL="0 3"      # fn_courses notes (no course executes X) go to stderr; table missing -> courses 0 and 3
fi
nc() { echo $#; }
# names of tier2 go to a file (long lists); NF = that file, "-" = no list (full shadow)
NF=-; [ ${#NAMES[@]} -gt 0 -o $KIND = tier2 ] && NF=$D/names.txt
# ---- steps
step "check_all" 9 "$T/check_all.sh $D/check"
if [ $KIND = tier2 -a -f $T/diffemu/diffemu.py -a ${#NAMES[@]} -gt 0 ]; then step "diffemu ${#NAMES[@]} names" $(awk "BEGIN{e=${#NAMES[@]}*(\"${HS:-}\"!=\"\"?0.6:0.1); print (e<3?3:e)}") "diffemu $NF"; fi      # 0.55 min/name measured with HS=1 (41 names 23 min, 1109_1356); timeout stays 3x est
case $KIND in
  tier1|header) step "smoke course 0" 0.7 "courses 'smoke' '0' $CRASH";;
  infra)     step "union sweep 0-14" 6 "sweep union 0 14 $CRASH"; step "DRIVE=31 courses 0,3" 1.4 "courses drive31 '0 3' $CRASH DRIVE=31";;
  tier2)     step "targeted courses ($CL)" $(awk "BEGIN{print 0.6*$(nc $CL)}") "courses targeted '$CL' $CRASH"
             step "DRIVE=31 courses 0,3" 1.4 "courses drive31 '0 3' $CRASH DRIVE=31"
             step "shadow race ($CL)" $(awk "BEGIN{print 2+0.7*$(nc $CL)}") "shadow race '$CL' $NF"
             # EARLY shadow (boot-time wrapping) crashes today (known, see ROADMAP): opt-in with GATE_EARLY=1 until the crash search is done
             [ "${GATE_EARLY:-0}" = 1 ] && step "shadow EARLY course 0" 2.5 "shadow early '0' $NF";;
  bridge)    step "bridge shadow (course $CL)" $(awk "BEGIN{print 2+0.7*$(nc $CL)}") "bridgeshadow '$CL' ${NAMES[*]}"
             step "targeted courses ($CL)" $(awk "BEGIN{print 0.6*$(nc $CL)}") "courses targeted '$CL' $CRASH";;
  cluster)   step "targeted courses ($CL), clusters ${NAMES[*]}" $(awk "BEGIN{print 0.6*$(nc $CL)}") "courses targeted '$CL' $CRASH"
             step "DRIVE=31 courses 0,3" 1.4 "courses drive31 '0 3' $CRASH DRIVE=31";;
  standalone|full)      # estimates from the 2026-11-03 gates with the globgen fix (plan_speedup_2026-11-03 section 1)
             step "classify guard" 0.2 "python3 $T/delink/classify.py --guard"
             if [ -n "$PARLINK" ]; then step "MKRANGE GEN_DATA IMPLIBS HARNESS link (started beside check_all, load $L1 < 8)" 3 "linkwait"
             else step "MKRANGE GEN_DATA IMPLIBS HARNESS link (sequential, load $L1 >= 8)" 6 "standalone_link"; fi
             step "origbytes vs baseline" 1 "origcheck"
             step "DS drift: generated data == committed data/link/gen" 0.1 "python3 -I $T/globals/dsform.py check $D/link/gen $R/data/link/gen"      # W16 DS (additive): refresh = dsform.py split <gen> data/link/gen at the freeze
             step "classsweep (report-only): div / fpucopy / x87 order candidates vs the original" 0.5 "~/.cache/mfl_diffemu_venv/bin/python $T/delink/classsweep.py run $D/link $D/classsweep.csv"      # W14 A4: exit 0 unless the tool breaks; rows = compile-proof candidates, never a verdict
             [ $KIND = full ] && step "crash-only 15 courses on the linked exe" 6 "$T/delink/sweep.sh $D/link/ours.exe \$(cat $D/delta.txt) $D/sweep '$(seq -s' ' 0 14)' 4 | tee $D/sweep.log; [ \$(grep -c ': ok' $D/sweep.log) = 15 ] && python3 -I $T/delink/colorcheck.py $D/sweep" sweep15:link,tools
             step "mini sweep: arcade + cup rows 0-14 through the menus, DRIVE=31" 5 "$T/delink/sa_oracles.sh sweep $D/link \$(cat $D/delta.txt) $D/minisweep" minisweep:link,tools
             step "DRIVE=31 course 0 state compare" 2 "statecheck" state:link,tools
             step "statehash compare (report-only): stored course-0 pair, --uninit / --sound lines" 0.3 "python3 $T/statehash/gatestep.py $D/statehash"      # W15 A5: no Wine (data/gate_pair.txt); exit 0 unless an input is missing / statecmp breaks
             if [ $KIND = full ]; then step "render oracle: d3dtrace course:0/7/12 + title vs cached control, ours vs ours" 3 "$T/delink/sa_oracles.sh render $D/link \$(cat $D/delta.txt) $D/render" render:link,tools
             else step "render oracle: d3dtrace course:0 vs cached control, ours vs ours2" 1.5 "RENDER_TARGETS=course:0 $T/delink/sa_oracles.sh render $D/link \$(cat $D/delta.txt) $D/render"; fi
             step "scenario smoke (options_all, pause_all training, menus_main, arcade_win)" 5 "$T/delink/sa_oracles.sh scen $D/link \$(cat $D/delta.txt) $D/scen" scen:link,tools
             if [ $KIND = full ]; then step "training: lessons 0 2 3 to the end (tt_check) + lesson 5 crash-only" 9 "$T/delink/sa_oracles.sh training $D/link \$(cat $D/delta.txt) $D/training" training:link,tools
             else step "training: lessons 0 and 3 to the end (tt_check)" 5 "TT_ROWS='0 3' TT_CRASHONLY= $T/delink/sa_oracles.sh training $D/link \$(cat $D/delta.txt) $D/training"; fi
             # W17 DET: RET scan of a v143 link (FIXES=all) vs the original: a function the callers read EAX / AX / ST0 of that does not give it (_RwaThreadCreate, rwp_sphere, vr1); allow-list tools/gate/ret_allow.txt
             # W17 GATEFAST E: the scan (and the wait for the v143 link) sits after the Wine steps and right before V8, so the first Wine step no longer idles ~4.5 min for the link; still a mandatory step (a bad link / finding fails the gate)
             if [ -n "$PARLINK" ]; then step "RET scan: v143 link (background, after the harness link) + tools/gate/ret_scan.py" 0.5 "v143wait"
             else step "RET scan: v143 link (sequential) + tools/gate/ret_scan.py" 4.5 "v143wait"; fi
             # V7 (plan W6 section 4, T9): release link + release_smoke title/race, MFL_TRAP_NOBOX=1, no mfl_trap.log, pcm_check2 on the dump; hard 30 min
             # V8 (plan W17 4.10, HEAP): play smoke (race, pause, Continue, Quit Game) of the RET step's v143 link ($D/v143/lnk = MFLng.exe, FIXES=all) with WINEDEBUG=fixme-all,warn+heap; no link of its own (the RET step already waited for it and failed the gate on a bad link)
             [ $KIND = full ] && step "V8 v143 play smoke under warn+heap: race, pause, Continue, Quit Game" 1 "$W/release_v8.sh $D/v143/lnk $D/v8"
             # W17 GATEFAST C: with PARLINK the release link runs in the background after the harness + v143 links (v7bg); this step waits for it (v7wait), the Wine part stays here, alone and last
             [ $KIND = full ] && step "V7 release smoke: link_release + title + race, no trap log, pcm_check2" 12 "v7wait && { $(ihw v7 link,tools,release "timeout -k 10 1800 $W/release_v7.sh $D/v7"); }";;      # W17 GATEFAST B: the v7 key needs the release link, so the decision follows v7wait
  milestone) step "full sweep 0-14 RUNS=2 --count" 12 "sweep full 0 14 RUNS=2 SHOTS_RUNS=1 COURSE_TIMEOUT=420 COUNT=--count"
             step "fn_courses refresh" 0.1 "python3 $T/fn_courses.py build $D/full"
             step "DRIVE=31 sweep" 6 "sweep drive31 0 14 $CRASH DRIVE=31"
             step "win crash-only (DRIVE=33, courses 0,3,7)" 2 "courses win '0 3 7' $CRASH DRIVE=33"
             step "lose crash-only (DRIVE=65, courses 0,3,7)" 2 "courses lose '0 3 7' $CRASH DRIVE=65"
             step "AI scenarios (cup rows 0 7 10 12 13)" 15 "scen_check cup '0:1 7:1 10:1 12:2 13:2'"
             step "full tier 2 shadow, all courses" 10 "shadow race '$(seq -s' ' 0 14)' -";;
esac
[ $KIND = tier2 -a ${#NAMES[@]} = 0 ] && echo "note: no changed tier 2 functions, shadow steps will be skipped"
echo "gate $KIND: ${#PLAN[@]} steps, about $est min, output $D"; echo "$TOLINE"
i=0; for p in "${PLAN[@]}"; do i=$((i+1)); IFS='|' read -r l m c <<< "$p"; echo "  $i. $l  (~$m min)"; [ -n "$DRY" ] && echo "       ${c:0:230}"; done
[ -n "$DRY" ] && { [ -n "$SA" ] && echo "default env: LIB_LUA=${LIB_LUA:-src} LIB_QHULL=${LIB_QHULL:-src} LIB_ZLIB=${LIB_ZLIB:-src} LIB_CRT=${LIB_CRT:-libcmt} LIB_RW=${LIB_RW-librw:g0,stream,d3dx,g1,g2,g3,collis,splanim,bezpat,d3d9vd,hanimcam,rwmath,pixfmt,tristrip,colltree,image,resample,sortcmp,uvanim,camsync,rwleaf,d3d9vc,rwleaf2,splopen,imgread,rt2d,pngread,lod,d3drs,d3dconv,d3dim2d,d3dras,d3dlights,d3dxform,d3d9pipe,d3dras2,d3d9texdic,d3d9vdtan,texread,texread2,matfx,matfx2,d3d9dev,d3d9dev2,d3d9rasq,d3d9sys,noded3d9,noded3d9i,d3d9submit,d3d9patch,d3d9ptank,d3d9vsu,d3d9vs,d3d9vsgen,d3d9nat,d3d9vs2} RW_DLL=${RW_DLL:-pinned output/librw/mflrw.dll} (LIB_*=orig / LIB_RW=orig for A/B), DELTA start ${DELTA:-$(cat $R/output/gate/standalone_delta.txt 2>/dev/null || echo ba000)}"; exit 0; }
# ---- guards
WIP=$(git -C $R status --porcelain --untracked-files=all -- recomp); [ -n "$WIP" ] && { echo "src/ has uncommitted / untracked files (lane WIP belongs in agents/<lane>/ or a scratch dir, linked via T2_SHADOW_DIR / --src); not starting:"; echo "$WIP"; exit 2; }      # window 4: a stray WIP file cost a 25-min check_all (cheatgrep)
L=$(cut -d' ' -f1 /proc/loadavg | cut -d. -f1); [ $L -gt ${LOADMAX:-6} ] && { echo "load $L too high (LOADMAX ${LOADMAX:-6}), not starting"; exit 1; }
mkdir -p $D; $T/provenance.sh $D; $T/tree_hash.sh > $D/tree.txt; git -C $R rev-parse HEAD > $D/head.txt; exec > >(tee -a $D/gate.log) 2>&1; echo "$TOLINE"; [ $NF != - ] && printf "%s\n" "${NAMES[@]}" > $NF; CHILD=; LPID=; trap '[ -n "$CHILD" ] && kill -TERM $CHILD 2>/dev/null; echo "gate interrupted"; exit 130' INT TERM
GT0=$(date +%s); trap '[ -n "$LPID" ] && kill -TERM $LPID 2>/dev/null; echo "=== [$(date +%H:%M:%S)] gate end: $(( $(date +%s) - GT0 )) s total"' EXIT      # a background link (PARLINK) never outlives the gate (timeout relays the TERM to its process group); GS1 W17: end line with the total (every exit after this line)
# W10 tree guard (agent_rules 17): HEAD + every tracked path outside output/ (the gate itself rewrites ledgers there) must not change while the gate runs.
# Checked after every step; a change prints TREE CHANGED once; kind full then ends with GATE FAILED (publish.sh needs the start tree), the other kinds only warn.
treesig() { echo "$(git -C $R rev-parse HEAD) $(git -C $R ls-tree $($T/tree_hash.sh) | grep -v $'\toutput$' | sha1sum | cut -c1-12)"; }
SIG0=$(treesig); TCH=
failcheck() { grep -E "regress failed|timed out|INVALID| [1-9][0-9]* warnings" "$1"; }      # lines that mean a crash / stall / non-frozen run
courses() {       # courses <tag> '<list>' [ENV=..]...: one courses.sh call per course (sequential, PAR=4 inside), a progress line each
  local tag=$1 list=$2; shift 2; local c n=0 tot=$(nc $list)
  for c in $list; do n=$((n+1)); echo "[$(date +%H:%M)] $tag: course $c ($n/$tot)"
    env EXTRA_OVL="$EXTRA" "$@" PAR=4 $W/courses.sh $D/$tag $c $c 90 >> $D/$tag.log 2>&1; tail -1 $D/$tag.log | cut -c1-200; done
  ! failcheck $D/$tag.log
}
sweep() {         # sweep <tag> <a> <b> [ENV=..]...: courses_par.sh P=2 (2 x PAR 2 game processes), progress lines polled from the part logs
  local tag=$1 a=$2 b=$3; shift 3; local seen=0 n
  env EXTRA_OVL="$EXTRA" "$@" WALL=${WALL:-$(lscale 2400)} $W/courses_par.sh $D/$tag 2 $a $b 90 > $D/$tag.log 2>&1 & CHILD=$!
  while kill -0 $CHILD 2>/dev/null; do sleep 15; n=$(grep -h "^course" $D/$tag/p*.log 2>/dev/null | wc -l)
    [ $n -gt $seen ] && { echo "[$(date +%H:%M)] $tag: $n/$((b-a+1)) courses done"; seen=$n; }; done
  wait $CHILD; CHILD=; cat $D/$tag.log | cut -c1-200
  ! failcheck $D/$tag.log
}
scen_check() {   # scen_check <scenario> '<row>:<right> ...': tools/wine-run/scenario.sh runs on the shipped build; a Wine crash of the overlay (control clean) fails.  AI route-following (cup 'Race Game' events) was not reached by any course sweep: ai_find_target_b crashed there while every other gate passed (2026-10-18)
  local sc=$1 spec rc=0 row right out; for spec in $2; do row=${spec%%:*}; right=${spec##*:}
    out=$(SCEN_ROW=$row SCEN_RIGHT=$right NOGDB=1 SCEN_TAG=g$$ SCEN_OUT=$D/scen $W/scenario.sh $sc 2>&1 | grep -E '^(ctrl|ovl)'); echo "scenario $sc row $row right $right: $(echo $out | tr '\n' ' ')"
    echo "$out" | grep -q '^ovl : clean' || rc=1; done; return $rc
}
shadow() {        # shadow <race|early> '<courses>' <names file|->: shadowgen2 --changed (tier 2 cache), build with T2_SHADOW_DIR, merge the logs; DIFF = fail; race results go to the cache
  local mode=$1 list=$2 nf=$3 g=$D/shadow_$mode a=()
  [ "$nf" != - ] && a=($nf); [ "$nf" != - -a $mode = race ] && a+=(--changed)      # EARLY re-tests the named functions regardless of the cache (the race step has just recorded them)
  [ $mode = early ] && export EARLY=1
  python3 $T/shadowgen2.py $R/src/automatch_near $g/src "${a[@]}" || return 1
  [ -s $g/src/shadow_names.txt ] || { echo "nothing to shadow ($mode)"; return 0; }
  courses shadow_$mode "$list" $CRASH T2_SHADOW_DIR=$g/src RELCHECK=off || return 1
  python3 $W/shadow_merge.py $D/shadow_$mode $g/src/shadow_names.txt $g/table.txt $([ $mode = race ] && echo --record) | tee $g/summary.txt
  ! grep -q " DIFF " $g/table.txt
}
diffemu() {       # diffemu <names file>: DIFF fails, INCONCLUSIVE only warns (needs the unicorn venv, see README)
  python3 $T/diffemu/diffemu.py --names $1 2>&1 | tee $D/diffemu.log $D/diffemu_stock.log | tail -15
  if [ -n "${HS:-}" ]; then      # HS=1 (opt-in): additionally the state-seeded harness of tools/diffemu_audit/tweak (README there); same DIFF / INCONCLUSIVE rules
    ~/.cache/mfl_diffemu_venv/bin/python $T/diffemu_audit/tweak/gate_hs.py $1 ${HS_CASES:-1500} ${HS_BUDGET:-300} 2>&1 | tee -a $D/diffemu.log $D/diffemu_hs.log | tail -15
  fi
  # NaN-form ratchet (T-weak3): a tier 2 function with a compare that treats NaN the other way than the original (tools/diffemu_audit/tweak/nancmp.py --flips; src/nancmp_allow.txt for justified cases)
  ~/.cache/mfl_diffemu_venv/bin/python $T/diffemu_audit/tweak/nancmp.py --flips $(cat $1) 2>&1 | tee -a $D/diffemu.log | tail -8
  ! grep "^FLIP " $D/diffemu.log | grep -qv "(allowed)" || { echo "nancmp: NaN-form FLIP (a compare takes NaN the other side than the original)"; return 1; }
  # W7 T14: verdicts by tools/diffemu_audit/hs_only.py: any DIFF fails, except a stock DIFF / INCONCLUSIVE of a function listed in hs_only.txt whose HS run of THIS gate is EQUAL; unlisted INCONCLUSIVE warns
  python3 $T/diffemu_audit/hs_only.py $D/diffemu_stock.log $([ -n "${HS:-}" ] && echo $D/diffemu_hs.log) 2>&1 | tee -a $D/diffemu.log | grep -v "^note" | tail -15
  [ ${PIPESTATUS[0]} = 0 ] || { echo "diffemu: DIFF verdict (hs_only.py)"; return 1; }; return 0
}
standalone_link() {      # fresh harness link; target configuration by default (B1): LIB_LUA/QHULL/ZLIB=src, A/B with LIB_*=orig; LIB_RW / RW_DLL pass through (unset = off).
  # DELTA starts at $DELTA, else the last converged delta (output/gate/standalone_delta.txt), else ba000; retried with the printed delta until stable, at most 4 links
  local d=${DELTA:-$(cat $R/output/gate/standalone_delta.txt 2>/dev/null)}; d=${d:-ba000}; local k out
  local ls=${LIB_LUA:-src} lq=${LIB_QHULL:-src} lz=${LIB_ZLIB:-src} lc=${LIB_CRT:-libcmt} lr=${LIB_RW-librw:g0,stream,d3dx,g1,g2,g3,collis,splanim,bezpat,d3d9vd,hanimcam,rwmath,pixfmt,tristrip,colltree,image,resample,sortcmp,uvanim,camsync,rwleaf,d3d9vc,rwleaf2,splopen,imgread,rt2d,pngread,lod,d3drs,d3dconv,d3dim2d,d3dras,d3dlights,d3dxform,d3d9pipe,d3dras2,d3d9texdic,d3d9vdtan,texread,texread2,matfx,matfx2,d3d9dev,d3d9dev2,d3d9rasq,d3d9sys,noded3d9,noded3d9i,d3d9submit,d3d9patch,d3d9ptank,d3d9vsu,d3d9vs,d3d9vsgen,d3d9nat,d3d9vs2}; [ $lc = orig ] && lc=; [ $lr = orig ] && lr=; [ $ls = orig ] && ls=; [ $lq = orig ] && lq=; [ $lz = orig ] && lz=
  echo "standalone env: LIB_LUA=${ls:-orig} LIB_QHULL=${lq:-orig} LIB_ZLIB=${lz:-orig} LIB_CRT=${lc:-orig} LIB_RW=${lr:-orig} RW_DLL=${RW_DLL:-pinned} DELTA start $d"
  for k in link link2 link3 link4; do
    LIB_LUA=$ls LIB_QHULL=$lq LIB_ZLIB=$lz LIB_CRT=$lc LIB_RW=$lr DROP_RW=${DROP_RW:-1} DROP_RWTRAP=${DROP_RWTRAP:-1} DROP_DINPUT=${DROP_DINPUT:-1} MKRANGE=1 GEN_DATA=1 IMPLIBS=1 HARNESS=1 DELTA=$d $T/delink/link_ours.sh $D/$k 2>&1 | tee $D/$k.log | tail -4; out=${PIPESTATUS[0]}
    [ $out = 0 ] && { echo $d > $D/delta.txt; mkdir -p $R/output/gate; echo $d > $R/output/gate/standalone_delta.txt; [ $k != link ] && { mv $D/link $D/link1 && ln -s $k $D/link; }; return 0; }      # T-N13: `ln -sfn` onto the existing DIRECTORY link made link/link2: the gate then ran origbytes + the sweep on the first, wrong-delta link
    d=$(sed -n 's/.*DELTA mismatch: rerun with DELTA=\([0-9a-f]*\).*/\1/p' $D/$k.log); [ -n "$d" ] || return 1
  done; return 1
}
linkwait() {      # the link step of a PARLINK gate: wait for the background standalone_link started before check_all, its log, its exit status
  while [ ! -f $D/link.rc ] && kill -0 $LPID 2>/dev/null; do sleep 10; done
  cat $D/link_bg.log; [ -f $D/link.rc ] || { echo "background link ended without a result (timeout / killed)"; return 1; }; return $(cat $D/link.rc)
}
v143wait() {      # W17 DET: the RET step; with PARLINK its v143 link runs in the background after the harness link (started below), else here
  if [ -n "$LPID" ]; then while [ ! -f $D/v143/link.rc ] && kill -0 $LPID 2>/dev/null; do sleep 10; done
  else $T/gate/v143_ret.sh link $D/v143; fi
  [ "$(cat $D/v143/link.rc 2>/dev/null)" = 0 ] || { tail -5 $D/v143/link.log 2>/dev/null; echo "RET: FAIL v143 link (log $D/v143/link.log)"; return 1; }
  $T/gate/v143_ret.sh scan $D/v143
}
v7bg() {          # W17 GATEFAST C: the V7 release link (CPU only, no game) in the background after the harness and v143 links (one chain, never a third parallel job); start / end lines go to gate.log (overlap evidence, rule 46)
  echo "=== [$(date +%H:%M:%S)] V7 release link started in the background (log $D/v7/link.log)"
  $W/release_v7.sh --link-only $D/v7; echo "=== [$(date +%H:%M:%S)] V7 release link (background) ended, exit $(cat $D/v7/link.rc 2>/dev/null)"
}
v7wait() {        # step V7: wait for v7bg; without PARLINK (no LPID) the release link runs here (a failed link is reported by release_v7.sh's FAIL line)
  [ -n "$LPID" ] || { $W/release_v7.sh --link-only $D/v7; return 0; }
  while [ ! -f $D/v7/link.rc ] && kill -0 $LPID 2>/dev/null; do sleep 10; done
  [ -f $D/v7/link.rc ] || { echo "V7: FAIL background release link ended without a result (timeout / killed; log $D/v7/link.log)"; return 1; }
}
origcheck() {      # .data length of ours.map (T-P15) + origbytes of the link vs output/zero_original_baseline.txt ("key bytes" lines); GATE_BASELINE_WRITE=1 writes it
  $T/delink/sa_oracles.sh data $D/link $(cat $D/delta.txt) $D || return 1
  python3 $T/trapcheck.py --selftest $D/link || return 1      # the trap fixture on this gate's own link (negtest inside check_all runs before the link exists)
  python3 $T/delink/origbytes.py $D/link --out $D > $D/origbytes.log 2>&1 || { tail -5 $D/origbytes.log; return 1; }
  python3 $T/delink/d3dx_closure.py $D/link --selftest > $D/d3dx_closure.log 2>&1; c=$?; tail -2 $D/d3dx_closure.log; [ $c = 0 ] || { grep -A3 "^FAIL" $D/d3dx_closure.log | head -12; return 1; }      # W14 A6: d3dx_dead.txt ranges unreached (names incl. .inc, pointer closure, absolute words) + run-time negative case
  python3 -I - $D/zero_original_bytes.json $R/output/zero_original_baseline.txt ${GATE_BASELINE_WRITE:-0} $(readlink -f $D/link) <<'PY'
import json, os, sys
j = json.load(open(sys.argv[1])); bf, wr = sys.argv[2], sys.argv[3] == "1"
lk = os.path.relpath(sys.argv[4], os.path.dirname(os.path.dirname(os.path.abspath(bf))))      # "# link <path>" line: negtest.sh runs the trapcheck selftest on the baseline link
cur = {"code:" + L: v.get("original", 0) for L, v in j["code"].items()}
for L, secs in j["data_lib_by_layer"].items():
    for sec, n in secs.items(): cur["datalib:%s:%s" % (L, sec)] = n
for sec, v in j["data_by_section"].items():
    for k in ("lib", "gap"): cur["data:%s:%s" % (sec, k)] = v.get(k, 0)
cur["rsrc"] = j["resources"]["rsrc_original_bytes"]
old = {}
pf = bf.replace(".txt", ".proposed.txt")      # S0: a pending proposed baseline (layer relabel) is compared instead of the old one until it is moved over the baseline
if os.path.exists(bf):
    for l in open(pf if os.path.exists(pf) and not wr else bf):
        if l.strip() and l[0] != "#" and not l.startswith("state "): k, n = l.rsplit(None, 1); old[k] = int(n)
for k in sorted(cur): print("%-34s %9d %s" % (k, cur[k], "" if k not in old else "(baseline %d%s)" % (old[k], ", FELL" if cur[k] < old[k] else "")))
if wr:
    keep = [l for l in open(bf) if l.startswith("state ")] if os.path.exists(bf) else []
    open(bf, "w").write("# gate.sh standalone: original bytes per layer of the MKRANGE harness link, %s; a layer that grows fails the gate (GATE_BASELINE_WRITE=1 rewrites after a deliberate change)\n# link %s\n" % (j.get("date", "?"), lk) + "".join("%s %d\n" % kv for kv in sorted(cur.items())) + "".join(keep)); print("baseline written"); os.path.exists(pf) and os.remove(pf); sys.exit(0)
bad = [k for k in cur if k in old and cur[k] > old[k]] + [k for k in cur if k not in old]
for k in bad: print("GROWN/NEW", k, cur[k], old.get(k))
sys.exit(1 if bad else 0)
PY
}
statecheck() {      # DRIVE=31 course 0: ctrl vs linked, masked diff of cars / vehicles <= max(control-control noise, baseline "state <file> N" row)
  DRIVE=31 $T/delink/state_compare.sh $D/state $D/link/ours.exe $(cat $D/delta.txt) 0 90 > $D/state.log 2>&1; tail -3 $D/state.log | cut -c1-200
  local f rc=0 nm cc ref; for f in cars vehicles; do
    nm=$(sed -n "s/^$f:.*noise-masked \([0-9]*\)  ctrl1-lnk2.*/\1/p" $D/state/result_c0.txt); cc=$(sed -n "s/^$f: ctrl1-ctrl2 \([0-9]*\) .*/\1/p" $D/state/result_c0.txt)
    ref=$(sed -n "s/^state $f \([0-9]*\)$/\1/p" $R/output/zero_original_baseline.txt); ref=${ref:-0}
    [ -n "$nm" ] || { echo "state $f: no result"; rc=1; continue; }
    echo "state $f: masked diff $nm, control noise $cc, baseline $ref"; [ $nm -le $(( cc > ref ? cc : ref )) ] || { echo "state $f: above the control noise"; rc=1; }
  done; return $rc
}
bridgeshadow() {  # bridgeshadow '<courses>' names...: the bridged functions as shadow build (--shadow, only the named bridges enabled)
  local list=$1; shift; local en; en=$(IFS=,; echo "$*")
  courses bridge_shadow "$list" $CRASH EXTRA_OVL="--automatch --bridges --shadow" BRIDGE_ENABLED="$en" RELCHECK=off || return 1
  local f ok=0; for f in $D/bridge_shadow/c*/out_ovl_1/shadowlog.bin; do python3 $W/shadow_report.py $f $R/src/bridges_shadow/shadow_names.txt | tee -a $D/bridge_shadow/report.txt | grep -iE "diff" | grep -E "$(IFS='|'; echo "$*")" && ok=1; done
  [ $ok = 0 ]
}
export LIB_RW RW_DLL; export -f lscale loadnow standalone_link linkwait v143wait v7bg v7wait origcheck statecheck courses sweep shadow diffemu bridgeshadow failcheck nc scen_check; export T R W D CRASH EXTRA
if [ -n "$PARLINK" ]; then      # the link beside check_all (both need ~5 min); the link step later only waits for it (linkwait)
  echo "=== [$(date +%H:%M)] link started in the background beside check_all (load $L1 < 8; log $D/link_bg.log)"
  timeout -k 10 $((STEP_TIMEOUT * 120)) bash -c "standalone_link > $D/link_bg.log 2>&1; echo \$? > $D/link.rc; [ \$(cat $D/link.rc) = 0 ] || exit 0; echo \"=== [\$(date +%H:%M:%S)] v143 link for the RET scan started in the background\"; $T/gate/v143_ret.sh link $D/v143; echo \"=== [\$(date +%H:%M:%S)] v143 link ended, exit \$(cat $D/v143/link.rc)\"; [ $KIND = full ] && v7bg" & LPID=$!; export LPID      # W17 DET: the v143 link follows the harness link (CPU only; no third parallel job)
fi
i=0
for p in "${PLAN[@]}"; do i=$((i+1)); IFS='|' read -r l m c <<< "$p"
  echo "=== [$(date +%H:%M:%S)] step $i/${#PLAN[@]}: $l"      # GS1 W17: seconds (tools/logsteps.py reads both forms)
  timeout -k 10 $(lscale $(awk "BEGIN{print int(${STEP_TIMEOUT:-$(awk "BEGIN{print 3*$m+5}")}*60)}")) bash -c "$c" & CHILD=$!; wait $CHILD; rc=$?; CHILD=      # W13 C4: loadscale.sh (cap 3, was 2 here)
  [ $rc = 0 ] || { [ "$l" = check_all ] && { echo "check_all failing check (last 12 log lines; the failing check prints its own name and reason last):"; grep -v "^===" $D/gate.log | tail -12; }; echo "GATE FAILED at step $i ($l), exit $rc; logs in $D"; echo "  next: groupsearch only on the failing course (wine-run/percourse.sh / groupsearch.py)"; exit 1; }
  [ -z "$TCH" ] && [ "$(treesig)" != "$SIG0" ] && { TCH="after step $i ($l): start $SIG0, now $(treesig)"; echo "TREE CHANGED $TCH (a commit or a tracked edit outside output/ during the gate)"; git -C $R status --porcelain --untracked-files=no -- . ':!output' | head -5; }
done
[ -n "$TCH" ] && [ $KIND = full ] && { echo "GATE FAILED at step $i (tree changed $TCH): the steps passed on a mixed tree, publish.sh needs a full gate on one tree; rerun"; exit 1; }
[ -n "$TCH" ] && echo "WARNING: tree changed $TCH; this gate tested a mixed tree"
echo "GATE $KIND PASSED ($i steps)"
