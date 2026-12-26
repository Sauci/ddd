/* What the module declares: see module_app.c. The two whose names the application has as well are
   declared as the module defines them, and Module_Own, whose name nothing else has, is not. */
#include <stdint.h>

extern uint32_t Module_Undescribed;
extern float Module_Dropped;
extern float Module_Own;

float module_step(void);
float module_unused(void);

float module_step(void) {
    return Module_Undescribed + Module_Own;
}

float module_unused(void) {
    return Module_Dropped;
}
