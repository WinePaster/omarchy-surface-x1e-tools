// The infrared camera with its light. Errors are thrown as Problem, with a short name the window can translate.
#pragma once
#include <cstdint>
#include <stdexcept>

constexpr int WIDTH = 644, HEIGHT = 604;

struct Problem : std::runtime_error {
    using std::runtime_error::runtime_error;
};

class Camera {
public:
    explicit Camera(bool lit = true);  // Without the light it needs no root, and shows a face only by daylight.
    ~Camera();
    Camera(const Camera &) = delete;
    Camera &operator=(const Camera &) = delete;
    // The newest picture, WIDTH x HEIGHT bytes, or null when none came within a second or a signal did.
    const uint8_t *next();
    // The exposure target against the sensor's own, in half stops from -6 to 6.
    void expose(int half_stops);

private:
    struct State;
    State *state;
};

// Puts the light out, for the process that outlives a crashed one.
void light_off();
