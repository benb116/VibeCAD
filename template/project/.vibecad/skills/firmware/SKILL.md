---
name: firmware
description: Write or change firmware (PlatformIO or avr-gcc MCUs or a Linux single-board computer such as a Raspberry Pi), keep its pin map in step with the schematic, and run host tests. Use for any change under src/firmware/ or to [pins] in src/system.toml.
---

# Firmware

Hardware-independent logic goes in modules that build for the `native` env and are host-tested (the `test` command below; `pio test -e native` for PlatformIO); only a thin layer touches the hardware. Pins, timing and geometry come from `src/system.toml`, never from numbers typed into source.

## Toolchains: a contract, not a list of supported tools

The template cannot support every firmware tool, so it defines what it needs and lets the project fill it in. `./vibecad firmware` writes `build/firmware/params.h` and `version.h`, then runs these `project.toml` `[firmware]` commands in `src/firmware/` (shell; `$VIBECAD_FIRMWARE_GEN` is the generated-headers folder, `$VIBECAD_ROOT` the project root):

- `install`: fetch what the build needs (a device pack, a compiler, a library). `.vibecad/setup` and CI run it. Optional.
- `test`: host tests. `build`: the target build. Either may be empty.
- `artifacts`: globs (from the project root) of files a release attaches, e.g. `build/firmware/*.hex`.

`toolchain` is a preset for these: `platformio` (`pio test -e native`, `pio run`; installs PlatformIO), `avr-gcc` (`make test`, `make`; installs gcc-avr, avr-libc, make), `make` (the same commands, installs nothing), `custom` (no preset: you set the commands), `none`. Any command you set overrides the preset. Arduino, Zephyr, ESP-IDF, CMake and the rest are `custom` with their own commands.

**Pick or write what fits the chip and the engineer's tools; do not force PlatformIO.** Put the commands in `project.toml`, write the build files (Makefile, CMakeLists, `sketch.yaml`) in `src/firmware/`, and make them include `$VIBECAD_FIRMWARE_GEN`. Say in a decision record why the tool was chosen. A part the system compiler lacks (avr-libc older than 2.1 has no ATtiny1616) is an `install` line that fetches the device pack, and a variable the Makefile reads.

## The pin map has three places, and one check

1. **Schematic** (source of truth for what is wired). Name the net on each firmware-visible signal with a label, e.g. `STATUS_LED`. The label must reach the MCU or header pin (`GPIO5`, `PA5`, `IO5`).
2. **`[pins]` in `src/system.toml`**: `status_led = "GPIO5"`. The key is the net name in any case (a `PIN_` prefix on the net is fine); the value is the pin name exactly as the symbol shows it, and a valid C identifier.
3. **Firmware** uses `PIN_STATUS_LED` from the generated `params.h` (`./vibecad firmware`). Do not redefine it or use a bare number.

`./vibecad check pins` compares all three: a `[pins]` entry with no net, a net that lands on a different pin, two signals on one pin, a `PIN_X` in the sources that is not in `[pins]`, an entry no source uses (warning), and a stale `build/firmware/params.h`. It reads the schematic through `kicad-cli sch export netlist` (`.vibecad/setup --add kicad`). Without KiCad it falls back to the pad nets in the `.kicad_pcb` and says so; a pad function (`pinfunction`) is only present once the board was updated from the schematic.

**Change a pin** in the same change everywhere: schematic (then update the board from it), `[pins]`, firmware. Run `./vibecad check pins kicad-params`. Pin choice has its own limits (boot-strapping pins, ADC2 with Wi-Fi on ESP32, input-only pins, 3.3 V logic, which GPIOs a Pi uses for I2C, UART or the HAT ID EEPROM): read the datasheet and write the reason in a decision record when it is not obvious.

## Raspberry Pi and other Linux boards

- Use BCM names in `[pins]` (`GPIO17`), which is what the `Connector:Raspberry_Pi_2_3` symbol and the libgpiod line names use. The physical header pin number is in the netlist but is not what the check compares.
- A Pi runs Linux, so `toolchain = "none"` in `project.toml` is usual: there is no PlatformIO target. `params.h` still serves C/C++ programs. A Python or shell program reads `src/system.toml` directly (`tomllib`) and takes `[pins]` from there; keep that code in `src/firmware/` so the same check scans it for the name, and keep logic that does not need GPIO in plain modules with `pytest` tests.
- Overlays, `config.txt` and systemd units belong in `src/firmware/` too. Anything that changes the pin function (I2S, SPI, PWM audio, UART) goes in a decision record next to the pin choice.

## Done when

- `./vibecad firmware` passes (writes `params.h` and `version.h`, runs the host tests and the target build).
- `./vibecad check pins` and `./vibecad check kicad-params` pass.
- If a pin or net changed, `./vibecad electrical` shows no new ERC/DRC findings.
