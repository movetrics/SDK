// Sample client for the Movetrics FDT: connect, read the versions and the plates, set the rate, stream, print each
// plate's forces, moments and centre of pressure, and stop cleanly. Start here when you integrate the FDT into a
// C++ application; every call it makes is in movetrics/fdt_client.hpp.
//
//     fdt_sample_client COM3                       the FDT on a Windows COM port
//     fdt_sample_client /dev/ttyUSB0 --rate 2000   Linux; /dev/cu.usbserial-XXXX on macOS
//     fdt_sample_client tcp:127.0.0.1:7800         the SDK's simulator: python -m movetrics_fdt simulate --tcp 7800
//
// Apache-2.0. Copyright 2026 Movetrics.

#include "movetrics/fdt_client.hpp"

#include <cmath>
#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <stdexcept>
#include <string>

namespace fdt = movetrics::fdt;

namespace {

volatile std::sig_atomic_t g_stop = 0;
void on_interrupt(int) { g_stop = 1; }  // Ctrl-C: leave the loop, then stop the stream cleanly

// After START the first frame comes within about 2.5 s, also right after a reset with four plates; a host that waits
// 8 s before it gives up is safe.
constexpr int kFirstFrameTimeoutMs = 8000;

struct Options {
    std::string link;
    int rate = 1000;
    int cutoff = 0;
    double seconds = 10;
    std::string sync = "none";
    int print_ms = 500;
};

int usage(const char* program) {
    std::printf(
        "usage: %s LINK [--rate N] [--cutoff HZ] [--seconds S] [--sync MODE] [--print-ms MS]\n"
        "\n"
        "  LINK        COM3 (Windows), /dev/ttyUSB0 (Linux), /dev/cu.usbserial-XXXX (macOS), or tcp:HOST:PORT for\n"
        "              the simulator (python -m movetrics_fdt simulate --tcp 7800)\n"
        "  --rate      frames per second per plate, 50 to 2000 (default 1000; at most 1000 with four plates)\n"
        "  --cutoff    the FDT's low-pass in Hz, 0 = off (default 0)\n"
        "  --seconds   how long to stream, 0 = until Ctrl-C (default 10)\n"
        "  --sync      FDTs with a sync jack: none (default: not sent), off, events, master, pulses,\n"
        "              start-on-rise, gate\n"
        "  --print-ms  how often to print the latest sample of each plate (default 500)\n",
        program);
    return 2;
}

bool parse(int argc, char** argv, Options& options) {
    for (int i = 1; i < argc; ++i) {
        const std::string arg = argv[i];
        const bool has_value = i + 1 < argc;
        if (arg == "--rate" && has_value) {
            options.rate = std::atoi(argv[++i]);
        } else if (arg == "--cutoff" && has_value) {
            options.cutoff = std::atoi(argv[++i]);
        } else if (arg == "--seconds" && has_value) {
            options.seconds = std::atof(argv[++i]);
        } else if (arg == "--sync" && has_value) {
            options.sync = argv[++i];
        } else if (arg == "--print-ms" && has_value) {
            options.print_ms = std::atoi(argv[++i]);
        } else if (!arg.empty() && arg[0] != '-' && options.link.empty()) {
            options.link = arg;
        } else {
            return false;
        }
    }
    return !options.link.empty();
}

// The sync mode bits for a --sync name, or -1 for an unknown name. Every mode except "off" also asks for event
// frames, so each edge on the jack shows up in the stream with its time.
int sync_bits(const std::string& name) {
    using namespace fdt::sync_mode;
    if (name == "off") return OFF;
    if (name == "events") return EVENT_FRAMES;
    if (name == "master") return MASTER_OUT | EVENT_FRAMES;  // SYNC OUT is high while the stream runs
    if (name == "pulses") return PULSE_TRAIN | EVENT_FRAMES;  // SYNC OUT pulses every 1,000 ms while streaming
    if (name == "start-on-rise") return START_ON_RISE | EVENT_FRAMES;
    if (name == "gate") return START_ON_RISE | STOP_ON_FALL | EVENT_FRAMES;
    return -1;
}

std::string mm(double metres) {
    if (std::isnan(metres)) return "      -";  // no centre of pressure below 50 N
    char text[32];
    std::snprintf(text, sizeof text, "%7.1f", metres * 1000.0);
    return text;
}

void print_header() {
    std::printf("    t (s) plate    Fx (N)    Fy (N)    Fz (N)  Mx (N*m)  My (N*m)  Mz (N*m) CoPx (mm) CoPy (mm)\n");
}

void print_sample(const fdt::Sample& s) {
    std::printf("%9.4f %5d %9.1f %9.1f %9.1f %9.2f %9.2f %9.2f   %s   %s\n", s.t, s.plate, s.fx, s.fy, s.fz, s.mx,
                s.my, s.mz, mm(s.cop_x).c_str(), mm(s.cop_y).c_str());
}

struct PlateCount {
    std::uint64_t samples = 0;
    double first_t = 0;
    double last_t = 0;
};

int run(const Options& options) {
    std::printf("Movetrics FDT sample client (library %s)\n", fdt::kLibraryVersion);
    fdt::Client client(fdt::open_link(options.link));
    std::printf("link      %s\n", client.link_name().c_str());

    // 1. Who is there: the firmware versions and the plates the FDT found.
    const fdt::FirmwareVersion version = client.firmware_version();
    std::printf("firmware  FDT %s, Bluetooth bridge %s\n", version.stm32.c_str(), version.esp32.c_str());
    const fdt::Status status = client.status();
    std::string plates;
    for (const fdt::StatusRecord& record : status.records) {
        if (record.platform_address == 0) continue;  // the general record
        plates += (plates.empty() ? "" : ", ") + std::to_string(record.platform_address);
    }
    std::printf("plates    %s (GET_STATUS %s)\n", plates.empty() ? "none found" : plates.c_str(),
                status.length_class.c_str());

    // 2. The rate and the low-pass: the FDT keeps them in RAM only, so set them after every connect.
    client.set_rate(options.rate, options.cutoff);
    if (options.cutoff == 0) {
        std::printf("rate      %d frames per second per plate, low-pass off\n", options.rate);
    } else {
        std::printf("rate      %d frames per second per plate, low-pass %d Hz\n", options.rate, options.cutoff);
    }

    // 3. Optional: the sync jack.
    bool armed = false;
    if (options.sync != "none") {
        const int bits = sync_bits(options.sync);
        if (bits < 0) {
            std::fprintf(stderr, "unknown --sync mode '%s'\n", options.sync.c_str());
            return 2;
        }
        if (!client.get_sync_mode()) {
            std::printf("sync      this FDT has no sync jack; streaming without it\n");
        } else {
            client.set_sync_mode(static_cast<std::uint8_t>(bits));
            armed = (bits & fdt::sync_mode::START_ON_RISE) != 0;
            std::printf("sync      %s (mode 0x%02X)\n", options.sync.c_str(), bits);
        }
    }

    // 4. Stream. poll() returns Samples, Events and Gaps in the order they happened; call it often.
    std::signal(SIGINT, on_interrupt);
    client.start_stream();
    const std::uint64_t started = fdt::steady_ms();
    const std::uint64_t duration_ms = static_cast<std::uint64_t>(options.seconds * 1000.0);
    if (armed) {
        std::printf("armed: the stream starts at the next rising edge on SYNC IN (Ctrl-C stops)\n");
    } else if (duration_ms) {
        std::printf("streaming for %g s (Ctrl-C stops)\n", options.seconds);
    } else {
        std::printf("streaming until Ctrl-C\n");
    }
    print_header();

    std::map<int, PlateCount> counts;
    std::map<int, fdt::Sample> latest;
    std::uint64_t gaps = 0;
    long long missing = 0;
    std::uint64_t events = 0;
    std::uint64_t next_print = started + static_cast<std::uint64_t>(options.print_ms);
    bool any = false;
    while (!g_stop) {
        const std::uint64_t now = fdt::steady_ms();
        if (duration_ms && now - started >= duration_ms) break;
        if (!any && !armed && now - started >= static_cast<std::uint64_t>(kFirstFrameTimeoutMs)) break;
        for (const fdt::Item& item : client.poll(20)) {
            if (const auto* sample = std::get_if<fdt::Sample>(&item)) {
                PlateCount& count = counts[sample->plate];
                if (count.samples++ == 0) count.first_t = sample->t;
                count.last_t = sample->t;
                latest[sample->plate] = *sample;
                any = true;
            } else if (const auto* event = std::get_if<fdt::Event>(&item)) {
                ++events;
                std::printf("%9.6f event %s (source %d, count %u)\n", event->t, event->name.c_str(), event->source,
                            event->count);
            } else if (const auto* gap = std::get_if<fdt::Gap>(&item)) {
                ++gaps;
                missing += gap->missing;
                std::printf("%9.4f gap   plate %d: %lld frames missing after %.4f s\n", gap->end_t, gap->plate,
                            gap->missing, gap->start_t);
            }
        }
        if (fdt::steady_ms() >= next_print) {
            for (const auto& entry : latest) print_sample(entry.second);
            latest.clear();
            next_print += static_cast<std::uint64_t>(options.print_ms);
        }
    }

    // 5. Stop, and read what the FDT sent before its ACK.
    client.stop_stream();
    for (const fdt::Item& item : client.poll(0)) {
        if (const auto* sample = std::get_if<fdt::Sample>(&item)) {
            PlateCount& count = counts[sample->plate];
            if (count.samples++ == 0) count.first_t = sample->t;
            count.last_t = sample->t;
        }
    }
    std::printf("stopped:");
    for (const auto& entry : counts) {
        const PlateCount& c = entry.second;
        const double span = c.last_t - c.first_t;
        std::printf(" plate %d %llu samples (%.1f/s);", entry.first, static_cast<unsigned long long>(c.samples),
                    span > 0 ? static_cast<double>(c.samples - 1) / span : 0.0);
    }
    std::printf(" %llu gaps (%lld frames missing), %llu events, %llu dropped by the queue, %llu bytes discarded\n",
                static_cast<unsigned long long>(gaps), missing, static_cast<unsigned long long>(events),
                static_cast<unsigned long long>(client.dropped_frames()),
                static_cast<unsigned long long>(client.discarded_bytes()));
    if (!any) {
        std::fprintf(stderr, "no frames within %d s of START: check that the plates are connected and powered\n",
                     kFirstFrameTimeoutMs / 1000);
        return 3;
    }
    return 0;
}

}  // namespace

int main(int argc, char** argv) {
    Options options;
    if (!parse(argc, argv, options)) return usage(argv[0]);
    try {
        return run(options);
    } catch (const std::invalid_argument& error) {
        std::fprintf(stderr, "error: %s\n", error.what());
        return 2;
    } catch (const std::exception& error) {
        std::fprintf(stderr, "error: %s\n", error.what());
        return 1;
    }
}
