/* A unit clang builds with -Oz for a Cortex-M4, linked with --gc-sections. clang puts the
   variables one function uses together into a block, and DWARF states each as the address of the
   block and an offset in it. A block holds at most 127 bytes and takes the smaller variables
   first, so the first one holds what entry() uses, and the second what merged_unused() does,
   which nothing calls: the linker discards that block, and leaves its address at 0. */
#include <stdint.h>

typedef struct {
    uint16_t raw;
    uint16_t age;
} Merged_Cell_t;

uint32_t Merged_Speed = 0x01020304;
uint32_t Merged_Torque = 0x05060708;
static volatile uint32_t Merged_Current = 0x090A0B0C;
Merged_Cell_t Merged_Cell = {0x0D0E, 0x0F10};
uint32_t Merged_Curve[13] = {1, 2, 3};
uint32_t Merged_Trace[13] = {4, 5, 6};
uint32_t Merged_Lost[14] = {7, 8, 9};
static volatile uint32_t Merged_Gone[14] = {10, 11, 12};

/* The same bytes as clang_merged_b.c's, and another type: the linker keeps them once. */
static const uint8_t Merged_Map[4] = {1, 2, 3, 4};

int32_t merged_other(uint32_t at);

uint32_t entry(uint32_t at) {
    Merged_Speed += at;
    Merged_Torque ^= Merged_Speed;
    Merged_Current += Merged_Torque;
    Merged_Cell.raw += (uint16_t)at;
    Merged_Cell.age ^= Merged_Cell.raw;
    Merged_Curve[at] += Merged_Current;
    Merged_Trace[at] ^= Merged_Curve[at];
    return Merged_Trace[at] + Merged_Map[at] + (uint32_t)merged_other(at);
}

void merged_unused(uint32_t at) {
    Merged_Lost[at] += at;
    Merged_Gone[at] ^= Merged_Lost[at];
}
