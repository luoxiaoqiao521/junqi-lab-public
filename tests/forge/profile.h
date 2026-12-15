#pragma once
#include "settings.h"

namespace forge {
// Disjoint wall-time counters. Timing is disabled during both throughput and strength trials.
enum Part { Step, Leaf, Captures, Ordering, Hash, Exchange, Index, PartCount };
struct Profile {
  bool active=false;
  std::array<double,PartCount> elapsed{};
  std::array<int,PartCount> calls{};
  template<class Fn>
  auto measure(Part part,Fn fn) {
    if (!active) return fn();
    const auto start=Clock::now();
    auto result=fn();
    elapsed[part]+=seconds(start);
    ++calls[part];
    return result;
  }
  void print() const {
    const char* labels[]={"step","leaf","captures","ordering","hash","exchange","index"};
    std::cout<<",\"profile\":{";
    for (int i=0;i<PartCount;++i) {
      if (i) std::cout<<',';
      std::cout<<'"'<<labels[i]<<"\":["<<elapsed[i]<<','<<calls[i]<<']';
    }
    std::cout<<'}';
  }
};
inline Profile profile;
} // namespace forge
