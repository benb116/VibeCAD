#ifndef BLINK_H
#define BLINK_H
/* LED is on during the first half of each period. Hardware-independent, so it can be host-tested. */
static inline int blink_is_on(unsigned now_ms, unsigned period_ms) {
    return (now_ms % period_ms) < (period_ms / 2);
}
#endif
