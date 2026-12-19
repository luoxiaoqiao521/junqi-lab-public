#pragma once
// Forced include for the archived controls only. Their six-digit default
// loses precision before aggregation. Preserve round-trip doubles without
// touching the archived sources, search or summation order.
#include <iostream>
#include <limits>
namespace diag {
inline const auto precision=std::cout.precision(std::numeric_limits<double>::max_digits10);
}
