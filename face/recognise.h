// Finds faces with YuNet and tells them apart with SFace, both run by ncnn.
#pragma once
#include "camera.h"

#include <array>
#include <ncnn/net.h>
#include <string>
#include <vector>

struct Face {
    float x, y, width, height, score;
    std::array<std::array<float, 2>, 5> points;  // Two eyes, the nose, two corners of the mouth; left in the picture first.

    // How far the head is turned and tilted: where the nose is between the eyes, and between eyes and mouth.
    float turn() const;
    float tilt() const;
    bool upright() const;
};

using Print = std::array<float, 128>;  // Of length 1, so a product of two is their likeness, up to 1.

float likeness(const Print &a, const Print &b);

class Recogniser {
public:
    explicit Recogniser(const std::string &models);
    std::vector<Face> find(const uint8_t *picture);  // The largest first.
    Print print(const uint8_t *picture, const Face &face);

private:
    ncnn::Net finder, reader;
};
