#include "mfl_tier2.h"
typedef struct StopclockPanel StopclockPanel; /* defined in clusters/cl_stopclock_render_timed_parts.c */
/*00659a7c*/ extern undefined4 g_load_659a7c;
extern void stopclock_render_timed_parts_n(StopclockPanel *panel);

/* stopclock_render_timed_parts_forward */

/* "calls stopclock_render_timed_parts" */

/* Forwarder for the stopclock render routine: calls stopclock_render_timed_parts with
 * &g_load_659a7c in eax. Takes no parameters and returns nothing. (inferred: the global is
 * the stopclock render's state/argument block) */
void stopclock_render_timed_parts_forward(void)

{
  stopclock_render_timed_parts_n((StopclockPanel *)(&g_load_659a7c));
  return;
}


