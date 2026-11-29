#include "mfl_tier2.h"
#include "mfl_fix.h"
/*00403030*/ extern int app_boot_init();
/*00403320*/ extern int app_shutdown_resources();
/*00405e40*/ extern int stub_return_zero();
/*00485240*/ extern RwBool RwTexDictionaryDestroy_004d5ac0(struct RwTexDictionary *p0);
/*004a1590*/ extern int app_initialise_rw_and_camera();
/*004a15b0*/ extern int app_main_loop();
/*004a1890*/ extern int game_options_reset();
/*004a2940*/ extern int app_shutdown_sequence_a(undefined4 p0, undefined4 p1);
/*004a2950*/ extern int rw_engine_shutdown();
/*004a2960*/ extern int cursor_show_if_windowed();
/*004a2d40*/ extern int app_parse_command_line();
/*004a5530*/ extern undefined __cdecl log_print(char *p0);
/*004a9360*/ extern int window_show();
/*004a9810*/ extern int window_destroy();
/*004a9c90*/ extern int window_create(undefined4 p0, undefined4 p1, undefined4 p2, undefined4 p3);
/*0076e7e4*/ extern char *g_app_76e7e4;
extern void mfl_resources_attach(void);
#if MFL_FIX_CRASHLOG && _MSC_VER >= 1900
extern void mfl_game_files_check(void);      /* recomp/mfl_resources.c */
extern volatile long mfl_crashlog_quiet_exit;      /* recomp/mfl_crashlog.c: 1 = no crash report for the coming exit */
#endif
/* app_initialise_on_bootup */

/* "'Calling AppInitialiseOnBootup' ... boot sequence" */

/* (inferred) WinMain-style arguments (hInstance, hPrevInstance, command line, nCmdShow); runs the boot sequence step by step, aborts with 0xffffffff when a step fails, otherwise runs the main loop and the shutdown sequence */
undefined4 __stdcall app_initialise_on_bootup(undefined4 hinstance, undefined4 prev_instance, undefined4 cmd_line, undefined4 show_cmd)

{
  int step_ok;
  undefined4 exit_code;
  
  window_create(hinstance,prev_instance,cmd_line,show_cmd);
#ifndef MFL_DIFFEMU      /* diffemu-define: MFL_DIFFEMU (the verification object leaves this call out; it is not in MFL.exe) */
  mfl_resources_attach();      /* not in the original: g_app_7e7700 = the user's MFL.exe (resources), recomp/mfl_resources.c */
#if MFL_FIX_CRASHLOG && _MSC_VER >= 1900
  mfl_game_files_check();      /* a missing game file or folder: one message box naming them, exit */
#endif
#endif
  app_parse_command_line();
#if MFL_FIX_LANG
  mfl_lang_apply();      /* no -vs / -cs / -l given: no setup dialogs, system language (recomp/mfl_resources.c) */
#endif
  step_ok = app_shutdown_sequence_a(0,0);
  if (step_ok != 0) {
    step_ok = game_options_reset();
    if (step_ok != 0) {
      step_ok = app_initialise_rw_and_camera();
      if (step_ok != 0) {
        stub_return_zero();
        window_show(show_cmd);
        log_print("Calling AppInitialiseOnBootup\n");
        step_ok = app_boot_init();
        if (step_ok != 0) {
          app_main_loop();
        }
        log_print("Calling AppDestroy\n");
        app_shutdown_resources();
        if (g_app_76e7e4 != 0) {
          RwTexDictionaryDestroy_004d5ac0((struct RwTexDictionary *)g_app_76e7e4);
          g_app_76e7e4 = (char *)(RwTexDictionary *)0x0;
        }
        log_print("Calling SoftwareTidyUpBeforeExiting\n");
        rw_engine_shutdown();
        log_print("Calling HardwareExitApplication\n");
        cursor_show_if_windowed();
        exit_code = window_destroy();
#if MFL_FIX_CRASHLOG && _MSC_VER >= 1900
        mfl_crashlog_quiet_exit = step_ok != 0;      /* main loop ran and shutdown done: the CRT's exit(exit_code) is a normal quit (code = last
                                                        message wParam); app_boot_init failed (0) stays reported */
#endif
        return exit_code;
      }
    }
  }
  return 0xffffffff;
}


