/* The other unit of clang_merged_a.c: see there. */
#include <stdint.h>

static const int8_t Merged_Map[4] = {1, 2, 3, 4};

int32_t merged_other(uint32_t at) {
    return Merged_Map[at];
}
