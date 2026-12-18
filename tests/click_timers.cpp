
#include <array>
#include <cassert>

#include "core/network_clicks.hpp"
#define CONFIG_NETWORK_CLICK_ACK_TIMEOUT_MS 500
#define CONFIG_NETWORK_CLICK_CONFIRM_RETRY_TIMEOUT_MS 1000
#define CONFIG_USE_NETWORK_CLICKS 1
#define DP_CONTEXT()
#define DPL(...)
namespace Debug
{}
namespace etl
{
using std::array;
}
namespace constants::config
{
constexpr uint8_t ACTIVE_NETWORK_CLICK_STORAGE_CAPACITY = 1, MAX_ACTIVE_NETWORK_CLICKS = 1;
}
namespace timeKeeper
{
uint32_t t = 0;
uint32_t getTime()
{
    return t;
}
}  // namespace timeKeeper
namespace BridgeSerial
{
bool isConnected()
{
    return true;
}
}  // namespace BridgeSerial
namespace BridgeSync
{
bool allowsMutatingCommands()
{
    return true;
}
}  // namespace BridgeSync
namespace Serializer
{
int confirms = 0;
bool serializeNetworkClick(uint8_t, constants::ClickType, bool ack, uint8_t)
{
    if (ack)
        ++confirms;
    return !ack;
}
}  // namespace Serializer
namespace lsh::core::static_config
{
uint8_t getNetworkClickSlotIndex(uint8_t, constants::ClickType)
{
    return 0;
}
constants::ClickType getNetworkClickType(uint8_t)
{
    return constants::ClickType::LONG;
}
uint8_t getNetworkClickClickableIndex(uint8_t)
{
    return 0;
}
int fallbacks = 0;
bool runNetworkClickFallback(uint8_t, constants::ClickType)
{
    ++fallbacks;
    return true;
}
}  // namespace lsh::core::static_config
#include "core/network_clicks.cpp"

#include <stdint.h>
#define LSH_USING_CPP17 1
#define LSH_OPTIONAL_CONSTEXPR_CTOR
constexpr uint8_t INPUT = 0, LOW = 0;
void pinMode(uint8_t, uint8_t)
{}
void digitalWrite(uint8_t, uint8_t)
{}
volatile bool pressed;
bool digitalRead(uint8_t)
{
    return pressed;
}
#include "peripherals/input/clickable.hpp"
using namespace constants::clickDetection;
using constants::ClickResult;

// Drive the generated and runtime state machines with the same bouncing edge,
// short press, long press and held super-long press.
template <uint8_t flags> void checkClicks()
{
    Clickable fixed(2), dynamic(3);
    for (unsigned duration : {10U, 26U, 27U, 200U, 426U, 427U, 600U, 1026U, 1027U, 1200U})
    {
        for (unsigned tick = 0; tick < duration + 100U; ++tick)
        {
            pressed = tick < duration && tick != 5U;
            const auto click = fixed.clickDetection<flags, 400U, 1000U>(1U);
            assert(click == dynamic.clickDetection(1U, flags, 400U, 1000U));

            // The final rising edge is at 6 ms and debounce adds 20 ms.
            // Check every tick so duplicate or missing events also fail.
            const bool stable = duration > 26U;
            const bool longFired = hasFlag(flags, LONG_ENABLED) && duration > 426U;
            const bool superFired = hasFlag(flags, SUPER_LONG_ENABLED) && duration > 1026U;
            const bool quick = hasFlag(flags, QUICK_SHORT);
            const bool release = stable && hasFlag(flags, SHORT_ENABLED) && !quick && !longFired && !superFired;
            assert((click == ClickResult::SHORT_CLICK_QUICK) == (stable && quick && tick == 26U));
            assert((click == ClickResult::SHORT_CLICK) == (release && tick == duration + 20U));
            assert((click == ClickResult::LONG_CLICK) == (longFired && tick == 426U));
            assert((click == ClickResult::SUPER_LONG_CLICK) == (superFired && tick == 1026U));
        }
    }
}

int main()
{
    using namespace NetworkClicks;
    checkClicks<makeFlags(true, false, false)>();
    checkClicks<makeFlags(false, true, false)>();
    checkClicks<makeFlags(false, false, true)>();
    checkClicks<makeFlags(true, true, false)>();
    checkClicks<makeFlags(true, false, true)>();
    checkClicks<makeFlags(false, true, true)>();
    checkClicks<makeFlags(true, true, true)>();

    constexpr auto type = constants::ClickType::LONG;
    assert(request(0, type) == RequestResult::Accepted);
    ++timeKeeper::t;
    assert(confirm(0, type));  // simulated UART rejects CONFIRM
    timeKeeper::t += 500;
    assert(!checkAllNetworkClicksTimers(false));
    assert(thereAreActiveNetworkClicks());
    assert(confirm(0, type));
    timeKeeper::t += 500;
    assert(!checkAllNetworkClicksTimers(false));
    assert(!thereAreActiveNetworkClicks());
    assert(lsh::core::static_config::fallbacks == 0);
    assert(request(0, type) == RequestResult::Accepted);
    timeKeeper::t += 500;
    assert(checkNetworkClickTimer(0, type, false));
    assert(lsh::core::static_config::fallbacks == 1);
}
