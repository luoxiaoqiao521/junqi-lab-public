#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdio>
#include <cstdint>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <limits>
#include <stdexcept>
#include <string>
#include <vector>

namespace jq::f1 {

// JQVE0001: magic, u32 width, u64 feature hash, 32 manifest digest bytes;
// then each layer's output-major weights followed by its biases. All little-endian.
class ValueModel {
  int width_ = 0;
  std::array<uint8_t,32> manifest_{};
  std::vector<float> parameters_;

  static uint64_t read_uint(std::istream& in, int bytes) {
    uint64_t value = 0;
    for (int i = 0; i < bytes; ++i) {
      const int byte = in.get();
      if (byte == EOF) throw std::runtime_error("truncated F1 value model");
      value |= static_cast<uint64_t>(byte) << (8 * i);
    }
    return value;
  }

  static const float* layer(const float* weights, const float* input, int width,
                            float* output, int count, bool relu) {
    const float* biases = weights + width * count;
    for (int row = 0; row < count; ++row) {
      float sum = 0.0f;
      for (int col = 0; col < width; ++col) sum += weights[col] * input[col];
      const float value = sum + biases[row];
      output[row] = relu ? std::max(value, 0.0f) : value;
      weights += width;
    }
    return biases + count;
  }

public:
  static ValueModel load(const std::filesystem::path& path, uint64_t expected_hash, int expected_width) {
    static_assert(sizeof(float) == 4 && std::numeric_limits<float>::is_iec559);
    std::ifstream in(path, std::ios::binary);
    std::array<char,8> magic{};
    if (!in.read(magic.data(), magic.size()) || std::memcmp(magic.data(), "JQVE0001", magic.size()) != 0)
      throw std::runtime_error("invalid F1 value model magic");
    const auto width = read_uint(in, 4);
    if (width == 0 || width > 256 || width != static_cast<uint64_t>(expected_width)
        || read_uint(in, 8) != expected_hash)
      throw std::runtime_error("F1 value feature schema mismatch");
    ValueModel model;
    model.width_ = expected_width;
    for (auto& byte : model.manifest_) byte = static_cast<uint8_t>(read_uint(in, 1));
    model.parameters_.resize(static_cast<size_t>((expected_width + 1) * 128 + 129 * 64 + 65));
    for (float& parameter : model.parameters_) {
      const auto bits = static_cast<uint32_t>(read_uint(in, 4));
      std::memcpy(&parameter, &bits, sizeof(parameter));
      if (!std::isfinite(parameter)) throw std::runtime_error("non-finite F1 value parameter");
    }
    if (in.peek() != EOF || in.bad()) throw std::runtime_error("invalid F1 value model length");
    return model;
  }

  const std::array<uint8_t,32>& manifest_digest() const { return manifest_; }

  float evaluate(const float* features, int width) const {
    if (width != width_) throw std::runtime_error("F1 value feature width mismatch");
    std::array<float,128> first;
    std::array<float,64> second;
    float logit;
    auto next = layer(parameters_.data(), features, width, first.data(), 128, true);
    next = layer(next, first.data(), 128, second.data(), 64, true);
    layer(next, second.data(), 64, &logit, 1, false);
    return 1.0f / (1.0f + std::exp(-logit));
  }

private:
  ValueModel() = default;
};

}  // namespace jq::f1
