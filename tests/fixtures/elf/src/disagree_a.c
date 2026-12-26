/* A negative input of two units that state one name at one address in two ways, linked with
   -fcommon so that the tentative definitions merge. This unit is the first: the common symbol
   Disagree_Cal is two bytes here and four in disagree_b.c, Disagree_Shared holds two elements
   here and four there, Disagree_Weak is a weak definition of two bytes that the other unit's
   strong one of four bytes replaces, and Disagree_Agreed is the same in both. */
#include <stdint.h>

uint16_t Disagree_Cal;
uint32_t Disagree_Shared[2];
uint32_t Disagree_Agreed;
__attribute__((weak)) uint16_t Disagree_Weak;

uint32_t entry(void) {
    return Disagree_Cal + Disagree_Shared[1] + Disagree_Agreed + Disagree_Weak;
}

/* Appended: what two units of one size can disagree on, and what they cannot. Disagree_Kind is an
   unsigned integer here and a floating point number in disagree_b.c, Disagree_Order holds its two
   members the other way round there, Disagree_Mode counts one enumerator from another value,
   Disagree_Number is an enum here and a plain integer there, and Disagree_Access is volatile here
   alone. Disagree_Spelt is one type, spelt in two ways. */
typedef struct {
    uint16_t raw;
    uint16_t age;
} Disagree_Order_t;
typedef enum { DISAGREE_OFF = 0, DISAGREE_ON = 1 } Disagree_Mode_t;

uint32_t Disagree_Kind;
Disagree_Order_t Disagree_Order;
Disagree_Mode_t Disagree_Mode;
Disagree_Mode_t Disagree_Number;
volatile uint32_t Disagree_Access;
uint8_t Disagree_Spelt[2][3];
