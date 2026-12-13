# Firmware

_Short description of how the firmware works and meets the other disciplines (which pins and timings it takes from `src/system.toml`)._

Hardware-independent logic goes in modules that build for the host so it can be tested
(`pio test -e native` with PlatformIO, `make test` with `avr-gcc`/`make`, your own `test` command with `custom`: see `[firmware]` in `project.toml`). Pins and geometry come from `#include "params.h"`, generated from `src/system.toml`.
