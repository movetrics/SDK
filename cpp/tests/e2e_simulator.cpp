// End to end: the C++ client against the SDK's simulator (python -m movetrics_fdt simulate), over TCP or a
// pseudo-terminal. run_e2e.py starts the simulator for each scenario and runs this program:
//
//     fdt_test_e2e LINK SCENARIO      SCENARIO: basic, sync, drops, four or serial
//
// Apache-2.0. Copyright 2026 Movetrics.

#include "movetrics/fdt_client.hpp"

#include "check.hpp"

#include <cmath>
#include <cstdio>
#include <map>
#include <string>
#include <vector>

using namespace movetrics::fdt;

namespace {

struct Collected {
    std::map<int, std::vector<Sample>> samples;
    std::vector<Event> events;
    std::vector<Gap> gaps;
};

void take(std::vector<Item> items, Collected& into) {
    for (Item& item : items) {
        if (auto* s = std::get_if<Sample>(&item)) into.samples[s->plate].push_back(*s);
        else if (auto* e = std::get_if<Event>(&item)) into.events.push_back(*e);
        else if (auto* g = std::get_if<Gap>(&item)) into.gaps.push_back(*g);
    }
}

Collected stream_for(Client& client, int ms) {
    Collected c;
    client.start_stream();
    const std::uint64_t end = steady_ms() + static_cast<std::uint64_t>(ms);
    while (steady_ms() < end) take(client.poll(20), c);
    client.stop_stream();
    take(client.poll(0), c);  // what the FDT sent before its ACK
    return c;
}

// Each plate's stamps step by exactly one period from the first frame after START, and both counts agree.
void check_grid(const Collected& c, int plates, int period_ticks, std::size_t at_least) {
    CHECK_EQ(c.samples.size(), static_cast<std::size_t>(plates));
    std::size_t first_count = 0;
    for (const auto& entry : c.samples) {
        const std::vector<Sample>& s = entry.second;
        CHECK(s.size() >= at_least);
        if (s.empty()) continue;
        if (first_count == 0) first_count = s.size();
        CHECK_EQ(s.size(), first_count);
        CHECK_EQ(s.front().stamp, static_cast<std::uint64_t>(period_ticks));
        bool steady = true;
        for (std::size_t i = 1; i < s.size(); ++i) {
            steady = steady && s[i].stamp - s[i - 1].stamp == static_cast<std::uint64_t>(period_ticks);
        }
        CHECK(steady);
    }
}

void report(const char* scenario, const Client& client, const Collected& c) {
    std::printf("%s:", scenario);
    for (const auto& entry : c.samples) {
        std::printf(" plate %d %zu samples;", entry.first, entry.second.size());
    }
    std::printf(" %zu gaps, %zu events, %llu dropped, %llu bytes discarded\n", c.gaps.size(), c.events.size(),
                static_cast<unsigned long long>(client.dropped_frames()),
                static_cast<unsigned long long>(client.discarded_bytes()));
}

double mean_total_fz(const Collected& c, int first_plate, int second_plate) {
    const auto& a = c.samples.at(first_plate);
    const auto& b = c.samples.at(second_plate);
    double sum = 0;
    const std::size_t n = std::min(a.size(), b.size());
    for (std::size_t i = 0; i < n; ++i) sum += a[i].fz + b[i].fz;
    return n ? sum / static_cast<double>(n) : 0.0;
}

void basic(const std::string& link) {
    check::counts().scope = "basic";
    Client client(open_link(link));
    const FirmwareVersion version = client.firmware_version();
    CHECK_EQ(version.stm32, std::string("1.2.8.20"));
    CHECK_EQ(version.esp32, std::string("000.000.000"));
    const Status status = client.status();
    CHECK_EQ(status.length_class, std::string("86x3"));
    CHECK(!client.get_sync_mode().has_value());      // this firmware line has no sync jack: NACK 7
    CHECK_THROWS(Error, client.set_sync_mode(sync_mode::EVENT_FRAMES));
    CHECK_THROWS(FrameError, client.set_rate(1028));  // 04 04 on the wire: refused before sending
    CHECK_THROWS(std::invalid_argument, client.set_rate(3000));
    client.keep_alive(600);
    client.set_rate(1000, 0);

    const Collected c = stream_for(client, 2000);
    report("basic", client, c);
    check_grid(c, 2, 10, 1500);
    CHECK(c.gaps.empty());
    CHECK_EQ(client.placeholders(), std::uint64_t{2});
    CHECK_EQ(client.dropped_frames(), std::uint64_t{0});
    CHECK_EQ(client.discarded_bytes(), std::uint64_t{0});
    // The simulator's person of 750 N stands on both plates, the centre of pressure within 3 cm of each centre.
    CHECK_NEAR(mean_total_fz(c, 1, 2), 750.0, 15.0);
    bool near_centre = true;
    for (const auto& entry : c.samples) {
        for (const Sample& s : entry.second) near_centre = near_centre && std::hypot(s.cop_x, s.cop_y) < 0.03;
    }
    CHECK(near_centre);

    // A second stream: the stamps start again at one period, with new placeholders and no gap.
    const Collected again = stream_for(client, 500);
    report("basic, second stream", client, again);
    check_grid(again, 2, 10, 300);
    CHECK(again.gaps.empty());
    CHECK_EQ(client.placeholders(), std::uint64_t{2});

    client.start_stream();
    CHECK_THROWS(Error, client.start_stream());
    client.stop_stream();
}

void sync(const std::string& link) {
    check::counts().scope = "sync";
    Client client(open_link(link));
    const std::optional<SyncModeReply> before = client.get_sync_mode();
    CHECK(before.has_value());
    CHECK_THROWS(std::invalid_argument, client.set_sync_mode(sync_mode::MASTER_OUT | sync_mode::PULSE_TRAIN));
    client.set_sync_mode(sync_mode::EVENT_FRAMES);
    const std::optional<SyncModeReply> after = client.get_sync_mode();
    CHECK(after.has_value() && after->mode == sync_mode::EVENT_FRAMES);
    client.set_rate(1000, 0);
    const Collected c = stream_for(client, 2200);
    report("sync", client, c);
    check_grid(c, 2, 10, 1500);
    CHECK(c.gaps.empty());
    // SYNC IN gets a 5 ms pulse every 0.5 s: each rise and each fall arrives as an event with its time.
    std::vector<double> rises, falls;
    for (const Event& e : c.events) {
        if (e.name == "sync_in_rise") rises.push_back(e.t);
        if (e.name == "sync_in_fall") falls.push_back(e.t);
    }
    CHECK(rises.size() >= 3);
    CHECK(falls.size() >= 3);
    for (std::size_t i = 1; i < rises.size(); ++i) CHECK_NEAR(rises[i] - rises[i - 1], 0.5, 0.05);
    // The first fall after the first rise ends the 5 ms pulse.
    for (double fall : falls) {
        if (rises.empty() || fall <= rises.front()) continue;
        CHECK(fall - rises.front() > 0.002 && fall - rises.front() < 0.05);
        break;
    }
    const double first_t = c.samples.at(1).front().t;
    const double last_t = c.samples.at(1).back().t;
    for (const Event& e : c.events) CHECK(e.t >= first_t - 0.01 && e.t <= last_t + 0.01);
    client.set_sync_mode(sync_mode::OFF);
}

void drops(const std::string& link) {
    check::counts().scope = "drops";
    Client client(open_link(link));
    client.set_rate(1000, 0);
    const Collected c = stream_for(client, 1500);
    report("drops", client, c);
    // The simulator drops one frame in 101: each loss is a gap of exactly one frame on that plate.
    CHECK(c.gaps.size() >= 10);
    long long missing = 0;
    bool single = true;
    for (const Gap& g : c.gaps) {
        single = single && g.missing == 1;
        missing += g.missing;
    }
    CHECK(single);
    CHECK_EQ(client.gaps(), static_cast<std::uint64_t>(c.gaps.size()));
    // Samples plus missing frames fill each plate's grid from its first to its last stamp.
    long long slots = 0, held = 0;
    for (const auto& entry : c.samples) {
        const std::vector<Sample>& s = entry.second;
        if (s.empty()) continue;
        slots += static_cast<long long>((s.back().stamp - s.front().stamp) / 10 + 1);
        held += static_cast<long long>(s.size());
    }
    CHECK_EQ(held + missing, slots);
}

void four(const std::string& link) {
    check::counts().scope = "four";
    Client client(open_link(link));
    const Status status = client.status();
    CHECK_EQ(status.length_class, std::string("86x5"));
    client.set_rate(1000, 0);  // with four plates the USB line carries at most 1,000 frames per second per plate
    const Collected c = stream_for(client, 1500);
    report("four", client, c);
    check_grid(c, 4, 10, 1000);
    CHECK(c.gaps.empty());
    CHECK_EQ(client.placeholders(), std::uint64_t{4});
    CHECK_NEAR(mean_total_fz(c, 1, 2), 750.0, 15.0);
    CHECK_NEAR(mean_total_fz(c, 3, 4), 750.0, 15.0);
}

void serial(const std::string& link) {
    check::counts().scope = "serial";
    Client client(open_link(link));  // a path: the POSIX serial link, 1,500,000 baud 8N1 on a pseudo-terminal
    CHECK_EQ(client.firmware_version().stm32, std::string("1.2.8.20"));
    client.set_rate(2000, 0);
    const Collected c = stream_for(client, 1000);
    report("serial", client, c);
    check_grid(c, 2, 5, 1500);
    CHECK(c.gaps.empty());
    CHECK_EQ(client.discarded_bytes(), std::uint64_t{0});
}

}  // namespace

int main(int argc, char** argv) {
    if (argc != 3) {
        std::fprintf(stderr, "usage: %s LINK basic|sync|drops|four|serial\n", argv[0]);
        return 2;
    }
    const std::string link = argv[1];
    const std::string scenario = argv[2];
    try {
        if (scenario == "basic") basic(link);
        else if (scenario == "sync") sync(link);
        else if (scenario == "drops") drops(link);
        else if (scenario == "four") four(link);
        else if (scenario == "serial") serial(link);
        else {
            std::fprintf(stderr, "unknown scenario %s\n", scenario.c_str());
            return 2;
        }
    } catch (const std::exception& error) {
        ::check::report(false, __FILE__, __LINE__, std::string("threw: ") + error.what());
    }
    return check::finish(("fdt_test_e2e " + scenario).c_str());
}
