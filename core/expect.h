#pragma once
#include <stdexcept>

namespace jq {
inline void expect_value(bool ok, const char* error) { if (!ok) throw std::runtime_error(error); }
}
