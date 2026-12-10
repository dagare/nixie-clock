/* nRF52840 med embassy-boot (se boot/):
     0x00000–0x0C000  bootloader (48 KiB, USB DFU)
     0x0C000–0x0D000  bootloader-tilstand (4 KiB)
     0x0D000–0x84000  aktiv app (476 KiB) ← denne firmwaren
     0x84000–0xFC000  DFU: ny firmware lastes hit (480 KiB = app + 1 side)
     0xFC000–0x100000 STORAGE (16 KiB, ledig) */
MEMORY
{
  BOOTLOADER       : ORIGIN = 0x00000000, LENGTH = 48K
  BOOTLOADER_STATE : ORIGIN = 0x0000C000, LENGTH = 4K
  FLASH            : ORIGIN = 0x0000D000, LENGTH = 476K
  DFU              : ORIGIN = 0x00084000, LENGTH = 480K
  STORAGE          : ORIGIN = 0x000FC000, LENGTH = 16K
  RAM              : ORIGIN = 0x20000000, LENGTH = 256K
}

__bootloader_state_start = ORIGIN(BOOTLOADER_STATE);
__bootloader_state_end = ORIGIN(BOOTLOADER_STATE) + LENGTH(BOOTLOADER_STATE);
__bootloader_dfu_start = ORIGIN(DFU);
__bootloader_dfu_end = ORIGIN(DFU) + LENGTH(DFU);
__storage_start = ORIGIN(STORAGE);
__storage_end = ORIGIN(STORAGE) + LENGTH(STORAGE);
