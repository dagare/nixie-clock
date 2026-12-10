/* Samme partisjoner som firmware/memory-boot.x – må holdes like. */
MEMORY
{
  FLASH            : ORIGIN = 0x00000000, LENGTH = 48K
  BOOTLOADER_STATE : ORIGIN = 0x0000C000, LENGTH = 4K
  ACTIVE           : ORIGIN = 0x0000D000, LENGTH = 476K
  DFU              : ORIGIN = 0x00084000, LENGTH = 480K
  RAM        (rwx) : ORIGIN = 0x20000000, LENGTH = 256K
}

__bootloader_state_start = ORIGIN(BOOTLOADER_STATE);
__bootloader_state_end = ORIGIN(BOOTLOADER_STATE) + LENGTH(BOOTLOADER_STATE);
__bootloader_active_start = ORIGIN(ACTIVE);
__bootloader_active_end = ORIGIN(ACTIVE) + LENGTH(ACTIVE);
__bootloader_dfu_start = ORIGIN(DFU);
__bootloader_dfu_end = ORIGIN(DFU) + LENGTH(DFU);
