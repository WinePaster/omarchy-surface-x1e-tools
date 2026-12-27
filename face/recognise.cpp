#include "recognise.h"

#include <algorithm>
#include <cmath>

namespace {
constexpr int SIDE = 640, CROP = 112, LEFT = (WIDTH - SIDE) / 2;  // The finder takes a square; 2 columns are left off at each side.
constexpr float SURE = 0.6f, OVERLAP = 0.3f;

// Where SFace wants the eyes, the nose and the mouth.
constexpr float PLACES[5][2] = {{38.2946f, 51.6963f}, {73.5318f, 51.5014f}, {56.0252f, 71.7366f}, {41.5493f, 92.3655f}, {70.7299f, 92.2041f}};

void load(ncnn::Net &net, const std::string &path) {
    net.opt.use_vulkan_compute = false;
    net.opt.num_threads = 4;
    // Half precision is faster, but its results differ from the published model's.
    net.opt.use_fp16_packed = net.opt.use_fp16_storage = net.opt.use_fp16_arithmetic = net.opt.use_bf16_storage = false;
    if (net.load_param((path + ".param").c_str()) || net.load_model((path + ".bin").c_str())) throw Problem("models");
}

float overlap(const Face &a, const Face &b) {
    float width = std::min(a.x + a.width, b.x + b.width) - std::max(a.x, b.x);
    float height = std::min(a.y + a.height, b.y + b.height) - std::max(a.y, b.y);
    if (width <= 0 || height <= 0) return 0;
    return width * height / (a.width * a.height + b.width * b.height - width * height);
}
}  // namespace

float Face::turn() const {
    float across = points[1][0] - points[0][0], down = points[1][1] - points[0][1];
    float x = points[2][0] - (points[0][0] + points[1][0]) / 2, y = points[2][1] - (points[0][1] + points[1][1]) / 2;
    return (x * across + y * down) / std::max(1.f, across * across + down * down);
}

float Face::tilt() const {
    float eyes[2] = {(points[0][0] + points[1][0]) / 2, (points[0][1] + points[1][1]) / 2};
    float mouth[2] = {(points[3][0] + points[4][0]) / 2 - eyes[0], (points[3][1] + points[4][1]) / 2 - eyes[1]};
    float nose[2] = {points[2][0] - eyes[0], points[2][1] - eyes[1]};
    return (nose[0] * mouth[0] + nose[1] * mouth[1]) / std::max(1.f, mouth[0] * mouth[0] + mouth[1] * mouth[1]);
}

bool Face::upright() const {
    float across = points[3][0] + points[4][0] - points[0][0] - points[1][0], down = points[3][1] + points[4][1] - points[0][1] - points[1][1];
    return down > std::abs(across);
}

float likeness(const Print &a, const Print &b) {
    float sum = 0;
    for (size_t i = 0; i < a.size(); i++) sum += a[i] * b[i];
    return sum;
}

Recogniser::Recogniser(const std::string &models) {
    load(finder, models + "/yunet");
    load(reader, models + "/sface");
}

std::vector<Face> Recogniser::find(const uint8_t *picture) {
    ncnn::Mat input(SIDE, SIDE, 3);
    for (int channel = 0; channel < 3; channel++) {
        ncnn::Mat plane = input.channel(channel);
        for (int row = 0; row < SIDE; row++) {
            float *out = plane.row(row);
            if (row >= HEIGHT) std::fill(out, out + SIDE, 0.f);
            else std::copy_n(picture + row * WIDTH + LEFT, SIDE, out);
        }
    }
    auto run = finder.create_extractor();
    run.input("in0", input);
    std::vector<Face> found;
    const int strides[] = {8, 16, 32};
    for (int level = 0; level < 3; level++) {
        ncnn::Mat parts[4];  // Is it a face, is it an object, the box, the points.
        for (int part = 0; part < 4; part++)
            if (run.extract(("out" + std::to_string(part * 3 + level)).c_str(), parts[part])) throw Problem("models");
        int stride = strides[level], cells = SIDE / stride;
        if (parts[0].h != cells * cells || parts[2].w != 4 || parts[3].w != 10) throw Problem("models");
        for (int cell = 0; cell < cells * cells; cell++) {
            float score = std::sqrt(std::clamp(parts[0].row(cell)[0], 0.f, 1.f) * std::clamp(parts[1].row(cell)[0], 0.f, 1.f));
            if (!(score > SURE)) continue;
            int column = cell % cells, row = cell / cells;
            const float *box = parts[2].row(cell), *points = parts[3].row(cell);
            Face face{};
            face.width = std::exp(box[2]) * stride;
            face.height = std::exp(box[3]) * stride;
            face.x = (column + box[0]) * stride - face.width / 2 + LEFT;
            face.y = (row + box[1]) * stride - face.height / 2;
            face.score = score;
            for (int point = 0; point < 5; point++)
                face.points[point] = {(points[point * 2] + column) * stride + LEFT, (points[point * 2 + 1] + row) * stride};
            found.push_back(face);
        }
    }
    std::sort(found.begin(), found.end(), [](auto &a, auto &b) { return a.score > b.score; });
    std::vector<Face> kept;
    for (auto &face : found)
        if (std::none_of(kept.begin(), kept.end(), [&](auto &other) { return overlap(face, other) > OVERLAP; })) kept.push_back(face);
    std::sort(kept.begin(), kept.end(), [](auto &a, auto &b) { return a.width * a.height > b.width * b.height; });
    return kept;
}

Print Recogniser::print(const uint8_t *picture, const Face &face) {
    // Turns, scales and moves the face so that its five points come closest to PLACES.
    float from[2]{}, to[2]{};
    for (int i = 0; i < 5; i++)
        for (int axis = 0; axis < 2; axis++) from[axis] += face.points[i][axis] / 5, to[axis] += PLACES[i][axis] / 5;
    float a = 0, b = 0, size = 0;
    for (int i = 0; i < 5; i++) {
        float x = face.points[i][0] - from[0], y = face.points[i][1] - from[1], u = PLACES[i][0] - to[0], v = PLACES[i][1] - to[1];
        a += x * u + y * v;
        b += x * v - y * u;
        size += x * x + y * y;
    }
    if (!(size > 0) || !(a * a + b * b > 0)) throw Problem("models");
    float scale = size / (a * a + b * b), back_a = a * scale, back_b = b * scale;  // The way back, from the crop to the picture.
    auto pixel = [&](int x, int y) { return x < 0 || y < 0 || x >= WIDTH || y >= HEIGHT ? 0.f : float(picture[y * WIDTH + x]); };
    ncnn::Mat input(CROP, CROP, 3);
    for (int row = 0; row < CROP; row++)
        for (int column = 0; column < CROP; column++) {
            float u = column - to[0], v = row - to[1];
            float x = back_a * u + back_b * v + from[0], y = back_a * v - back_b * u + from[1];
            int left = int(std::floor(x)), top = int(std::floor(y));
            float fx = x - left, fy = y - top;
            float value = std::round((pixel(left, top) * (1 - fx) + pixel(left + 1, top) * fx) * (1 - fy) +
                                     (pixel(left, top + 1) * (1 - fx) + pixel(left + 1, top + 1) * fx) * fy);
            for (int channel = 0; channel < 3; channel++) input.channel(channel).row(row)[column] = value;
        }
    auto run = reader.create_extractor();
    run.input("in0", input);
    ncnn::Mat output;
    if (run.extract("out0", output) || output.total() != 128) throw Problem("models");
    Print result;
    float length = 0;
    for (int i = 0; i < 128; i++) result[i] = output[i], length += result[i] * result[i];
    length = std::sqrt(length);
    if (!(length > 0) || !std::isfinite(length)) throw Problem("models");
    for (float &value : result) value /= length;
    return result;
}
