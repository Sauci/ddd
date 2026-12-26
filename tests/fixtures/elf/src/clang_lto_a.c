/* One of two units clang optimises at link time (-flto, whole and thin); clang_lto_b.c is the
   other. A static of one name in both, a weak definition the other unit's replaces - of one type
   in both, and of two - and two structures the optimisation takes apart: of Lto_Shared it keeps
   the member that is read, which leaves the variable no address, and Lto_Box becomes a variable
   of its one member, whose symbol is Lto_Box.0. shared.h comes first here alone, for the index
   clang_lto.h speaks of. */
#include "shared.h"

#include "clang_lto.h"

Shared_t Lto_Shared = {1, 2};
Lto_Box_t Lto_Box = {0x51525354};
Lto_Cell_t Lto_First = {{0x0102, 0x0304}, LTO_ON, 1, 5};
static volatile uint32_t Lto_Count = 0x11121314;
__attribute__((weak)) uint32_t Lto_Replaced = 1;
__attribute__((weak)) uint32_t Lto_Disputed = 2;

uint32_t entry(uint32_t at) {
    Lto_Count += at;
    Lto_Shared.x ^= (uint8_t)Lto_Count;
    Lto_Box.value += Lto_Shared.x;
    Lto_First.raw[at] += (uint16_t)Lto_Box.value;
    Lto_Replaced ^= Lto_First.raw[at];
    Lto_Disputed += Lto_Replaced;
    return Lto_Disputed + lto_other(at) + lto_apart(at);
}
