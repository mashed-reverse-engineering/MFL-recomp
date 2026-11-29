#!/bin/bash
# fpsgrid.sh <t1|t2|t3|t3c|t3c2|t3i|t3k|t2k>: plan_fps_2026-11-28_v2.md section 3 (lane FPS2-H W17).  State hash runs of a MFL_FIX_FIXED_STEP harness link on
# other frame grids (d3d9.c vgrid), compared with the 1/60 s control by g_tick_number (statecmp --tick); fpsjudge.py prints PASS / FAIL per test.
#   t1   control pair, 1/60 s grid (vsnap=3 16667 us)          t2  1/30 s (2 steps per frame)       t3  1/120 s (0 / 1 step per frame)
#   t3c  16668/1000000 s (clock control, FPS4 W17: every clock value and frame delta differs (50004 vs 50001 timer ticks per frame) but the step
#        carry grows 4 ticks a frame, a slip needs 6250 frames in one phase (FR caps at 2500): exactly 1 step per frame; fpsjudge REFUSES it otherwise.
#        The old 1001/60000 (59.94 Hz) slipped ~500 frames into a phase)      t3c2  100/5940 s (59.4 Hz: a 2-step frame every ~100 frames)
#   t3k  t3 on course 11 (arctic snow draws the sim RNG in render; fs1 render bracket)    t3c also runs fg_t1a (accel-only 1/60 s = clock control)
#   t2k  t2 on course 11 (2 steps per frame: measures FPS14 blocker 4, the render RpRandom draws following the frame rate)
#   t3i  1/60 and 1/120 s again with the tap script (a brake tap held for ONE frame, at 1/120 s the frame without a step; a fire press)
# Every run: course 0, AI opponents, player 0 on the keyboard keyed by tick (d3d9.c tkey: accelerate + a left / right pattern from race start;
# the same input per step at every grid), DRIVE=2048 (no harness input, fly-over to its end), ALOCK=1 SNDPIN=1 STEP_US=0 VSNAP=3 NOLIMIT=0 FRAMED=1.
# Env: SA_EXE / SA_DELTA (REQUIRED: the FIXED_STEP harness link), SH_WORK (default <repo>/output/statehash), FR (race frames at 1/60 s,
# default 2500; scaled by the grid; the round usually ends first).  Wine: one game process per run via one.sh -> tools/d3dtrace/run.sh.
T=$(dirname "$(readlink -f "$0")"); R=$(readlink -f "$T/../.."); W=${SH_WORK:-$R/output/statehash}
: ${SA_EXE:?SA_EXE=<FIXED_STEP harness link>/ours.exe} ${SA_DELTA:?SA_DELTA}
FR=${FR:-2500}; mkdir -p "$W/runs"
export RUN_TIMEOUT=${RUN_TIMEOUT:-600} DRIVE=${DRIVE:-2048} ALOCK=1 SNDPIN=1 STEP_US=0 VSNAP=3 NOLIMIT=0 FRAMED=1 SH_WORK=$W
DR=$W/fps_drive.txt; TP=$W/fps_tap.txt
# tkey ticks are absolute g_tick_number (reset at race start; phase 6 begins at tick 112 on course 0).  A key change at tick c reaches step c + 1
# at every grid only if the 1/30 s run presents tick c: it presents odd ticks up to 113 (the phase-6 start), then 114 (fixed_step_count's 1-step
# frame at the phase change) and even ticks after it (FPS8 W17: TK0 + 40 = 153 was odd, so T2's left steer began one step late, cars from tick 154).
# So: TK0 = 113 (odd), every later change point even (TK0 + odd offsets, periods and hold lengths even)
K=${TK0:-113}
printf 'tkey=%d:100000:1f\ntkey=%d:100000:cb:0:90:20\ntkey=%d:100000:cd:0:90:20\n' $K $((K + 41)) $((K + 85)) > $DR       # accelerate; left 20 of 90 ticks; right 20 of 90
{ cat $DR; printf 'tkey=%d:%d:2d:1\ntkey=%d:%d:1e\ntkey=%d:%d:1e:1\n' $((K + 150)) $((K + 151)) $((K + 230)) $((K + 236)) $((K + 300)) $((K + 301)); } > $TP   # + brake tap (first frame of one tick), fire 6 ticks, fire tap
DA=$W/fps_accel.txt; printf 'tkey=%d:100000:1f\n' $K > $DA       # t3c / t3c2: accelerate only (a slip frame at a steering change point would be the script, not the step)
one() { TKEYS=$1 VGRID=$2 "$T/one.sh" $3 ${5:-0} $4 || exit 1; }      # 5th arg: course (default 0)
ctl() { [ -f "$W/runs/fg_t1a/statehash.bin" ] || one $DA "" fg_t1a $FR; }      # accel-only 1/60 s control = also the clock control (t3c)
case $1 in
  t1)   one $DR "" fg_t1 $FR; one $DR "" fg_t1b $FR ;;
  t2)   one $DR 1/30 fg_t2 $((FR / 2)) ;;
  t3)   one $DR 1/120 fg_t3 $((FR * 2)) ;;
  t3c)  ctl; one $DA 16668/1000000 fg_t3c $FR ;;
  t3c2) ctl; one $DA 100/5940 fg_t3c2 $FR ;;
  t3k)  one $DR "" fg_t1k $FR 11; one $DR 1/120 fg_t3k $((FR * 2)) 11 ;;      # course 11 (arctic: render draws RpRandom, fs1 item 4)
  t2k)  one $DR "" fg_t1k $FR 11; one $DR 1/30 fg_t2k $((FR / 2)) 11 ;;      # course 11 at 1/30 s (FPS14 blocker 4)
  t3i)  one $TP "" fg_t1i $FR; one $TP 1/120 fg_t3i $((FR * 2)) ;;
  *) echo "usage: fpsgrid.sh t1|t2|t3|t3c|t3c2|t3i|t3k|t2k"; exit 2 ;;
esac
python3 "$T/fpsjudge.py" "$W/runs" $1
