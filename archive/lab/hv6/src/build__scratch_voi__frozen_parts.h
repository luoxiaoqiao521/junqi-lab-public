#pragma once
// HV1's frozen policy assembled from the panel, the same way HV1's own adapter
// check (tests/hv1/package.cpp, `adapter_matches`) builds it.
#include "../../tests/hv1/isolation.h"

namespace hv2 {
using namespace hv;

struct FrozenParts {
  bool dark;
  Json item;
  BeliefPackage prior;
  Forest weights;
  Policy policy;
  FrozenParts(const Panel& panel,bool own_only) :
    dark(own_only),
    item(parse_json(read_text("tests/hv1/final.json")).at(own_only ? "four_dark" : "double_open")),
    prior(panel.model(own_only)),weights(item.at("weights").str()),
    policy{panel.cfg,prior,weights,own_only,item.at("profile").str(),.01*item.at("scale").integer()} {
    expect_value(std::to_string(weights.fingerprint)==item.at("fnv").str(),"frozen model fingerprint");
  }
  FrozenParts(const FrozenParts&)=delete;
  // The root belief Position HV1 searches at this history.
  Position root(const History& h,const Activity& trace) const {
    auto p=dark ? do2::predict(h,prior) : prior.predict(h);
    refine(p,h,trace,weights,dark,policy.shrink);
    return p;
  }
};
} // namespace hv2
