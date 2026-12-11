#include <assert.h>
#include <stdio.h>
#include "params.h"
#include "blink.h"

int main(void) {
    assert(blink_is_on(0, PARAM_TIMING_BLINK_PERIOD_MS));
    assert(!blink_is_on(PARAM_TIMING_BLINK_PERIOD_MS / 2, PARAM_TIMING_BLINK_PERIOD_MS));
    puts("ok");
    return 0;
}
