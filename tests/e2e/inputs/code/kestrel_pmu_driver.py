"""KESTREL_SOC_X9 Power Management Unit (PMU) driver."""
from __future__ import annotations

KESTREL_PMU_BASE = 0x7A40_0000
KESTREL_PMU_FAULT_STAT_OFFSET = 0x01C8
ERR_KESTREL_PLL_UNLOCK_492 = -492


def kestrel_decode_fault_status(raw_val: int) -> dict[str, int]:
    """Decode KESTREL_PMU_FAULT_STAT (0x7A40_01C8) bitfields from a 32-bit raw value."""
    return {
        "THERM_TRIP": (raw_val >> 2) & 0x1,
        "RAIL_DROOP": (raw_val >> 5) & 0x7,
        "WDT_EXPIRED": (raw_val >> 11) & 0x1,
        "VREF_LOCK": (raw_val >> 15) & 0x1,
    }


def kestrel_configure_rail(rail_id: int, target_mv: int) -> int:
    """Compute the KESTREL_PMU_RAIL_CTRL (offset 0x38U) control word."""
    if target_mv < 650 or target_mv > 1350:
        raise ValueError(f"Voltage {target_mv}mV out of range [650, 1350]")
    step = (target_mv - 650) // 10
    return ((rail_id & 0xF) << 8) | (step & 0xFF)


def kestrel_recover_pll_unlock(hw_reg_write) -> int:
    """Recover from ERR_KESTREL_PLL_UNLOCK_492 by pulsing PLL_RST_N for 120 us."""
    hw_reg_write(KESTREL_PMU_BASE + 0x0084, 0x0000_0001)
    hw_reg_write(KESTREL_PMU_BASE + 0x0084, 0x0000_0000)
    return ERR_KESTREL_PLL_UNLOCK_492
