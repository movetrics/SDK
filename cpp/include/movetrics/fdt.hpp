// Movetrics FDT host protocol in C++17: CRC, request frames, the device reply decoder, GET_STATUS records and the
// conversion of the stream into SI units. No I/O here; fdt_client.hpp adds the serial and TCP links and the client.
//
// The protocol is the one the Python, TypeScript and MATLAB clients speak (docs/03 to docs/06, docs/19), and every
// rule below is checked against the shared byte vectors in vectors/ by cpp/tests/test_vectors.cpp.
//
//   Host request:  FE ED pa da cmd [payload] crc_lo crc_hi 04 04
//   Device reply:  BE EF pa cmd ...           crc_lo crc_hi 04 04
//   CRC-16/CCITT-FALSE over bytes 2 to n-5, stored low byte first.
//
// Apache-2.0. Copyright 2026 Movetrics.

#ifndef MOVETRICS_FDT_HPP
#define MOVETRICS_FDT_HPP

#include <array>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <stdexcept>
#include <string>
#include <variant>
#include <vector>

namespace movetrics {
namespace fdt {

inline constexpr const char* kLibraryVersion = "0.4.1";

using Bytes = std::vector<std::uint8_t>;

// ---- Errors -------------------------------------------------------------------------------------------------------

// Base class of the errors this library throws about the link and the protocol. A value out of range throws
// std::invalid_argument instead, before anything is sent.
class Error : public std::runtime_error {
public:
    using std::runtime_error::runtime_error;
};

// A frame could not be built or parsed. reason() is a short code shared with the other clients: crc_mismatch,
// bad_header, bad_end_marker, bad_length, bad_command, early_04_04_delimiter, too_long, unsupported_length,
// mixed_record_lengths, bad_platform_order. would_be() holds a frame the encoder refused to send.
class FrameError : public Error {
public:
    FrameError(std::string reason, const std::string& message, Bytes would_be = {});
    const std::string& reason() const noexcept { return reason_; }
    const Bytes& would_be() const noexcept { return would_be_; }

private:
    std::string reason_;
    Bytes would_be_;
};

// The command is not one this client sends (calibration, flash and firmware-update commands are never built).
class UnsupportedCommandError : public Error {
public:
    explicit UnsupportedCommandError(std::uint8_t command);
    std::uint8_t command() const noexcept { return command_; }

private:
    std::uint8_t command_;
};

// ---- CRC ----------------------------------------------------------------------------------------------------------

// CRC-16/CCITT-FALSE: initial value 0xFFFF, polynomial 0x1021, no reflection, no final XOR. Check value of
// "123456789" is 0x29B1.
std::uint16_t crc16_ccitt_false(const std::uint8_t* data, std::size_t size, std::uint16_t init = 0xFFFF) noexcept;
inline std::uint16_t crc16_ccitt_false(const Bytes& data) noexcept { return crc16_ccitt_false(data.data(), data.size()); }

// ---- Commands (docs/04) -------------------------------------------------------------------------------------------

namespace command {
inline constexpr std::uint8_t START_STREAM = 0x01;   // to FF/FF; no ACK, the stream starts
inline constexpr std::uint8_t STOP_STREAM = 0x05;    // to FF/00; ACK
inline constexpr std::uint8_t SET_FILTER = 0x1C;     // to 00/00; cutoff Hz, frames per second (u16 LE); ACK or NACK 3
inline constexpr std::uint8_t GET_STATUS = 0x22;     // to 00/00; one 85- or 86-byte record per address
inline constexpr std::uint8_t GET_FW_VERSION = 0x23; // to 00/00; 38-byte reply
inline constexpr std::uint8_t KEEP_ALIVE = 0x26;     // to 00/00; sleep interval in s (u16 LE); no reply
inline constexpr std::uint8_t SET_SYNC_MODE = 0x28;  // to 00/00; FDTs with a sync jack (1.2.8.24+); ACK, NACK 7 without
inline constexpr std::uint8_t GET_SYNC_MODE = 0x29;  // to 00/00; 26-byte reply, NACK 7 without a sync jack
}  // namespace command

// True for the eight commands above: the only codes encode_host_frame() builds.
bool is_implemented(std::uint8_t code) noexcept;
// The firmware's name of a command code ("GET_STATUS"), or "" for a code the firmware does not define.
const char* command_name(std::uint8_t code) noexcept;

inline constexpr std::uint8_t kBroadcastAddress = 0xFF;
inline constexpr std::size_t kMaxMessageLength = 320;  // the controller drops longer messages
inline constexpr std::uint8_t kAckCode = 0x06;
inline constexpr std::uint8_t kNackCode = 0x15;

// NACK error codes (docs/03).
namespace nack {
inline constexpr std::uint16_t PLATFORM_NOT_EXIST = 1;
inline constexpr std::uint16_t PLATFORM_NO_RESPONSE = 2;
inline constexpr std::uint16_t INVALID_PARAMETER = 3;
inline constexpr std::uint16_t SELF_TEST_FAILED = 4;
inline constexpr std::uint16_t WIFI_CONNECTION_FAILED = 5;
inline constexpr std::uint16_t WIFI_AP_START_FAILED = 6;
inline constexpr std::uint16_t UNKNOWN_COMMAND = 7;
inline constexpr std::uint16_t UNEFFECTIVE_COMMAND = 8;  // "not now": a firmware update, or another host owns the stream
inline constexpr std::uint16_t CRC = 9;
}  // namespace nack
// "ERR_INVALID_PARAMETER" for 3, "UNKNOWN" for a code the firmware does not define.
const char* nack_error_name(std::uint16_t code) noexcept;

// ---- Host request frames (docs/03) --------------------------------------------------------------------------------

// The frame for any command, with no checks beyond the byte ranges. Tests and simulators use it.
Bytes build_host_frame(std::uint8_t command, std::uint8_t address, std::uint8_t destination, const Bytes& payload = {});

// The frame to send. Throws UnsupportedCommandError for a command this client never sends, and FrameError
// early_04_04_delimiter (would_be() = the frame) when 04 04 appears before the end: the controller cuts a message at
// the first 04 04, so such a frame would arrive split. Example: KEEP_ALIVE 1028 s, whose payload is 04 04.
Bytes encode_host_frame(std::uint8_t command, std::uint8_t address, std::uint8_t destination, const Bytes& payload = {});

// The controller's side, for tests and simulators: the RX splitter cuts at the first 04 04 and drops messages longer
// than kMaxMessageLength; the parser resynchronises at the first FE ED and checks length, header, CRC and end.
class HostRxSplitter {
public:
    std::vector<Bytes> feed(const std::uint8_t* data, std::size_t size);
    std::vector<Bytes> feed(const Bytes& data) { return feed(data.data(), data.size()); }

private:
    Bytes buffer_;
    std::uint8_t previous_ = 0;
    bool overflow_ = false;
};

struct HostMessage {
    bool valid = false;
    std::string reason;  // shorter_than_9_bytes, bad_header, crc_mismatch or bad_end_marker when not valid
    std::uint8_t address = 0;
    std::uint8_t destination = 0;
    std::uint8_t command = 0;
    Bytes payload;
};
HostMessage parse_host_message(const Bytes& message);

// ---- Device replies (docs/03, docs/05, docs/06) -------------------------------------------------------------------

inline constexpr std::size_t kStreamFrameLength = 24;
inline constexpr std::size_t kAckLength = 9;
inline constexpr std::size_t kNackLength = 11;
inline constexpr std::size_t kFirmwareVersionLength = 38;
inline constexpr std::size_t kSyncModeLength = 26;
inline constexpr std::size_t kStatusRecordLength = 86;       // with batterySOC
inline constexpr std::size_t kStatusRecordLengthNoSoc = 85;  // the older layout without it
inline constexpr std::size_t kStatusMaxRecords = 5;          // the most a reply holds: the general record, then plates
inline constexpr std::uint8_t kEventAddress = 0xFD;          // event frames come from the controller itself
inline constexpr std::uint8_t kEventCode = 0x0E;

// One plate at one instant, as on the wire: the 0.1 ms stamp and six int16 values (N and N*m, wire signs).
struct StreamFrame {
    std::uint8_t platform_address = 0;  // 1, 2 (3, 4 on four-plate firmware)
    std::uint8_t command_code = command::START_STREAM;
    std::uint32_t time_stamp = 0;  // 0.1 ms ticks since START; 0 = placeholder sent right after START
    std::int16_t force_x = 0;
    std::int16_t force_y = 0;
    std::int16_t force_z = 0;
    std::int16_t moment_x = 0;
    std::int16_t moment_y = 0;
    std::int16_t moment_z = 0;

    bool is_placeholder() const noexcept { return time_stamp == 0; }
};

// A sync event from the controller (FDTs with a sync jack, after SET_SYNC_MODE asked for them). The edge lies
// offset_us after the start of tick time_stamp.
struct EventFrame {
    std::uint32_t time_stamp = 0;
    std::uint8_t event_type = 0;  // 1 sync_in_rise ... 10 arm_expired, see event_name()
    std::uint8_t source = 0;      // 0 for the sync jack, the plate for saturation
    std::uint32_t count = 0;
    std::int16_t offset_us = 0;
    std::uint16_t detail = 0;  // arm timeout (min), saturated channel mask, or frames dropped
    std::uint8_t mode = 0;     // the sync mode in force
};
// "sync_in_rise" for 1 ... "arm_expired" for 10, "unknown_<n>" otherwise.
std::string event_name(int event_type);

struct AckReply {
    std::uint8_t platform_address = 0;
    std::uint8_t command = 0;
};

struct NackReply {
    std::uint8_t platform_address = 0;
    std::uint8_t command = 0;
    std::uint16_t error_code = 0;
};

struct FirmwareVersion {
    std::uint8_t platform_address = 0;
    std::string stm32;  // the controller firmware, "1.2.8.20"
    std::string esp32;  // the Bluetooth bridge firmware
};

struct StatusRecord {
    std::uint8_t platform_address = 0;  // 0 = the general record, then one per detected plate
    std::uint8_t command_code = command::GET_STATUS;
    std::uint32_t error_flags = 0;
    std::int8_t temperature = 0;
    std::string serial_params;  // "1500000,8,N,1"
    std::string wifi_ssid;
    std::array<std::uint8_t, 4> wifi_ip{};
    std::array<std::uint8_t, 4> wifi_mask{};
    std::array<std::uint8_t, 4> wifi_gw{};
    std::uint32_t cache_frames = 0;
    std::uint16_t calibration_factor_x = 0;
    std::uint16_t calibration_factor_y = 0;
    std::uint16_t calibration_factor_z = 0;
    std::optional<std::uint8_t> battery_soc;  // only in the 86-byte record; 255 = not measured
    Bytes raw;
};

struct Status {
    std::vector<StatusRecord> records;  // wire order: address 0 first, then plates in increasing order
    std::string length_class;           // "85", "86", or "86x3" for three 86-byte records
};

struct SyncModeReply {
    std::uint8_t mode = 0;
    std::uint16_t pulse_period_ms = 0;
    std::uint8_t pulse_width_ms = 0;
    std::uint8_t debounce_ticks = 0;
    std::uint8_t arm_timeout_min = 0;
    std::uint8_t state = 0;  // 0x01 armed, 0x02 restored, 0x04 saved, 0x08 SYNC IN high, 0x10 SYNC OUT high, 0x20 streaming
    std::uint8_t contract = 0;
    std::uint32_t edges_in = 0;
    std::uint32_t edges_out = 0;
    std::uint16_t overflows = 0;
};

// Wrap a reply body (pa, cmd, ...) in BE EF, its CRC and 04 04. Tests and simulators use it.
Bytes build_device_frame(const Bytes& body);
// True when a device frame has BE EF, 04 04 and a matching CRC (at least 9 bytes).
bool envelope_is_valid(const std::uint8_t* frame, std::size_t size) noexcept;

// Decoders for one whole frame each. They throw FrameError (bad_length, bad_header, bad_end_marker, crc_mismatch,
// bad_command) for anything else.
StreamFrame decode_stream_frame(const std::uint8_t* frame, std::size_t size);
Bytes encode_stream_frame(const StreamFrame& frame);
EventFrame decode_event_frame(const std::uint8_t* frame, std::size_t size);
Bytes encode_event_frame(const EventFrame& event);
AckReply decode_ack(const std::uint8_t* frame, std::size_t size);
NackReply decode_nack(const std::uint8_t* frame, std::size_t size);
FirmwareVersion decode_firmware_version(const std::uint8_t* frame, std::size_t size);
SyncModeReply decode_sync_mode_reply(const std::uint8_t* frame, std::size_t size);
StatusRecord decode_status_record(const std::uint8_t* frame, std::size_t size);
// A whole GET_STATUS reply: 1 to 5 records, all 85 or all 86 bytes, address 0 first and plates in increasing order.
Status parse_status(const Bytes& reply);

using Reply = std::variant<StreamFrame, EventFrame, AckReply, NackReply, FirmwareVersion, StatusRecord, SyncModeReply>;

// Splits the device byte stream into replies. A frame is found by its BE EF header, its command byte and its length,
// and accepted only when its 04 04 end and CRC match; 04 04 never cuts the stream, because it can occur inside a
// frame. Bytes that start no valid frame are dropped one at a time and counted. Chunk boundaries do not matter.
class ReplyDecoder {
public:
    // Appends the replies completed by these bytes to out, in order.
    void push(const std::uint8_t* data, std::size_t size, std::vector<Reply>& out);
    std::uint64_t discarded_bytes() const noexcept { return discarded_; }
    void reset() noexcept { buffer_.clear(); }

private:
    Bytes buffer_;
    std::uint64_t discarded_ = 0;
};

// ---- The stream in SI units (docs/19) ----------------------------------------------------------------------------

inline constexpr int kTicksPerSecond = 10000;
inline constexpr double kMomentReferenceDepthM = 0.030;  // the moments refer to a point 30 mm below the top surface
inline constexpr double kCopMinFzN = 50.0;               // no centre of pressure below this vertical force
inline constexpr double kGapFactor = 1.5;                // a step longer than 1.5 periods is a gap
// Plate-frame value = sign x wire value (the Studio sign map: Fy and Mx change sign), for fx fy fz mx my mz.
inline constexpr std::array<int, 6> kStreamSign{1, -1, 1, -1, 1, 1};

// One plate at one instant: t in s from the FDT clock, forces in N, moments in N*m about the reference 30 mm below
// the top surface, centre of pressure in m from the plate centre (NaN below kCopMinFzN), all in the plate frame.
struct Sample {
    double t = 0;
    int plate = 0;
    double fx = 0, fy = 0, fz = 0, mx = 0, my = 0, mz = 0;
    double cop_x = 0, cop_y = 0;
    std::uint64_t stamp = 0;                 // unwrapped 0.1 ms ticks
    std::array<std::int16_t, 6> raw{};      // the wire values
};

struct Event {
    double t = 0;
    int type = 0;
    std::string name;
    int source = 0;
    std::uint32_t count = 0;
    std::uint16_t detail = 0;
    std::uint64_t stamp = 0;
    int offset_us = 0;
};

// A hole in one plate's stream: no sample between start_t and end_t, `missing` whole periods lost.
struct Gap {
    int plate = 0;
    double start_t = 0;
    double end_t = 0;
    long long missing = 0;
};

using Item = std::variant<Sample, Event, Gap>;

// (cop_x, cop_y) in m from the plate centre, plate frame; NaN, NaN below min_fz_n.
std::array<double, 2> plate_cop(double fx, double fy, double fz, double mx, double my,
                                double min_fz_n = kCopMinFzN, double depth_m = kMomentReferenceDepthM) noexcept;

// Wire frames in, Samples, Events and Gaps out. Make a new converter after every START: the stamp restarts at 0.
// rate_hz is the frames per second per plate set with SET_FILTER; 0 learns the period as the smallest step per plate.
class SampleConverter {
public:
    explicit SampleConverter(double rate_hz = 0.0, double cop_min_fz_n = kCopMinFzN);
    // Nothing for a placeholder; a Gap before the first sample after a hole.
    void push(const StreamFrame& frame, std::vector<Item>& out);
    void push(const EventFrame& event, std::vector<Item>& out);
    std::uint64_t placeholders() const noexcept { return placeholders_; }
    std::uint64_t gaps() const noexcept { return gaps_; }

private:
    std::uint64_t unwrap(std::uint32_t stamp) noexcept;

    double period_ = 0.0;  // ticks; 0 = learn it
    double cop_min_;
    std::array<std::optional<std::uint64_t>, 256> last_{};
    std::array<std::optional<std::uint64_t>, 256> learnt_{};
    std::uint64_t high_ = 0;
    std::uint32_t previous_wire_ = 0;
    std::uint64_t placeholders_ = 0;
    std::uint64_t gaps_ = 0;
};

}  // namespace fdt
}  // namespace movetrics

#endif  // MOVETRICS_FDT_HPP
