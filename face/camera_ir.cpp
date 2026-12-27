// The Surface Pro 11's infrared camera: vd55g0 -> csiphy0 -> a free csid -> its vfe.
//
// Only links that nobody uses are turned on, and they are turned off again, so the other cameras
// keep their route. libcamera leaves this camera linked to csid0 when it looks for cameras; the csiphy
// takes one link at a time, so that one steps aside meanwhile.
#include "camera.h"

#include <cerrno>
#include <cstring>
#include <fcntl.h>
#include <linux/media.h>
#include <linux/v4l2-subdev.h>
#include <linux/videodev2.h>
#include <poll.h>
#include <string>
#include <sys/file.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>
#include <vector>

namespace {
const char *LIGHT = "/sys/class/leds/ir:flash/brightness";
const char *LEVEL = "32";  // Of 255, which is 600 mA. Twice as much makes the picture no better.
constexpr uint32_t GREY8 = 0x2001;  // MEDIA_BUS_FMT_Y8_1X8
constexpr int BUFFERS = 4, STANDARD_BIAS = 6;

int call(int fd, unsigned long request, void *argument) {
    int result;
    do result = ioctl(fd, request, argument); while (result < 0 && errno == EINTR);
    return result;
}

struct File {
    int fd = -1;
    File() = default;
    File(const std::string &path, int flags) : fd(open(path.c_str(), flags | O_CLOEXEC)) {}
    File(File &&other) noexcept : fd(other.fd) { other.fd = -1; }
    File &operator=(File &&other) noexcept { std::swap(fd, other.fd); return *this; }
    ~File() { if (fd >= 0) close(fd); }
    operator int() const { return fd; }
};

bool light(const char *level) {
    File file(LIGHT, O_WRONLY);
    return file >= 0 && write(file, level, strlen(level)) > 0;
}

class Graph {
public:
    File device;
    std::vector<media_entity_desc> entities;

    Graph() {
        for (int number = 0; number < 8; number++) {
            File candidate("/dev/media" + std::to_string(number), O_RDWR);
            if (candidate < 0) continue;
            std::vector<media_entity_desc> found;
            media_entity_desc entity{};
            entity.id = MEDIA_ENT_ID_FLAG_NEXT;
            while (call(candidate, MEDIA_IOC_ENUM_ENTITIES, &entity) == 0) {
                found.push_back(entity);
                entity.id |= MEDIA_ENT_ID_FLAG_NEXT;
            }
            for (auto &one : found)
                if (!strncmp(one.name, "vd55g0 ", 7)) {
                    device = std::move(candidate);
                    entities = std::move(found);
                    return;
                }
        }
        throw Problem("camera.missing");
    }

    const media_entity_desc &find(const std::string &name, bool prefix = false) const {
        for (auto &entity : entities)
            if (prefix ? !strncmp(entity.name, name.c_str(), name.size()) : name == entity.name) return entity;
        throw Problem("camera.missing");
    }

    std::vector<media_link_desc> links(const media_entity_desc &entity) const {
        std::vector<media_pad_desc> pads(entity.pads);
        std::vector<media_link_desc> result(entity.links);
        media_links_enum all{};
        all.entity = entity.id;
        all.pads = pads.data();
        all.links = result.data();
        if (call(device, MEDIA_IOC_ENUM_LINKS, &all) < 0) throw Problem("camera.failed");
        return result;  // Only the links that leave this entity.
    }

    // Is anything but `from` connected to this pad?
    bool taken(const media_entity_desc &sink, uint16_t pad, uint32_t from) const {
        for (auto &entity : entities)
            for (auto &link : links(entity))
                if (link.sink.entity == sink.id && link.sink.index == pad && (link.flags & MEDIA_LNK_FL_ENABLED) && entity.id != from)
                    return true;
        return false;
    }

    bool connect(media_link_desc link, bool on) const {
        link.flags = on ? MEDIA_LNK_FL_ENABLED : 0;
        return call(device, MEDIA_IOC_SETUP_LINK, &link) == 0;
    }

    media_link_desc link(const media_entity_desc &source, uint16_t pad, const media_entity_desc &sink) const {
        for (auto &one : links(source))
            if (one.source.index == pad && one.sink.entity == sink.id && one.sink.index == 0) return one;
        throw Problem("camera.missing");
    }

    static File node(const media_entity_desc &entity, int flags) {
        File file("/dev/char/" + std::to_string(entity.dev.major) + ":" + std::to_string(entity.dev.minor), flags);
        if (file < 0) throw Problem("camera.failed");
        return file;
    }
};

void shape(const media_entity_desc &entity, int pads) {
    File node = Graph::node(entity, O_RDWR);
    for (int pad = 0; pad < pads; pad++) {
        v4l2_subdev_format format{};
        format.which = V4L2_SUBDEV_FORMAT_ACTIVE;
        format.pad = pad;
        format.format.width = WIDTH;
        format.format.height = HEIGHT;
        format.format.code = GREY8;
        format.format.field = V4L2_FIELD_NONE;
        if (call(node, VIDIOC_SUBDEV_S_FMT, &format) < 0) throw Problem(errno == EBUSY ? "camera.busy" : "camera.failed");
        if (format.format.width != WIDTH || format.format.height != HEIGHT || format.format.code != GREY8) throw Problem("camera.failed");
    }
}
}  // namespace

struct Camera::State {
    Graph graph;
    std::vector<media_link_desc> on, aside;
    File sensor, video;
    void *maps[BUFFERS]{};
    size_t sizes[BUFFERS]{};
    unsigned stride = WIDTH;
    bool streaming = false, lit = false;
    std::vector<uint8_t> picture = std::vector<uint8_t>(WIDTH * HEIGHT);

    void control(uint32_t id, int value) {
        v4l2_control change{id, value};
        call(sensor, VIDIOC_S_CTRL, &change);
    }

    void queue(unsigned index) {
        v4l2_plane plane{};
        v4l2_buffer buffer{};
        buffer.type = V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE;
        buffer.memory = V4L2_MEMORY_MMAP;
        buffer.index = index;
        buffer.length = 1;
        buffer.m.planes = &plane;
        if (call(video, VIDIOC_QBUF, &buffer) < 0) throw Problem("camera.failed");
    }

    void route() {
        auto &phy = graph.find("msm_csiphy0");
        // csid0 comes first for the rear camera, so it is left alone.
        for (int number : {1, 2}) {
            auto &csid = graph.find("msm_csid" + std::to_string(number));
            auto &vfe = graph.find("msm_vfe" + std::to_string(number) + "_rdi0");
            if (graph.taken(csid, 0, phy.id) || graph.taken(vfe, 0, csid.id)) continue;
            for (auto &link : graph.links(phy)) {
                if (!(link.flags & MEDIA_LNK_FL_ENABLED) || link.sink.entity == csid.id) continue;
                if (!graph.connect(link, false)) throw Problem("camera.busy");  // Refused while it carries a picture.
                aside.push_back(link);
            }
            for (auto &link : {graph.link(phy, 1, csid), graph.link(csid, 1, vfe)}) {
                if (!graph.connect(link, true)) throw Problem("camera.busy");
                on.push_back(link);
            }
            shape(graph.find("vd55g0 ", true), 1);
            shape(phy, 2);
            shape(csid, 2);
            shape(vfe, 2);
            video = Graph::node(graph.find("msm_vfe" + std::to_string(number) + "_video0"), O_RDWR | O_NONBLOCK);
            return;
        }
        throw Problem("camera.busy");
    }

    void start(bool wanted) {
        // One at a time, or the second would put out the light of the first.
        if (flock(graph.device, LOCK_EX | LOCK_NB)) throw Problem("camera.busy");
        route();
        sensor = Graph::node(graph.find("vd55g0 ", true), O_RDWR);
        v4l2_format format{};
        format.type = V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE;
        format.fmt.pix_mp.width = WIDTH;
        format.fmt.pix_mp.height = HEIGHT;
        format.fmt.pix_mp.pixelformat = V4L2_PIX_FMT_GREY;
        format.fmt.pix_mp.num_planes = 1;
        if (call(video, VIDIOC_S_FMT, &format) < 0) throw Problem(errno == EBUSY ? "camera.busy" : "camera.failed");
        auto &got = format.fmt.pix_mp;
        stride = got.plane_fmt[0].bytesperline;
        if (got.width != WIDTH || got.height != HEIGHT || got.pixelformat != V4L2_PIX_FMT_GREY || stride < WIDTH) throw Problem("camera.failed");

        v4l2_requestbuffers request{};
        request.count = BUFFERS;
        request.type = format.type;
        request.memory = V4L2_MEMORY_MMAP;
        if (call(video, VIDIOC_REQBUFS, &request) < 0 || request.count != BUFFERS) throw Problem("camera.busy");
        for (unsigned index = 0; index < BUFFERS; index++) {
            v4l2_plane plane{};
            v4l2_buffer buffer{};
            buffer.type = format.type;
            buffer.memory = V4L2_MEMORY_MMAP;
            buffer.index = index;
            buffer.length = 1;
            buffer.m.planes = &plane;
            if (call(video, VIDIOC_QUERYBUF, &buffer) < 0 || plane.length < size_t(stride) * HEIGHT) throw Problem("camera.failed");
            void *map = mmap(nullptr, plane.length, PROT_READ, MAP_SHARED, video, plane.m.mem_offset);
            if (map == MAP_FAILED) throw Problem("camera.failed");
            maps[index] = map;
            sizes[index] = plane.length;
            queue(index);
        }
        control(V4L2_CID_EXPOSURE_AUTO, V4L2_EXPOSURE_AUTO);
        if (wanted && !light(LEVEL)) throw Problem("camera.light");
        lit = wanted;
        int type = format.type;
        if (call(video, VIDIOC_STREAMON, &type) < 0) throw Problem(errno == EBUSY ? "camera.busy" : "camera.failed");
        streaming = true;
    }

    void stop() {
        if (lit) light_off();
        if (sensor >= 0) control(V4L2_CID_AUTO_EXPOSURE_BIAS, STANDARD_BIAS);
        if (streaming) {
            int type = V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE;
            call(video, VIDIOC_STREAMOFF, &type);
        }
        for (int index = 0; index < BUFFERS; index++)
            if (maps[index]) munmap(maps[index], sizes[index]);
        video = File();
        while (!on.empty()) {
            graph.connect(on.back(), false);
            on.pop_back();
        }
        for (auto &link : aside) graph.connect(link, true);  // Refused if another camera has taken the csid.
        aside.clear();
    }
};

void light_off() { light("0"); }

Camera::Camera(bool lit) : state(new State) {
    try {
        state->start(lit);
    } catch (...) {
        state->stop();
        delete state;
        throw;
    }
}

Camera::~Camera() {
    state->stop();
    delete state;
}

// The driver passes this on only while the sensor streams.
void Camera::expose(int half_stops) { state->control(V4L2_CID_AUTO_EXPOSURE_BIAS, STANDARD_BIAS + half_stops); }

const uint8_t *Camera::next() {
    pollfd ready{state->video, POLLIN, 0};
    if (poll(&ready, 1, 1000) <= 0) return nullptr;
    if (!(ready.revents & POLLIN)) throw Problem("camera.failed");
    int newest = -1;
    for (;;) {
        v4l2_plane plane{};
        v4l2_buffer buffer{};
        buffer.type = V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE;
        buffer.memory = V4L2_MEMORY_MMAP;
        buffer.length = 1;
        buffer.m.planes = &plane;
        if (call(state->video, VIDIOC_DQBUF, &buffer) < 0) {
            if (errno == EAGAIN) break;
            throw Problem("camera.failed");
        }
        if (newest >= 0) state->queue(newest);
        newest = buffer.index;
        if (buffer.flags & V4L2_BUF_FLAG_ERROR) {
            state->queue(newest);
            newest = -1;
        }
    }
    if (newest < 0) return nullptr;
    auto *source = static_cast<const uint8_t *>(state->maps[newest]);
    for (int row = 0; row < HEIGHT; row++) memcpy(&state->picture[row * WIDTH], source + size_t(row) * state->stride, WIDTH);
    state->queue(newest);
    return state->picture.data();
}
