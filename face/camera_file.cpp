// For the tests: plays pictures from the file in FACE_FRAMES, each once, at 60 a second.
#include "camera.h"

#include <cstdio>
#include <cstdlib>
#include <unistd.h>
#include <vector>

struct Camera::State {
    FILE *file = nullptr;
    std::vector<uint8_t> picture = std::vector<uint8_t>(WIDTH * HEIGHT);
};

void light_off() {}

Camera::Camera(bool) : state(new State) {
    const char *path = getenv("FACE_FRAMES");
    state->file = path ? fopen(path, "rb") : nullptr;
    if (!state->file) throw Problem("camera.missing");
}

Camera::~Camera() {
    fclose(state->file);
    delete state;
}

void Camera::expose(int) {}

const uint8_t *Camera::next() {
    usleep(16000);
    if (fread(state->picture.data(), 1, state->picture.size(), state->file) != state->picture.size()) throw Problem("camera.failed");
    return state->picture.data();
}
