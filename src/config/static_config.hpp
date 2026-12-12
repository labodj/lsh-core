/**
 * @file    static_config.hpp
 * @author  Jacopo Labardi (labodj)
 * @brief   Declares cold generated accessors for the selected static profile.
 *
 * Copyright 2026 Jacopo Labardi
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */

#ifndef LSH_CORE_CONFIG_STATIC_CONFIG_HPP
#define LSH_CORE_CONFIG_STATIC_CONFIG_HPP

#include <stdint.h>

#include "util/constants/click_types.hpp"

class Actuator;

namespace lsh::core::static_config
{
static constexpr uint8_t CLICK_SCAN_STATE_CHANGED = 0x01U;    //!< A local click action changed at least one actuator state.
static constexpr uint8_t CLICK_SCAN_NETWORK_PENDING = 0x02U;  //!< A network-click request was accepted and needs timeout polling.

// These declarations are implemented by the generated static profile selected
// at build time. They form the narrow ABI between hand-written runtime code and
// generated topology code: fixed code can ask for IDs, dispatch cold bridge
// commands, or run hot generated scans without storing TOML topology in SRAM.
/// Wire ID for a dense output slot. Zero is reserved for invalid indices.
[[nodiscard]] auto getActuatorId(uint8_t actuatorIndex) noexcept -> uint8_t;
/** @return Dense index for a generated actuator object, or `UINT8_MAX` for an external object. */
[[nodiscard]] auto getActuatorIndex(const ::Actuator *actuator) noexcept -> uint8_t;
/// Wire ID for a dense input slot. Zero is reserved for invalid indices.
[[nodiscard]] auto getClickableId(uint8_t clickableIndex) noexcept -> uint8_t;
/// Resolve a wire ID before indexing actuator storage. Unknown IDs return UINT8_MAX.
[[nodiscard]] auto getActuatorIndexById(uint8_t actuatorId) noexcept -> uint8_t;
/// Resolve a button ID received from the bridge. Unknown IDs return UINT8_MAX.
[[nodiscard]] auto getClickableIndexById(uint8_t clickableId) noexcept -> uint8_t;
/// Translate a compact timer slot to the corresponding actuator index.
[[nodiscard]] auto getAutoOffActuatorIndex(uint8_t autoOffIndex) noexcept -> uint8_t;
/// Return UINT8_MAX for an actuator without an auto-off slot.
[[nodiscard]] auto getAutoOffIndexByActuatorIndex(uint8_t actuatorIndex) noexcept -> uint8_t;
/// Configured auto-off duration in milliseconds, or zero when disabled.
[[nodiscard]] auto getAutoOffTimer(uint8_t actuatorIndex) noexcept -> uint32_t;
/// Number of actuator inputs used by the generated indicator expression.
[[nodiscard]] auto getIndicatorActuatorLinkCount(uint8_t indicatorIndex) noexcept -> uint8_t;
/// Apply a single controller command and report whether an output changed.
[[nodiscard]] auto setActuatorStateById(uint8_t actuatorId, bool state) noexcept -> bool;
/// Stream the selected device topology directly to the bridge.
[[nodiscard]] auto writeDetailsPayload() noexcept -> bool;
/// Run the local action assigned to a short press at this input index.
[[nodiscard]] auto runShortClick(uint8_t clickableIndex) noexcept -> bool;
/// Run the local long-press action for the selected profile.
[[nodiscard]] auto runLongClick(uint8_t clickableIndex) noexcept -> bool;
/// Apply the local action for the longest configured hold threshold.
[[nodiscard]] auto runSuperLongClick(uint8_t clickableIndex) noexcept -> bool;
/// Dispatch a local click by duration and report any actuator change.
[[nodiscard]] auto runClick(uint8_t clickableIndex, constants::ClickType clickType) noexcept -> bool;
/// Apply local recovery when the network transaction cannot complete.
[[nodiscard]] auto runNetworkClickFallback(uint8_t clickableIndex, constants::ClickType clickType) noexcept -> bool;
/// Number of independently tracked network requests for this input.
[[nodiscard]] auto getNetworkClickSlotCount(uint8_t clickableIndex) noexcept -> uint8_t;
/// Map the input and click duration to a pending request slot.
[[nodiscard]] auto getNetworkClickSlotIndex(uint8_t clickableIndex, constants::ClickType clickType) noexcept -> uint8_t;
/// Find the input owning a pending request during a timeout sweep.
[[nodiscard]] auto getNetworkClickClickableIndex(uint8_t slotIndex) noexcept -> uint8_t;
/// Recover the click duration associated with a pending request slot.
[[nodiscard]] auto getNetworkClickType(uint8_t slotIndex) noexcept -> constants::ClickType;
/// Check generated input bindings during optional runtime validation.
[[nodiscard]] auto isClickableConfigurationValid(uint8_t clickableIndex) noexcept -> bool;
/// Advance input state machines by the full elapsed interval and return CLICK_SCAN flags.
[[nodiscard]] auto scanClickables(uint16_t elapsed_ms) noexcept -> uint8_t;
/// Switch off all configured outputs, including protected ones.
[[nodiscard]] auto turnOffAllActuators() noexcept -> bool;
/// Leave protected outputs unchanged during fallback.
[[nodiscard]] auto turnOffUnprotectedActuators() noexcept -> bool;
/// Advance existing pulses before this iteration can start new ones.
[[nodiscard]] auto checkPulseTimers(uint16_t elapsed_ms) noexcept -> bool;
/// Compare active switch timestamps with the current clock in milliseconds.
[[nodiscard]] auto checkAutoOffTimers(uint32_t now_ms) noexcept -> bool;
/// Apply a byte in protocol bit order and report whether any output changed.
[[nodiscard]] auto applyPackedActuatorStateByte(uint8_t byteIndex, uint8_t packedByte) noexcept -> bool;
/// Evaluate the generated expression without touching the output pin.
[[nodiscard]] auto computeIndicatorState(uint8_t indicatorIndex) noexcept -> bool;
/// Apply indicator expressions after actuator updates have settled.
void refreshIndicators() noexcept;
}  // namespace lsh::core::static_config

#endif  // LSH_CORE_CONFIG_STATIC_CONFIG_HPP
