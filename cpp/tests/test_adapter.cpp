// The motion capture sketch's arithmetic (examples/mocap_adapter.hpp) on the vocabulary vector's sample: wire
// (12, 25, 812, 31, -44, 3) is Fx 12 N, Fy 25 N, Fz 812 N and moments 31, -44 and 3 N*m about the point 30 mm below
// the top surface.
//
// Apache-2.0. Copyright 2026 Movetrics.

#include "mocap_adapter.hpp"

#include "check.hpp"

#include <cmath>
#include <vector>

using namespace movetrics::fdt;
using namespace movetrics::fdt::mocap;

namespace {

StreamFrame wire_sample() {
    StreamFrame w;
    w.platform_address = 1;
    w.time_stamp = 100;
    w.force_x = 12;
    w.force_y = 25;
    w.force_z = 812;
    w.moment_x = 31;
    w.moment_y = -44;
    w.moment_z = 3;
    return w;
}

void channels() {
    check::counts().scope = "channels";
    const Channels amti = amti_channels(wire_sample());
    CHECK_NEAR(amti.fx, 12, 1e-12);
    CHECK_NEAR(amti.fy, 25, 1e-12);
    CHECK_NEAR(amti.fz, 812, 1e-12);
    CHECK_NEAR(amti.mx, 31 - 0.030 * 25, 1e-12);   // 30.25 N*m about the top centre
    CHECK_NEAR(amti.my, -44 + 0.030 * 12, 1e-12);  // -43.64 N*m
    CHECK_NEAR(amti.mz, 3, 1e-12);

    // The same from the Sample the converter makes of that frame.
    SampleConverter converter(2000);
    std::vector<Item> out;
    converter.push(wire_sample(), out);
    const Sample& s = std::get<Sample>(out.at(0));
    const Channels again = amti_channels(s);
    CHECK_NEAR(again.mx, amti.mx, 1e-12);
    CHECK_NEAR(again.my, amti.my, 1e-12);
    CHECK_NEAR(again.fy, amti.fy, 1e-12);

    // C3D TYPE 2 in a file in mm: the ground reaction, N*mm (merge-c3d writes these numbers).
    const Channels c3d = c3d_type2_channels(amti);
    CHECK_NEAR(c3d.fx, -12, 1e-9);
    CHECK_NEAR(c3d.fy, -25, 1e-9);
    CHECK_NEAR(c3d.fz, -812, 1e-9);
    CHECK_NEAR(c3d.mx, -30250, 1e-9);
    CHECK_NEAR(c3d.my, 43640, 1e-9);
    CHECK_NEAR(c3d.mz, -3000, 1e-9);
    const Channels metres = c3d_type2_channels(amti, 1000.0);
    CHECK_NEAR(metres.mx, -30.25, 1e-12);
}

void geometry() {
    check::counts().scope = "geometry";
    // The two plates of a sample plate file from a camera system: diag(1, -1, -1) and diag(-1, 1, -1).
    const PlateGeometry one = flat_plate(230, 250, 0);
    const PlateGeometry two = flat_plate(230, -270, 180);
    const double expect_one[3][3] = {{1, 0, 0}, {0, -1, 0}, {0, 0, -1}};
    const double expect_two[3][3] = {{-1, 0, 0}, {0, 1, 0}, {0, 0, -1}};
    for (std::size_t r = 0; r < 3; ++r) {
        for (std::size_t c = 0; c < 3; ++c) {
            CHECK_EQ(one.axes[r][c], expect_one[r][c]);
            CHECK_EQ(two.axes[r][c], expect_two[r][c]);
        }
    }
    // The axes are right-handed: x cross y is z.
    const PlateGeometry turned = flat_plate(0, 0, 30);
    const auto& a = turned.axes;
    const double zx = a[1][0] * a[2][1] - a[2][0] * a[1][1];
    const double zy = a[2][0] * a[0][1] - a[0][0] * a[2][1];
    const double zz = a[0][0] * a[1][1] - a[1][0] * a[0][1];
    CHECK_NEAR(zx, a[0][2], 1e-12);
    CHECK_NEAR(zy, a[1][2], 1e-12);
    CHECK_NEAR(zz, a[2][2], 1e-12);
}

void lab() {
    check::counts().scope = "lab";
    const Channels amti = amti_channels(wire_sample());
    // The CoP on the plate is the vocabulary's: 53.74 mm along x, 37.25 mm along y.
    const LabWrench one = lab_wrench(amti, flat_plate(230, 250, 0));
    CHECK(one.loaded);
    CHECK_NEAR(one.force_n[0], -12, 1e-12);
    CHECK_NEAR(one.force_n[1], 25, 1e-12);
    CHECK_NEAR(one.force_n[2], 812, 1e-12);  // the ground reaction points up
    CHECK_NEAR(one.cop_mm[0], 230 + 1000 * 0.05374384236453202, 1e-9);
    CHECK_NEAR(one.cop_mm[1], 250 - 1000 * 0.03725369458128079, 1e-9);
    CHECK_NEAR(one.cop_mm[2], 0, 1e-12);
    const double x = 0.05374384236453202, y = 0.03725369458128079;
    CHECK_NEAR(one.free_moment_nm, 3 - x * 25 + y * 12, 1e-12);

    const LabWrench two = lab_wrench(amti, flat_plate(230, -270, 180));
    CHECK_NEAR(two.force_n[0], 12, 1e-12);
    CHECK_NEAR(two.force_n[1], -25, 1e-12);
    CHECK_NEAR(two.cop_mm[0], 230 - 1000 * x, 1e-9);
    CHECK_NEAR(two.cop_mm[1], -270 + 1000 * y, 1e-9);

    // A turned plate: the CoP turns with it and stays at the same distance from the centre.
    const LabWrench turned = lab_wrench(amti, flat_plate(100, 100, 90));
    CHECK_NEAR(std::hypot(turned.cop_mm[0] - 100, turned.cop_mm[1] - 100), 1000 * std::hypot(x, y), 1e-9);
    CHECK_NEAR(std::hypot(turned.force_n[0], turned.force_n[1]), std::hypot(12.0, 25.0), 1e-12);

    // Below 50 N there is no CoP.
    Channels light = amti;
    light.fz = 49;
    const LabWrench empty = lab_wrench(light, flat_plate(0, 0, 0));
    CHECK(!empty.loaded);
    CHECK(std::isnan(empty.cop_mm[0]));
}

void blocks() {
    check::counts().scope = "blocks";
    AnalogBlocks packer(2, 1000, 100);
    CHECK(packer.valid());
    CHECK_EQ(packer.channels(), 12);
    CHECK_EQ(packer.subframes(), 10);
    CHECK(!AnalogBlocks(2, 1000, 120).valid());  // 1,000 is not a whole multiple of 120

    // Stamps 10, 20 ... 250 (0.001 s to 0.025 s) on both plates; plate 2 misses stamp 150.
    SampleConverter converter(1000);
    std::vector<Item> items;
    for (std::uint32_t stamp = 10; stamp <= 250; stamp += 10) {
        for (std::uint8_t plate = 1; plate <= 2; ++plate) {
            if (plate == 2 && stamp == 150) continue;
            StreamFrame w = wire_sample();
            w.platform_address = plate;
            w.time_stamp = stamp;
            w.force_z = static_cast<std::int16_t>(stamp);  // so each sub-frame is recognisable
            converter.push(w, items);
        }
    }
    for (const Item& item : items) {
        if (const auto* s = std::get_if<Sample>(&item)) packer.add(*s);
    }
    CHECK_EQ(packer.completed().size(), std::size_t{2});  // camera frames 0 and 1; frame 2 is still open
    CHECK_EQ(packer.current_frame(), 2LL);
    if (packer.completed().size() == 2) {
        const std::vector<double>& frame0 = packer.completed()[0];
        const std::vector<double>& frame1 = packer.completed()[1];
        // Channel 2 is plate 1's Fz: sub-frame 0 of frame 0 had no sample (the stream starts at 1 ms).
        CHECK(std::isnan(frame0[2 * 10 + 0]));
        CHECK_NEAR(frame0[2 * 10 + 1], 10, 0);
        CHECK_NEAR(frame0[2 * 10 + 9], 90, 0);
        CHECK_NEAR(frame1[2 * 10 + 0], 100, 0);
        // Channel 8 is plate 2's Fz: its gap at 15 ms stays NaN.
        CHECK(std::isnan(frame1[8 * 10 + 5]));
        CHECK_NEAR(frame1[8 * 10 + 6], 160, 0);
        // Channel 3 is plate 1's Mx about the top centre.
        CHECK_NEAR(frame1[3 * 10 + 4], 31 - 0.030 * 25, 1e-12);
        CHECK_EQ(packer.completed_frames()[1], 1LL);
    }
    packer.take();
    CHECK(packer.completed().empty());
}

}  // namespace

int main() {
    channels();
    geometry();
    lab();
    blocks();
    return check::finish("fdt_test_adapter");
}
