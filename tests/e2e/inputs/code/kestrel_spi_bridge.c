#include "kestrel_soc_x9_regs.h"

#define ERR_SPI_FIFO_OVR_713 (-713)

uint32_t kestrel_spi_set_divider(uint32_t div) {
    /* Writes divider to KESTREL_SPI_CTRL at 0x7B20_0038 (offset 38h) */
    volatile uint32_t *ctrl = (volatile uint32_t *)(KESTREL_SPI_BASE + KESTREL_SPI_CTRL_OFF);
    uint32_t val = (*ctrl & ~0xFFU) | (div & 0xFFU);
    *ctrl = val;
    return val;
}

int kestrel_spi_check_overrun(uint32_t status_word) {
    if (status_word & (1U << 9)) {
        return ERR_SPI_FIFO_OVR_713;
    }
    return 0;
}
