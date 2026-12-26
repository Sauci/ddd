/* The other of the two units clang_lto_a.c describes. Thin link-time optimisation takes
   lto_other() into that unit, and makes the statics it reads visible there under names of their
   own; lto_apart() stays where it is, and so does the name of its static. */
#include "clang_lto.h"

volatile Lto_Mode_t Lto_Mode = LTO_FAULT;
volatile uint16_t Lto_Pair[2] = {0x0506, 0x0708};
Lto_Cell_t Lto_Second = {{0x090A, 0x0B0C}, LTO_FAULT, 0, 9};
static volatile uint32_t Lto_Count = 0x21222324;
static volatile uint16_t Lto_Only = 0x3132;
static volatile uint16_t Lto_Apart = 0x4142;
uint32_t Lto_Replaced = 0x61626364;
float Lto_Disputed = 1.5f;

uint32_t lto_other(uint32_t at) {
    Lto_Count ^= at;
    Lto_Second.raw[at] += (uint16_t)Lto_Count;
    Lto_Pair[at] = Lto_Second.raw[at];
    Lto_Mode = Lto_Pair[0] > 9 ? LTO_ON : LTO_OFF;
    return Lto_Second.raw[at] + Lto_Only;
}

__attribute__((noinline)) uint32_t lto_apart(uint32_t at) {
    Lto_Apart += (uint16_t)at;
    return Lto_Apart;
}
