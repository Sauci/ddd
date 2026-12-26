/* The second unit of disagree_a.c: see there. */
#include <stdint.h>

uint32_t Disagree_Cal;
uint32_t Disagree_Shared[4];
uint32_t Disagree_Agreed;
uint32_t Disagree_Weak = 0x12345678;

/* Appended: the other half of disagree_a.c's pairs of one size. */
typedef struct {
    uint16_t age;
    uint16_t raw;
} Disagree_Order_t;
typedef enum { DISAGREE_OFF = 0, DISAGREE_ON = 2 } Disagree_Mode_t;
typedef unsigned char Disagree_Row_t[3];

float Disagree_Kind;
Disagree_Order_t Disagree_Order;
Disagree_Mode_t Disagree_Mode;
uint32_t Disagree_Number;
uint32_t Disagree_Access;
Disagree_Row_t Disagree_Spelt[2];
