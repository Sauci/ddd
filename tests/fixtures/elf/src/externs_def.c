/* A negative input of three units: this one defines what the other two declare, externs_a.c and
   externs_b.c, some of it with another type. What they declare is in externs.h, which this unit
   does not include, so that no compiler sees the two together, and a linker compares no types. */
#include <stdint.h>

typedef struct {
    uint16_t raw;
    uint16_t age;
} Extern_Order_t;
enum Extern_Mode_e { EXTERN_OFF, EXTERN_ON };

uint32_t Extern_Gain = 1;
uint16_t Extern_Row[8];
uint16_t Extern_Table[8];
int16_t Extern_Grid[2][4];
Extern_Order_t Extern_Order;
enum Extern_Mode_e Extern_Mode;
uint16_t Extern_Open[8];
uint16_t Extern_Spelt;
uint32_t Extern_View;
volatile uint32_t Extern_Poll;

/* Declared by externs_a.c alone: see there. */
uint32_t Extern_Raw;
uint32_t Extern_Bound;
uint32_t Extern_Inner;
uint32_t Extern_Unread;

float read_a(void);
float read_b(void);

float entry(void) {
    return read_a() + read_b();
}
