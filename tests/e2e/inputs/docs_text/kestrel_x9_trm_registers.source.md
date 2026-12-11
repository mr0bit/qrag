# KESTREL_SOC_X9 Technical Reference Manual — PMU & SPI Registers

## 1. Power Management Unit (PMU) Register Map

The KESTREL_SOC_X9 Power Management Unit (PMU) controls core voltage rails, PLL lock supervision, and thermal fault reporting. Base address: 0x7A40_0000.

| Register | Offset | Full Address | Reset | Description |
| --- | --- | --- | --- | --- |
| KESTREL_PMU_RAIL_CTRL | 0x38U | 0x7A40_0038 | 0x0000_041E | Core rail target voltage control (650mV-1350mV, 10mV steps) |
| KESTREL_PMU_PLL_CFG | 0x0084 | 0x7A40_0084 | 0x0000_0000 | PLL reset and divider configuration; bit 0 is PLL_RST_N |
| KESTREL_PMU_FAULT_STAT | 0x01C8 | 0x7A40_01C8 | 0x0000_8000 | Latched PMU fault status register (W1C) |

## 2. KESTREL_PMU_FAULT_STAT (0x7A40_01C8) Bitfields

Read-only / write-1-to-clear status register at base 0x7A40_0000 + offset 0x01C8.

| Bits | Field | Access | Reset | Description |
| --- | --- | --- | --- | --- |
| [31:16] | RESERVED | RO | 0x0000 | Always reads zero |
| [15] | VREF_LOCK | RO | 1 | 1 = Internal 0.9V bandgap reference locked |
| [14:12] | RESERVED | RO | 0x0 | Reserved |
| [11] | WDT_EXPIRED | W1C | 0 | 1 = PMU watchdog timer expired without kick |
| [10:8] | RESERVED | RO | 0x0 | Reserved |
| [7:5] | RAIL_DROOP | W1C | 0x0 | 3-bit droop severity code (0=none, 5=critical_55mV, 7=brownout) |
| [4:3] | RESERVED | RO | 0x0 | Reserved |
| [2] | THERM_TRIP | W1C | 0 | 1 = Die junction exceeded 118C thermal trip threshold |
| [1:0] | RESERVED | RO | 0x0 | Reserved |

## 3. SPI Bridge & Fault Error Codes

The KESTREL_SPI_CTRL register resides at base 0x7B20_0000, offset 38h (full address 0x7B20_0038). Note that both PMU RAIL_CTRL and SPI CTRL use offset 0x38U / 38h relative to their respective bases.

Error Code ERR_KESTREL_PLL_UNLOCK_492 (-492): Triggered when PLL lock drops for > 15 us. Recovery: pulse PLL_RST_N (bit 0 of 0x7A40_0084) high for 120 us, then clear.

Error Code ERR_SPI_FIFO_OVR_713 (-713): Triggered when SPI RX FIFO overflows (status bit 9). Recovery: flush RX FIFO and lower divider in KESTREL_SPI_CTRL.
