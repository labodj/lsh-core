/**
 * @file    msgpack_serial_framing.hpp
 * @author  Jacopo Labardi (labodj)
 * @brief   Declares the serial framing helpers used for MsgPack payloads exchanged with `lsh-bridge`.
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

#ifndef LSH_CORE_COMMUNICATION_MSGPACK_SERIAL_FRAMING_HPP
#define LSH_CORE_COMMUNICATION_MSGPACK_SERIAL_FRAMING_HPP

#include <stdint.h>

#include "communication/constants/transport.hpp"
#include "communication/msgpack_frame_receiver.hpp"

namespace lsh::core::transport
{
/**
 * @brief Maximum deframed v3 command size for this controller's packed state.
 * ACK/FAILOVER_CLICK: map4 + four one-byte keys with fixstr headers + p,t + uint8 i,c.
 * SET_STATE: map2, keys and command (6 bytes), fixarray/array16, up to two bytes per uint8.
 * Escaping is removed before a byte enters the receiver buffer.
 */
constexpr auto maxInboundPayloadSize(uint16_t packedStateBytes) noexcept -> uint16_t
{
    constexpr uint16_t clickBytes = 15U;
    const uint16_t arrayHeader = packedStateBytes < 16U ? 1U : 3U;
    const uint16_t stateBytes = 6U + arrayHeader + 2U * packedStateBytes;
    return stateBytes > clickBytes ? stateBytes : clickBytes;
}

using lsh::transport::MsgPackFrameConsumeResult;
/// Bind the shared receiver to the escape bytes of this Core's wire protocol.
using MsgPackFrameReceiver =
    lsh::transport::MsgPackFrameReceiver<MSGPACK_FRAME_END, MSGPACK_FRAME_ESCAPE, MSGPACK_FRAME_ESCAPED_END, MSGPACK_FRAME_ESCAPED_ESCAPE>;

}  // namespace lsh::core::transport

#endif  // LSH_CORE_COMMUNICATION_MSGPACK_SERIAL_FRAMING_HPP
