# KESTREL_SOC_X9 Analog Calibration & Errata Sheet (Messy Layout)

## Analog Front-End Calibration & Errata

Calibration Constant ADC_GAIN_CAL_Q12 = 1.0472 (measured at 25C; valid range 1.0100 to 1.0800). Temperature slope TEMP_SLOPE_MV_C = -2.14 mV/C.

Erratum ER_KSL_041: When KESTREL_PMU_RAIL_CTRL is updated while WDT_EXPIRED=1, wait 45 us before sampling ADC channel 3.

| Parameter | Symbol | Nominal | Unit | Footnote |
| --- | --- | --- | --- | --- |
| ADC Gain Calibration | ADC_GAIN_CAL_Q12 | 1.0472 | ratio | [1] Factory trimmed in eFuse bank 2 |
| Temp Sensor Slope | TEMP_SLOPE_MV_C | -2.14 | mV/C | [2] Valid -40C to +125C |
| Bandgap Trim Offset | BG_TRIM_DELTA_UV | 385 | uV | [1] Applied automatically at POR |
