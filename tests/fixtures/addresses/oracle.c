/* oracle.c - written by docker/build_address_fixtures.py out of symbols.json; do not edit.
 *
 * The offset of every symbol the a2l of tests/fixtures/addresses/project/ carries an
 * ECU_ADDRESS for, from the variable it belongs to, as this unit's compiler lays the variable
 * out: one constant per symbol, in the order symbols.json lists them. The build reads them back
 * out of each image and adds the variable's address, which nm gives.
 *
 * Then one constant per bitfield of the project, in the order symbols.json lists them, each in
 * a section of its own: the variable it belongs to, with that one field set to all ones. The
 * build reads each section back out of each image, and the bits set in it are the field's.
 */
#include <stddef.h>
#include <stdint.h>

#include "ddd_globals.h"

__attribute__((used, section(".address_oracle"))) const uint32_t address_oracle[] = {
    offsetof(struct { __typeof__(Cells) r; }, r[0].raw),
    offsetof(struct { __typeof__(Cells) r; }, r[0].v),
    offsetof(struct { __typeof__(Cells) r; }, r[1].raw),
    offsetof(struct { __typeof__(Cells) r; }, r[1].v),
    offsetof(struct { __typeof__(Cells) r; }, r[2].raw),
    offsetof(struct { __typeof__(Cells) r; }, r[2].v),
    offsetof(struct { __typeof__(Enabled) r; }, r),
    offsetof(struct { __typeof__(Energy) r; }, r),
    offsetof(struct { __typeof__(Gain) r; }, r),
    offsetof(struct { __typeof__(Gear) r; }, r),
    offsetof(struct { __typeof__(Grid) r; }, r[0][0].raw),
    offsetof(struct { __typeof__(Grid) r; }, r[0][0].v),
    offsetof(struct { __typeof__(Grid) r; }, r[0][1].raw),
    offsetof(struct { __typeof__(Grid) r; }, r[0][1].v),
    offsetof(struct { __typeof__(Grid) r; }, r[0][2].raw),
    offsetof(struct { __typeof__(Grid) r; }, r[0][2].v),
    offsetof(struct { __typeof__(Grid) r; }, r[1][0].raw),
    offsetof(struct { __typeof__(Grid) r; }, r[1][0].v),
    offsetof(struct { __typeof__(Grid) r; }, r[1][1].raw),
    offsetof(struct { __typeof__(Grid) r; }, r[1][1].v),
    offsetof(struct { __typeof__(Grid) r; }, r[1][2].raw),
    offsetof(struct { __typeof__(Grid) r; }, r[1][2].v),
    offsetof(struct { __typeof__(Inlet) r; }, r.cells[0].raw),
    offsetof(struct { __typeof__(Inlet) r; }, r.cells[0].v),
    offsetof(struct { __typeof__(Inlet) r; }, r.cells[1].raw),
    offsetof(struct { __typeof__(Inlet) r; }, r.cells[1].v),
    offsetof(struct { __typeof__(Inlet) r; }, r.history),
    offsetof(struct { __typeof__(Inlet) r; }, r.latest.timestamp),
    offsetof(struct { __typeof__(Inlet) r; }, r.latest.value),
    offsetof(struct { __typeof__(Inlet) r; }, r.state),
    offsetof(struct { __typeof__(Limit) r; }, r),
    offsetof(struct { __typeof__(Mixed) r; }, r.after),
    offsetof(struct { __typeof__(Mixed) r; }, r.last),
    offsetof(struct { __typeof__(Mixed) r; }, r.next),
    offsetof(struct { __typeof__(Ratio) r; }, r),
    offsetof(struct { __typeof__(Samples) r; }, r),
    offsetof(struct { __typeof__(Speed) r; }, r),
    offsetof(struct { __typeof__(Status) r; }, r.level),
    offsetof(struct { __typeof__(Status) r; }, r.tail),
    offsetof(struct { __typeof__(Status) r; }, r.word),
    offsetof(struct { __typeof__(Table) r; }, r),
    offsetof(struct { __typeof__(Ticks) r; }, r),
    offsetof(struct { __typeof__(Torque) r; }, r),
    offsetof(struct { __typeof__(Tuning) r; }, r.gain),
    offsetof(struct { __typeof__(Tuning) r; }, r.shift),
    offsetof(struct { __typeof__(Tuning) r; }, r.timeout),
};

/* One constant per bitfield: its variable with that field set to all ones, in a section of its
 * own, numbered as symbols.json lists the bitfields. */
__attribute__((used, section(".mask_oracle.0"))) const __typeof__(Cells) mask_oracle_0 = {[0].bias = -1};
__attribute__((used, section(".mask_oracle.1"))) const __typeof__(Cells) mask_oracle_1 = {[0].valid = 0x1u};
__attribute__((used, section(".mask_oracle.2"))) const __typeof__(Cells) mask_oracle_2 = {[1].bias = -1};
__attribute__((used, section(".mask_oracle.3"))) const __typeof__(Cells) mask_oracle_3 = {[1].valid = 0x1u};
__attribute__((used, section(".mask_oracle.4"))) const __typeof__(Cells) mask_oracle_4 = {[2].bias = -1};
__attribute__((used, section(".mask_oracle.5"))) const __typeof__(Cells) mask_oracle_5 = {[2].valid = 0x1u};
__attribute__((used, section(".mask_oracle.6"))) const __typeof__(Grid) mask_oracle_6 = {[0][0].bias = -1};
__attribute__((used, section(".mask_oracle.7"))) const __typeof__(Grid) mask_oracle_7 = {[0][0].valid = 0x1u};
__attribute__((used, section(".mask_oracle.8"))) const __typeof__(Grid) mask_oracle_8 = {[0][1].bias = -1};
__attribute__((used, section(".mask_oracle.9"))) const __typeof__(Grid) mask_oracle_9 = {[0][1].valid = 0x1u};
__attribute__((used, section(".mask_oracle.10"))) const __typeof__(Grid) mask_oracle_10 = {[0][2].bias = -1};
__attribute__((used, section(".mask_oracle.11"))) const __typeof__(Grid) mask_oracle_11 = {[0][2].valid = 0x1u};
__attribute__((used, section(".mask_oracle.12"))) const __typeof__(Grid) mask_oracle_12 = {[1][0].bias = -1};
__attribute__((used, section(".mask_oracle.13"))) const __typeof__(Grid) mask_oracle_13 = {[1][0].valid = 0x1u};
__attribute__((used, section(".mask_oracle.14"))) const __typeof__(Grid) mask_oracle_14 = {[1][1].bias = -1};
__attribute__((used, section(".mask_oracle.15"))) const __typeof__(Grid) mask_oracle_15 = {[1][1].valid = 0x1u};
__attribute__((used, section(".mask_oracle.16"))) const __typeof__(Grid) mask_oracle_16 = {[1][2].bias = -1};
__attribute__((used, section(".mask_oracle.17"))) const __typeof__(Grid) mask_oracle_17 = {[1][2].valid = 0x1u};
__attribute__((used, section(".mask_oracle.18"))) const __typeof__(Inlet) mask_oracle_18 = {.cells[0].bias = -1};
__attribute__((used, section(".mask_oracle.19"))) const __typeof__(Inlet) mask_oracle_19 = {.cells[0].valid = 0x1u};
__attribute__((used, section(".mask_oracle.20"))) const __typeof__(Inlet) mask_oracle_20 = {.cells[1].bias = -1};
__attribute__((used, section(".mask_oracle.21"))) const __typeof__(Inlet) mask_oracle_21 = {.cells[1].valid = 0x1u};
__attribute__((used, section(".mask_oracle.22"))) const __typeof__(Mixed) mask_oracle_22 = {.big = 0xFFFFFFFFFFu};
__attribute__((used, section(".mask_oracle.23"))) const __typeof__(Mixed) mask_oracle_23 = {.flags = 0x7u};
__attribute__((used, section(".mask_oracle.24"))) const __typeof__(Mixed) mask_oracle_24 = {.small = -1};
__attribute__((used, section(".mask_oracle.25"))) const __typeof__(Status) mask_oracle_25 = {.count = 0x1FFu};
__attribute__((used, section(".mask_oracle.26"))) const __typeof__(Status) mask_oracle_26 = {.delta = -1};
__attribute__((used, section(".mask_oracle.27"))) const __typeof__(Status) mask_oracle_27 = {.drift = -1};
__attribute__((used, section(".mask_oracle.28"))) const __typeof__(Status) mask_oracle_28 = {.mode = 0x1Fu};
__attribute__((used, section(".mask_oracle.29"))) const __typeof__(Status) mask_oracle_29 = {.ready = 0x1u};
__attribute__((used, section(".mask_oracle.30"))) const __typeof__(Status) mask_oracle_30 = {.trim = -1};
__attribute__((used, section(".mask_oracle.31"))) const __typeof__(Status) mask_oracle_31 = {.wide = 0xFFFFFu};
__attribute__((used, section(".mask_oracle.32"))) const __typeof__(Tuning) mask_oracle_32 = {.bias = -1};
__attribute__((used, section(".mask_oracle.33"))) const __typeof__(Tuning) mask_oracle_33 = {.enable = 0x1u};
__attribute__((used, section(".mask_oracle.34"))) const __typeof__(Tuning) mask_oracle_34 = {.retries = 0x7u};

/* The image's entry point: the images are read, never run. */
void address_oracle_entry(void) {}
