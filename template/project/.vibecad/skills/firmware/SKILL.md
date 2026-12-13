---
name: firmware
description: Write or change firmware (PlatformIO or avr-gcc MCUs or a Linux single-board computer such as a Raspberry Pi), keep its pin map in step with the schematic, and run host tests. Use for any change under src/firmware/ or to [pins] in src/system.toml.
---

# Firmware

Hardware-independent logic goes in modules that build for the `native` env and are host-tested (`pio test -e native`); only a thin layer touches the hardware. Pins, timing and geometry come from `src/system.toml`, never from numbers typed into source.

## Toolchains

`project.toml` `[firmware] toolchain` decides what `./vibecad firmware` runs and what setup installs.

- `platformio`: `pio test -e native` and `pio run` in `src/firmware/` (`platformio.ini`).
- `avr-gcc`: `make test` (host compiler) and `make` (avr-gcc) in `src/firmware/`, whose `Makefile` you own. Contract: targets `all` and `test`, include `../../build/firmware` for `params.h` and `version.h`, write outputs to `build/firmware/avr/` (`firmware.hex`/`.elf` go into a release). avr-libc older than 2.1 lacks the newest ATtiny parts: set `DFP` to a Microchip device pack, as the starter Makefile explains.
- `none`, `zephyr`, `esp-idf`: headers only, no build yet.

## The pin map has three places, and one check

1. **Schematic** (source of truth for what is wired). Name the net on each firmware-visible signal with a label, e.g. `STATUS_LED`. The label must reach the MCU or header pin (`GPIO5`, `PA5`, `IO5`).
2. **`[pins]` in `src/system.toml`**: `status_led = "GPIO5"`. The key is the net name in any case (a `PIN_` prefix on the net is fine); the value is the pin name exactly as the symbol shows it, and a valid C identifier.
3. **Firmware** uses `PIN_STATUS_LED` from the generated `params.h` (`./vibecad firmware`). Do not redefine it or use a bare number.

`./vibecad check pins` compares all three: a `[pins]` entry with no net, a net that lands on a different pin, two signals on one pin, a `PIN_X` in the sources that is not in `[pins]`, an entry no source uses (warning), and a stale `build/firmware/params.h`. It reads the schematic through `kicad-cli sch export netlist` (dev container). Without KiCad it falls back to the pad nets in the `.kicad_pcb` and says so; a pad function (`pinfunction`) is only present once the board was updated from the schematic.

**Change a pin** in the same change everywhere: schematic (then update the board from it), `[pins]`, firmware. Run `./vibecad check pins kicad-params`. Pin choice has its own limits (boot-strapping pins, ADC2 with Wi-Fi on ESP32, input-only pins, 3.3 V logic, which GPIOs a Pi uses for I2C, UART or the HAT ID EEPROM): read the datasheet and write the reason in a decision record when it is not obvious.

## Raspberry Pi and other Linux boards

- Use BCM names in `[pins]` (`GPIO17`), which is what the `Connector:Raspberry_Pi_2_3` symbol and the libgpiod line names use. The physical header pin number is in the netlist but is not what the check compares.
- A Pi runs Linux, so `toolchain = "none"` in `project.toml` is usual: there is no PlatformIO target. `params.h` still serves C/C++ programs. A Python or shell program reads `src/system.toml` directly (`tomllib`) and takes `[pins]` from there; keep that code in `src/firmware/` so the same check scans it for the name, and keep logic that does not need GPIO in plain modules with `pytest` tests.
- Overlays, `config.txt` and systemd units belong in `src/firmware/` too. Anything that changes the pin function (I2S, SPI, PWM audio, UART) goes in a decision record next to the pin choice.

## Verify

1. `./vibecad firmware` (writes `params.h`, `version.h`, runs host tests and the target build).
2. `./vibecad check pins kicad-params`.
3. If a pin or net changed, `./vibecad electrical` for ERC/DRC too.
