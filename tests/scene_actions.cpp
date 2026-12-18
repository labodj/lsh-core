// SPDX-License-Identifier: Apache-2.0
#include <cassert>
#include <cstdint>

constexpr uint8_t CONFIG_PULSE_STORAGE_CAPACITY = 1U;
namespace constants::timings
{
constexpr uint16_t ACTUATOR_DEBOUNCE_TIME_MS = 20U;
}

// Check every transition. Looking only at the final state would miss an
// interlock opening in the wrong order or an unsafe intermediate scene.
struct Relay
{
    bool on = false;
    bool rejectOff = false;
    bool getState() const
    {
        return on;
    }
    template <uint8_t index> bool setStateStatic(bool state, uint32_t);
};
Relay actuator0_relay_a, actuator1_relay_b, actuator2_door_strike;

template <uint8_t index> bool Relay::setStateStatic(bool state, uint32_t)
{
    if (state == on || (!state && rejectOff))
        return false;
    if (state && index == 2U)
        assert(!actuator0_relay_a.on && !actuator1_relay_b.on);
    on = state;
    assert(!(actuator0_relay_a.on && actuator1_relay_b.on));
    return true;
}

#include "actions.hpp"

static bool scanScene()
{
    uint8_t scanResultFlags = 0;
    constexpr uint8_t CLICK_SCAN_STATE_CHANGED = 1;
#include "scan.hpp"
    return scanResultFlags != 0U;
}

int main()
{
    assert(actuator0_relay_aActionSet(true));
    actuator0_relay_a.rejectOff = true;
    assert(!actuator1_relay_bActionSet(true));
    assert(actuator0_relay_a.on && !actuator1_relay_b.on);
    actuator0_relay_a.rejectOff = false;
    assert(actuator1_relay_bActionSet(true));
    assert(!actuator0_relay_a.on && actuator1_relay_b.on);

    assert(runShortClick(1U));
    assert(!actuator1_relay_b.on && actuator2_door_strike.on);
    assert(!checkPulseTimers(299U));
    assert(checkPulseTimers(1U));
    assert(!actuator2_door_strike.on);

    assert(actuator0_relay_aActionSet(true));
    assert(scanScene());
    assert(!actuator0_relay_a.on && actuator2_door_strike.on);
    assert(!checkPulseTimers(200U));
    (void)runLongClick(0U);  // A second ON restarts the pulse.
    assert(!checkPulseTimers(299U));
    actuator2_door_strike.rejectOff = true;
    assert(!checkPulseTimers(1U) && actuator2_door_strike.on);
    actuator2_door_strike.rejectOff = false;
    assert(checkPulseTimers(1U) && !actuator2_door_strike.on);
    assert(activePulseActuators == 0U);
}
