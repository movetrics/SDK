// Movetrics FDT host protocol: frames, replies, GET_STATUS and the stream in SI units. See fdt.hpp.
// Every rule here matches the Python client (python/movetrics_fdt) and is checked against vectors/ by the tests.
//
// Apache-2.0. Copyright 2026 Movetrics.

#include "movetrics/fdt.hpp"

#include <algorithm>
#include <cmath>
#include <cstring>
#include <limits>

namespace movetrics {
namespace fdt {

namespace {

constexpr std::uint8_t kHostHeader0 = 0xFE;
constexpr std::uint8_t kHostHeader1 = 0xED;
constexpr std::uint8_t kDeviceHeader0 = 0xBE;
constexpr std::uint8_t kDeviceHeader1 = 0xEF;
constexpr std::uint8_t kEot = 0x04;
constexpr std::size_t kMinRequestLength = 9;

std::uint16_t read_u16(const std::uint8_t* p) noexcept { return static_cast<std::uint16_t>(p[0] | (p[1] << 8)); }

std::uint32_t read_u32(const std::uint8_t* p) noexcept {
    return static_cast<std::uint32_t>(p[0]) | (static_cast<std::uint32_t>(p[1]) << 8) |
           (static_cast<std::uint32_t>(p[2]) << 16) | (static_cast<std::uint32_t>(p[3]) << 24);
}

std::int16_t read_i16(const std::uint8_t* p) noexcept { return static_cast<std::int16_t>(read_u16(p)); }

void put_u16(Bytes& out, std::uint16_t value) {
    out.push_back(static_cast<std::uint8_t>(value & 0xFF));
    out.push_back(static_cast<std::uint8_t>(value >> 8));
}

void put_u32(Bytes& out, std::uint32_t value) {
    for (int shift = 0; shift < 32; shift += 8) out.push_back(static_cast<std::uint8_t>((value >> shift) & 0xFF));
}

// A NUL-terminated ASCII field; bytes above 0x7F become '?' so a damaged record cannot produce invalid text.
std::string text_field(const std::uint8_t* p, std::size_t size) {
    std::string out;
    for (std::size_t i = 0; i < size && p[i] != 0; ++i) out.push_back(p[i] < 0x80 ? static_cast<char>(p[i]) : '?');
    return out;
}

void check_envelope(const std::uint8_t* frame, std::size_t size, std::size_t length) {
    if (size != length) {
        throw FrameError("bad_length", "expected " + std::to_string(length) + " bytes, got " + std::to_string(size));
    }
    if (frame[0] != kDeviceHeader0 || frame[1] != kDeviceHeader1) throw FrameError("bad_header", "a reply starts BE EF");
    if (frame[size - 2] != kEot || frame[size - 1] != kEot) throw FrameError("bad_end_marker", "a reply ends 04 04");
    if (!envelope_is_valid(frame, size)) throw FrameError("crc_mismatch", "the reply's CRC does not match");
}

}  // namespace

// ---- Errors -------------------------------------------------------------------------------------------------------

FrameError::FrameError(std::string reason, const std::string& message, Bytes would_be)
    : Error(message.empty() ? reason : reason + ": " + message), reason_(std::move(reason)),
      would_be_(std::move(would_be)) {}

UnsupportedCommandError::UnsupportedCommandError(std::uint8_t command)
    : Error([command] {
          const char* name = command_name(command);
          std::string text = "command 0x";
          const char* digits = "0123456789ABCDEF";
          text += digits[command >> 4];
          text += digits[command & 0x0F];
          if (*name) text += std::string(" (") + name + ")";
          return text + " is not sent by this client: it sends START_STREAM, STOP_STREAM, SET_FILTER, GET_STATUS, "
                        "GET_FW_VERSION, KEEP_ALIVE, SET_SYNC_MODE and GET_SYNC_MODE only";
      }()),
      command_(command) {}

// ---- CRC ----------------------------------------------------------------------------------------------------------

std::uint16_t crc16_ccitt_false(const std::uint8_t* data, std::size_t size, std::uint16_t init) noexcept {
    std::uint16_t crc = init;
    for (std::size_t i = 0; i < size; ++i) {
        crc = static_cast<std::uint16_t>(crc ^ (static_cast<std::uint16_t>(data[i]) << 8));
        for (int bit = 0; bit < 8; ++bit) {
            crc = (crc & 0x8000) ? static_cast<std::uint16_t>((crc << 1) ^ 0x1021) : static_cast<std::uint16_t>(crc << 1);
        }
    }
    return crc;
}

// ---- Commands -----------------------------------------------------------------------------------------------------

bool is_implemented(std::uint8_t code) noexcept {
    switch (code) {
        case command::START_STREAM:
        case command::STOP_STREAM:
        case command::SET_FILTER:
        case command::GET_STATUS:
        case command::GET_FW_VERSION:
        case command::KEEP_ALIVE:
        case command::SET_SYNC_MODE:
        case command::GET_SYNC_MODE:
            return true;
        default:
            return false;
    }
}

const char* command_name(std::uint8_t code) noexcept {
    // The firmware's command list (docs/04 section 10). Names only: most of these are never sent by this client.
    switch (code) {
        case 0x01: return "START_STREAM";
        case 0x02: return "START_ACQ";
        case 0x03: return "STOP_ACQ";
        case 0x04: return "CLEAR_CACHE";
        case 0x05: return "STOP_STREAM";
        case 0x06: return "GET_FRAME";
        case 0x07: return "SET_SAMPLING_RATE";
        case 0x08: return "GET_SAMPLING_RATE";
        case 0x11: return "SET_CALIBRATION";
        case 0x12: return "SET_CHANNEL_MASK";
        case 0x13: return "GET_CHANNEL_MASK";
        case 0x14: return "INCREASE_VALUE";
        case 0x15: return "DECREASE_VALUE";
        case 0x16: return "END_CALIBRATION";
        case 0x17: return "GET_CALIBRATION";
        case 0x18: return "SET_LAYOUT";
        case 0x19: return "SAVE_CALIBRATION";
        case 0x1A: return "GET_CURRENT_CONFIG";
        case 0x1B: return "SET_TARE";
        case 0x1C: return "SET_FILTER";
        case 0x21: return "RUN_SELF_TEST";
        case 0x22: return "GET_STATUS";
        case 0x23: return "GET_FW_VERSION";
        case 0x24: return "GET_SERIAL_NUMBER";
        case 0x25: return "CONTROLLER_RESET";
        case 0x26: return "KEEP_ALIVE";
        case 0x27: return "GET_PAD_HEALTH";
        case 0x28: return "SET_SYNC_MODE";
        case 0x29: return "GET_SYNC_MODE";
        case 0x31: return "SET_SERIAL_PARAM";
        case 0x32: return "SET_WIFI_SSID";
        case 0x33: return "SERVER_AP_ENABLE";
        case 0x34: return "ANALOG_ENABLE";
        case 0x35: return "SERVER_BT_ENABLE";
        case 0x36: return "SERVER_USB_ENABLE";
        case 0x37: return "PRINTOUT_ENABLE";
        case 0x38: return "PRINTOUT_DISABLE";
        case 0x39: return "ANALOG_TEST";
        case 0x40: return "FIRMWARE_UPDATE";
        case 0x50: return "PADS_CALIBRATION_START";
        case 0x51: return "PADS_CALIBRATION_STOP";
        case 0x52: return "PADS_GET_FACTORY_GF";
        case 0x53: return "PADS_SAVE_FACTORY_GF";
        case 0x54: return "PADS_GET_CF";
        case 0x55: return "PADS_SAVE_CF";
        default: return "";
    }
}

const char* nack_error_name(std::uint16_t code) noexcept {
    switch (code) {
        case 1: return "ERR_PLATFORM_NOT_EXIST";
        case 2: return "ERR_PLATFORM_NO_RESPONSE";
        case 3: return "ERR_INVALID_PARAMETER";
        case 4: return "ERR_SELF_TEST_FAILED";
        case 5: return "ERR_WIFI_CONNECTION_FAILED";
        case 6: return "ERR_WIFI_AP_START_FAILED";
        case 7: return "ERR_UNKNOWN_COMMAND";
        case 8: return "ERR_UNEFFECTIVE_COMMAND";
        case 9: return "ERR_CRC";
        default: return "UNKNOWN";
    }
}

// ---- Host request frames ------------------------------------------------------------------------------------------

Bytes build_host_frame(std::uint8_t command, std::uint8_t address, std::uint8_t destination, const Bytes& payload) {
    Bytes frame;
    frame.reserve(kMinRequestLength + payload.size());
    frame.push_back(kHostHeader0);
    frame.push_back(kHostHeader1);
    frame.push_back(address);
    frame.push_back(destination);
    frame.push_back(command);
    frame.insert(frame.end(), payload.begin(), payload.end());
    put_u16(frame, crc16_ccitt_false(frame.data() + 2, frame.size() - 2));
    frame.push_back(kEot);
    frame.push_back(kEot);
    return frame;
}

Bytes encode_host_frame(std::uint8_t command, std::uint8_t address, std::uint8_t destination, const Bytes& payload) {
    if (!is_implemented(command)) throw UnsupportedCommandError(command);
    Bytes frame = build_host_frame(command, address, destination, payload);
    if (frame.size() > kMaxMessageLength) {
        throw FrameError("too_long", "a host frame of " + std::to_string(frame.size()) + " bytes exceeds " +
                                         std::to_string(kMaxMessageLength));
    }
    // The controller closes a message at the first 04 04, so no pair may end before the last byte.
    for (std::size_t i = 1; i + 1 < frame.size(); ++i) {
        if (frame[i - 1] == kEot && frame[i] == kEot) {
            throw FrameError("early_04_04_delimiter",
                             "the frame contains 04 04 before its end marker, so the controller would split it",
                             frame);
        }
    }
    return frame;
}

std::vector<Bytes> HostRxSplitter::feed(const std::uint8_t* data, std::size_t size) {
    std::vector<Bytes> messages;
    for (std::size_t i = 0; i < size; ++i) {
        const std::uint8_t byte = data[i];
        if (buffer_.size() < kMaxMessageLength) {
            buffer_.push_back(byte);
        } else {
            overflow_ = true;
        }
        if (previous_ == kEot && byte == kEot) {
            if (!overflow_) messages.push_back(buffer_);
            buffer_.clear();
            overflow_ = false;
            previous_ = 0;
        } else {
            previous_ = byte;
        }
    }
    return messages;
}

HostMessage parse_host_message(const Bytes& message) {
    HostMessage out;
    std::size_t start = 0;
    if (message.size() >= kMinRequestLength && !(message[0] == kHostHeader0 && message[1] == kHostHeader1)) {
        // Resynchronise at the first FE ED that leaves at least nine bytes, as the controller's parser does.
        for (std::size_t i = 1; i + kMinRequestLength <= message.size(); ++i) {
            if (message[i] == kHostHeader0 && message[i + 1] == kHostHeader1) {
                start = i;
                break;
            }
        }
    }
    const std::size_t n = message.size() - start;
    const std::uint8_t* buf = message.data() + start;
    if (n < kMinRequestLength) {
        out.reason = "shorter_than_9_bytes";
        return out;
    }
    if (buf[0] != kHostHeader0 || buf[1] != kHostHeader1) {
        out.reason = "bad_header";
        return out;
    }
    if (crc16_ccitt_false(buf + 2, n - 6) != read_u16(buf + n - 4)) {
        out.reason = "crc_mismatch";
        return out;
    }
    if (buf[n - 2] != kEot || buf[n - 1] != kEot) {
        out.reason = "bad_end_marker";
        return out;
    }
    out.valid = true;
    out.address = buf[2];
    out.destination = buf[3];
    out.command = buf[4];
    out.payload.assign(buf + 5, buf + n - 4);
    return out;
}

// ---- Device replies -----------------------------------------------------------------------------------------------

Bytes build_device_frame(const Bytes& body) {
    Bytes frame{kDeviceHeader0, kDeviceHeader1};
    frame.insert(frame.end(), body.begin(), body.end());
    put_u16(frame, crc16_ccitt_false(frame.data() + 2, frame.size() - 2));
    frame.push_back(kEot);
    frame.push_back(kEot);
    return frame;
}

bool envelope_is_valid(const std::uint8_t* frame, std::size_t size) noexcept {
    if (size < kAckLength || frame[0] != kDeviceHeader0 || frame[1] != kDeviceHeader1 || frame[size - 2] != kEot ||
        frame[size - 1] != kEot) {
        return false;
    }
    return crc16_ccitt_false(frame + 2, size - 6) == read_u16(frame + size - 4);
}

std::string event_name(int event_type) {
    switch (event_type) {
        case 1: return "sync_in_rise";
        case 2: return "sync_in_fall";
        case 3: return "sync_out_rise";
        case 4: return "sync_out_fall";
        case 5: return "stream_armed";
        case 6: return "stream_started_by_trigger";
        case 7: return "saturation";
        case 8: return "frames_dropped";
        case 9: return "saturation_end";
        case 10: return "arm_expired";
        default: return "unknown_" + std::to_string(event_type);
    }
}

StreamFrame decode_stream_frame(const std::uint8_t* frame, std::size_t size) {
    check_envelope(frame, size, kStreamFrameLength);
    if (frame[3] != command::START_STREAM) throw FrameError("bad_command", "a stream frame has command 0x01");
    StreamFrame out;
    out.platform_address = frame[2];
    out.command_code = frame[3];
    out.time_stamp = read_u32(frame + 4);
    out.force_x = read_i16(frame + 8);
    out.force_y = read_i16(frame + 10);
    out.force_z = read_i16(frame + 12);
    out.moment_x = read_i16(frame + 14);
    out.moment_y = read_i16(frame + 16);
    out.moment_z = read_i16(frame + 18);
    return out;
}

Bytes encode_stream_frame(const StreamFrame& frame) {
    Bytes body{frame.platform_address, frame.command_code};
    put_u32(body, frame.time_stamp);
    for (std::int16_t value : {frame.force_x, frame.force_y, frame.force_z, frame.moment_x, frame.moment_y,
                               frame.moment_z}) {
        put_u16(body, static_cast<std::uint16_t>(value));
    }
    return build_device_frame(body);
}

EventFrame decode_event_frame(const std::uint8_t* frame, std::size_t size) {
    check_envelope(frame, size, kStreamFrameLength);
    if (frame[2] != kEventAddress || frame[3] != kEventCode) {
        throw FrameError("bad_command", "an event frame has address 0xFD and code 0x0E");
    }
    EventFrame out;
    out.time_stamp = read_u32(frame + 4);
    out.event_type = frame[8];
    out.source = frame[9];
    out.count = read_u32(frame + 10);
    out.offset_us = read_i16(frame + 14);
    out.detail = read_u16(frame + 16);
    out.mode = frame[18];
    return out;
}

Bytes encode_event_frame(const EventFrame& event) {
    Bytes body{kEventAddress, kEventCode};
    put_u32(body, event.time_stamp);
    body.push_back(event.event_type);
    body.push_back(event.source);
    put_u32(body, event.count);
    put_u16(body, static_cast<std::uint16_t>(event.offset_us));
    put_u16(body, event.detail);
    body.push_back(event.mode);
    body.push_back(0);
    return build_device_frame(body);
}

AckReply decode_ack(const std::uint8_t* frame, std::size_t size) {
    check_envelope(frame, size, kAckLength);
    if (frame[4] != kAckCode) throw FrameError("bad_ack_code", "an ACK has 0x06 at byte 4");
    return AckReply{frame[2], frame[3]};
}

NackReply decode_nack(const std::uint8_t* frame, std::size_t size) {
    check_envelope(frame, size, kNackLength);
    if (frame[4] != kNackCode) throw FrameError("bad_nack_code", "a NACK has 0x15 at byte 4");
    return NackReply{frame[2], frame[3], read_u16(frame + 5)};
}

FirmwareVersion decode_firmware_version(const std::uint8_t* frame, std::size_t size) {
    check_envelope(frame, size, kFirmwareVersionLength);
    if (frame[3] != command::GET_FW_VERSION) throw FrameError("bad_command", "a version reply has command 0x23");
    return FirmwareVersion{frame[2], text_field(frame + 4, 15), text_field(frame + 19, 15)};
}

SyncModeReply decode_sync_mode_reply(const std::uint8_t* frame, std::size_t size) {
    check_envelope(frame, size, kSyncModeLength);
    if (frame[3] != command::GET_SYNC_MODE) throw FrameError("bad_command", "a sync mode reply has command 0x29");
    SyncModeReply out;
    out.mode = frame[4];
    out.pulse_period_ms = read_u16(frame + 5);
    out.pulse_width_ms = frame[7];
    out.debounce_ticks = frame[8];
    out.arm_timeout_min = frame[9];
    out.state = frame[10];
    out.contract = frame[11];
    out.edges_in = read_u32(frame + 12);
    out.edges_out = read_u32(frame + 16);
    out.overflows = read_u16(frame + 20);
    return out;
}

StatusRecord decode_status_record(const std::uint8_t* frame, std::size_t size) {
    if (size != kStatusRecordLength && size != kStatusRecordLengthNoSoc) {
        throw FrameError("bad_length", "a GET_STATUS record is 85 or 86 bytes, got " + std::to_string(size));
    }
    check_envelope(frame, size, size);
    if (frame[3] != command::GET_STATUS) throw FrameError("bad_command", "a status record has command 0x22");
    // Offsets of T_StatusResponse (docs/06): the 85-byte layout is the same without batterySOC at byte 81.
    StatusRecord out;
    out.platform_address = frame[2];
    out.command_code = frame[3];
    out.error_flags = read_u32(frame + 4);
    out.temperature = static_cast<std::int8_t>(frame[8]);
    out.serial_params = text_field(frame + 9, 20);
    out.wifi_ssid = text_field(frame + 29, 30);
    std::copy(frame + 59, frame + 63, out.wifi_ip.begin());
    std::copy(frame + 63, frame + 67, out.wifi_mask.begin());
    std::copy(frame + 67, frame + 71, out.wifi_gw.begin());
    out.cache_frames = read_u32(frame + 71);
    out.calibration_factor_x = read_u16(frame + 75);
    out.calibration_factor_y = read_u16(frame + 77);
    out.calibration_factor_z = read_u16(frame + 79);
    if (size == kStatusRecordLength) out.battery_soc = frame[81];
    out.raw.assign(frame, frame + size);
    return out;
}

Status parse_status(const Bytes& reply) {
    const std::size_t total = reply.size();
    for (std::size_t length : {kStatusRecordLengthNoSoc, kStatusRecordLength}) {
        if (total == 0 || total % length != 0) continue;
        const std::size_t count = total / length;
        if (count < 1 || count > kStatusMaxRecords) continue;
        Status status;
        for (std::size_t offset = 0; offset < total; offset += length) {
            status.records.push_back(decode_status_record(reply.data() + offset, length));
        }
        // A reply starts with the general record (address 0); its plates follow in increasing order, addresses 1 to 4.
        int previous = -1;
        for (const StatusRecord& record : status.records) {
            const int address = record.platform_address;
            const bool first_ok = previous >= 0 || address == 0;
            if (address > static_cast<int>(kStatusMaxRecords) - 1 || !first_ok || address <= previous) {
                throw FrameError("bad_platform_order",
                                 "expected address 0 first, then plates 1 to 4 in increasing order");
            }
            previous = address;
        }
        status.length_class = std::to_string(length) + (count == 1 ? "" : "x" + std::to_string(count));
        return status;
    }
    for (std::size_t ones = 1; ones < kStatusMaxRecords; ++ones) {
        for (std::size_t others = 1; ones + others <= kStatusMaxRecords; ++others) {
            if (ones * kStatusRecordLengthNoSoc + others * kStatusRecordLength == total) {
                throw FrameError("mixed_record_lengths", "a GET_STATUS reply of " + std::to_string(total) +
                                                             " bytes mixes 85-byte and 86-byte records");
            }
        }
    }
    throw FrameError("unsupported_length", "a GET_STATUS reply of " + std::to_string(total) +
                                               " bytes: expected 1 to 5 records of 85 or of 86 bytes");
}

namespace {

// Lengths a reply that starts BE EF can have, from its command byte; ACK and NACK are tried for every command.
std::size_t candidate_lengths(std::uint8_t command, std::size_t (&out)[4]) noexcept {
    std::size_t n = 0;
    switch (command) {
        case command::START_STREAM:
        case kEventCode:
            out[n++] = kStreamFrameLength;
            break;
        case command::GET_SYNC_MODE:
            out[n++] = kSyncModeLength;
            break;
        case command::GET_STATUS:
            out[n++] = kStatusRecordLength;
            out[n++] = kStatusRecordLengthNoSoc;
            break;
        case command::GET_FW_VERSION:
            out[n++] = kFirmwareVersionLength;
            break;
        default:
            break;
    }
    out[n++] = kAckLength;
    out[n++] = kNackLength;
    return n;
}

// The typed reply for a candidate whose envelope is valid, or nothing when its bytes are not that kind.
std::optional<Reply> typed_reply(const std::uint8_t* frame, std::size_t length) {
    const std::uint8_t command = frame[3];
    try {
        if (length == kAckLength && frame[4] == kAckCode) return Reply{decode_ack(frame, length)};
        if (length == kNackLength && frame[4] == kNackCode) return Reply{decode_nack(frame, length)};
        if (command == command::START_STREAM && length == kStreamFrameLength) return Reply{decode_stream_frame(frame, length)};
        if (command == kEventCode && length == kStreamFrameLength && frame[2] == kEventAddress) {
            return Reply{decode_event_frame(frame, length)};
        }
        if (command == command::GET_SYNC_MODE && length == kSyncModeLength) return Reply{decode_sync_mode_reply(frame, length)};
        if (command == command::GET_STATUS && (length == kStatusRecordLength || length == kStatusRecordLengthNoSoc)) {
            return Reply{decode_status_record(frame, length)};
        }
        if (command == command::GET_FW_VERSION && length == kFirmwareVersionLength) {
            return Reply{decode_firmware_version(frame, length)};
        }
    } catch (const FrameError&) {
        return std::nullopt;
    }
    return std::nullopt;
}

}  // namespace

void ReplyDecoder::push(const std::uint8_t* data, std::size_t size, std::vector<Reply>& out) {
    buffer_.insert(buffer_.end(), data, data + size);
    const std::size_t npos = static_cast<std::size_t>(-1);
    std::size_t start = 0;  // bytes before start are used up
    for (;;) {
        std::size_t head = npos;
        for (std::size_t i = start; i + 1 < buffer_.size(); ++i) {
            if (buffer_[i] == kDeviceHeader0 && buffer_[i + 1] == kDeviceHeader1) {
                head = i;
                break;
            }
        }
        if (head == npos) {
            // No header: keep a trailing BE, which may be the first half of the next header.
            const std::size_t keep = (start < buffer_.size() && buffer_.back() == kDeviceHeader0) ? 1 : 0;
            const std::size_t end = buffer_.size() - keep;
            discarded_ += end - start;
            start = end;
            break;
        }
        discarded_ += head - start;
        start = head;
        if (buffer_.size() - start < 4) break;
        std::size_t lengths[4];
        const std::size_t count = candidate_lengths(buffer_[start + 3], lengths);
        bool undecided = false;
        bool found = false;
        for (std::size_t k = 0; k < count; ++k) {
            const std::size_t length = lengths[k];
            if (buffer_.size() - start < length) {
                undecided = true;  // a longer reply may still complete: wait for more bytes
                continue;
            }
            const std::uint8_t* candidate = buffer_.data() + start;
            if (!envelope_is_valid(candidate, length)) continue;
            std::optional<Reply> reply = typed_reply(candidate, length);
            if (!reply) continue;
            out.push_back(std::move(*reply));
            start += length;
            found = true;
            break;
        }
        if (found) continue;
        if (undecided) break;
        ++start;  // nothing valid starts here: drop one byte and look for the next header
        ++discarded_;
    }
    buffer_.erase(buffer_.begin(), buffer_.begin() + static_cast<std::ptrdiff_t>(start));
}

// ---- The stream in SI units ---------------------------------------------------------------------------------------

std::array<double, 2> plate_cop(double fx, double fy, double fz, double mx, double my, double min_fz_n,
                                double depth_m) noexcept {
    if (!(fz >= min_fz_n)) {
        const double nan = std::numeric_limits<double>::quiet_NaN();
        return {nan, nan};
    }
    return {(-my - depth_m * fx) / fz, (-mx + depth_m * fy) / fz};
}

SampleConverter::SampleConverter(double rate_hz, double cop_min_fz_n)
    : period_(rate_hz > 0 ? kTicksPerSecond / rate_hz : 0.0), cop_min_(cop_min_fz_n) {}

std::uint64_t SampleConverter::unwrap(std::uint32_t stamp) noexcept {
    // The wire stamp is uint32 and wraps after 4.97 days; a step back by more than half the range is a wrap.
    if (stamp < previous_wire_ && previous_wire_ - stamp > 0x80000000u) high_ += 0x100000000ull;
    previous_wire_ = stamp;
    return high_ + stamp;
}

void SampleConverter::push(const EventFrame& event, std::vector<Item>& out) {
    const std::uint64_t stamp = unwrap(event.time_stamp);
    Event item;
    // The edge lies offset_us after the start of its tick, so t is finer than the 0.1 ms stamp.
    item.t = static_cast<double>(stamp) / kTicksPerSecond + event.offset_us / 1e6;
    item.type = event.event_type;
    item.name = event_name(event.event_type);
    item.source = event.source;
    item.count = event.count;
    item.detail = event.detail;
    item.stamp = stamp;
    item.offset_us = event.offset_us;
    out.push_back(std::move(item));
}

void SampleConverter::push(const StreamFrame& frame, std::vector<Item>& out) {
    if (frame.is_placeholder()) {
        ++placeholders_;
        return;
    }
    const std::uint64_t stamp = unwrap(frame.time_stamp);
    const std::size_t plate = frame.platform_address;
    if (last_[plate]) {
        const std::uint64_t last = *last_[plate];
        const long double step = static_cast<long double>(stamp) - static_cast<long double>(last);
        if (step > 0 && period_ <= 0) {
            const std::uint64_t whole = stamp - last;
            learnt_[plate] = learnt_[plate] ? std::min(*learnt_[plate], whole) : whole;
        }
        const double period = period_ > 0 ? period_ : (learnt_[plate] ? static_cast<double>(*learnt_[plate]) : 0.0);
        if (period > 0 && step > kGapFactor * period) {
            Gap gap;
            gap.plate = static_cast<int>(plate);
            gap.start_t = static_cast<double>(last) / kTicksPerSecond;
            gap.end_t = static_cast<double>(stamp) / kTicksPerSecond;
            // Round half to even, as the other clients do, so every client counts the same samples missing.
            gap.missing = static_cast<long long>(std::nearbyint(static_cast<double>(step) / period)) - 1;
            ++gaps_;
            out.push_back(gap);
        }
    }
    last_[plate] = stamp;
    Sample sample;
    sample.t = static_cast<double>(stamp) / kTicksPerSecond;
    sample.plate = static_cast<int>(plate);
    sample.stamp = stamp;
    sample.raw = {frame.force_x, frame.force_y, frame.force_z, frame.moment_x, frame.moment_y, frame.moment_z};
    double* values[6] = {&sample.fx, &sample.fy, &sample.fz, &sample.mx, &sample.my, &sample.mz};
    for (std::size_t k = 0; k < 6; ++k) *values[k] = static_cast<double>(kStreamSign[k] * sample.raw[k]);
    const auto cop = plate_cop(sample.fx, sample.fy, sample.fz, sample.mx, sample.my, cop_min_);
    sample.cop_x = cop[0];
    sample.cop_y = cop[1];
    out.push_back(std::move(sample));
}

}  // namespace fdt
}  // namespace movetrics
