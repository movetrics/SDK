// The client against a scripted controller in memory: the bytes each command sends, the replies it waits for, the
// refusals before anything is sent, NACKs and timeouts, the stream with its placeholders, gaps and events, a restart,
// a full queue, a closed link and replies cut into single bytes.
//
// Apache-2.0. Copyright 2026 Movetrics.

#include "movetrics/fdt_client.hpp"

#include "check.hpp"

#include <algorithm>
#include <chrono>
#include <cstdio>
#include <limits>
#include <string>
#include <thread>
#include <vector>

using namespace movetrics::fdt;

namespace {

std::string hex_of(const Bytes& data) {
    static const char* digits = "0123456789abcdef";
    std::string out;
    for (std::uint8_t byte : data) {
        out.push_back(digits[byte >> 4]);
        out.push_back(digits[byte & 0x0F]);
    }
    return out;
}

// A controller in memory: it answers the eight commands the way the firmware does and streams on demand.
class FakeFdt final : public Transport {
public:
    std::string firmware = "1.2.8.20";
    int plates = 2;
    bool status_85 = false;
    bool sync_jack = false;
    bool ack_stop = true;
    std::optional<std::uint16_t> nack_start;      // answer START with this NACK
    std::optional<std::uint16_t> nack_filter;     // answer SET_FILTER with this NACK
    std::size_t chunk = std::numeric_limits<std::size_t>::max();  // at most this many bytes per read()
    int ticks_per_read = 2;                      // stream ticks sent per read() while streaming
    int period = 10;                             // ticks between frames: 10 = 1,000 frames per second
    std::vector<int> drop_ticks;                 // stream ticks whose frames are lost
    std::vector<std::uint32_t> event_ticks;      // a SYNC IN rise at these ticks (with EVENT_FRAMES)
    Bytes garbage_after_start;                   // bytes sent right after the placeholders
    bool hang_up_when_drained = false;           // the other side closes the link once everything is read

    std::vector<HostMessage> received;  // every command, in order
    Bytes raw_received;
    bool streaming = false;
    std::uint32_t tick = 0;
    std::uint8_t sync_mode = 0;
    bool closed = false;

    void write(const std::uint8_t* data, std::size_t size) override {
        if (closed) throw TransportError("fake link closed");
        raw_received.insert(raw_received.end(), data, data + size);
        for (const Bytes& message : splitter_.feed(data, size)) {
            const HostMessage parsed = parse_host_message(message);
            if (!parsed.valid) continue;
            received.push_back(parsed);
            answer(parsed);
        }
    }

    std::size_t read(std::uint8_t* buffer, std::size_t capacity, int timeout_ms) override {
        if (closed) throw TransportError("fake link closed");
        // The line carries only so much: no new frames while a few kilobytes still wait to be read.
        if (streaming && out_.size() < 4096) {
            for (int k = 0; k < ticks_per_read; ++k) stream_tick();
        }
        if (out_.empty()) {
            if (hang_up_when_drained) {
                closed = true;
                throw TransportError("fake link was closed by the other side");
            }
            if (timeout_ms > 0) std::this_thread::sleep_for(std::chrono::milliseconds(1));
            return 0;
        }
        const std::size_t n = std::min({capacity, out_.size(), chunk});
        std::copy(out_.begin(), out_.begin() + static_cast<std::ptrdiff_t>(n), buffer);
        out_.erase(out_.begin(), out_.begin() + static_cast<std::ptrdiff_t>(n));
        return n;
    }

    void close() noexcept override { closed = true; }
    std::string name() const override { return "fake"; }

    void send(const Bytes& bytes) { out_.insert(out_.end(), bytes.begin(), bytes.end()); }
    std::size_t count(std::uint8_t command) const {
        std::size_t n = 0;
        for (const HostMessage& message : received) n += message.command == command ? 1 : 0;
        return n;
    }

private:
    void reply(std::uint8_t address, std::uint8_t command, const Bytes& body = {}) {
        Bytes all{address, command};
        all.insert(all.end(), body.begin(), body.end());
        send(build_device_frame(all));
    }
    void ack(std::uint8_t address, std::uint8_t command) { reply(address, command, {kAckCode}); }
    void nack(std::uint8_t address, std::uint8_t command, std::uint16_t code) {
        reply(address, command, {kNackCode, static_cast<std::uint8_t>(code & 0xFF), static_cast<std::uint8_t>(code >> 8)});
    }

    void answer(const HostMessage& m) {
        switch (m.command) {
            case command::GET_FW_VERSION: {
                Bytes body(30, 0);
                std::copy(firmware.begin(), firmware.end(), body.begin());
                const std::string esp = "000.000.000";
                std::copy(esp.begin(), esp.end(), body.begin() + 15);
                reply(0x00, command::GET_FW_VERSION, body);
                break;
            }
            case command::GET_STATUS:
                for (int address = 0; address <= plates; ++address) {
                    Bytes body(status_85 ? 77 : 78, 0);  // 85 or 86 bytes with the envelope
                    body[4] = 30;  // temperature
                    const std::string serial = "1500000,8,N,1";
                    std::copy(serial.begin(), serial.end(), body.begin() + 5);
                    if (!status_85) body[77] = 255;  // batterySOC: not measured
                    reply(static_cast<std::uint8_t>(address), command::GET_STATUS, body);
                }
                break;
            case command::SET_FILTER:
                if (nack_filter) {
                    nack(0x00, command::SET_FILTER, *nack_filter);
                } else {
                    period = 10000 / (m.payload[1] | (m.payload[2] << 8));
                    ack(0x00, command::SET_FILTER);
                }
                break;
            case command::START_STREAM:
                if (nack_start) {
                    nack(0x00, command::START_STREAM, *nack_start);
                    break;
                }
                streaming = true;
                tick = 0;
                for (int plate = 1; plate <= plates; ++plate) {
                    StreamFrame placeholder;
                    placeholder.platform_address = static_cast<std::uint8_t>(plate);
                    placeholder.force_z = 1;
                    send(encode_stream_frame(placeholder));
                }
                send(garbage_after_start);
                break;
            case command::STOP_STREAM:
                streaming = false;
                if (ack_stop) ack(0xFF, command::STOP_STREAM);
                break;
            case command::KEEP_ALIVE:
                break;  // no reply
            case command::SET_SYNC_MODE:
                if (!sync_jack) {
                    nack(0x00, m.command, nack::UNKNOWN_COMMAND);
                } else if (streaming) {
                    nack(0x00, m.command, nack::UNEFFECTIVE_COMMAND);
                } else {
                    sync_mode = m.payload.at(0);
                    ack(0x00, m.command);
                }
                break;
            case command::GET_SYNC_MODE: {
                if (!sync_jack) {
                    nack(0x00, m.command, nack::UNKNOWN_COMMAND);
                    break;
                }
                // mode, period 1000 ms, width 5 ms, debounce 5, timeout 30 min, state "saved", contract 1, counters 0
                Bytes body{sync_mode, 0xE8, 0x03, 5, 5, 30, 0x04, 1};
                body.resize(18, 0);
                reply(0x00, command::GET_SYNC_MODE, body);
                break;
            }
            default:
                nack(0x00, m.command, nack::UNKNOWN_COMMAND);
        }
    }

    void stream_tick() {
        tick += static_cast<std::uint32_t>(period);
        for (std::uint32_t at : event_ticks) {
            if (at > tick - static_cast<std::uint32_t>(period) && at <= tick && (sync_mode & sync_mode::EVENT_FRAMES)) {
                EventFrame event;
                event.time_stamp = at;
                event.event_type = 1;
                event.count = 1;
                event.offset_us = 37;
                event.mode = sync_mode;
                send(encode_event_frame(event));
            }
        }
        if (std::find(drop_ticks.begin(), drop_ticks.end(), static_cast<int>(tick)) != drop_ticks.end()) return;
        for (int plate = 1; plate <= plates; ++plate) {
            StreamFrame frame;
            frame.platform_address = static_cast<std::uint8_t>(plate);
            frame.time_stamp = tick;
            frame.force_x = 12;
            frame.force_y = 25;
            frame.force_z = 812;
            frame.moment_x = 31;
            frame.moment_y = -44;
            frame.moment_z = 3;
            send(encode_stream_frame(frame));
        }
    }

    HostRxSplitter splitter_;
    Bytes out_;
};

struct Rig {
    FakeFdt* fdt;
    Client client;
};

Rig make(ClientOptions options = {}, void (*setup)(FakeFdt&) = nullptr) {
    auto fake = std::make_unique<FakeFdt>();
    FakeFdt* raw = fake.get();
    if (setup) setup(*raw);
    return Rig{raw, Client(std::move(fake), options)};
}

ClientOptions quick() {
    ClientOptions options;
    options.reply_timeout_ms = 100;
    options.record_gap_ms = 20;
    options.start_check_ms = 20;
    return options;
}

template <class T>
std::vector<T> only(const std::vector<Item>& items) {
    std::vector<T> out;
    for (const Item& item : items) {
        if (const T* value = std::get_if<T>(&item)) out.push_back(*value);
    }
    return out;
}

std::vector<Item> poll_until(Client& client, std::size_t samples, int budget_ms = 2000) {
    std::vector<Item> all;
    const std::uint64_t end = steady_ms() + static_cast<std::uint64_t>(budget_ms);
    while (only<Sample>(all).size() < samples && steady_ms() < end) {
        for (Item& item : client.poll(10)) all.push_back(std::move(item));
    }
    return all;
}

// ---- The tests ----------------------------------------------------------------------------------------------------

void firmware_and_status() {
    check::counts().scope = "firmware_and_status";
    Rig rig = make(quick());
    const FirmwareVersion version = rig.client.firmware_version();
    CHECK_EQ(version.stm32, std::string("1.2.8.20"));
    CHECK_EQ(version.esp32, std::string("000.000.000"));
    CHECK_EQ(hex_of(rig.fdt->raw_received), std::string("feed0000239dd80404"));  // vectors: host-encode-fw-version-probe
    const Status status = rig.client.status();
    CHECK_EQ(status.length_class, std::string("86x3"));
    CHECK_EQ(status.records.size(), std::size_t{3});
    for (std::size_t i = 0; i < status.records.size(); ++i) {
        CHECK_EQ(static_cast<int>(status.records[i].platform_address), static_cast<int>(i));
        CHECK_EQ(status.records[i].serial_params, std::string("1500000,8,N,1"));
        CHECK_EQ(static_cast<int>(status.records[i].temperature), 30);
        CHECK(status.records[i].battery_soc.has_value() && *status.records[i].battery_soc == 255);
    }
    Rig old = make(quick(), [](FakeFdt& f) { f.status_85 = true; f.plates = 4; });
    const Status five = old.client.status();
    CHECK_EQ(five.length_class, std::string("85x5"));
    CHECK(!five.records.at(4).battery_soc.has_value());
}

void set_rate_rules() {
    check::counts().scope = "set_rate_rules";
    Rig rig = make(quick());
    rig.client.set_rate(1000, 0);
    CHECK_EQ(rig.client.rate_hz(), 1000);
    CHECK_EQ(rig.fdt->received.size(), std::size_t{2});  // GET_FW_VERSION first, then SET_FILTER
    CHECK_EQ(static_cast<int>(rig.fdt->received.at(0).command), static_cast<int>(command::GET_FW_VERSION));
    CHECK_EQ(static_cast<int>(rig.fdt->received.at(1).command), static_cast<int>(command::SET_FILTER));
    CHECK_EQ(hex_of(rig.fdt->received.at(1).payload), std::string("00e803"));  // cutoff 0, 1,000 frames/s LE

    // Values out of range are refused before anything is sent.
    const std::size_t before = rig.fdt->received.size();
    CHECK_THROWS(std::invalid_argument, rig.client.set_rate(49));
    CHECK_THROWS(std::invalid_argument, rig.client.set_rate(2001));
    CHECK_THROWS(std::invalid_argument, rig.client.set_rate(500, 250));  // the cutoff must be below half the rate
    CHECK_THROWS(std::invalid_argument, rig.client.set_rate(1000, 256));
    // 1,028 frames per second is 04 04 on the wire: the controller would cut the frame there.
    try {
        rig.client.set_rate(1028, 0);
        FAIL("set_rate(1028) was sent");
    } catch (const FrameError& error) {
        CHECK_EQ(error.reason(), std::string("early_04_04_delimiter"));
    }
    CHECK_EQ(rig.fdt->received.size(), before);

    // Firmware that reads 0x1C differently is never sent SET_FILTER.
    for (const char* firmware : {"1.2.7.9", "BOOT-1.0.0.3", ""}) {
        Rig other = make(quick());
        other.fdt->firmware = firmware;
        CHECK_THROWS(Error, other.client.set_rate(1000));
        CHECK_EQ(other.fdt->count(command::SET_FILTER), std::size_t{0});
    }
    Rig later = make(quick());
    later.fdt->firmware = "1.2.8.0-rc1";
    later.client.set_rate(2000, 50);
    CHECK_EQ(later.client.rate_hz(), 2000);

    Rig refused = make(quick());
    refused.fdt->nack_filter = nack::INVALID_PARAMETER;
    try {
        refused.client.set_rate(1000);
        FAIL("a NACK was not reported");
    } catch (const NackError& error) {
        CHECK_EQ(error.error_code(), nack::INVALID_PARAMETER);
        CHECK_EQ(std::string(error.error_name()), std::string("ERR_INVALID_PARAMETER"));
    }
    CHECK_EQ(refused.client.rate_hz(), 0);
}

void keep_alive_bytes() {
    check::counts().scope = "keep_alive_bytes";
    Rig rig = make(quick());
    rig.client.keep_alive(600);
    CHECK_EQ(hex_of(rig.fdt->raw_received), std::string("feed00002658023e820404"));  // vectors: host-encode-keep-alive-600-s
    CHECK_THROWS(std::invalid_argument, rig.client.keep_alive(0));
    CHECK_THROWS(std::invalid_argument, rig.client.keep_alive(65536));
    CHECK_THROWS(FrameError, rig.client.keep_alive(1028));
    CHECK_EQ(rig.fdt->received.size(), std::size_t{1});
}

void stream_start_poll_stop() {
    check::counts().scope = "stream_start_poll_stop";
    Rig rig = make(quick());
    rig.client.set_rate(1000, 0);
    rig.client.start_stream();
    CHECK(rig.client.streaming());
    CHECK_THROWS(Error, rig.client.start_stream());
    CHECK_THROWS(Error, rig.client.set_rate(500));
    const std::vector<Item> items = poll_until(rig.client, 200);
    const std::vector<Sample> samples = only<Sample>(items);
    CHECK(samples.size() >= 200);
    CHECK(only<Gap>(items).empty());
    CHECK_EQ(rig.client.placeholders(), std::uint64_t{2});
    if (samples.size() >= 2) {
        const Sample& first = samples[0];
        CHECK_EQ(first.plate, 1);
        CHECK_EQ(first.stamp, std::uint64_t{10});
        CHECK_NEAR(first.t, 0.001, 1e-12);
        // The vocabulary vector's sample: Fy and Mx change sign, CoP from the reference 30 mm below the top.
        CHECK_NEAR(first.fy, -25.0, 0);
        CHECK_NEAR(first.mx, -31.0, 0);
        CHECK_NEAR(first.cop_x, 0.05374384236453202, 1e-12);
        CHECK_NEAR(first.cop_y, 0.03725369458128079, 1e-12);
        CHECK_EQ(samples[1].plate, 2);
    }
    rig.client.stop_stream();
    CHECK(!rig.client.streaming());
    CHECK_EQ(hex_of(Bytes(rig.fdt->raw_received.end() - 9, rig.fdt->raw_received.end())),
             std::string("feedff00055a530404"));  // vectors: host-encode-stop-stream
    CHECK_EQ(rig.client.dropped_frames(), std::uint64_t{0});
    CHECK_EQ(rig.client.discarded_bytes(), std::uint64_t{0});
    // START went to FF/FF, as in the vectors.
    bool start_seen = false;
    for (const HostMessage& m : rig.fdt->received) {
        if (m.command == command::START_STREAM) {
            start_seen = m.address == 0xFF && m.destination == 0xFF;
        }
    }
    CHECK(start_seen);
}

void gaps_and_events() {
    check::counts().scope = "gaps_and_events";
    Rig rig = make(quick(), [](FakeFdt& f) {
        f.sync_jack = true;
        f.drop_ticks = {50, 60, 200};
        f.event_ticks = {123};
    });
    rig.client.set_rate(1000, 0);
    rig.client.set_sync_mode(sync_mode::EVENT_FRAMES);
    CHECK_EQ(hex_of(rig.fdt->received.back().payload), std::string("080000000000"));
    rig.client.start_stream();
    const std::vector<Item> items = poll_until(rig.client, 60);
    rig.client.stop_stream();
    const std::vector<Gap> gaps = only<Gap>(items);
    CHECK_EQ(gaps.size(), std::size_t{4});  // ticks 50-60 on both plates, tick 200 on both plates
    if (gaps.size() == 4) {
        CHECK_EQ(gaps[0].plate, 1);
        CHECK_EQ(gaps[0].missing, 2LL);
        CHECK_NEAR(gaps[0].start_t, 0.004, 1e-12);
        CHECK_NEAR(gaps[0].end_t, 0.007, 1e-12);
        CHECK_EQ(gaps[2].missing, 1LL);
    }
    CHECK_EQ(rig.client.gaps(), std::uint64_t{4});
    const std::vector<Event> events = only<Event>(items);
    CHECK_EQ(events.size(), std::size_t{1});
    if (!events.empty()) {
        CHECK_EQ(events[0].name, std::string("sync_in_rise"));
        CHECK_NEAR(events[0].t, 0.0123 + 37e-6, 1e-12);
    }
    // The event keeps its place between the samples around it.
    double previous = 0;
    bool ordered = true;
    for (const Item& item : items) {
        double t = 0;
        if (const auto* s = std::get_if<Sample>(&item)) t = s->t;
        else if (const auto* e = std::get_if<Event>(&item)) t = e->t - 37e-6;
        else continue;
        ordered = ordered && t + 1e-9 >= previous;
        previous = t;
    }
    CHECK(ordered);
}

void sync_mode_rules() {
    check::counts().scope = "sync_mode_rules";
    Rig none = make(quick());
    CHECK(!none.client.get_sync_mode().has_value());  // NACK 7: no sync jack
    try {
        none.client.set_sync_mode(sync_mode::START_ON_RISE);
        FAIL("set_sync_mode on an FDT without the jack");
    } catch (const NackError&) {
        FAIL("NACK 7 should read as 'no sync modes'");
    } catch (const Error& error) {
        CHECK(std::string(error.what()).find("no sync modes") != std::string::npos);
    }
    CHECK_THROWS(std::invalid_argument,
                 none.client.set_sync_mode(sync_mode::MASTER_OUT | sync_mode::PULSE_TRAIN));
    Rig jack = make(quick(), [](FakeFdt& f) { f.sync_jack = true; });
    jack.client.set_sync_mode(sync_mode::START_ON_RISE | sync_mode::EVENT_FRAMES, 500, 10, 5, 2);
    CHECK_EQ(hex_of(jack.fdt->received.back().payload), std::string("09f4010a0502"));
    const std::optional<SyncModeReply> settings = jack.client.get_sync_mode();
    CHECK(settings.has_value());
    if (settings) {
        CHECK_EQ(static_cast<int>(settings->mode), 0x09);
        CHECK_EQ(static_cast<int>(settings->pulse_period_ms), 1000);
        CHECK_EQ(static_cast<int>(settings->contract), 1);
    }
}

void start_refused() {
    check::counts().scope = "start_refused";
    Rig rig = make(quick(), [](FakeFdt& f) { f.nack_start = nack::UNEFFECTIVE_COMMAND; });
    try {
        rig.client.start_stream();
        FAIL("a refused START was not reported");
    } catch (const NackError& error) {
        CHECK_EQ(error.error_code(), nack::UNEFFECTIVE_COMMAND);
        CHECK_EQ(static_cast<int>(error.command()), static_cast<int>(command::START_STREAM));
        CHECK(std::string(error.what()).find("another host") != std::string::npos);
    }
    CHECK(!rig.client.streaming());
}

void stop_without_ack_times_out() {
    check::counts().scope = "stop_without_ack_times_out";
    Rig rig = make(quick(), [](FakeFdt& f) { f.ack_stop = false; });
    rig.client.start_stream();
    const std::uint64_t t0 = steady_ms();
    CHECK_THROWS(TimeoutError, rig.client.stop_stream());
    CHECK(steady_ms() - t0 >= 100);
    CHECK(rig.client.streaming());  // after a timeout the stream still counts as running, as in the Python client
    rig.fdt->ack_stop = true;
}

void restart_keeps_each_stream_apart() {
    check::counts().scope = "restart_keeps_each_stream_apart";
    Rig rig = make(quick());
    rig.client.set_rate(1000, 0);
    rig.client.start_stream();
    rig.client.stop_stream();  // its frames stay queued: nobody polled
    rig.client.start_stream();
    const std::vector<Item> items = poll_until(rig.client, 100);
    rig.client.stop_stream();
    const std::vector<Sample> samples = only<Sample>(items);
    CHECK(only<Gap>(items).empty());  // the stamp restarts at the second START: no gap, no step back
    std::size_t restarts = 0;
    for (std::size_t i = 1; i < samples.size(); ++i) restarts += samples[i].stamp < samples[i - 1].stamp ? 1 : 0;
    CHECK_EQ(restarts, std::size_t{1});
    CHECK_EQ(rig.client.placeholders(), std::uint64_t{2});  // of the second stream
}

void queue_limit_drops_oldest() {
    check::counts().scope = "queue_limit_drops_oldest";
    ClientOptions options = quick();
    options.queue_limit = 10;
    Rig rig = make(options, [](FakeFdt& f) { f.ticks_per_read = 50; });
    rig.client.start_stream();  // pumps for start_check_ms without anyone polling
    CHECK(rig.client.dropped_frames() > 0);
    const std::vector<Record> records = rig.client.read_records(0);
    CHECK(records.size() <= 10);
    rig.client.stop_stream();
}

void bytes_one_at_a_time_and_garbage() {
    check::counts().scope = "bytes_one_at_a_time_and_garbage";
    Rig rig = make(quick(), [](FakeFdt& f) {
        f.chunk = 1;
        f.garbage_after_start = {0x00, 0xBE, 0x01, 0x04, 0x04, 0xEF};
    });
    CHECK_EQ(rig.client.firmware_version().stm32, std::string("1.2.8.20"));
    rig.client.set_rate(1000, 0);
    rig.client.start_stream();
    const std::vector<Item> items = poll_until(rig.client, 20, 5000);
    rig.client.stop_stream();
    CHECK(only<Sample>(items).size() >= 20);
    CHECK(only<Gap>(items).empty());
    CHECK_EQ(rig.client.discarded_bytes(), std::uint64_t{6});
}

void closed_link_delivers_queue_first() {
    check::counts().scope = "closed_link_delivers_queue_first";
    Rig rig = make(quick());
    rig.client.start_stream();
    rig.fdt->ticks_per_read = 0;
    rig.fdt->hang_up_when_drained = true;
    const std::vector<Item> items = rig.client.poll(10);
    CHECK(!only<Sample>(items).empty());  // the frames that came before the link closed
    CHECK_THROWS(TransportError, rig.client.poll(10));
    CHECK_THROWS(TransportError, rig.client.firmware_version());
}

// Passes everything to a FakeFdt that outlives the clients, so the test can count what they sent.
class Borrowed final : public Transport {
public:
    explicit Borrowed(FakeFdt& fdt) : fdt_(fdt) {}
    void write(const std::uint8_t* data, std::size_t size) override { fdt_.write(data, size); }
    std::size_t read(std::uint8_t* buffer, std::size_t capacity, int timeout_ms) override {
        return fdt_.read(buffer, capacity, timeout_ms);
    }
    void close() noexcept override {}
    std::string name() const override { return "borrowed"; }

private:
    FakeFdt& fdt_;
};

void destructor_and_move() {
    check::counts().scope = "destructor_and_move";
    FakeFdt fdt;
    {
        Client a(std::make_unique<Borrowed>(fdt), quick());
        a.start_stream();
        Client b(std::move(a));  // b owns the link now; a must not stop or close it
        CHECK(b.streaming());
        CHECK(!a.streaming());
        CHECK_THROWS(TransportError, a.firmware_version());
    }
    // b's destructor stopped the stream it started, once.
    CHECK_EQ(fdt.count(command::STOP_STREAM), std::size_t{1});
    CHECK(!fdt.streaming);
    {
        Client c(std::make_unique<Borrowed>(fdt), quick());
        Client d(std::make_unique<Borrowed>(fdt), quick());
        c.start_stream();
        d = std::move(c);  // d had no stream; it takes over c's
        CHECK(d.streaming());
    }
    CHECK_EQ(fdt.count(command::STOP_STREAM), std::size_t{2});
}

void stray_replies_are_ignored() {
    check::counts().scope = "stray_replies_are_ignored";
    Rig rig = make(quick());
    // A NACK for another command and an ACK nobody asked for arrive before the version reply.
    rig.fdt->send(build_device_frame({0x00, command::GET_STATUS, kNackCode, 0x01, 0x00}));
    rig.fdt->send(build_device_frame({0xFF, command::STOP_STREAM, kAckCode}));
    CHECK_EQ(rig.client.firmware_version().stm32, std::string("1.2.8.20"));
}

}  // namespace

int main() {
    firmware_and_status();
    set_rate_rules();
    keep_alive_bytes();
    stream_start_poll_stop();
    gaps_and_events();
    sync_mode_rules();
    start_refused();
    stop_without_ack_times_out();
    restart_keeps_each_stream_apart();
    queue_limit_drops_oldest();
    bytes_one_at_a_time_and_garbage();
    closed_link_delivers_queue_first();
    destructor_and_move();
    stray_replies_are_ignored();
    return check::finish("fdt_test_client");
}
