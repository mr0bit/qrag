#ifndef KESTREL_SOC_X9_REGS_H
#define KESTREL_SOC_X9_REGS_H

#include <stdint.h>

/* Base addresses for KESTREL_SOC_X9 peripherals */
#define KESTREL_PMU_BASE        0x7A400000U
#define KESTREL_SPI_BASE        0x7B200000U

/* PMU register offsets */
#define KESTREL_PMU_RAIL_CTRL   0x38U
#define KESTREL_PMU_PLL_CFG     0x0084U
#define KESTREL_PMU_FAULT_STAT  0x01C8U

/* SPI register offsets */
#define KESTREL_SPI_CTRL_OFF    0x38U
#define KESTREL_SPI_BAUD_OFF    0x0044U

/* KESTREL_PMU_FAULT_STAT bitfield masks & shifts */
#define KESTREL_FAULT_THERM_TRIP_SHIFT   2U
#define KESTREL_FAULT_THERM_TRIP_MASK    (0x1U << KESTREL_FAULT_THERM_TRIP_SHIFT)

#define KESTREL_FAULT_RAIL_DROOP_SHIFT   5U
#define KESTREL_FAULT_RAIL_DROOP_MASK    (0x7U << KESTREL_FAULT_RAIL_DROOP_SHIFT)

#define KESTREL_FAULT_WDT_EXPIRED_SHIFT  11U
#define KESTREL_FAULT_WDT_EXPIRED_MASK   (0x1U << KESTREL_FAULT_WDT_EXPIRED_SHIFT)

#define KESTREL_FAULT_VREF_LOCK_SHIFT    15U
#define KESTREL_FAULT_VREF_LOCK_MASK     (0x1U << KESTREL_FAULT_VREF_LOCK_SHIFT)

typedef struct {
    volatile uint32_t RESERVED_0[14];
    volatile uint32_t RAIL_CTRL;      /* 0x0038 */
    volatile uint32_t RESERVED_1[18];
    volatile uint32_t PLL_CFG;        /* 0x0084 */
    volatile uint32_t RESERVED_2[80];
    volatile uint32_t FAULT_STAT;     /* 0x01C8 */
} KESTREL_PMU_Regs_t;

#endif /* KESTREL_SOC_X9_REGS_H */
