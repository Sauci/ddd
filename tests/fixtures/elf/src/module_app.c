/* A negative input of four units, two of which are a module: module_def.c and module_use.c are
   linked into one object, in which objcopy then makes the variables local, as a library is
   delivered that keeps its names to itself. This unit and module_cal.c, which is built without
   -g, are the application, and each has a variable of a name the module has as well: which of the
   two an extern of that name means is decided before the image is linked. */
#include <stdint.h>

extern float Module_Undescribed;
uint32_t Module_Dropped = 1;

float module_step(void);

float entry(void) {
    return module_step() + Module_Undescribed + Module_Dropped;
}
