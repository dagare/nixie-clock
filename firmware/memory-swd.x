/* nRF52840 uten SoftDevice (nrf-sdc lenkes inn som bibliotek).
   Siste 8 KiB flash er satt av til lagring. */
MEMORY
{
  FLASH   : ORIGIN = 0x00000000, LENGTH = 1024K - 8K
  STORAGE : ORIGIN = 0x000FE000, LENGTH = 8K
  RAM     : ORIGIN = 0x20000000, LENGTH = 256K
}

__storage_start = ORIGIN(STORAGE);
__storage_end = ORIGIN(STORAGE) + LENGTH(STORAGE);

/* embassy-boot-symboler (brukes ikke uten bootloader, men må finnes for lenking) */
__bootloader_state_start = 0x000FC000;
__bootloader_state_end = 0x000FD000;
__bootloader_dfu_start = 0x000FD000;
__bootloader_dfu_end = 0x000FE000;
