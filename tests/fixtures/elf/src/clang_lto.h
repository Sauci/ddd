/* Shared by clang_lto_a.c and clang_lto_b.c. clang's link-time optimisation writes the enum and
   the array type below once, in the first unit that uses them, and the second unit refers to them
   there: DWARF names a file by an index into the table of the unit an entry lies in, and this
   header has another index in each. */
#ifndef CLANG_LTO_H
#define CLANG_LTO_H

#include <stdint.h>

typedef enum { LTO_OFF = 0, LTO_ON = 1, LTO_FAULT = 200 } Lto_Mode_t;

typedef struct {
    uint16_t raw[2];
    Lto_Mode_t mode;
    uint8_t ready : 1;
    uint8_t level : 5;
} Lto_Cell_t;

typedef struct {
    uint32_t value;
} Lto_Box_t;

uint32_t lto_other(uint32_t at);
uint32_t lto_apart(uint32_t at);

#endif
