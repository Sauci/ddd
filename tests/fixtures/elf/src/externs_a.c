/* One of the two units of externs.h: see externs_def.c. Three more declarations are its own, each
   of another type than the variable of its name there, and the image names none of them as one of
   that variable: Extern_Bound is what C calls the symbol Extern_Raw here; Extern_Unread is not
   read, and gcc leaves it out; and Extern_Inner is declared inside the function, and described
   there. */
#include "externs.h"

extern float Extern_Bound __asm__("Extern_Raw");
extern float Extern_Unread;

float read_a(void) {
    extern float Extern_Inner;
    return Extern_Gain + Extern_Row[1] + Extern_Table[1] + Extern_Grid[1][1] + Extern_Order.age +
           Extern_Mode + Extern_Open[1] + Extern_Spelt + Extern_View + Extern_Poll + Extern_Bound +
           Extern_Inner;
}
