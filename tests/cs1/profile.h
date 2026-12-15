#pragma once
#include <chrono>
#include <cstdint>
#include <ostream>

// Inserted only in the profiling build of the opening revision.
namespace cs1 {
using Clock = std::chrono::steady_clock;
struct Sample { int64_t ns = 0, calls = 0; };
inline Sample whole, turn, lost, empty;
struct Timer {
  Sample& sample;
  Clock::time_point start = Clock::now();
  ~Timer() {
    sample.ns += std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-start).count();
    ++sample.calls;
  }
};

inline void report(std::ostream& out) {
  const auto start = Clock::now();
  for (int i=0; i<1000000; ++i) { Timer t{empty}; }
  const auto ns = std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-start).count();
  const double span = double(empty.ns)/empty.calls, cost = double(ns)/empty.calls;
  const auto net = [span](Sample s) { return s.ns-span*s.calls; };
  // With exhausted-mover rules advance_turn never calls team_lost.
  const double step = net(whole)-cost*(turn.calls+lost.calls);
  out << ",\"step_calls\":" << whole.calls << ",\"turn_calls\":" << turn.calls
      << ",\"lost_calls\":" << lost.calls << ",\"step_ns\":" << whole.ns
      << ",\"turn_ns\":" << turn.ns << ",\"lost_ns\":" << lost.ns
      << ",\"span_ns\":" << span << ",\"timer_ns\":" << cost
      << ",\"advance_pct\":" << 100*net(turn)/step << ",\"team_pct\":" << 100*net(lost)/step;
}
}  // namespace cs1
