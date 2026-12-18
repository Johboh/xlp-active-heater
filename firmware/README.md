# Firmware & Bootloader Guide

Because `xlp-active-heater` (Path A) matches the official `PCB-FDM-XL-HTController` pinout and hardware topology, **no custom application firmware is required** — stock Original Prusa XL / XL+ firmware (`Prusa-Firmware-Buddy` v8.0.0+ / v9.2.0) embeds `/system/res/puppies/fw-htcontroller.bin` and flashes it automatically over RS-485 during boot!

You only need to flash the **8 KB Puppy Bootloader** once via SWD (`J3`) during initial board bring-up.

---

## 1. Bootloader Requirements (Verified Against `Prusa-Firmware-Buddy`)

The XLBuddy `PuppyBootstrap` sequence (`src/puppies/PuppyBootstrap.cpp`) expects the following from the bootloader on `Dock::HTCONTROLLER` (Dwarf 6):

| Parameter | Required Value | Notes |
|---|---|---|
| MCU | `STM32G070RBT6` (128 KB Flash) | 8 KB bootloader (`0x08000000`–`0x08001FFF`), 120 KB app (`0x08002000`–`0x0801FFFF`) |
| RS-485 UART | `USART1` (`PC4` TX, `PC5` RX, `PA12` DE) | `230,400 baud, 8N1`, DE active-HIGH |
| Clock | `12 MHz` HSE -> `64 MHz` SYSCLK | Exact same clock tree as `htcontroller.ioc` |
| Fixed Boot Address | **`0x10`** (`FIXED_ADDRESS=0x10`, `NEEDS_ADDRESS_CHANGE=0`) | `is_dynamicly_addressable(HTCONTROLLER) == false` |
| Protocol Version | **`0x0302`** | Major version must be `0x03` |
| Hardware Type (`hw_type`) | **`47`** (`0x2F`) | `get_puppy_info(HTCONTROLLER).hw_info_hwtype` |
| Bootloader Version (`bl_version`) | **`>= 294`** | `PuppyBootstrap::MINIMAL_BOOTLOADER_VERSION` |
| Application Size | `122,880` bytes (`128 KB - 8 KB`) | Matches `link_platform.ld` (`TOTAL_FLASH_SIZE = 128K`, `BL_SIZE = 8K`) |
| OTP (`READ_OTP`) | 32 bytes at offset `0` | Blank/unprogrammed OTP is accepted (logs a warning only; shown in Board Info) |
| Watchdog | IWDG enabled (`LSI / 32`, reload `999` -> `1.0 s`) | Handed over to `fw-htcontroller.bin` |

---

## 2. Building & Flashing `Prusa-Bootloader-Puppy`

1. Clone Prusa's bootloader repository:
   ```bash
   git clone https://github.com/prusa3d/Prusa-Bootloader-Puppy.git
   ```
2. Add/configure the `prusa_htcontroller` board target in `Config.h` (matching `stm32g070rb`, `USART1` on `PC4`/`PC5`/`PA12`, `INFO_HW_TYPE = 47`, `FIXED_ADDRESS = 0x10`, `NEEDS_ADDRESS_CHANGE = 0`, `bl_version >= 294`, protocol `0x0302`).
3. Ensure `PB1` (`D_ENABLE`) and `PB3` (`D_HEATER_PWM`) remain pulled low / Hi-Z (board has `100 kΩ` hardware pull-downs) throughout bootloader execution so the 24 V heater rail stays OFF while waiting for XLBuddy.
4. Flash the compiled `.bin` / `.hex` to `0x08000000` via ST-Link / J-Link on header `J3` (`1:3V3, 2:SWDIO, 3:SWCLK, 4:NRST, 5:GND`).

---

## 3. First Power-On & XLBuddy Auto-Flash Bring-Up

1. **Bench Test Without 24 V Heater Load First:**
   - Power the board with a current-limited 24 V bench supply (0.5 A limit) and verify `+5V` (~5.1 V) and `+3V3` (`3.25–3.35 V`, strictly within `3.15–3.45 V`).
   - Connect all 3 NTC thermistors (or `100 kΩ` test resistors) and a 4-wire 24 V fan (`Fan 0`).
2. **Connect to XL / XL+ Dwarf 6 Bus:**
   - Wire `J2` (`GND`, `RS485_A`, `RS485_B`, `DWARF6_RST_IN`) to the XLBuddy / Splitter Dwarf 6 slot.
   - Power on the printer. XLBuddy will pulse `dwarf6Reset`, detect `hw_type = 47` at `0x10`, automatically flash `/system/res/puppies/fw-htcontroller.bin` (progress bar shown on LCD), and start the application on Modbus address `0x20`.
3. **Connect 24 V PTC Heater Element & Run Selftest:**
   - Connect the 24 V PTC heater element to `J4` and dedicated 24 V PSU (≥ 15 A) to `J1`.
   - On boot, `fw-htcontroller.bin` runs its 4-state power switch & shunt self-test automatically (`node_state` transitions `0 -> 1`).
   - Run the printer's **Control -> Calibrations & Tests -> Active Heater Selftest** from the XL+ LCD to verify Fan 0 RPM (`1000–10000 RPM`) and all three NTC temperature rises (`+3 °C` chamber, `+5 °C` outlet & ribs).
