"""NOKOV SDK client (experimental): the layouts, the conversions, and the library in a child process.

The layout and conversion tests need nothing. The stand-in tests compile a small library with the system's C compiler
and run the whole path (ctypes, child process, queue) against it. The library tests run when MOVETRICS_NOKOV_SDK
names NOKOV's libnokov_sdk.so (from github.com/NOKOV-MOCAP/mocap_nokov, deps/nokov_sdk/lib/x64); none of them needs
a XINGYING server.
"""

import ctypes
import ctypes.util
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from ctypes import POINTER, c_char_p, cast, sizeof

from movetrics_fdt import nokov_sdk
from movetrics_fdt.nokov_sdk import (NokovAnalogFrame, NokovClient, NokovForcePlates, NokovFrame, NokovNotice,
                                     NokovSdkError, _AnalogChannelFrame, _DataDescriptions, _DataParam,
                                     _ForcePlateDescription, _ForcePlates, _Frame, _FrameOfMocapData,
                                     _MarkerSetDescription, _NotifyMsg, _RigidBodyDescription, _ServerDescription,
                                     _SkeletonDescription, _analog_frame_from_c, _descriptions_from_c, _extension,
                                     _force_plates_from_c, _frame_from_c, _layout_check, _notice_from_c, _server_from_c,
                                     _test_frame, _text, check_library, library_path)

LIBRARY = os.environ.get(nokov_sdk.ENV_LIBRARY, "")
SIXTY_FOUR_BIT = sizeof(ctypes.c_void_p) == 8
C_COMPILER = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")

# Compiled from NOKOV's NokovSDKTypes.h with g++ on x86-64 (sizeof and offsetof in a probe program): the header of
# the library builds 2.5.51.57 and 2.5.53.12, and the header of NOKOV's SDK 4.1.0 (the current one on GitHub), which
# adds the structures from _FrameOfMocapData on.
HEADER_SIZES = {"_ForcePlateData": 28, "_ForcePlates": 232, "_ForcePlateDescription": 8584, "_Frame": 152208,
                "_RigidBodyData": 72, "_Marker": 24, "_MarkerSetData": 272, "_SkeletonData": 16, "_DataDescription": 16,
                "_DataDescriptions": 3208, "_ServerDescription": 525, "_RigidBodyDescription": 292,
                "_SkeletonDescription": 58664, "_MarkerSetDescription": 272, "_NotifyMsg": 136,
                "_FrameOfMocapData": 1032376, "_FrameExtendData": 880168, "_ExtendData": 88016,
                "_RigidBodyExtendData": 88, "_AnalogChannelFrame": 9640, "_DataParam": 20}
HEADER_OFFSETS = {
    ("_ForcePlates", "nForcePlates"): 4, ("_ForcePlates", "ForcePlates"): 8,
    ("_ForcePlateDescription", "fCalMat"): 76, ("_ForcePlateDescription", "fCorners"): 332,
    ("_ForcePlateDescription", "iPlateType"): 380, ("_ForcePlateDescription", "szChannelNames"): 392,
    ("_Frame", "nOtherMarkers"): 54408, ("_Frame", "OtherMarkers"): 54416, ("_Frame", "nRigidBodies"): 54424,
    ("_Frame", "RigidBodies"): 54432, ("_Frame", "nSkeletons"): 126432, ("_Frame", "nLabeledMarkers"): 128040,
    ("_Frame", "LabeledMarkers"): 128044, ("_Frame", "nAnalogdatas"): 152044, ("_Frame", "Analogdata"): 152048,
    ("_Frame", "fLatency"): 152176, ("_Frame", "Timecode"): 152180, ("_Frame", "iTimeStamp"): 152192,
    ("_Frame", "params"): 152200, ("_RigidBodyData", "Markers"): 40, ("_RigidBodyData", "MeanError"): 64,
    ("_RigidBodyData", "params"): 68, ("_DataDescription", "Data"): 8, ("_DataDescriptions", "arrDataDescriptions"): 8,
    ("_NotifyMsg", "nTimeStamp"): 24, ("_NotifyMsg", "sMsg"): 32,
    ("_FrameOfMocapData", "params"): 152200, ("_FrameOfMocapData", "extendData"): 152208,
    ("_FrameExtendData", "extendData"): 8, ("_ExtendData", "length"): 8, ("_ExtendData", "extendData"): 16,
    ("_RigidBodyExtendData", "reserve"): 72, ("_AnalogChannelFrame", "nSubFrame"): 8,
    ("_AnalogChannelFrame", "Analogdata"): 12, ("_AnalogChannelFrame", "Timecode"): 9612,
    ("_AnalogChannelFrame", "TimecodeSubframe"): 9616, ("_AnalogChannelFrame", "iTimeStamp"): 9624,
    ("_AnalogChannelFrame", "params"): 9632,
}


@unittest.skipUnless(SIXTY_FOUR_BIT, "the header offsets were compiled for 64-bit")
class LayoutTests(unittest.TestCase):
    def test_sizes_and_offsets_match_the_compiled_header(self):
        for name, size in HEADER_SIZES.items():
            self.assertEqual(sizeof(getattr(nokov_sdk, name)), size, name)
        for (name, member), offset in HEADER_OFFSETS.items():
            self.assertEqual(getattr(getattr(nokov_sdk, name), member).offset, offset, f"{name}.{member}")


class ConversionTests(unittest.TestCase):
    def test_a_frame_with_every_part(self):
        frame, keep = _test_frame()
        item = _frame_from_c(frame, 12.5)
        self.assertEqual((item.frame, item.arrival, item.timestamp, item.timecode, item.timecode_subframe, item.params),
                         (4242, 12.5, 1234567890123, 123456, 7, 3))
        self.assertAlmostEqual(item.latency, 0.0125, places=6)
        self.assertEqual(item.marker_sets, (("set0", ((1.0, 2.0, 3.0), (4.0, 5.0, 6.0))),))
        self.assertEqual(item.unlabeled_markers, ((7.0, 8.0, 9.0),))
        body = item.rigid_bodies[0]
        self.assertEqual((body.id, body.position, body.quaternion, body.mean_error, body.params),
                         (11, (1.5, 2.5, 3.5), (0.125, 0.25, 0.375, 0.875), 0.5, 5))
        self.assertEqual((body.markers, body.marker_ids, body.marker_sizes),
                         (((10.0, 11.0, 12.0), (13.0, 14.0, 15.0)), (21, 22), (14.0, 15.0)))
        skeleton = item.skeletons[0]
        self.assertEqual((skeleton.id, [bone.id for bone in skeleton.bones], skeleton.bones[1].position[0]), (30, [31, 32], 32.5))
        self.assertEqual([(m.id, m.x, m.size, m.params) for m in item.labeled_markers], [(41, 1.0, 9.0, 1), (42, 4.0, 9.5, 2)])
        self.assertEqual(item.analog, (1.25, 2.5, 3.75))
        self.assertEqual(item.clamped, ())
        self.assertIsInstance(frame, _FrameOfMocapData)  # full size, for the library's copy
        self.assertEqual(_extension(frame), (1, nokov_sdk.EXTEND_DATA_RIGID_BODY, 1, 88, 0, 0.0, -0.25, 1.5, 120.0,
                                             -3.0, 7))
        del keep

    def test_analog_channel_frames(self):
        data = _AnalogChannelFrame()
        data.iFrame, data.nAnalogdatas, data.nSubFrame = 812, 3, 4
        for channel in range(3):
            for subframe in range(4):
                data.Analogdata[channel][subframe] = 10.0 * channel + subframe
        data.Timecode, data.TimecodeSubframe, data.iTimeStamp, data.params = 5, 6, 1733400000123, 1
        item = _analog_frame_from_c(data, 2.5)
        self.assertEqual(item.channels, ((0.0, 1.0, 2.0, 3.0), (10.0, 11.0, 12.0, 13.0), (20.0, 21.0, 22.0, 23.0)))
        self.assertEqual((item.frame, item.arrival, item.timestamp, item.timecode, item.timecode_subframe, item.params,
                          item.subframes, item.clamped), (812, 2.5, 1733400000123, 5, 6, 1, 4, ()))
        data.nAnalogdatas, data.nSubFrame = 81, 31
        item = _analog_frame_from_c(data, 0.0)
        self.assertEqual((len(item.channels), item.subframes), (80, 30))
        self.assertEqual(item.clamped, ("analog channels: 81 read as 80, the header's limit",
                                        "analog sub-frames: 31 read as 30, the header's limit"))
        data.nAnalogdatas = 0
        self.assertEqual((_analog_frame_from_c(data, 0.0).channels, _analog_frame_from_c(data, 0.0).subframes), ((), 0))

    def test_notices(self):
        message = _NotifyMsg()
        message.nType, message.nValue = nokov_sdk.NOTIFY_FRAME_RATE_CHANGE, nokov_sdk.NOTIFY_UPDATE
        message.nParam1, message.nParam4, message.nTimeStamp = 240, -1, 1733400000123
        message.sMsg = "帧率 240".encode("utf-8")
        item = _notice_from_c(message, 1.0)
        self.assertEqual(item, NokovNotice(6, 4, (240, 0, 0, -1), 1733400000123, "帧率 240", 1.0))
        self.assertEqual(item.frame_rate, 240)
        message.nType = nokov_sdk.NOTIFY_RIGID_BODY_CHANGE
        self.assertIsNone(_notice_from_c(message, 1.0).frame_rate)

    def test_counts_beyond_the_header_limits_are_clamped_and_said(self):
        frame = _Frame()
        frame.nLabeledMarkers, frame.nAnalogdatas, frame.nRigidBodies, frame.nOtherMarkers = 5000, 40, -3, 7  # no array
        item = _frame_from_c(frame, 0.0)
        self.assertEqual((len(item.labeled_markers), len(item.analog), item.rigid_bodies, item.unlabeled_markers),
                         (1000, 32, (), ()))
        self.assertEqual(item.clamped, ("rigid bodies: -3 read as 0", "labeled markers: 5000 read as 1000, the header's limit",
                                        "analog values: 40 read as 32, the header's limit"))
        plates = _ForcePlates()
        plates.iFrame, plates.nForcePlates = 9, 12
        self.assertEqual(len(_force_plates_from_c(plates, 0.0).plates), 8)
        self.assertEqual(_force_plates_from_c(plates, 0.0).clamped, ("force plates: 12 read as 8, the header's limit",))

    def test_force_plates(self):
        plates = _ForcePlates()
        plates.iFrame, plates.nForcePlates = 77, 2
        for index, plate in enumerate(plates.ForcePlates[:2]):
            plate.Fxyz[:] = [1.0 + index, -2.0, 750.0]
            plate.xyz[:] = [100.0, 200.0 + index, 0.0]
            plate.Mfree = 0.25
        item = _force_plates_from_c(plates, 3.0)
        self.assertEqual((item.frame, item.arrival, len(item.plates)), (77, 3.0, 2))
        self.assertEqual((item.plates[1].index, item.plates[1].force, item.plates[1].point, item.plates[1].free_moment),
                         (1, (2.0, -2.0, 750.0), (100.0, 201.0, 0.0), 0.25))

    def test_descriptions_and_server(self):
        keep = []
        plate = _ForcePlateDescription()
        plate.ID, plate.scale, plate.fWidth, plate.fLength = 1, 1, 400.0, 600.0
        plate.Position[:] = [0.0, 300.0, 0.0]
        plate.Orientation[0][0] = plate.Orientation[1][1] = plate.Orientation[2][2] = 1.0
        plate.fCalMat[0][0], plate.fCalMat[7][7] = 2.5, 8.0
        plate.fCorners[0][:] = [200.0, 300.0, 0.0]
        plate.iPlateType, plate.iChannelDataType, plate.nChannels = 2, 0, 2
        plate.szChannelNames[0].value, plate.szChannelNames[1].value = b"Fx", "测力台1 Fz".encode("gbk")
        body = _RigidBodyDescription()
        body.szName, body.ID, body.parentID, body.offsety, body.qw = "刚体1".encode("utf-8"), 3, -1, 12.0, 1.0
        names = (c_char_p * 2)(b"LASI", b"RASI")
        markers = _MarkerSetDescription()
        markers.szName, markers.nMarkers, markers.szMarkerNames = b"all", 2, cast(names, POINTER(c_char_p))
        skeleton = _SkeletonDescription()
        skeleton.szName, skeleton.skeletonID, skeleton.nRigidBodies = b"body", 5, 1
        skeleton.RigidBodies[0].szName, skeleton.RigidBodies[0].ID = b"pelvis", 1
        parameters = _DataParam(240)
        descriptions = _DataDescriptions()
        descriptions.nDataDescriptions = 6
        for index, (kind, member, value) in enumerate([
                (nokov_sdk.DESCRIPTOR_MARKERSET, "MarkerSetDescription", markers),
                (nokov_sdk.DESCRIPTOR_RIGIDBODY, "RigidBodyDescription", body),
                (nokov_sdk.DESCRIPTOR_SKELETON, "SkeletonDescription", skeleton),
                (nokov_sdk.DESCRIPTOR_FORCEPLATE, "ForcePlateDescription", plate),
                (nokov_sdk.DESCRIPTOR_MARKERSET_EX, "MarkerSetData", None),
                (nokov_sdk.DESCRIPTOR_PARAM, "DataParam", parameters)]):
            descriptions.arrDataDescriptions[index].type = kind
            if value is not None:
                setattr(descriptions.arrDataDescriptions[index].Data, member, ctypes.pointer(value))
        keep += [names, markers, body, skeleton, plate, parameters]
        item = _descriptions_from_c(descriptions)
        self.assertEqual(item.marker_sets[0].name, "all")
        self.assertEqual(item.marker_sets[0].marker_names, ("LASI", "RASI"))
        self.assertEqual((item.rigid_bodies[0].name, item.rigid_bodies[0].id, item.rigid_bodies[0].parent_id,
                          item.rigid_bodies[0].offset), ("刚体1", 3, -1, (0.0, 12.0, 0.0)))
        self.assertEqual((item.skeletons[0].name, item.skeletons[0].id, item.skeletons[0].bones[0].name), ("body", 5, "pelvis"))
        fp = item.force_plates[0]
        self.assertEqual((fp.id, fp.width, fp.length, fp.position, fp.plate_type, fp.channel_data_type),
                         (1, 400.0, 600.0, (0.0, 300.0, 0.0), 2, 0))
        self.assertEqual((fp.calibration_matrix[0][0], fp.calibration_matrix[7][7], fp.corners[0], fp.orientation[1]),
                         (2.5, 8.0, (200.0, 300.0, 0.0), (0.0, 1.0, 0.0)))
        self.assertEqual(fp.channel_names, ("Fx", "测力台1 Fz"))  # GBK, as from Chinese Windows
        self.assertEqual(item.other_types, (nokov_sdk.DESCRIPTOR_MARKERSET_EX,))
        self.assertEqual(item.frame_rate, 240)
        server = _ServerDescription()
        server.HostPresent, server.szHostComputerName, server.szHostApp = True, b"MOCAP-PC", b"XINGYING"
        server.HostComputerAddress[:], server.HostAppVersion[:], server.NokovSDKVersion[:] = [10, 1, 1, 198], [4, 7, 0, 0], [1, 3, 0, 12]
        self.assertEqual(_server_from_c(server), nokov_sdk.NokovServer(True, "MOCAP-PC", "10.1.1.198", "XINGYING", "4.7.0.0", "1.3.0.12"))

    def test_text(self):
        self.assertEqual(_text("跳跃".encode("utf-8")), "跳跃")
        self.assertEqual(_text("跳跃".encode("gbk")), "跳跃")
        self.assertEqual(_text(b"ab\0cd"), "ab")
        self.assertEqual(_text(None), "")
        self.assertEqual(_text(b"\xff\xfe\xfd"), "���")

    def test_a_missing_or_foreign_library_is_refused_plainly(self):
        saved = os.environ.pop(nokov_sdk.ENV_LIBRARY, None)
        try:
            with self.assertRaisesRegex(NokovSdkError, "MOVETRICS_NOKOV_SDK"):
                library_path()
            with self.assertRaisesRegex(NokovSdkError, "MOVETRICS_NOKOV_SDK"):
                NokovClient("10.1.1.198")
        finally:
            if saved is not None:
                os.environ[nokov_sdk.ENV_LIBRARY] = saved
        with self.assertRaisesRegex(NokovSdkError, "cannot load"):
            check_library(os.path.join(os.path.dirname(__file__), "no-such-library.so"))
        libc = ctypes.util.find_library("c") if os.name == "posix" else None
        if libc:
            with self.assertRaisesRegex(NokovSdkError, "does not export CreateClient"):
                check_library(libc)


class _CopyingLibrary:
    """XingYing_CopyFrame and XingYing_FreeFrame in Python: copies the first `size` bytes, like a library built with a
    header whose frame is that long."""

    def __init__(self, size: int, code: int = 0):
        self.size, self.code, self.freed = size, code, 0

    def XingYing_CopyFrame(self, source, copy):  # noqa: N802 - the library's name
        if self.code == 0:  # source and copy come as byref(...); _obj is the structure itself
            ctypes.memmove(ctypes.addressof(copy._obj), ctypes.addressof(source._obj), self.size)
        return self.code

    def XingYing_FreeFrame(self, frame):  # noqa: N802
        self.freed += 1
        return 0


class CopyCheckTests(unittest.TestCase):
    def test_the_check_tells_the_two_header_generations_apart(self):
        self.assertEqual(_layout_check(_CopyingLibrary(sizeof(_Frame))), ([], "classic"))
        self.assertEqual(_layout_check(_CopyingLibrary(sizeof(_FrameOfMocapData))), ([], "extended"))

    def test_a_library_that_copies_less_or_only_part_of_the_extension_block_differs(self):
        problems, layout = _layout_check(_CopyingLibrary(_Frame.fLatency.offset))  # a frame that ends before fLatency
        self.assertEqual(layout, "unknown")
        self.assertIn("timestamp: wrote 1234567890123, the library copied 0", problems)
        problems, layout = _layout_check(_CopyingLibrary(sizeof(_Frame) + 12))  # 12 bytes of the extension block
        self.assertEqual(layout, "unknown")
        self.assertTrue(problems[-1].startswith("extension block: wrote (1, 1, 1, 88,"), problems)
        library = _CopyingLibrary(0, code=3)
        self.assertEqual(_layout_check(library), (["XingYing_CopyFrame returned 3"], "unknown"))
        self.assertEqual(library.freed, 0)  # nothing was copied, so nothing is freed


# A stand-in for NOKOV's library: the flat C interface the module calls, items laid out at the byte offsets of
# NokovSDKTypes.h on 64-bit systems, and a thread that calls the callbacks as the library does, from the moment
# Initialize connects. FRAME_BYTES is what XingYing_CopyFrame copies; SDK41 adds the SDK 4.1.0 callbacks.
STAND_IN_C = r"""
#include <pthread.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

typedef void (*item_callback)(void *item, void *user);
typedef void (*message_callback)(int level, char *text);
struct client { item_callback data, plates, analog, notice; message_callback message; pthread_t thread; int started, running; };

static void put32(unsigned char *base, size_t at, int32_t value) { memcpy(base + at, &value, 4); }
static void put16(unsigned char *base, size_t at, int16_t value) { memcpy(base + at, &value, 2); }
static void putf(unsigned char *base, size_t at, float value) { memcpy(base + at, &value, 4); }
static void put64(unsigned char *base, size_t at, int64_t value) { memcpy(base + at, &value, 8); }

int CreateClient(void **handle) { *handle = calloc(1, sizeof(struct client)); return *handle ? 0 : 1; }
int DestroyClient(void *handle) { free(handle); return 0; }
void SetVerbosityLevel(void *handle, int level) { (void)handle; (void)level; }
int SetMessageCallback(void *handle, message_callback f) { ((struct client *)handle)->message = f; return 0; }
int SetDataCallback(void *handle, item_callback f, void *user) { (void)user; ((struct client *)handle)->data = f; return 0; }
int SetForcePlateCallback(void *handle, item_callback f, void *user) { (void)user; ((struct client *)handle)->plates = f; return 0; }
#if SDK41
int SetAnalogChCallback(void *handle, item_callback f, void *user) { (void)user; ((struct client *)handle)->analog = f; return 0; }
int SetNotifyMsgCallback(void *handle, item_callback f, void *user) { (void)user; ((struct client *)handle)->notice = f; return 0; }
#endif
int WaitForForcePlateInit(void *handle, long ms) { (void)handle; (void)ms; return 0; }

static void *stream(void *argument) {
    struct client *client = argument;
    unsigned char *frame = calloc(1, FRAME_BYTES), plates[232], analog[9640], notice[136];
    if (client->notice) {
        memset(notice, 0, sizeof notice);
        put32(notice, 0, 6); put32(notice, 4, 4); put32(notice, 8, 200); put64(notice, 24, 1733400000123LL);
        memcpy(notice + 32, "frame rate 200", 15);
        client->notice(notice, NULL);
    }
    for (int i = 0; i < 3; i++) {
        put32(frame, 0, 100 + i); put64(frame, 152192, 1733400000000LL + 5 * i); put16(frame, 152200, 1);
        if (client->data) client->data(frame, NULL);
        memset(plates, 0, sizeof plates);
        put32(plates, 0, 100 + i); put32(plates, 4, 1);
        putf(plates, 8, 1.0f); putf(plates, 12, -2.0f); putf(plates, 16, 700.0f + (float)i);
        putf(plates, 20, 10.0f); putf(plates, 24, 20.0f); putf(plates, 32, 0.5f);
        if (client->plates) client->plates(plates, NULL);
        if (client->analog) {
            memset(analog, 0, sizeof analog);
            put32(analog, 0, 100 + i); put32(analog, 4, 12); put32(analog, 8, 5);
            for (int c = 0; c < 12; c++)
                for (int s = 0; s < 5; s++) putf(analog, 12 + (size_t)(c * 30 + s) * 4, (float)(c * 10 + s + i));
            put64(analog, 9624, 1733400000000LL + 5 * i);
            client->analog(analog, NULL);
        }
    }
    free(frame);
    while (__atomic_load_n(&client->running, __ATOMIC_ACQUIRE)) usleep(10000);
    return NULL;
}

int Initialize(void *handle, char *server) {
    struct client *client = handle;
    if (strcmp(server, "refuse") == 0) {
        if (client->message) client->message(3, (char *)"Connection refused");
        return 15;
    }
    client->running = 1;
    client->started = pthread_create(&client->thread, NULL, stream, client) == 0;
    return client->started ? 0 : 1;
}

int Uninitialize(void *handle) {
    struct client *client = handle;
    __atomic_store_n(&client->running, 0, __ATOMIC_RELEASE);
    if (client->started) pthread_join(client->thread, NULL);
    client->started = 0;
    return 0;
}

int GetServerDescription(void *handle, unsigned char *description) {
    (void)handle;
    usleep(100000); /* a round trip to XINGYING, while the stream already runs */
    memset(description, 0, 525);
    description[0] = 1;
    strcpy((char *)description + 1, "STAND-IN");
    memcpy(description + 257, "\x7f\x00\x00\x01", 4);
    strcpy((char *)description + 261, "XINGYING");
    memcpy(description + 517, "\x04\x07\x00\x08", 4);
    memcpy(description + 521, "\x04\x01\x00\x05", 4);
    return 0;
}

int GetDataDescriptions(void *handle, unsigned char **out) {
    unsigned char *descriptions = calloc(1, 3208);
    int32_t *parameters = calloc(5, sizeof(int32_t));
    (void)handle;
    parameters[0] = 200;
    put32(descriptions, 0, 1);
    put32(descriptions, 8, 5);
    memcpy(descriptions + 16, &parameters, sizeof parameters);
    *out = descriptions;
    return 0;
}

int FreeDataDescriptions(void *handle, unsigned char *descriptions) {
    int32_t *parameters;
    (void)handle;
    memcpy(&parameters, descriptions + 16, sizeof parameters);
    free(parameters);
    free(descriptions);
    return 0;
}

void XingYing_GetVersion(unsigned char version[4]) { version[0] = 4; version[1] = 1; version[2] = 0; version[3] = 99; }
int XingYing_CopyFrame(const void *source, void *copy) { memcpy(copy, source, FRAME_BYTES); return 0; }
int XingYing_FreeFrame(void *frame) { (void)frame; return 0; }
"""


def _take(client: NokovClient, count: int, timeout_s: float = 15.0) -> list:
    items, deadline = [], time.monotonic() + timeout_s
    while len(items) < count and time.monotonic() < deadline:
        item = client.get(timeout=0.5)
        if item is not None:
            items.append(item)
    return items


@unittest.skipUnless(SIXTY_FOUR_BIT and os.name == "posix" and C_COMPILER, "needs a C compiler on a 64-bit POSIX system")
class StandInLibraryTests(unittest.TestCase):
    """The module against a stand-in library compiled here: real ctypes calls, the child process and the queue."""

    @classmethod
    def setUpClass(cls):
        cls._folder = tempfile.TemporaryDirectory()
        source = os.path.join(cls._folder.name, "stand_in.c")
        with open(source, "w", encoding="utf-8") as file:
            file.write(STAND_IN_C)

        def build(name: str, frame_bytes: int, sdk41: bool) -> str:
            target = os.path.join(cls._folder.name, f"lib{name}.so")
            subprocess.run([C_COMPILER, "-shared", "-fPIC", "-O1", "-pthread", f"-DFRAME_BYTES={frame_bytes}",
                            f"-DSDK41={int(sdk41)}", "-o", target, source], check=True, capture_output=True)
            return target

        cls.classic = build("classic", 152208, False)
        cls.extended = build("extended", 1032376, True)
        cls.short = build("short", 152176, True)  # copies up to Analogdata only

    @classmethod
    def tearDownClass(cls):
        cls._folder.cleanup()

    def test_the_check_names_the_layout_and_the_sdk_4_1_callbacks(self):
        classic, extended = check_library(self.classic), check_library(self.extended)
        self.assertEqual((classic.layout_problems, classic.frame_layout, classic.analog_channels, classic.notifications),
                         ((), "classic", False, False))
        self.assertEqual((extended.layout_problems, extended.frame_layout, extended.analog_channels,
                          extended.notifications, extended.version, extended.known_version),
                         ((), "extended", True, True, "4.1.0.99", False))

    def test_a_library_whose_layout_differs_is_refused_before_it_connects(self):
        short = check_library(self.short)
        self.assertEqual(short.frame_layout, "unknown")
        self.assertIn("timestamp: wrote 1234567890123, the library copied 0", short.layout_problems)
        with self.assertRaisesRegex(NokovSdkError, "data layout differs"):
            NokovClient("127.0.0.1", library=self.short).open()

    def test_an_sdk_4_1_library_streams_frames_force_plates_analog_channels_and_notices(self):
        with NokovClient("127.0.0.1", library=self.extended) as nokov:
            self.assertEqual((nokov.server.host_name, nokov.server.app, nokov.server.sdk_version),
                             ("STAND-IN", "XINGYING", "4.1.0.5"))
            self.assertEqual(nokov.descriptions.frame_rate, 200)
            items = _take(nokov, 10)  # all of them came while the child read the descriptions
        self.assertEqual([type(item).__name__ for item in items],
                         ["NokovNotice"] + ["NokovFrame", "NokovForcePlates", "NokovAnalogFrame"] * 3)
        notice = items[0]
        self.assertEqual((notice.frame_rate, notice.action, notice.timestamp, notice.text),
                         (200, nokov_sdk.NOTIFY_UPDATE, 1733400000123, "frame rate 200"))
        frames = [item for item in items if isinstance(item, NokovFrame)]
        self.assertEqual([(frame.frame, frame.timestamp, frame.params) for frame in frames],
                         [(100, 1733400000000, 1), (101, 1733400000005, 1), (102, 1733400000010, 1)])
        plates = [item for item in items if isinstance(item, NokovForcePlates)]
        self.assertEqual([(item.frame, item.plates[0].force, item.plates[0].point, item.plates[0].free_moment)
                          for item in plates][2], (102, (1.0, -2.0, 702.0), (10.0, 20.0, 0.0), 0.5))
        analog = [item for item in items if isinstance(item, NokovAnalogFrame)]
        self.assertEqual([(item.frame, len(item.channels), item.subframes) for item in analog],
                         [(100, 12, 5), (101, 12, 5), (102, 12, 5)])
        self.assertEqual((analog[1].channels[0], analog[1].channels[11][4], analog[2].timestamp),
                         ((1.0, 2.0, 3.0, 4.0, 5.0), 115.0, 1733400000010))
        self.assertEqual(nokov.dropped, {"frames": 0, "force_plates": 0, "analog": 0, "notices": 0, "messages": 0})

    def test_a_classic_library_streams_without_the_sdk_4_1_items(self):
        with NokovClient("127.0.0.1", library=self.classic) as nokov:
            items = _take(nokov, 6)
            self.assertIsNone(nokov.get(timeout=0.3))  # nothing more: no analog frames, no notices
        self.assertEqual([type(item).__name__ for item in items], ["NokovFrame", "NokovForcePlates"] * 3)

    def test_analog_channels_can_be_left_out(self):
        with NokovClient("127.0.0.1", library=self.extended, analog_channels=False) as nokov:
            items = _take(nokov, 7)
            self.assertIsNone(nokov.get(timeout=0.3))
        self.assertEqual([type(item).__name__ for item in items],
                         ["NokovNotice"] + ["NokovFrame", "NokovForcePlates"] * 3)

    def test_a_refused_connection_says_why(self):
        with self.assertRaisesRegex(NokovSdkError, r"Initialize\('refuse'\) returned 15.*the library said: Connection "
                                                   r"refused"):
            NokovClient("refuse", library=self.extended).open()


@unittest.skipUnless(LIBRARY, "set MOVETRICS_NOKOV_SDK to NOKOV's libnokov_sdk.so (github.com/NOKOV-MOCAP/mocap_nokov)")
class LibraryTests(unittest.TestCase):
    def test_version_and_layout(self):
        library = check_library(LIBRARY)
        self.assertTrue(library.layout_ok, library.layout_problems)
        self.assertIn(library.version, nokov_sdk.KNOWN_VERSIONS)
        self.assertEqual(library.frame_layout, "classic")  # the GitHub builds' header ends the frame after params

    def test_no_server_is_refused_within_the_librarys_timeout_and_cleans_up(self):
        client = NokovClient("127.0.0.1", library=LIBRARY, connect_timeout_s=30, verbosity=nokov_sdk.VERBOSITY_DEBUG)
        started = time.monotonic()
        with self.assertRaisesRegex(NokovSdkError, r"Initialize\('127.0.0.1'\) returned 15"):
            client.open()
        self.assertLess(time.monotonic() - started, 20)
        self.assertIsNone(client._process)  # the child was joined
        self.assertTrue(client.library.layout_ok)
        self.assertTrue(any("Connection refused" in message.text for message in client.messages))
        client.close()  # closing again is harmless


if __name__ == "__main__":
    unittest.main()
