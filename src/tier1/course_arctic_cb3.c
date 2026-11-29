#include "mfl_tier2.h"
#include "mfl_fix.h"
/*0042b230*/ extern int course_sky_clumps_update();
/*0042b2a0*/ extern int course_sky_clumps_render();
/*004524e0*/ extern undefined __cdecl course_arctic_cb3_object_init(void *p0);
/*004525b0*/ extern int course_arctic_snow_quad_draw();
/*004757a0*/ extern int get_viewport_camera_matrix();
/*00481fd0*/ extern float random_range();
/*005dda24*/ extern float k_f_0_75;
/*005ddb20*/ extern float k_f_0_9;
/*007d2128*/ extern struct RwGlobalsRelease *RwEngineInstance;
/*008c58c0*/ extern undefined4 g_course_arctic_8c58c0;
#if MFL_FIX_FIXED_STEP
int g_mfl_arctic_cb3_calls;      /* calls in the current render (render_frame, cl_app_main_loop.c, clears it first): one per race viewport */
#endif
/* Per-frame update and render for the arctic course: sky clumps plus a falling-snow effect. */
/* course_arctic_cb3
 * Per-frame update and render for the arctic course: sky clumps plus a falling-snow effect.
 * Takes no parameters, returns nothing.
 * The snow state is g_course_arctic_8c58c0: 0 = no snow active, otherwise the snow object
 * (its address is passed to course_arctic_cb3_object_init and course_arctic_snow_quad_draw).
 * Random rolls are in [0, 1) (inferred from FLOAT_ONE_BITS): snow starts when roll > 0.75 (about 25% per frame)
 * and stops when roll > 0.9 (about 10% per frame) (inferred).
 */
void course_arctic_cb3(void)
{
#if MFL_FIX_FIXED_STEP
  g_mfl_arctic_cb3_calls++;
#endif
  course_sky_clumps_update(get_viewport_camera_matrix(0));
  course_sky_clumps_render();
  RwRenderStateSet(rwRENDERSTATESRCBLEND,(void *)rwBLENDSRCALPHA);
  RwRenderStateSet(rwRENDERSTATEDESTBLEND,(void *)rwBLENDONE);
  if (g_course_arctic_8c58c0 != 0) {
    course_arctic_snow_quad_draw(&g_course_arctic_8c58c0,get_viewport_camera_matrix(0));
    if (random_range(0,FLOAT_ONE_BITS) > k_f_0_9) {
      g_course_arctic_8c58c0 = 0;
    }
  }
  else {
    if (random_range(0,FLOAT_ONE_BITS) > k_f_0_75) {
      course_arctic_cb3_object_init(&g_course_arctic_8c58c0);
    }
  }
  RwRenderStateSet(rwRENDERSTATESRCBLEND,(void *)rwBLENDSRCALPHA);
  RwRenderStateSet(rwRENDERSTATEDESTBLEND,(void *)rwBLENDINVSRCALPHA);
  return;
}

#if MFL_FIX_FIXED_STEP
/* MFL_FIX_FIXED_STEP: the snow above draws from the simulation's random generator in the render (the start / stop rolls,
   course_arctic_cb3_object_init's angle and flags, course_arctic_snow_quad_draw's alpha), so at one step per frame every step is
   followed by these draws (FPS16 W17: at 30 fps the AI's turbo_used rolls, player_stat_add_turbo_used, came out different).
   mfl_race_steps_run (an_hk_789.c) calls this before each further step of a frame: the draws and snow-state changes of the last
   render's calls, without drawing (the quad, its frustum test and g_course_arctic_8c590c, the cb10 glow alpha, are render only).
   ponytail: the count is the last render's, so the first race frame after another screen replays 0 calls; the cup scene's draws
   (phase 7) are not replayed (render_frame, cl_app_main_loop.c). */
void mfl_arctic_snow_replay(void)
{
  int i;

  for (i = 0; i < g_mfl_arctic_cb3_calls; i++) {
    if (g_course_arctic_8c58c0 != 0) {
      random_range(0,0x437f0000);      /* course_arctic_snow_quad_draw: alpha in [0, 255) */
      if (random_range(0,FLOAT_ONE_BITS) > k_f_0_9) {
        g_course_arctic_8c58c0 = 0;
      }
    }
    else if (random_range(0,FLOAT_ONE_BITS) > k_f_0_75) {
      course_arctic_cb3_object_init(&g_course_arctic_8c58c0);
    }
  }
}
#endif
