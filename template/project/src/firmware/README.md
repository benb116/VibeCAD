# Firmware

_Short description of how the firmware works and meets the other disciplines (which pins and timings it takes from `src/params/system.toml`)._

Hardware-independent logic goes in modules that build for the `native` env so it can be host-tested
(`pio test -e native`). Pins and geometry come from `#include "params.h"`, generated from `src/params/system.toml`.
