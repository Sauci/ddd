/* The other of the two units of externs.h: see externs_def.c. */
#include "externs.h"

float read_b(void) {
    return Extern_Gain + Extern_Row[1] + Extern_Table[1] + Extern_Grid[1][1] + Extern_Order.age +
           Extern_Mode + Extern_Open[1] + Extern_Spelt + Extern_View + Extern_Poll;
}
