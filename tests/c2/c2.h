#pragma once
// C2: the B7 relational root belief in double-open, inside HV6.
// Built only through tests/c2/build.py (audited build-local copies of the B7
// headers; the only behavioural edits make joint_root follow fp.dark and let
// View carry the observation mode). Players receive their own View only.
#include <native_model.h>
#include "../hv2/search.h"
#include "../hv2/record.h"
#include "../hv1/frozen.h"

namespace c2 {
using namespace b7;

constexpr int Cap=1250, TermCenti=1995;
inline const char* B30="data/derived/hv3/b3-0.bin";

inline hv::Options hv6_options(const FrozenParts& fp) {
  auto o=fp.policy.options;
  expect_value(!fp.dark && fp.policy.variant=="even_open" && o.cap==2000 && o.depth==8 && o.width==2 &&
               o.roots==18 && fp.policy.cfg.nodes==65536,"double-open HV1 profile");
  o.cap=Cap;
  return o;
}

// HV6 = HV1 root + b3-0 (no HV1 share) + HV2 term v1-0-gbdt k 19.95, cap 1250 (archive/lab/hv6/final.json).
struct Hv6 {
  const FrozenParts& fp;
  const Belief3& b3;
  const hv2::Value& term;
  hv::Options opt;
  Hv6(const FrozenParts& f,const Belief3& b,const hv2::Value& t) : fp(f),b3(b),term(t),opt(hv6_options(f)) {}
  do1::Choice choose(const Seat& seat) const {
    const auto& h=seat.history;
    expect_value(h.view.viewer==h.view.turn && !seat.dark && !fp.dark,"personal double-open decision");
    auto root=fp.root(h,seat.trace);
    b3.apply(root,h,seat.trace,fp.prior.predict(h),false);
    hv2::Search search{fp.policy.cfg,opt,h.view.viewer,team_of(h.view.viewer),false,&term};
    return search.choose(root);
  }
};

// C2 = HV6 with only the root belief replaced by the relational network.
struct Player {
  const FrozenParts& fp;
  const Belief3& b3;
  const Native& net;
  const hv2::Value& term;
  hv::Options opt;
  Player(const FrozenParts& f,const Belief3& b,const Native& n,const hv2::Value& t)
    : fp(f),b3(b),net(n),term(t),opt(hv6_options(f)) {}
  void root(const View& v,Position& pos) const {
    expect_value(!v.dark && !fp.dark,"double-open view");
    const auto items=joint_root(fp,b3,v,pos);
    const auto data=features(v,v.own,v.path,pos,items);
    net.apply(pos,data,v);
  }
  do1::Choice choose(const View& v) const {
    Position pos;
    root(v,pos);
    const int s=v.history.view.viewer;
    expect_value(s==v.history.view.turn,"personal decision required");
    hv2::Search search{fp.policy.cfg,opt,s,team_of(s),false,&term};
    return search.choose(pos);
  }
};

inline void check_term(const hv2::Value& t) {
  expect_value(t.type==1 && t.k==.01*TermCenti,"HV2 double-open term v1-0-gbdt");
}
} // namespace c2
