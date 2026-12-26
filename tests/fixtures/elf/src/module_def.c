/* What the module defines: see module_app.c. The linker discards Module_Dropped, which a function
   alone reads that nothing calls. */
#include <stdint.h>

uint32_t Module_Undescribed = 2;
float Module_Dropped = 2;
uint32_t Module_Own = 2;
