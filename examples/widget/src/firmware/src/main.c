#include "params.h"
#include "version.h"
#include "blink.h"

#ifndef UNIT_TEST
int main(void) {
    /* Target hardware setup goes here. */
    (void)PIN_STATUS_LED;
    return blink_is_on(0, PARAM_TIMING_BLINK_PERIOD_MS) ? 0 : 1;
}
#endif
