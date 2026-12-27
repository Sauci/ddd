/* The application of module-described.elf, beside the module of module-localized.elf, whose
   variables objcopy makes local before the link: see module_app.c. This unit is built with -g as
   the module's are, so the debug information describes two globals of each name. Nothing reads its
   Module_Own: the linker discards it, and keeps the module's. */
#include <stdint.h>

float Module_Undescribed = 1;
uint32_t Module_Dropped = 1;
float Module_Own = 1;

float module_step(void);

float entry(void) {
    return module_step() + Module_Undescribed + Module_Dropped;
}
