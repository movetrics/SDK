// Movetrics FDT client in C++17: the USB serial and TCP links, and a client that sends the eight commands of the
// host protocol and reads the stream. Windows (MSVC, MinGW-w64), Linux and macOS. See fdt.hpp for the protocol.
//
//     auto fdt = movetrics::fdt::Client(movetrics::fdt::open_link("COM3"));   // or "tcp:127.0.0.1:7800"
//     fdt.set_rate(1000, 0);                    // frames per second per plate, low-pass off
//     fdt.start_stream();
//     for (auto& item : fdt.poll(100)) { ... }  // Sample, Event or Gap, in arrival order
//     fdt.stop_stream();
//
// One thread uses a Client: the commands and poll() share the link. Call poll() often enough to keep up with the
// stream (two plates at 2,000 frames per second are 96 kB/s); frames that arrive while a command waits for its
// reply are queued and come out of the next poll().
//
// Apache-2.0. Copyright 2026 Movetrics.

#ifndef MOVETRICS_FDT_CLIENT_HPP
#define MOVETRICS_FDT_CLIENT_HPP

#include "movetrics/fdt.hpp"

#include <cstdint>
#include <deque>
#include <memory>
#include <optional>
#include <string>
#include <variant>
#include <vector>

namespace movetrics {
namespace fdt {

// The link failed, closed, or could not be opened.
class TransportError : public Error {
public:
    using Error::Error;
};

// No reply arrived in time.
class TimeoutError : public Error {
public:
    using Error::Error;
};

// The controller refused a command with NACK. error_code() is one of nack::..., error_name() its firmware name.
class NackError : public Error {
public:
    NackError(std::uint8_t command, std::uint16_t error_code, const std::string& hint = "");
    std::uint8_t command() const noexcept { return command_; }
    std::uint16_t error_code() const noexcept { return error_code_; }
    const char* error_name() const noexcept { return nack_error_name(error_code_); }

private:
    std::uint8_t command_;
    std::uint16_t error_code_;
};

// ---- Links --------------------------------------------------------------------------------------------------------

// A duplex byte link to the FDT. Chunk boundaries carry no meaning.
class Transport {
public:
    virtual ~Transport() = default;
    // Sends every byte or throws TransportError.
    virtual void write(const std::uint8_t* data, std::size_t size) = 0;
    // Returns up to capacity bytes as soon as any are there, waiting at most timeout_ms for the first one; 0 when
    // none came. Throws TransportError when the link is gone.
    virtual std::size_t read(std::uint8_t* buffer, std::size_t capacity, int timeout_ms) = 0;
    virtual void close() noexcept = 0;
    virtual std::string name() const = 0;
};

inline constexpr unsigned kDefaultBaud = 1500000;  // the FDT's USB serial line: 1,500,000 baud, 8N1, no flow control

// The FDT's USB serial port (FTDI FT232R): "COM3" on Windows (COM10 and above work too), "/dev/ttyUSB0" on Linux,
// "/dev/cu.usbserial-XXXX" on macOS. DTR and RTS stay low, as in the other Movetrics clients.
std::unique_ptr<Transport> open_serial(const std::string& port, unsigned baud = kDefaultBaud);

// A TCP connection: the SDK's simulator (`movetrics-fdt simulate --tcp 7800`) or a serial-to-TCP bridge.
std::unique_ptr<Transport> open_tcp(const std::string& host, unsigned short port, int connect_timeout_ms = 5000);

// "tcp:HOST:PORT" opens TCP, anything else names a serial port.
std::unique_ptr<Transport> open_link(const std::string& where);

// ---- Client -------------------------------------------------------------------------------------------------------

inline constexpr int kMinRateHz = 50;          // frames per second per plate
inline constexpr int kMaxRateHz = 2000;        // 1,000 with four plates: the USB line carries about 150 kB/s
inline constexpr int kDefaultCutoffHz = 50;    // the FDT's low-pass after a reset
inline constexpr int kDefaultKeepAliveS = 600; // the FDT's sleep interval after a reset

// Bits of SET_SYNC_MODE (FDTs with a sync jack). MASTER_OUT and PULSE_TRAIN exclude each other.
namespace sync_mode {
inline constexpr std::uint8_t OFF = 0x00;
inline constexpr std::uint8_t START_ON_RISE = 0x01;      // START arms; a rising edge on SYNC IN starts the stream
inline constexpr std::uint8_t STOP_ON_FALL = 0x02;       // a falling edge on SYNC IN stops it
inline constexpr std::uint8_t MASTER_OUT = 0x04;         // SYNC OUT is high while the stream runs
inline constexpr std::uint8_t EVENT_FRAMES = 0x08;       // every SYNC edge arrives as an event frame in the stream
inline constexpr std::uint8_t PULSE_TRAIN = 0x10;        // SYNC OUT pulses every pulse_period_ms while streaming
inline constexpr std::uint8_t SATURATION_EVENTS = 0x20;  // an event when a channel clips, and when it recovers
}  // namespace sync_mode

struct ClientOptions {
    int reply_timeout_ms = 2000;    // wait for a reply to a command
    int record_gap_ms = 200;        // GET_STATUS: quiet time after the last record
    int start_check_ms = 250;       // START sends no ACK: watch this long for a NACK
    std::size_t queue_limit = 65536;  // stream frames held for poll(); beyond it the oldest is dropped and counted
};

// A frame of the stream as it came: wire values.
using Record = std::variant<StreamFrame, EventFrame>;

class Client {
public:
    explicit Client(std::unique_ptr<Transport> link, ClientOptions options = {});
    // Stops a stream this client started (best effort) and closes the link.
    ~Client();
    Client(const Client&) = delete;
    Client& operator=(const Client&) = delete;
    Client(Client&&) noexcept;
    Client& operator=(Client&&) noexcept;

    // GET_FW_VERSION: the controller and bridge firmware versions.
    FirmwareVersion firmware_version();
    // GET_STATUS: the general record and one record per detected plate.
    Status status();
    // SET_FILTER: frames per second per plate (50 to 2,000) and the low-pass cutoff (0 = off, else 1 to 255 Hz and
    // below half the rate). The FDT keeps it in RAM only, so set it after every connect. Only with the stream
    // stopped; refused (Error, nothing sent) unless GET_FW_VERSION reports Movetrics firmware 1.2.8.0 or later,
    // because older firmware reads 0x1C differently.
    void set_rate(int frames_per_second, int cutoff_hz = kDefaultCutoffHz);
    // START_STREAM: the FDT answers no ACK; a NACK within start_check_ms throws NackError.
    void start_stream();
    // STOP_STREAM: waits for the ACK. Frames sent before it stay queued for poll().
    void stop_stream();
    // KEEP_ALIVE: the sleep interval in s (1 to 65,535). No reply. 0 would turn the sleep off and is refused.
    void keep_alive(int seconds = kDefaultKeepAliveS);
    // SET_SYNC_MODE (sync jack, FDT 1.2.8.24+): mode bits from sync_mode, then 0 for any value keeps its default
    // (1,000 ms period, 5 ms width, 0.5 ms debounce, 30 min arm timeout). Throws Error when the FDT has no sync jack.
    void set_sync_mode(std::uint8_t mode, std::uint16_t pulse_period_ms = 0, std::uint8_t pulse_width_ms = 0,
                       std::uint8_t debounce_ticks = 0, std::uint8_t arm_timeout_min = 0);
    // GET_SYNC_MODE: the sync settings and counters, or nothing when this FDT has no sync jack (NACK 7).
    std::optional<SyncModeReply> get_sync_mode();

    // The stream in SI units: Samples, Events and Gaps in arrival order, placeholders dropped. Waits up to
    // timeout_ms when nothing is queued. A new converter starts with every start_stream().
    std::vector<Item> poll(int timeout_ms);
    // The stream as wire frames (stream and event frames), for code that converts itself.
    std::vector<Record> read_records(int timeout_ms);

    bool streaming() const noexcept { return streaming_; }
    int rate_hz() const noexcept { return rate_hz_; }  // set by set_rate(); 0 before
    std::uint64_t dropped_frames() const noexcept { return dropped_frames_; }
    std::uint64_t discarded_bytes() const noexcept { return decoder_.discarded_bytes(); }
    // Of the current stream: placeholders dropped (one per plate after START) and gaps found.
    std::uint64_t placeholders() const noexcept { return converter_ ? converter_->placeholders() : 0; }
    std::uint64_t gaps() const noexcept { return converter_ ? converter_->gaps() : 0; }
    const std::string& link_name() const noexcept { return link_name_; }
    void close() noexcept;

private:
    using Clock = std::uint64_t;  // milliseconds of a steady clock
    void require_link() const;
    void send(const Bytes& frame);
    // Reads once from the link (waiting up to timeout_ms) and sorts what it decodes: stream and event frames go to
    // records_, every other reply to replies_. Returns the number of bytes read.
    std::size_t pump(int timeout_ms);
    // Reads what the link holds now; when no record is queued, waits up to timeout_ms for one.
    void fill(int timeout_ms);
    // The next reply that is not a stream or event frame, or nothing when the deadline passes first.
    std::optional<Reply> next_reply(Clock deadline);
    // Sends a command that the controller answers with ACK or NACK. Returns the NACK, or nothing for the ACK.
    std::optional<NackReply> exchange(std::uint8_t command, const Bytes& frame);
    void queue(Record record);
    NackError nack_error(const NackReply& reply) const;

    std::unique_ptr<Transport> link_;
    ClientOptions options_;
    std::string link_name_;
    std::string link_error_;  // why the link failed; the queued records are still delivered first
    Bytes chunk_;
    ReplyDecoder decoder_;
    std::deque<Record> records_;
    std::deque<Reply> replies_;
    std::optional<SampleConverter> converter_;
    // start_stream() begins a new converter, but records of the previous stream may still be queued: they are
    // converted first, by the converter of their own stream.
    std::size_t restart_after_ = 0;
    bool restart_pending_ = false;
    bool streaming_ = false;
    int rate_hz_ = 0;
    std::uint64_t dropped_frames_ = 0;
};

// Milliseconds since an arbitrary start, from a steady clock.
std::uint64_t steady_ms();

}  // namespace fdt
}  // namespace movetrics

#endif  // MOVETRICS_FDT_CLIENT_HPP
