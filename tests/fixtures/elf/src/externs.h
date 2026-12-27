/* The header two units of externs-disagree.elf are compiled with: it declares the variables
   externs_def.c defines, and is out of date for some of them. */
#include <stdint.h>

typedef struct {
    uint16_t raw;
    int16_t age;
} Extern_Order_t;

/* Of another type than the definition: a floating point number over an integer, a shorter array,
   other elements in an array whose length is left out, another second dimension in one, and a
   structure one of whose members is signed here and unsigned there. */
extern float Extern_Gain;
extern uint16_t Extern_Row[4];
extern float Extern_Table[];
extern int16_t Extern_Grid[][3];
extern Extern_Order_t Extern_Order;

/* Of the type of the definition, or of one C takes for it: an integer over an enum, a length left
   out, another name of the type, a view that only reads, and volatile left out. */
extern uint32_t Extern_Mode;
extern uint16_t Extern_Open[];
extern unsigned short Extern_Spelt;
extern const uint32_t Extern_View;
extern uint32_t Extern_Poll;
