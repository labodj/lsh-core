// Exercise the real loop with a deterministic clock and a two-output test profile.
// Only the edges of the loop are simulated. The three dispatch sites must all
// run after the timer sweep, even when UART traffic rescues a disconnected link.
#include <cassert>
#include <cstdint>

#define LSH_STATIC_CONFIG_CLICKABLES 1
#define LSH_STATIC_CONFIG_PULSE_ACTUATORS 2
#define CONFIG_USE_NETWORK_CLICKS 1
#define CONFIG_COM_SERIAL (&serial)
#define DP_CONTEXT()
#define DPL(...)
#define DFM()

namespace Debug
{}
namespace constants::timings
{
constexpr uint16_t CLICKABLE_SCAN_INTERVAL_MS = 1, NETWORK_CLICK_CHECK_INTERVAL_MS = 1, DELAY_AFTER_RECEIVE_MS = 50;
}
namespace constants::bridgeSerial
{
constexpr uint16_t COM_SERIAL_MAX_RX_BYTES_PER_LOOP = 16;
constexpr uint8_t COM_SERIAL_MAX_RX_PAYLOADS_PER_LOOP = 2;
}  // namespace constants::bridgeSerial

namespace timeKeeper
{
uint32_t now;
void update()
{}
uint32_t getTime()
{
    return now;
}
}  // namespace timeKeeper
namespace Configurator
{
void configure()
{}
void finalizeSetup()
{}
}  // namespace Configurator
namespace BridgeSync
{
void begin()
{}
void tick(uint16_t)
{}
}  // namespace BridgeSync
namespace Serializer
{
unsigned sent;
bool serializeActuatorsState()
{
    ++sent;
    return true;
}
}  // namespace Serializer
namespace NetworkClicks
{
bool checkAllNetworkClicksTimers(bool)
{
    return false;
}
bool thereAreActiveNetworkClicks()
{
    return false;
}
}  // namespace NetworkClicks

constexpr uint16_t pulseMs = 50;
uint16_t remaining[2]{};
bool buttonPending;
struct HardwareSerial
{
    bool pending = false;
    bool available() const
    {
        return pending;
    }
} serial;

namespace BridgeSerial
{
bool connected;
uint16_t receiveIdleAge_ms;
void init()
{}
void tickSendIdleTimer(uint16_t)
{}
bool isConnected()
{
    return connected;
}
struct ReceiveResult
{
    uint16_t consumedBytes = 1;
    bool payloadDispatched = true;
    struct
    {
        bool stateChanged = true;
        bool networkClickHandled = false;
    } dispatch;
};
ReceiveResult receiveAndDispatch(uint16_t)
{
    serial.pending = false;
    receiveIdleAge_ms = 0;
    remaining[0] = pulseMs;
    return {};
}
}  // namespace BridgeSerial

namespace lsh::core::static_config
{
constexpr uint8_t CLICK_SCAN_STATE_CHANGED = 1, CLICK_SCAN_NETWORK_PENDING = 2;
uint8_t scanClickables(uint16_t)
{
    if (!buttonPending)
        return 0;
    buttonPending = false;
    remaining[1] = pulseMs;
    return CLICK_SCAN_STATE_CHANGED;
}
bool checkPulseTimers(uint16_t elapsed)
{
    bool changed = false;
    for (auto &left : remaining)
    {
        changed |= left != 0 && elapsed >= left;
        left = elapsed >= left ? 0 : left - elapsed;
    }
    return changed;
}
}  // namespace lsh::core::static_config

#include "core/lsh_core.cpp"

int main()
{
    lsh::core::setup();
    lsh::core::loop();
    for (int connected = 0; connected <= 1; ++connected)
    {
        BridgeSerial::connected = connected != 0;
        timeKeeper::now += 500;
        serial.pending = buttonPending = true;
        lsh::core::loop();
        assert(remaining[0] == pulseMs && remaining[1] == pulseMs);
        timeKeeper::now += pulseMs - 1;
        lsh::core::loop();
        assert(remaining[0] == 1 && remaining[1] == 1);
        ++timeKeeper::now;
        lsh::core::loop();
        assert(remaining[0] == 0 && remaining[1] == 0);
    }

    // Repeated valid frames keep RX busy. New changes must not postpone
    // publication indefinitely, even when there is no quiet interval.
    const auto sent = Serializer::sent;
    for (unsigned elapsed = 0; elapsed < 200; elapsed += 40)
    {
        timeKeeper::now += 40;
        serial.pending = true;
        lsh::core::loop();
    }
    assert(Serializer::sent > sent);
}
