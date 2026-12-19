#pragma once
#include "player.h"

namespace hv {
// This adapter never opens the layout library or any replay. The model
// artifacts consist of aggregate prior counts and fitted tree ensembles.
class Bundle {
  static OpeningPrior load_prior(bool dark,int alpha) {
    std::ifstream in("data/derived/hv1/opening.counts",std::ios::binary);
    OpeningPrior::Counts counts[2];
    in.read(reinterpret_cast<char*>(counts),sizeof(counts));
    expect_value(bool(in) && in.peek()==std::char_traits<char>::eof(),"missing aggregate priors");
    expect_value(fnv1a(&counts[0],sizeof(counts[0]))==12098732333837744957ull &&
                 fnv1a(&counts[1],sizeof(counts[1]))==378460541336134822ull,"aggregate prior drift");
    return OpeningPrior(counts[dark],alpha);
  }
  static Json selected(bool dark) {
    const auto plan=parse_json(read_text("tests/hv1/final.json"));
    const auto profiles=read_text("tests/hv1/profiles.json");
    expect_value(std::to_string(fnv1a(profiles.data(),profiles.size()))==plan.at("profiles_fnv").str(),
                 "frozen search profile drift");
    return plan.at(dark ? "four_dark" : "double_open");
  }
  const Config cfg{do2::plan()};
  const BeliefPackage prior;
  const Forest forest;
  const Policy policy;
  friend class Player;

  Bundle(bool dark,const Json& item) :
    prior{load_prior(dark,cfg.alpha)},forest(item.at("weights").str()),
    policy{cfg,prior,forest,dark,item.at("profile").str(),.01*item.at("scale").integer()} {
    const auto& extra=policy.options.calibration;
    expect_value(std::to_string(forest.fingerprint)==item.at("fnv").str() &&
                 std::to_string(extra ? extra->fingerprint : 0)==item.at("calibration_fnv").str(),
                 "frozen model fingerprint");
    expect_value(rules_hash(cfg.rules)==16911164571526809060ull && cfg.nodes==65536 &&
                 policy.variant!="champ" && policy.variant!="belief","frozen configuration");
  }
public:
  explicit Bundle(bool own_only) :
    Bundle(own_only,selected(own_only)) {}
  Bundle(const Bundle&)=delete;
  Bundle& operator=(const Bundle&)=delete;
};

// Share a const bundle, never a listener. A new Player is required for
// every seat of every game. No truth-bearing input is part of this API.
class Player {
  const Policy& policy;
  Seat seat;
public:
  Player(const Bundle& bundle,const Observation& start) :
    policy(bundle.policy),seat(start,policy.dark) {}
  Player(Bundle&&,const Observation&)=delete;
  void advance(const Observation& after,Move action,Outcome outcome) {
    seat.advance(after,action,outcome,policy);
  }
  do1::Choice choose() const { return seat.choose(policy); }
};
} // namespace hv
