// cluster-entries: app_main_loop
/* Installed cluster app_main_loop (tools/cluster_install.py from output/cluster_pilot_x2/app_main_loop.c); entries are patched at their original addresses by build_overlay.py --clusters. */
#include "mfl_tier2.h"
#include "mfl_fix.h"
extern __declspec(dllimport) void __stdcall Sleep(int milliseconds);
/*00843e7c*/ extern int g_quit_requested;
/*0076e7e8*/ extern int g_sleep_remainder;
/*0076e840*/ extern int g_app_main_76e840;
/*0076e844*/ extern int g_app_main_76e844;
/*0076e848*/ extern int g_app_main_76e848;
/*004a1b20*/ extern void main_loop_init(void);
/*004a9300*/ extern int pump_windows_messages(void);
/*004a41f0*/ extern int timer_ticks(void);
/*004a1d80*/ extern void frontend_init_menus(void);
/*004a20d0*/ extern void input_update(void);
/*004a20e0*/ extern void app_state_frontend_frame(void);
/*004a2240*/ extern void app_state_menu_render(void);
/*004a1a70*/ extern void debug_keys_and_profile(void);
/*004a2880*/ extern void app_frame_wait(void);

#if MFL_FIX_BACKGROUND_RUN
extern __declspec(dllimport) int __stdcall WaitMessage(void);
/*00771a1c*/ extern int g_pump_windows_771a1c;      /* window active (WM_ACTIVATE); 2 = inactive but running (clusters/cl_window_create_cb_4a9830.c) */
/*0076e7f4*/ extern int g_app_state;
#define APP_STATE_RACE_RUNNING 3      /* APP_STATE_RACE */
#endif

#define FRAME_TICKS 50000
#define TICKS_PER_MS 3000

#if MFL_FIX_FIXED_STEP
/*007ef7e8*/ extern unsigned int g_frame_ticks;
/*007d2128*/ extern void *RwEngineInstance;
/*007da6b8*/ extern int g_rp_7da6b8;      /* offset of the random plugin's globals in *RwEngineInstance (RpRandomPluginAttach) */
/*008c58c0*/ extern undefined4 g_course_arctic_8c58c0;      /* first word of the arctic snow record (course_arctic_cb3, course_arctic_cb3_object_init) */
#define RANDOM_WORDS 31      /* RpRandom's additive-feedback table (an_codfh_RandomOpen.c DEG_3) */
#define SNOW_WORDS 19        /* the snow record: init flag, RwMatrix, flags (words 0..0x12) */
/*00475730*/ extern int get_viewport_camera(int vp);
extern int g_mfl_arctic_cb3_calls;      /* tier1/course_arctic_cb3.c: course_arctic_cb3 calls of this render (mfl_arctic_snow_replay) */
extern int g_mfl_cup_scene_calls;      /* automatch_near/an_hk_586.c: cup scene spring grid updates of this render (mfl_cup_scene_replay) */
/*004d1e10*/ extern struct RwCamera * RwCameraSetViewWindow(struct RwCamera *p0, struct RwV2d *p1);

/* MFL_FIX_FIXED_STEP: the render draws from the simulation's random generator (course_arctic_cb3 snow, the cup scene's spring grid,
   menu_draw_event_select), so in the original every step is followed by one render's draws.  A frame without a step still renders: its
   draws and the snow state they decide are put back after it, and the simulation sees the same sequence as at one step per frame.
   A frame with 2+ steps renders once: the arctic snow and cup scene draws of the renders between its steps are replayed before each
   further step (mfl_arctic_snow_replay, tier1/course_arctic_cb3.c, and mfl_cup_scene_replay, an_hk_586.c, count the calls of this render).
   ponytail: menu_draw_event_select / menu_draw_event_icons (the game setup pages, no step runs there) are not replayed: their draws
   follow the frame rate, as the time spent in the menus does.
   The race camera's view window is set by the step only (camera_update -> camera_apply_rotation -> camera_update_view_window), and the race
   render leaves the 0.8 x 0.8 default window behind (camera_set_default_view_window after the HUD pass).  A frame without a step therefore
   started its render with the default window: the world was drawn with the wrong field of view, and its BeginUpdate synced the frustum planes
   that the next step's game logic tests (rwp_objects_cull_and_register_triggers: contact trigger spheres, shadows, dust) to that window.
   So it starts with the window the last render after a step started with, as at one step per frame. */
static void render_frame(void)
{
  static struct RwCamera *step_camera;      /* the viewport camera and its view window at the start of the last render after a step */
  static struct RwV2d step_window;
  struct { unsigned int *table, *fptr, *rptr, *end_ptr; } *rng = (void *)((char *)RwEngineInstance + g_rp_7da6b8), saved;
  unsigned int table[RANDOM_WORDS], snow[SNOW_WORDS];
  int i;
  struct RwCamera *camera = (struct RwCamera *)get_viewport_camera(0);

  g_mfl_arctic_cb3_calls = 0;
  g_mfl_cup_scene_calls = 0;
  if (g_frame_ticks != 0) {
    step_camera = camera;
    if (camera != 0) {
      step_window = RwCamera_viewWindow(camera);
    }
    app_state_menu_render();
    return;
  }
  if (camera != 0 && camera == step_camera &&
      (RwCamera_viewWindow(camera).x != step_window.x || RwCamera_viewWindow(camera).y != step_window.y)) {
    RwCameraSetViewWindow(camera, &step_window);
  }
  saved = *rng;
  for (i = 0; i < RANDOM_WORDS; i++) table[i] = rng->table[i];
  for (i = 0; i < SNOW_WORDS; i++) snow[i] = (&g_course_arctic_8c58c0)[i];
  app_state_menu_render();
  *rng = saved;
  for (i = 0; i < RANDOM_WORDS; i++) rng->table[i] = table[i];
  for (i = 0; i < SNOW_WORDS; i++) (&g_course_arctic_8c58c0)[i] = snow[i];
}
#endif

#if MFL_FIX_FPS_CAP
extern __declspec(dllimport) unsigned int __stdcall timeBeginPeriod(unsigned int period_ms);

/* MFL_FIX_FPS_CAP: wait until the next point of a fixed 60 Hz schedule (one FRAME_TICKS step after the last one) in 1 ms Sleeps, the
   last one ending less than half a ms early; a frame more than one budget late restarts the schedule (no burst of short frames after a
   stall).  Every Sleep advances the harness's virtual clock, so the loop also ends there. */
#if MFL_FIX_FIXED_STEP && MFL_FIX_PREFS
static const int k_fps_cap[3] = { 60, 30, 0 };      /* the key fps_cap (index of its word); 0 = no limit (vsync or the GPU sets the rate) */
#endif

static void frame_wait_schedule(void)
{
  static int timer_period_set;
  static int deadline;
  int budget = FRAME_TICKS;
  int late;

  if (timer_period_set == 0) {
    timeBeginPeriod(1);
    timer_period_set = 1;
  }
#if MFL_FIX_FIXED_STEP && MFL_FIX_PREFS      /* the simulation follows real time, so the frame rate is free */
  budget = mfl_pref(MFL_PREF_FPS_CAP);
  budget = budget >= 0 && budget < 3 ? k_fps_cap[budget] : 60;
  if (budget == 0) {
    return;
  }
  budget = FRAME_TICKS * 60 / budget;
#endif
  deadline = deadline + budget;
  late = timer_ticks() - deadline;
  if (late > budget || late < -budget) {      /* also the first call (and after fps_cap changed): deadline is anywhere relative to the timer */
    deadline = timer_ticks();
  }
  while (deadline - timer_ticks() >= TICKS_PER_MS / 2) {
    Sleep(1);
  }
}
#endif

/* Main loop: one frame per iteration, then sleep away what is left of the 50000-tick frame budget (whole ms; the sub-ms remainder is carried in g_sleep_remainder). */
int app_main_loop(void)
{
  int start;
  int frame_ticks;
  int sleep_ms;

  main_loop_init();
  while (g_quit_requested == 0 && pump_windows_messages() == 0) {
#if MFL_FIX_BACKGROUND_RUN      /* inactive in a window (the window procedure's 2): menus and loads run on; a running race waits as the original
                                   ponytail: the race is held by the original's frame-per-message wait, not by the pause menu (its sound still stutters) */
    if (g_pump_windows_771a1c == 2 && g_app_state == APP_STATE_RACE_RUNNING) {
      WaitMessage();
    }
#endif
    start = timer_ticks();
    frontend_init_menus();
    input_update();
    app_state_frontend_frame();
#if MFL_FIX_FIXED_STEP
    render_frame();
#else
    app_state_menu_render();
#endif
    debug_keys_and_profile();
    app_frame_wait();
    frame_ticks = timer_ticks() - start;
    if (frame_ticks < FRAME_TICKS) {
      sleep_ms = (FRAME_TICKS - frame_ticks) / TICKS_PER_MS;
      g_sleep_remainder = g_sleep_remainder + (FRAME_TICKS - frame_ticks) % TICKS_PER_MS;
      if (g_sleep_remainder >= TICKS_PER_MS) {
        sleep_ms = sleep_ms + 1;
        g_sleep_remainder = g_sleep_remainder - TICKS_PER_MS;
      }
#if !MFL_FIX_FPS_CAP
      Sleep(sleep_ms);      /* with MFL_FIX_FIXED_STEP alone this cap still holds the frame rate at <= 60 */
#endif
      g_app_main_76e840 = sleep_ms;      /* with MFL_FIX_FPS_CAP only the statistic; the wait is below */
    } else {
      g_app_main_76e840 = 0;
    }
#if MFL_FIX_FPS_CAP
    frame_wait_schedule();
#endif
    g_app_main_76e844 = g_sleep_remainder;
    g_app_main_76e848 = frame_ticks;
  }
  return 1;
}

