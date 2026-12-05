// The FDT client: the eight commands of the host protocol and the stream, over any Transport. See fdt_client.hpp.
// The behaviour follows the Python client (python/movetrics_fdt/client.py) rule for rule: the same timeouts, the
// same refusals before anything is sent, the same NACK hints.
//
// Apache-2.0. Copyright 2026 Movetrics.

#include "movetrics/fdt_client.hpp"

#include <algorithm>
#include <array>
#include <chrono>
#include <iterator>
#include <stdexcept>
#include <thread>
#include <utility>

namespace movetrics {
namespace fdt {

namespace {

constexpr std::size_t kReadChunk = 1 << 16;
constexpr std::size_t kReplyQueueLimit = 256;  // replies nobody waits for are dropped beyond this, oldest first
// The firmware team's tools leave 100 ms between SET_FILTER and START: the controller rebuilds its filter then.
constexpr int kSetRateSettleMs = 100;
// SET_FILTER means cutoff and rate only on Movetrics firmware from 1.2.8.0; older and vendor firmware read 0x1C
// differently, so set_rate() asks the version first.
constexpr std::array<long, 4> kMinSetFilterFirmware{1, 2, 8, 0};
// NACK 8 to START or STOP: from firmware 1.2.8.28 a stream belongs to the port that started it, and the other port
// may only ask questions; a firmware update gets the same answer.
constexpr const char* kStreamNotNowHint =
    "another host on the FDT's other port (USB or Bluetooth) may own the stream, and only it can stop it; "
    "or a firmware update is running";

std::string hex2(std::uint8_t value) {
    const char* digits = "0123456789ABCDEF";
    return {digits[value >> 4], digits[value & 0x0F]};
}

// The four leading numbers of a version string ("1.2.8.20" or "1.2.8.20-rc1"), or nothing.
std::optional<std::array<long, 4>> leading_version(const std::string& text) {
    std::array<long, 4> parts{};
    std::size_t at = 0;
    for (std::size_t k = 0; k < parts.size(); ++k) {
        if (k > 0) {
            if (at >= text.size() || text[at] != '.') return std::nullopt;
            ++at;
        }
        const std::size_t begin = at;
        long value = 0;
        while (at < text.size() && text[at] >= '0' && text[at] <= '9' && at - begin < 9) {
            value = value * 10 + (text[at] - '0');
            ++at;
        }
        if (at == begin) return std::nullopt;
        parts[k] = value;
    }
    return parts;
}

std::string ms_text(int ms) { return std::to_string(ms) + " ms"; }

}  // namespace

std::uint64_t steady_ms() {
    using namespace std::chrono;
    return static_cast<std::uint64_t>(duration_cast<milliseconds>(steady_clock::now().time_since_epoch()).count());
}

NackError::NackError(std::uint8_t command, std::uint16_t error_code, const std::string& hint)
    : Error([&] {
          std::string text = "controller NACK " + std::to_string(error_code) + " (" + nack_error_name(error_code) +
                             ") for command 0x" + hex2(command);
          return hint.empty() ? text : text + ": " + hint;
      }()),
      command_(command),
      error_code_(error_code) {}

// ---- Life cycle ---------------------------------------------------------------------------------------------------

Client::Client(std::unique_ptr<Transport> link, ClientOptions options)
    : link_(std::move(link)), options_(options), chunk_(kReadChunk) {
    if (!link_) throw TransportError("no link: open one with open_link(), open_serial() or open_tcp()");
    link_name_ = link_->name();
    options_.reply_timeout_ms = std::max(options_.reply_timeout_ms, 1);
    options_.record_gap_ms = std::max(options_.record_gap_ms, 1);
    options_.start_check_ms = std::max(options_.start_check_ms, 0);
    options_.queue_limit = std::max<std::size_t>(options_.queue_limit, 1);
}

Client::~Client() {
    if (link_ && streaming_ && link_error_.empty()) {
        try {
            stop_stream();
        } catch (...) {
            // Best effort: a destructor must not throw, and the link may already be gone.
        }
    }
    close();
}

Client::Client(Client&& other) noexcept
    : link_(std::move(other.link_)),
      options_(other.options_),
      link_name_(std::move(other.link_name_)),
      link_error_(std::move(other.link_error_)),
      chunk_(std::move(other.chunk_)),
      decoder_(std::move(other.decoder_)),
      records_(std::move(other.records_)),
      replies_(std::move(other.replies_)),
      converter_(std::move(other.converter_)),
      restart_after_(other.restart_after_),
      restart_pending_(other.restart_pending_),
      streaming_(other.streaming_),
      rate_hz_(other.rate_hz_),
      dropped_frames_(other.dropped_frames_) {
    other.streaming_ = false;
}

Client& Client::operator=(Client&& other) noexcept {
    if (this != &other) {
        if (link_ && streaming_ && link_error_.empty()) {
            try {
                stop_stream();
            } catch (...) {
            }
        }
        close();
        link_ = std::move(other.link_);
        options_ = other.options_;
        link_name_ = std::move(other.link_name_);
        link_error_ = std::move(other.link_error_);
        chunk_ = std::move(other.chunk_);
        decoder_ = std::move(other.decoder_);
        records_ = std::move(other.records_);
        replies_ = std::move(other.replies_);
        converter_ = std::move(other.converter_);
        restart_after_ = other.restart_after_;
        restart_pending_ = other.restart_pending_;
        streaming_ = other.streaming_;
        rate_hz_ = other.rate_hz_;
        dropped_frames_ = other.dropped_frames_;
        other.streaming_ = false;
    }
    return *this;
}

void Client::close() noexcept {
    if (link_) {
        link_->close();
        link_.reset();
    }
    streaming_ = false;
}

// ---- Commands -----------------------------------------------------------------------------------------------------

FirmwareVersion Client::firmware_version() {
    const Bytes frame = encode_host_frame(command::GET_FW_VERSION, 0x00, 0x00);
    replies_.clear();
    send(frame);
    const Clock deadline = steady_ms() + static_cast<Clock>(options_.reply_timeout_ms);
    for (;;) {
        std::optional<Reply> reply = next_reply(deadline);
        if (!reply) throw TimeoutError("no GET_FW_VERSION reply within " + ms_text(options_.reply_timeout_ms));
        if (const auto* version = std::get_if<FirmwareVersion>(&*reply)) return *version;
        const auto* nack = std::get_if<NackReply>(&*reply);
        if (nack && nack->command == command::GET_FW_VERSION) throw nack_error(*nack);
    }
}

Status Client::status() {
    const Bytes frame = encode_host_frame(command::GET_STATUS, 0x00, 0x00);
    replies_.clear();
    send(frame);
    // Up to reply_timeout_ms for the first record; then the others follow, each within record_gap_ms of the last.
    std::vector<StatusRecord> records;
    const Clock first_deadline = steady_ms() + static_cast<Clock>(options_.reply_timeout_ms);
    while (records.empty()) {
        std::optional<Reply> reply = next_reply(first_deadline);
        if (!reply) throw TimeoutError("no GET_STATUS reply within " + ms_text(options_.reply_timeout_ms));
        if (auto* record = std::get_if<StatusRecord>(&*reply)) {
            records.push_back(std::move(*record));
            continue;
        }
        const auto* nack = std::get_if<NackReply>(&*reply);
        if (nack && nack->command == command::GET_STATUS) throw nack_error(*nack);
    }
    const Clock overall = steady_ms() + static_cast<Clock>(options_.reply_timeout_ms);
    Clock quiet = steady_ms() + static_cast<Clock>(options_.record_gap_ms);
    while (records.size() < kStatusMaxRecords) {
        std::optional<Reply> reply = next_reply(std::min(quiet, overall));
        if (!reply) break;
        if (auto* record = std::get_if<StatusRecord>(&*reply)) {
            records.push_back(std::move(*record));
            quiet = steady_ms() + static_cast<Clock>(options_.record_gap_ms);
        }
    }
    Bytes joined;
    for (const StatusRecord& record : records) joined.insert(joined.end(), record.raw.begin(), record.raw.end());
    return parse_status(joined);
}

void Client::set_rate(int frames_per_second, int cutoff_hz) {
    if (frames_per_second < kMinRateHz || frames_per_second > kMaxRateHz) {
        throw std::invalid_argument("frames_per_second must be " + std::to_string(kMinRateHz) + " to " +
                                    std::to_string(kMaxRateHz) + ", got " + std::to_string(frames_per_second));
    }
    if (cutoff_hz < 0 || cutoff_hz > 255 || (cutoff_hz != 0 && cutoff_hz * 2 >= frames_per_second)) {
        throw std::invalid_argument("cutoff_hz must be 0 (off) or 1 to 255 and below half the rate, got " +
                                    std::to_string(cutoff_hz));
    }
    if (streaming_) throw Error("stop the stream before set_rate(); the controller rebuilds its filter between streams");
    const Bytes payload{static_cast<std::uint8_t>(cutoff_hz), static_cast<std::uint8_t>(frames_per_second & 0xFF),
                        static_cast<std::uint8_t>(frames_per_second >> 8)};
    // Built before anything is sent: a rate whose bytes are 04 04 (1028) throws FrameError here.
    const Bytes frame = encode_host_frame(command::SET_FILTER, 0x00, 0x00, payload);
    const FirmwareVersion version = firmware_version();
    const std::optional<std::array<long, 4>> parts = leading_version(version.stm32);
    if (!parts || *parts < kMinSetFilterFirmware) {
        throw Error("set_rate needs Movetrics firmware 1.2.8.0 or later; the controller reports '" + version.stm32 + "'");
    }
    if (const std::optional<NackReply> nack = exchange(command::SET_FILTER, frame)) throw nack_error(*nack);
    rate_hz_ = frames_per_second;
    std::this_thread::sleep_for(std::chrono::milliseconds(kSetRateSettleMs));
}

void Client::start_stream() {
    require_link();
    if (streaming_) throw Error("the stream is already started by this client; call stop_stream() first");
    const Bytes frame = encode_host_frame(command::START_STREAM, kBroadcastAddress, kBroadcastAddress);
    replies_.clear();
    send(frame);
    streaming_ = true;
    restart_after_ = records_.size();
    restart_pending_ = true;
    // START has no ACK: the stream is running unless a NACK comes within start_check_ms.
    const Clock deadline = steady_ms() + static_cast<Clock>(options_.start_check_ms);
    while (std::optional<Reply> reply = next_reply(deadline)) {
        const auto* nack = std::get_if<NackReply>(&*reply);
        if (nack && nack->command == command::START_STREAM) {
            streaming_ = false;
            throw nack_error(*nack);
        }
    }
}

void Client::stop_stream() {
    const Bytes frame = encode_host_frame(command::STOP_STREAM, kBroadcastAddress, 0x00);
    // The controller sends the ACK before it clears the stream, so frames sent before it stay queued for poll().
    if (const std::optional<NackReply> nack = exchange(command::STOP_STREAM, frame)) throw nack_error(*nack);
    streaming_ = false;
}

void Client::keep_alive(int seconds) {
    if (seconds < 1 || seconds > 0xFFFF) {
        throw std::invalid_argument("keep_alive takes 1 to 65535 s, got " + std::to_string(seconds));
    }
    const Bytes frame = encode_host_frame(command::KEEP_ALIVE, 0x00, 0x00,
                                          {static_cast<std::uint8_t>(seconds & 0xFF),
                                           static_cast<std::uint8_t>(seconds >> 8)});
    send(frame);  // no reply
}

void Client::set_sync_mode(std::uint8_t mode, std::uint16_t pulse_period_ms, std::uint8_t pulse_width_ms,
                           std::uint8_t debounce_ticks, std::uint8_t arm_timeout_min) {
    if ((mode & sync_mode::MASTER_OUT) && (mode & sync_mode::PULSE_TRAIN)) {
        throw std::invalid_argument("MASTER_OUT and PULSE_TRAIN exclude each other (the firmware answers NACK 3)");
    }
    if (streaming_) throw Error("stop the stream before set_sync_mode()");
    const Bytes payload{mode,
                        static_cast<std::uint8_t>(pulse_period_ms & 0xFF),
                        static_cast<std::uint8_t>(pulse_period_ms >> 8),
                        pulse_width_ms,
                        debounce_ticks,
                        arm_timeout_min};
    const Bytes frame = encode_host_frame(command::SET_SYNC_MODE, 0x00, 0x00, payload);
    const std::optional<NackReply> nack = exchange(command::SET_SYNC_MODE, frame);
    if (!nack) return;
    if (nack->error_code == nack::UNKNOWN_COMMAND) {
        throw Error("this FDT has no sync modes (it answered 'unknown command'): they need firmware 1.2.8.24 or later "
                    "on an FDT with the sync jack");
    }
    if (nack->error_code == nack::UNEFFECTIVE_COMMAND) {
        throw Error("the FDT refused the sync mode while a stream runs or waits for its trigger; stop it first");
    }
    throw nack_error(*nack);
}

std::optional<SyncModeReply> Client::get_sync_mode() {
    const Bytes frame = encode_host_frame(command::GET_SYNC_MODE, 0x00, 0x00);
    replies_.clear();
    send(frame);
    const Clock deadline = steady_ms() + static_cast<Clock>(options_.reply_timeout_ms);
    for (;;) {
        std::optional<Reply> reply = next_reply(deadline);
        if (!reply) throw TimeoutError("no GET_SYNC_MODE reply within " + ms_text(options_.reply_timeout_ms));
        if (const auto* settings = std::get_if<SyncModeReply>(&*reply)) return *settings;
        const auto* nack = std::get_if<NackReply>(&*reply);
        if (nack && nack->command == command::GET_SYNC_MODE) {
            if (nack->error_code == nack::UNKNOWN_COMMAND) return std::nullopt;  // no sync jack
            throw nack_error(*nack);
        }
    }
}

// ---- The stream ---------------------------------------------------------------------------------------------------

std::vector<Item> Client::poll(int timeout_ms) {
    fill(timeout_ms);
    std::vector<Item> out;
    while (!records_.empty()) {
        if (restart_pending_ && restart_after_ == 0) {
            converter_.emplace(static_cast<double>(rate_hz_));
            restart_pending_ = false;
        }
        if (!converter_) converter_.emplace(static_cast<double>(rate_hz_));
        std::visit([this, &out](const auto& record) { converter_->push(record, out); }, records_.front());
        records_.pop_front();
        if (restart_pending_ && restart_after_ > 0) --restart_after_;
    }
    if (restart_pending_ && restart_after_ == 0) {
        // Everything of the previous stream is out: the next record starts the new one.
        converter_.emplace(static_cast<double>(rate_hz_));
        restart_pending_ = false;
    }
    return out;
}

std::vector<Record> Client::read_records(int timeout_ms) {
    fill(timeout_ms);
    std::vector<Record> out(std::make_move_iterator(records_.begin()), std::make_move_iterator(records_.end()));
    records_.clear();
    if (restart_pending_) {
        converter_.emplace(static_cast<double>(rate_hz_));
        restart_pending_ = false;
        restart_after_ = 0;
    }
    return out;
}

// ---- Plumbing -----------------------------------------------------------------------------------------------------

void Client::require_link() const {
    if (!link_) throw TransportError("the client is closed");
    if (!link_error_.empty()) throw TransportError(link_error_);
}

void Client::send(const Bytes& frame) {
    require_link();
    try {
        link_->write(frame.data(), frame.size());
    } catch (const TransportError& error) {
        link_error_ = error.what();
        throw;
    }
}

std::size_t Client::pump(int timeout_ms) {
    require_link();
    std::size_t got = 0;
    try {
        got = link_->read(chunk_.data(), chunk_.size(), std::max(timeout_ms, 0));
    } catch (const TransportError& error) {
        link_error_ = error.what();
        throw;
    }
    if (got == 0) return 0;
    std::vector<Reply> replies;
    decoder_.push(chunk_.data(), got, replies);
    for (Reply& reply : replies) {
        if (auto* frame = std::get_if<StreamFrame>(&reply)) {
            queue(*frame);
        } else if (auto* event = std::get_if<EventFrame>(&reply)) {
            queue(*event);  // events belong to the stream: they stay in order with the frames around them
        } else {
            if (replies_.size() >= kReplyQueueLimit) replies_.pop_front();
            replies_.push_back(std::move(reply));
        }
    }
    return got;
}

void Client::fill(int timeout_ms) {
    try {
        // Take what the driver holds now; a short read means its buffer is empty.
        for (int reads = 0; reads < 16; ++reads) {
            if (pump(0) < chunk_.size()) break;
        }
        if (!records_.empty() || timeout_ms <= 0) return;
        const Clock deadline = steady_ms() + static_cast<Clock>(timeout_ms);
        for (;;) {
            const Clock now = steady_ms();
            if (!records_.empty() || now >= deadline) return;
            pump(static_cast<int>(deadline - now));
        }
    } catch (const TransportError&) {
        // The link is gone: hand out what is queued first; the next call reports the failure.
        if (records_.empty()) throw;
    }
}

std::optional<Reply> Client::next_reply(Clock deadline) {
    for (;;) {
        if (!replies_.empty()) {
            Reply reply = std::move(replies_.front());
            replies_.pop_front();
            return reply;
        }
        const Clock now = steady_ms();
        if (now >= deadline) return std::nullopt;
        pump(static_cast<int>(deadline - now));
    }
}

std::optional<NackReply> Client::exchange(std::uint8_t code, const Bytes& frame) {
    replies_.clear();
    send(frame);
    const Clock deadline = steady_ms() + static_cast<Clock>(options_.reply_timeout_ms);
    for (;;) {
        std::optional<Reply> reply = next_reply(deadline);
        if (!reply) {
            throw TimeoutError(std::string("no ACK for ") + command_name(code) + " within " +
                               ms_text(options_.reply_timeout_ms));
        }
        const auto* ack = std::get_if<AckReply>(&*reply);
        if (ack && ack->command == code) return std::nullopt;
        const auto* nack = std::get_if<NackReply>(&*reply);
        if (nack && nack->command == code) return *nack;
    }
}

void Client::queue(Record record) {
    if (records_.size() >= options_.queue_limit) {
        records_.pop_front();
        ++dropped_frames_;
        if (restart_pending_ && restart_after_ > 0) --restart_after_;
    }
    records_.push_back(std::move(record));
}

NackError Client::nack_error(const NackReply& reply) const {
    const bool stream_command = reply.command == command::START_STREAM || reply.command == command::STOP_STREAM;
    const bool not_now = reply.error_code == nack::UNEFFECTIVE_COMMAND;
    return NackError(reply.command, reply.error_code, stream_command && not_now ? kStreamNotNowHint : "");
}

}  // namespace fdt
}  // namespace movetrics
