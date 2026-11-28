#include "mfl_tier2.h"
struct ScorePanelEntry; /* defined in clusters/cl_score_panel_entry_render.c */
/*00658df0*/ extern undefined g_score_panel_658df0;
extern void score_panel_entry_render_n(struct ScorePanelEntry *entry);
extern char g_score_panel_658fc0[];

#define ENTRY_SIZE (0x74)
#define ENTRY_ENABLED_OFFSET (0x6c)


/* Draws the score panel: walks the entry table from g_score_panel_658df0 up to
   g_score_panel_658fc0 (ENTRY_SIZE bytes per entry) and renders every entry whose
   enabled flag (ENTRY_ENABLED_OFFSET) is non-zero. Takes no parameters, returns nothing.
   (inferred) */

/* score_panel_render */

/* "entries that are enabled" */

void score_panel_render(void)

{
  undefined *entry;
  
  /* visit each entry in the table; stop once past the end of the array */
  entry = &g_score_panel_658df0;
  do {
    if (*(int *)(entry + ENTRY_ENABLED_OFFSET) != 0) {
      score_panel_entry_render_n((struct ScorePanelEntry *)entry);
    }
    entry = entry + ENTRY_SIZE;
  } while ((LONG_PTR)entry < ((LONG_PTR)&g_score_panel_658fc0));
  return;
}


