Firmware. Hardware-independent logic goes in modules that build for the `native` env so it can be host-tested
(`pio test -e native`). Pins and geometry come from `#include "params.h"`, generated from `params/system.toml`.
