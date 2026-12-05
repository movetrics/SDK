// Runs the SDK's shared vectors against the C++ library: crc16, host_frames, stream_frames, status, ota_frames,
// sync_events and vocabulary (and the CRC rule of pad_bus and boot_frames where those files exist). Every case is
// either checked or listed below with the reason it is out of scope, and the totals are checked at the end, so a
// new case cannot go unchecked. The rules are the ones the Python client's tests apply (python/tests).
//
//     fdt_test_vectors PATH/TO/vectors
//
// Apache-2.0. Copyright 2026 Movetrics.

#include "movetrics/fdt.hpp"

#include "check.hpp"
#include "json.hpp"

#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <map>
#include <set>
#include <string>
#include <vector>

using namespace movetrics::fdt;
using testjson::Value;

namespace {

std::string g_vectors;
bool g_public = false;  // the public repository has no pad_bus.json and boot_frames.json, and no firmware-update cases

Bytes bytes_of(const std::string& hex) {
    Bytes out;
    for (std::size_t i = 0; i + 1 < hex.size(); i += 2) {
        out.push_back(static_cast<std::uint8_t>(std::stoul(hex.substr(i, 2), nullptr, 16)));
    }
    return out;
}

std::string hex_of(const std::uint8_t* data, std::size_t size) {
    static const char* digits = "0123456789abcdef";
    std::string out;
    for (std::size_t i = 0; i < size; ++i) {
        out.push_back(digits[data[i] >> 4]);
        out.push_back(digits[data[i] & 0x0F]);
    }
    return out;
}
std::string hex_of(const Bytes& data) { return hex_of(data.data(), data.size()); }
std::string hex2(unsigned value) { return hex_of(Bytes{static_cast<std::uint8_t>(value & 0xFF)}); }
std::string hex4(unsigned value) {
    return hex_of(Bytes{static_cast<std::uint8_t>(value >> 8), static_cast<std::uint8_t>(value & 0xFF)});
}
std::uint8_t byte_of(const Value& hex) { return bytes_of(hex.str()).at(0); }

bool file_exists(const std::string& path) {
    std::ifstream file(path);
    return static_cast<bool>(file);
}

Value load(const std::string& name) { return testjson::load(g_vectors + "/" + name); }

struct Tally {
    int checked = 0;
    int anchors = 0;
    int out_of_scope = 0;
};
std::map<std::string, Tally> g_tally;

void counted(const std::string& file, const Value& c) {
    Tally& tally = g_tally[file];
    ++tally.checked;
    if (c.has("kind") && c["kind"].str() == "anchor") ++tally.anchors;
}

// ---- crc16.json ---------------------------------------------------------------------------------------------------

void check_crc(const Value& c) {
    const Bytes input = bytes_of(c["input_hex"].str());
    const std::uint16_t crc = crc16_ccitt_false(input);
    CHECK_EQ(hex4(crc), c["crc_hex"].str());
    if (c.has("stored_hex")) CHECK_EQ(hex_of(Bytes{static_cast<std::uint8_t>(crc & 0xFF),
                                                   static_cast<std::uint8_t>(crc >> 8)}),
                                      c["stored_hex"].str());
    if (c.has("frame_hex")) {
        // The CRC covers bytes 2 to n-5 and is stored low byte first, before 04 04.
        CHECK_EQ(hex_of(build_host_frame(input.at(2), input.at(0), input.at(1))), c["frame_hex"].str());
    }
}

// ---- host_frames.json ---------------------------------------------------------------------------------------------

// The controller's answer to one RX message (its parser and dispatch at the pinned firmware), in the device_reply
// shape of the vectors: "command_reply", "nack:<code>" or "none:<reason>". Same rules as the Python and TypeScript
// test models: resync at the first FE ED with nine bytes, fewer than nine bytes or a bad header are silent, a CRC
// mismatch is NACK 9, an end other than 04 04 is NACK 7, a payload below the minimum is NACK 3, a code without a case
// is NACK 7, and some commands send nothing when they succeed.
struct ControllerAnswer {
    std::string reply;
    bool dispatched = false;
};

ControllerAnswer controller_answer(const Bytes& message) {
    const HostMessage parsed = parse_host_message(message);
    if (!parsed.valid) {
        if (parsed.reason == "crc_mismatch") return {"nack:9", false};
        if (parsed.reason == "bad_end_marker") return {"nack:7", false};
        return {"none:" + parsed.reason, false};
    }
    const std::uint8_t code = parsed.command;
    if (code == 0x00) return {"none:no_command", false};
    const std::size_t length = parsed.payload.size();
    const bool too_short = (code == 0x1C && length < 3) || ((code == 0x07 || code == 0x26 || code == 0x53) && length < 2) ||
                           ((code == 0x12 || code == 0x14 || code == 0x15 || code == 0x31 || code == 0x34) && length < 1);
    if (too_short) return {"nack:3", false};
    static const std::set<int> dispatch{0x01, 0x05, 0x06, 0x07, 0x08, 0x11, 0x12, 0x13, 0x14, 0x15, 0x16, 0x18, 0x19,
                                        0x1a, 0x1b, 0x1c, 0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x31, 0x33, 0x34,
                                        0x35, 0x36, 0x37, 0x38, 0x39, 0x40, 0x52, 0x53, 0x60, 0x61, 0x62, 0x63};
    if (!dispatch.count(code)) return {"nack:7", false};
    static const std::set<int> silent{0x00, 0x01, 0x06, 0x11, 0x14, 0x15, 0x26, 0x37, 0x38};
    return {silent.count(code) ? "none:no_reply_on_success" : "command_reply", true};
}

std::string expected_reply(const Value& device_reply) {
    if (device_reply.has("nack_code")) return "nack:" + device_reply["nack_code"].text;
    if (device_reply["reply"].str() == "none") return "none:" + device_reply["reason"].str();
    return device_reply["reply"].str();
}

void check_host_anchor(const Value& c) {
    const HostMessage parsed = parse_host_message(bytes_of(c["frame_hex"].str()));
    const Value& expect = c["expect"];
    CHECK(expect["valid"].boolean);
    CHECK(parsed.valid);
    CHECK_EQ(hex2(parsed.command), expect["command"].str());
    CHECK_EQ(hex_of(parsed.payload), expect["payload_hex"].str());
}

void check_host_encode(const Value& c) {
    const std::uint8_t code = byte_of(c["command"]);
    const std::uint8_t address = byte_of(c["address_hex"]);
    const std::uint8_t destination = byte_of(c["destination_hex"]);
    const Bytes payload = bytes_of(c["payload_hex"].str());
    if (c["expect_frame_hex"].is_null()) {
        try {
            encode_host_frame(code, address, destination, payload);
            FAIL("the encoder refused nothing");
        } catch (const FrameError& error) {
            CHECK_EQ(error.reason(), c["expect_error"].str());
            CHECK_EQ(hex_of(error.would_be()), c["would_be_frame_hex"].str());
        }
        return;
    }
    // The builder gives the bytes of any command; the encoder gives them only for a command this client sends.
    CHECK_EQ(hex_of(build_host_frame(code, address, destination, payload)), c["expect_frame_hex"].str());
    if (is_implemented(code)) {
        CHECK_EQ(hex_of(encode_host_frame(code, address, destination, payload)), c["expect_frame_hex"].str());
    } else {
        CHECK_THROWS(UnsupportedCommandError, encode_host_frame(code, address, destination, payload));
    }
}

void check_host_decode(const Value& c) {
    HostRxSplitter splitter;
    const std::vector<Bytes> messages = splitter.feed(bytes_of(c["frame_hex"].str()));
    const Value& expected_messages = c["rx_messages_hex"];
    CHECK_EQ(messages.size(), expected_messages.size());
    const Value& expect = c["expect"];
    for (std::size_t i = 0; i < messages.size() && i < expected_messages.size(); ++i) {
        CHECK_EQ(hex_of(messages[i]), expected_messages[i].str());
        const HostMessage parsed = parse_host_message(messages[i]);
        CHECK_EQ(parsed.valid, expect["valid"].boolean);
        if (parsed.valid && expect.has("command")) {
            CHECK_EQ(hex2(parsed.command), expect["command"].str());
            CHECK_EQ(hex_of(parsed.payload), expect["payload_hex"].str());
        }
        const ControllerAnswer answer = controller_answer(messages[i]);
        CHECK_EQ(answer.reply, expected_reply(expect["device_reply"]));
        CHECK_EQ(answer.dispatched, expect["dispatched"].boolean);
        if (!parsed.valid && expect["device_reply"].has("reason")) {
            CHECK_EQ(parsed.reason, expect["device_reply"]["reason"].str());
        }
    }
}

void check_host(const Value& c) {
    const std::string& id = c["id"].str();
    if (id.rfind("host-anchor-", 0) == 0) return check_host_anchor(c);
    if (id.rfind("host-encode-", 0) == 0) return check_host_encode(c);
    if (id.rfind("host-decode-", 0) == 0) return check_host_decode(c);
    FAIL("a host_frames case of an unknown family");
}

// ---- stream_frames.json -------------------------------------------------------------------------------------------

void check_stream_fields(const StreamFrame& frame, const Value& fields) {
    for (const auto& member : fields.members) {
        const std::string& name = member.first;
        const long long want = member.second.i64();
        long long got = -999999;
        if (name == "platform_address") got = frame.platform_address;
        else if (name == "commandCode") got = frame.command_code;
        else if (name == "timeStamp") got = frame.time_stamp;
        else if (name == "forceX") got = frame.force_x;
        else if (name == "forceY") got = frame.force_y;
        else if (name == "forceZ") got = frame.force_z;
        else if (name == "momentX") got = frame.moment_x;
        else if (name == "momentY") got = frame.moment_y;
        else if (name == "momentZ") got = frame.moment_z;
        else FAIL("an unknown stream field");
        CHECK_EQ(got, want);
    }
}

StreamFrame stream_frame_of(const Value& fields) {
    StreamFrame frame;
    frame.platform_address = static_cast<std::uint8_t>(fields["platform_address"].i64());
    frame.command_code = static_cast<std::uint8_t>(fields["commandCode"].i64());
    frame.time_stamp = static_cast<std::uint32_t>(fields["timeStamp"].u64());
    frame.force_x = static_cast<std::int16_t>(fields["forceX"].i64());
    frame.force_y = static_cast<std::int16_t>(fields["forceY"].i64());
    frame.force_z = static_cast<std::int16_t>(fields["forceZ"].i64());
    frame.moment_x = static_cast<std::int16_t>(fields["momentX"].i64());
    frame.moment_y = static_cast<std::int16_t>(fields["momentY"].i64());
    frame.moment_z = static_cast<std::int16_t>(fields["momentZ"].i64());
    return frame;
}

void check_stream(const Value& c) {
    const Value& expect = c["expect"];
    if (c.has("expect_frame_hex")) {
        const Bytes built = encode_stream_frame(stream_frame_of(expect["fields"]));
        CHECK_EQ(hex_of(built), c["expect_frame_hex"].str());
        check_stream_fields(decode_stream_frame(built.data(), built.size()), expect["fields"]);
        return;
    }
    const Bytes raw = bytes_of(c["frame_hex"].str());
    if (!expect["valid"].boolean) {
        try {
            decode_stream_frame(raw.data(), raw.size());
            FAIL("the decoder accepted a bad frame");
        } catch (const FrameError& error) {
            CHECK_EQ(error.reason(), expect["reason"].str());
        }
        // The reply decoder drops the same bytes and yields nothing.
        ReplyDecoder decoder;
        std::vector<Reply> out;
        decoder.push(raw.data(), raw.size(), out);
        CHECK(out.empty());
        return;
    }
    const StreamFrame frame = decode_stream_frame(raw.data(), raw.size());
    if (expect.has("command")) CHECK_EQ(hex2(frame.command_code), expect["command"].str());
    if (expect.has("fields")) check_stream_fields(frame, expect["fields"]);
    // And through the reply decoder, one byte at a time: chunk boundaries do not matter.
    ReplyDecoder decoder;
    std::vector<Reply> out;
    for (std::uint8_t byte : raw) decoder.push(&byte, 1, out);
    CHECK_EQ(out.size(), std::size_t{1});
    CHECK(!out.empty() && std::holds_alternative<StreamFrame>(out[0]));
    CHECK_EQ(decoder.discarded_bytes(), std::uint64_t{0});
}

// ---- status.json --------------------------------------------------------------------------------------------------

std::vector<long long> ip_of(const std::array<std::uint8_t, 4>& ip) { return {ip[0], ip[1], ip[2], ip[3]}; }
std::vector<long long> list_of(const Value& value) {
    std::vector<long long> out;
    for (const Value& item : value.items) out.push_back(item.i64());
    return out;
}

void check_record(const StatusRecord& record, const Value& fields) {
    for (const auto& member : fields.members) {
        const std::string& name = member.first;
        const Value& want = member.second;
        if (name == "platform_address") CHECK_EQ(static_cast<long long>(record.platform_address), want.i64());
        else if (name == "commandCode") CHECK_EQ(static_cast<long long>(record.command_code), want.i64());
        else if (name == "errorFlags") CHECK_EQ(static_cast<long long>(record.error_flags), want.i64());
        else if (name == "temperature") CHECK_EQ(static_cast<long long>(record.temperature), want.i64());
        else if (name == "serialParams") CHECK_EQ(record.serial_params, want.str());
        else if (name == "wifiSSID") CHECK_EQ(record.wifi_ssid, want.str());
        else if (name == "wifiIP") CHECK(ip_of(record.wifi_ip) == list_of(want));
        else if (name == "wifiMask") CHECK(ip_of(record.wifi_mask) == list_of(want));
        else if (name == "wifiGW") CHECK(ip_of(record.wifi_gw) == list_of(want));
        else if (name == "cacheFrames") CHECK_EQ(static_cast<long long>(record.cache_frames), want.i64());
        else if (name == "calibrationFactorX") CHECK_EQ(static_cast<long long>(record.calibration_factor_x), want.i64());
        else if (name == "calibrationFactorY") CHECK_EQ(static_cast<long long>(record.calibration_factor_y), want.i64());
        else if (name == "calibrationFactorZ") CHECK_EQ(static_cast<long long>(record.calibration_factor_z), want.i64());
        else if (name == "batterySOC") {
            CHECK(record.battery_soc.has_value());
            if (record.battery_soc) CHECK_EQ(static_cast<long long>(*record.battery_soc), want.i64());
        } else {
            FAIL("an unknown status field");
        }
    }
    if (!fields.has("batterySOC")) CHECK(!record.battery_soc.has_value());
}

void check_status(const Value& c) {
    const Bytes frame = bytes_of(c["frame_hex"].str());
    // Every record also comes out of the reply decoder as a status record, with nothing discarded.
    ReplyDecoder decoder;
    std::vector<Reply> replies;
    decoder.push(frame.data(), frame.size(), replies);
    CHECK_EQ(decoder.discarded_bytes(), std::uint64_t{0});
    for (const Reply& reply : replies) CHECK(std::holds_alternative<StatusRecord>(reply));
    if (c.has("records")) {
        const Status status = parse_status(frame);
        CHECK_EQ(status.length_class, c["expect_length_class"].str());
        CHECK_EQ(status.records.size(), c["records"].size());
        CHECK_EQ(replies.size(), c["records"].size());
        for (std::size_t i = 0; i < status.records.size() && i < c["records"].size(); ++i) {
            check_record(status.records[i], c["records"][i]);
        }
        // The pinned reference parser rejects this reply; the firmware sends it (the documented deviation).
        CHECK_EQ(c["expect"]["reference_parser"].str(), std::string("reject"));
        return;
    }
    // One record is checked as a record, its length class taken from its size, as the other clients' tests do.
    const StatusRecord record = decode_status_record(frame.data(), frame.size());
    check_record(record, c["fields"]);
    CHECK_EQ(std::string(frame.size() == 85 ? "85" : "86"), c["expect_length_class"].str());
    CHECK_EQ(replies.size(), std::size_t{1});
    const std::string reference = c["expect"]["reference_parser"].str();
    CHECK(reference == "accept" || (reference == "reject" && frame.size() == 86));
}

// ---- ota_frames.json: the host-link cases -------------------------------------------------------------------------

const std::set<std::string> kFirmwareUpdateCases{"ota-derived-request-status-s", "ota-derived-request-data-salted",
                                                 "ota-derived-reply-ok", "ota-derived-reply-param-error"};

void check_ota(const Value& c) {
    const std::string& id = c["id"].str();
    const Bytes frame = bytes_of(c["frame_hex"].str());
    const Value& expect = c["expect"];
    if (frame.size() >= 2 && frame[0] == 0xFE && frame[1] == 0xED) {
        const HostMessage parsed = parse_host_message(frame);
        CHECK_EQ(parsed.valid, expect["valid"].boolean);
        if (expect.has("command")) {
            CHECK_EQ(hex2(parsed.command), expect["command"].str());
            // The version probe and the bridge's STOP are frames this client sends itself, byte for byte.
            CHECK_EQ(hex_of(encode_host_frame(parsed.command, parsed.address, parsed.destination, parsed.payload)),
                     c["frame_hex"].str());
        }
        if (expect.has("payload_hex")) CHECK_EQ(hex_of(parsed.payload), expect["payload_hex"].str());
        if (kFirmwareUpdateCases.count(id)) {
            // FIRMWARE_UPDATE (0x40) is never built by this client.
            CHECK_THROWS(UnsupportedCommandError, encode_host_frame(parsed.command, parsed.address, parsed.destination,
                                                                   parsed.payload));
        }
        return;
    }
    CHECK(envelope_is_valid(frame.data(), frame.size()));
    if (c.has("fields") && c["fields"].has("stm32FW")) {
        const FirmwareVersion version = decode_firmware_version(frame.data(), frame.size());
        CHECK_EQ(static_cast<long long>(version.platform_address), c["fields"]["platform_address"].i64());
        CHECK_EQ(version.stm32, c["fields"]["stm32FW"].str());
        CHECK_EQ(version.esp32, c["fields"]["esp32FW"].str());
        ReplyDecoder decoder;
        std::vector<Reply> replies;
        decoder.push(frame.data(), frame.size(), replies);
        CHECK_EQ(replies.size(), std::size_t{1});
        CHECK(!replies.empty() && std::holds_alternative<FirmwareVersion>(replies[0]));
        return;
    }
    // The 18-byte firmware-update reply: its envelope is valid, and the client does not read it as anything else.
    ReplyDecoder decoder;
    std::vector<Reply> replies;
    decoder.push(frame.data(), frame.size(), replies);
    CHECK(replies.empty());
}

// ---- pad_bus.json and boot_frames.json: the CRC rule only ---------------------------------------------------------

void check_crc_rule(const Value& c) {
    if (!c.has("crc_covers")) return;
    const Bytes frame = bytes_of(c["frame_hex"].str());
    const Bytes stored = bytes_of(c["crc_stored_hex"].str());
    const std::size_t first = static_cast<std::size_t>(c["crc_covers"]["first"].i64());
    const std::size_t last = static_cast<std::size_t>(c["crc_covers"]["last"].i64());
    const std::uint16_t crc = crc16_ccitt_false(frame.data() + first, last + 1 - first);
    CHECK_EQ(hex_of(Bytes{static_cast<std::uint8_t>(crc & 0xFF), static_cast<std::uint8_t>(crc >> 8)}),
             hex_of(stored));
    CHECK_EQ(hex_of(frame.data() + frame.size() - 2, 2), hex_of(stored));
}

// ---- sync_events.json ---------------------------------------------------------------------------------------------

void check_sync(const Value& c) {
    const Bytes raw = bytes_of(c["frame_hex"].str());
    const Value& f = c["fields"];
    const std::string& id = c["id"].str();
    ReplyDecoder decoder;
    std::vector<Reply> replies;
    decoder.push(raw.data(), raw.size(), replies);
    CHECK_EQ(replies.size(), std::size_t{1});
    if (id.rfind("sync-event", 0) == 0) {
        const EventFrame event = decode_event_frame(raw.data(), raw.size());
        CHECK_EQ(static_cast<long long>(event.time_stamp), f["stamp"].i64());
        CHECK_EQ(static_cast<long long>(event.event_type), f["type"].i64());
        CHECK_EQ(static_cast<long long>(event.source), f["source"].i64());
        CHECK_EQ(static_cast<long long>(event.count), f["counter"].i64());
        CHECK_EQ(static_cast<long long>(event.offset_us), f["offset_us"].i64());
        CHECK_EQ(static_cast<long long>(event.detail), f["detail"].i64());
        CHECK_EQ(static_cast<long long>(event.mode), f["mode"].i64());
        CHECK_EQ(hex_of(encode_event_frame(event)), c["frame_hex"].str());
        CHECK(event_name(event.event_type).rfind("unknown", 0) != 0);
        CHECK(!replies.empty() && std::holds_alternative<EventFrame>(replies[0]));
        return;
    }
    const SyncModeReply reply = decode_sync_mode_reply(raw.data(), raw.size());
    CHECK_EQ(static_cast<long long>(reply.mode), f["mode"].i64());
    CHECK_EQ(static_cast<long long>(reply.pulse_period_ms), f["pulse_period_ms"].i64());
    CHECK_EQ(static_cast<long long>(reply.pulse_width_ms), f["pulse_width_ms"].i64());
    CHECK_EQ(static_cast<long long>(reply.debounce_ticks), f["debounce_ticks"].i64());
    CHECK_EQ(static_cast<long long>(reply.arm_timeout_min), f["arm_timeout_min"].i64());
    CHECK_EQ(static_cast<long long>(reply.state), f["state"].i64());
    CHECK_EQ(static_cast<long long>(reply.contract), f["contract"].i64());
    CHECK_EQ(static_cast<long long>(reply.edges_in), f["edges_in"].i64());
    CHECK_EQ(static_cast<long long>(reply.edges_out), f["edges_out"].i64());
    CHECK_EQ(static_cast<long long>(reply.overflows), f["overflows"].i64());
    CHECK(!replies.empty() && std::holds_alternative<SyncModeReply>(replies[0]));
}

// ---- vocabulary.json ----------------------------------------------------------------------------------------------

constexpr double kTolerance = 1e-9;  // the file's rule: integers exactly, floats within 1e-9, null CoP as NaN

double number_or_nan(const Value& value) { return value.is_null() ? std::nan("") : value.num(); }

void check_vocabulary(const Value& c) {
    const double rate = c["rate_hz"].is_null() ? 0.0 : c["rate_hz"].num();
    SampleConverter converter(rate);
    std::vector<Item> out;
    for (const Value& hex : c["frames"].items) {
        const Bytes raw = bytes_of(hex.str());
        if (raw.at(2) == kEventAddress && raw.at(3) == kEventCode) {
            converter.push(decode_event_frame(raw.data(), raw.size()), out);
        } else {
            converter.push(decode_stream_frame(raw.data(), raw.size()), out);
        }
    }
    const Value& expected = c["expected"];
    CHECK_EQ(out.size(), expected.size());
    for (std::size_t i = 0; i < out.size() && i < expected.size(); ++i) {
        const Value& want = expected[i];
        const std::string& kind = want["kind"].str();
        if (kind == "sample") {
            const auto* s = std::get_if<Sample>(&out[i]);
            CHECK(s != nullptr);
            if (!s) continue;
            CHECK_NEAR(s->t, want["t"].num(), kTolerance);
            CHECK_EQ(static_cast<long long>(s->plate), want["plate"].i64());
            CHECK_NEAR(s->fx, want["fx"].num(), kTolerance);
            CHECK_NEAR(s->fy, want["fy"].num(), kTolerance);
            CHECK_NEAR(s->fz, want["fz"].num(), kTolerance);
            CHECK_NEAR(s->mx, want["mx"].num(), kTolerance);
            CHECK_NEAR(s->my, want["my"].num(), kTolerance);
            CHECK_NEAR(s->mz, want["mz"].num(), kTolerance);
            CHECK_NEAR(s->cop_x, number_or_nan(want["cop_x"]), kTolerance);
            CHECK_NEAR(s->cop_y, number_or_nan(want["cop_y"]), kTolerance);
            CHECK_EQ(static_cast<unsigned long long>(s->stamp), want["stamp"].u64());
            for (std::size_t k = 0; k < 6; ++k) CHECK_EQ(static_cast<long long>(s->raw[k]), want["raw"][k].i64());
        } else if (kind == "event") {
            const auto* e = std::get_if<Event>(&out[i]);
            CHECK(e != nullptr);
            if (!e) continue;
            CHECK_NEAR(e->t, want["t"].num(), kTolerance);
            CHECK_EQ(static_cast<long long>(e->type), want["type"].i64());
            CHECK_EQ(e->name, want["name"].str());
            CHECK_EQ(static_cast<long long>(e->source), want["source"].i64());
            CHECK_EQ(static_cast<long long>(e->count), want["count"].i64());
            CHECK_EQ(static_cast<long long>(e->detail), want["detail"].i64());
            CHECK_EQ(static_cast<unsigned long long>(e->stamp), want["stamp"].u64());
            CHECK_EQ(static_cast<long long>(e->offset_us), want["offset_us"].i64());
        } else if (kind == "gap") {
            const auto* g = std::get_if<Gap>(&out[i]);
            CHECK(g != nullptr);
            if (!g) continue;
            CHECK_EQ(static_cast<long long>(g->plate), want["plate"].i64());
            CHECK_NEAR(g->start_t, want["start_t"].num(), kTolerance);
            CHECK_NEAR(g->end_t, want["end_t"].num(), kTolerance);
            CHECK_EQ(g->missing, want["missing"].i64());
        } else {
            FAIL("an unknown kind in vocabulary.json");
        }
    }
}

// ---- Running the files --------------------------------------------------------------------------------------------

using Checker = void (*)(const Value&);

void run_file(const std::string& name, Checker checker, const std::set<std::string>& out_of_scope = {}) {
    const Value file = load(name);
    Tally& tally = g_tally[name];
    for (const Value& c : file["cases"].items) {
        const std::string& id = c["id"].str();
        check::counts().scope = name + " " + id;
        if (out_of_scope.count(id)) {
            ++tally.out_of_scope;
            continue;
        }
        try {
            checker(c);
        } catch (const std::exception& error) {
            ::check::report(false, __FILE__, __LINE__, std::string("the check threw: ") + error.what());
        }
        counted(name, c);
    }
    check::counts().scope.clear();
}

}  // namespace

int main(int argc, char** argv) {
    g_vectors = argc > 1 ? argv[1] : "";
    if (g_vectors.empty()) {
        const char* env = std::getenv("MOVETRICS_VECTORS");
        g_vectors = env ? env : "../vectors";
    }
    if (!file_exists(g_vectors + "/crc16.json")) {
        std::fprintf(stderr, "no vectors in %s: pass the SDK's vectors/ folder\n", g_vectors.c_str());
        return 2;
    }
    g_public = !file_exists(g_vectors + "/pad_bus.json");

    run_file("crc16.json", check_crc);
    run_file("host_frames.json", check_host);
    run_file("stream_frames.json", check_stream);
    run_file("status.json", check_status);
    run_file("ota_frames.json", check_ota);
    run_file("sync_events.json", check_sync);
    run_file("vocabulary.json", check_vocabulary);
    if (!g_public) {
        run_file("pad_bus.json", check_crc_rule);
        run_file("boot_frames.json", check_crc_rule);
    }

    // Totals: every case is checked, and every anchor among them. The clock-map vectors (FDT time to a host clock,
    // for LSL) are for clients that map clocks; this one does not, so they are not read here.
    const std::map<std::string, int> expected_cases = {
        {"crc16.json", 6},      {"host_frames.json", 24}, {"stream_frames.json", 13},
        {"status.json", 6},     {"ota_frames.json", g_public ? 4 : 8},
        {"sync_events.json", 13}, {"vocabulary.json", 7}};
    int checked = 0;
    int anchors = 0;
    for (const auto& entry : expected_cases) {
        const Tally& tally = g_tally[entry.first];
        check::counts().scope = entry.first;
        CHECK_EQ(tally.checked, entry.second);
        CHECK_EQ(tally.out_of_scope, 0);
        checked += tally.checked;
        anchors += tally.anchors;
    }
    check::counts().scope.clear();
    CHECK_EQ(anchors, 20);
    if (!g_public) {
        CHECK_EQ(g_tally["pad_bus.json"].checked, 12);
        CHECK_EQ(g_tally["boot_frames.json"].checked, 8);
    }
    std::printf("vectors: %d cases checked (%d anchors) in %s%s\n", checked, anchors, g_vectors.c_str(),
                g_public ? "" : ", plus the CRC rule of pad_bus.json and boot_frames.json");
    return check::finish("fdt_test_vectors");
}
