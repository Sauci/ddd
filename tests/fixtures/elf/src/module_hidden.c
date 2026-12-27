/* The application of module-hidden.elf, beside the module of module-localized.elf, whose variables
   objcopy makes local before the link: see module_app.c. This one hides its own, as
   -fvisibility=hidden does, and the image is linked by lld, which makes a hidden variable local:
   no symbol is the global of a name that both have. module_cal.c, which is built without -g,
   defines the application's Module_Undescribed, and the module has no Module_Alone. */
#include <stdint.h>

#pragma GCC visibility push(hidden)
extern float Module_Undescribed;
uint32_t Module_Dropped = 1;
uint32_t Module_Alone = 1;
#pragma GCC visibility pop

float module_step(void);

float entry(void) {
    return module_step() + Module_Undescribed + Module_Dropped + Module_Alone;
}
