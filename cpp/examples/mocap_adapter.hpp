// A sketch for engineers who bring the FDT into a motion capture program natively: the arithmetic between the FDT's
// stream and the force-plate conventions such programs read for digital plates. Header only, on top of
// movetrics/fdt.hpp. It is a starting point for a driver, not a driver: it has not been run inside such a program.
//
//   amti_channels()       the six channels of an AMTI-type plate: the force the subject applies to the plate, plate
//                         axes with z down into the plate, moments about the centre of the top surface, N and N*m
//   c3d_type2_channels()  the same as C3D FORCE_PLATFORM TYPE 2 channels: the ground reaction, N and N*mm, as the
//                         SDK's merge-c3d writes them
//   lab_wrench()          force, centre of pressure and free moment in the lab, for a plate placed as forceplate.ini
//                         places it (centre of the top surface in mm, and its axes as a 3x3 matrix)
//   AnalogBlocks          samples packed per camera frame, channel by channel, as analog sub-frames
//
// The FDT's wire values use the AMTI axes already (z down, Fz positive under load); only the moments move, from the
// FDT's reference point 30 mm below the top surface to the top surface. See docs/19 and docs/24 of the SDK.
//
// Apache-2.0. Copyright 2026 Movetrics.

#ifndef MOVETRICS_FDT_MOCAP_ADAPTER_HPP
#define MOVETRICS_FDT_MOCAP_ADAPTER_HPP

#include "movetrics/fdt.hpp"

#include <array>
#include <cmath>
#include <cstddef>
#include <limits>
#include <vector>

namespace movetrics {
namespace fdt {
namespace mocap {

// One plate's six channels, in the order Fx Fy Fz Mx My Mz.
struct Channels {
    double fx = 0, fy = 0, fz = 0, mx = 0, my = 0, mz = 0;
};

// AMTI-type channels from a wire frame: forces as they are, moments moved up to the centre of the top surface.
inline Channels amti_channels(const StreamFrame& w) {
    const double d = kMomentReferenceDepthM;
    const double fx = w.force_x, fy = w.force_y, fz = w.force_z;
    return {fx, fy, fz, w.moment_x - d * fy, w.moment_y + d * fx, static_cast<double>(w.moment_z)};
}

// The same from a Sample (SI units, plate frame): the plate frame differs from the wire in the sign of Fy and Mx.
inline Channels amti_channels(const Sample& s) {
    const double d = kMomentReferenceDepthM;
    const double wx = s.fx, wy = -s.fy, wz = s.fz, wmx = -s.mx, wmy = s.my, wmz = s.mz;
    return {wx, wy, wz, wmx - d * wy, wmy + d * wx, wmz};
}

// C3D TYPE 2 channels: the ground reaction (minus the AMTI channels), moments in N times the file's length unit.
// mm_per_unit is 1 for a file in mm (moments in N*mm) and 1000 for a file in m.
inline Channels c3d_type2_channels(const Channels& amti, double mm_per_unit = 1.0) {
    const double k = 1000.0 / mm_per_unit;
    return {-amti.fx, -amti.fy, -amti.fz, -amti.mx * k, -amti.my * k, -amti.mz * k};
}

// A plate in the lab: the centre of its top surface (mm) and its axes. axes[r][c] is row r, column c of the 3x3
// matrix whose columns are the plate's x, y and z axes in lab coordinates, as the rotation block of forceplate.ini
// lists them. Plates lie flat, z down into the plate.
struct PlateGeometry {
    std::array<double, 3> centre_mm{};
    std::array<std::array<double, 3>, 3> axes{{{1, 0, 0}, {0, -1, 0}, {0, 0, -1}}};
};

// A flat plate in a lab with z up: its centre in mm, and the direction of its x axis as an angle from the lab's x
// axis, counter-clockwise seen from above. 0 gives the matrix diag(1, -1, -1), 180 gives diag(-1, 1, -1).
inline PlateGeometry flat_plate(double x_mm, double y_mm, double angle_deg, double z_mm = 0.0) {
    const double a = angle_deg * 3.14159265358979323846 / 180.0;
    double c = std::cos(a), s = std::sin(a);
    // Keep exact zeros and ones for the right angles, so a written matrix reads 1, -1 and 0.
    if (std::fabs(c) < 1e-12) c = 0.0;
    if (std::fabs(s) < 1e-12) s = 0.0;
    PlateGeometry plate;
    plate.centre_mm = {x_mm, y_mm, z_mm};
    plate.axes = {{{c, s, 0.0}, {s, -c, 0.0}, {0.0, 0.0, -1.0}}};
    return plate;
}

// What one plate's channels mean in the lab.
struct LabWrench {
    std::array<double, 3> force_n{};  // the ground reaction: the force the plate exerts on the subject
    std::array<double, 3> cop_mm{};   // on the top surface; NaN when the plate carries less than min_fz_n
    double free_moment_nm = 0;        // the ground reaction's moment about the vertical through the CoP; NaN as above
    bool loaded = false;
};

inline LabWrench lab_wrench(const Channels& amti, const PlateGeometry& plate, double min_fz_n = kCopMinFzN) {
    const auto& r = plate.axes;
    LabWrench out;
    const double f[3] = {amti.fx, amti.fy, amti.fz};
    for (std::size_t row = 0; row < 3; ++row) {
        out.force_n[row] = -(r[row][0] * f[0] + r[row][1] * f[1] + r[row][2] * f[2]);
    }
    out.loaded = amti.fz >= min_fz_n;
    if (!out.loaded) {
        const double nan = std::numeric_limits<double>::quiet_NaN();
        out.cop_mm = {nan, nan, nan};
        out.free_moment_nm = nan;
        return out;
    }
    // On the top surface (z = 0) of a plate with z down: x = -My / Fz, y = Mx / Fz, in m.
    const double x = -amti.my / amti.fz;
    const double y = amti.mx / amti.fz;
    for (std::size_t row = 0; row < 3; ++row) {
        out.cop_mm[row] = plate.centre_mm[row] + 1000.0 * (r[row][0] * x + r[row][1] * y);
    }
    // The moment left about the plate's z axis once the force acts at the CoP; the ground reaction carries minus it.
    const double tz = amti.mz - x * amti.fy + y * amti.fx;
    out.free_moment_nm = -tz * r[2][2];
    return out;
}

// Packs samples into one block per camera frame: six channels per plate (Fx Fy Fz Mx My Mz of plate 1, then plate 2
// ...), each holding the frame's sub-frames in time order, channel by channel, as an analog-channel frame of a motion
// capture SDK holds them. The FDT rate must be a whole multiple of the camera rate: 1,000 frames per second with a
// 100 Hz camera gives 10 sub-frames per frame. FDT time 0 is the start of camera frame 0; align the clocks first
// (a sync pulse or a trigger). A sub-frame with no sample (a gap) stays NaN.
class AnalogBlocks {
public:
    AnalogBlocks(int plates, int fdt_rate_hz, int camera_rate_hz)
        : plates_(plates), per_frame_(camera_rate_hz > 0 ? fdt_rate_hz / camera_rate_hz : 0), rate_(fdt_rate_hz) {
        valid_ = plates > 0 && camera_rate_hz > 0 && fdt_rate_hz % camera_rate_hz == 0 && per_frame_ > 0;
        reset_block(0);
    }

    bool valid() const { return valid_; }
    int channels() const { return 6 * plates_; }
    int subframes() const { return per_frame_; }

    // Adds one sample. When it belongs to a later camera frame, the current block is complete: it moves to
    // completed() first. Samples of earlier frames, and of plates beyond the count, are ignored.
    void add(const Sample& s) {
        if (!valid_ || s.plate < 1 || s.plate > plates_) return;
        const long long tick = std::llround(s.t * rate_);
        const long long frame = tick / per_frame_;
        if (frame < frame_) return;
        while (frame > frame_) {
            done_.push_back(block_);
            done_frames_.push_back(frame_);
            reset_block(frame_ + 1);
        }
        const std::size_t sub = static_cast<std::size_t>(tick % per_frame_);
        const Channels c = amti_channels(s);
        const double values[6] = {c.fx, c.fy, c.fz, c.mx, c.my, c.mz};
        for (int k = 0; k < 6; ++k) at(6 * (s.plate - 1) + k, sub) = values[k];
    }

    // Completed blocks, oldest first: channels() x subframes() values each, channel-major. take() empties the list.
    const std::vector<std::vector<double>>& completed() const { return done_; }
    const std::vector<long long>& completed_frames() const { return done_frames_; }
    void take() {
        done_.clear();
        done_frames_.clear();
    }

    // The block being filled, and its camera frame.
    const std::vector<double>& current() const { return block_; }
    long long current_frame() const { return frame_; }

private:
    double& at(int channel, std::size_t sub) {
        return block_[static_cast<std::size_t>(channel) * static_cast<std::size_t>(per_frame_) + sub];
    }
    void reset_block(long long frame) {
        frame_ = frame;
        block_.assign(static_cast<std::size_t>(channels()) * static_cast<std::size_t>(per_frame_ > 0 ? per_frame_ : 0),
                      std::numeric_limits<double>::quiet_NaN());
    }

    int plates_;
    int per_frame_;
    int rate_;
    bool valid_ = false;
    long long frame_ = 0;
    std::vector<double> block_;
    std::vector<std::vector<double>> done_;
    std::vector<long long> done_frames_;
};

}  // namespace mocap
}  // namespace fdt
}  // namespace movetrics

#endif  // MOVETRICS_FDT_MOCAP_ADAPTER_HPP
