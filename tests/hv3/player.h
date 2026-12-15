#pragma once
// HV3 player: HV1's root belief, refined once per decision by the HV3 belief
// (belief.h), then HV1's own selective search unchanged. Input is the seat's
// own observation history only.
#include "belief.h"

namespace hv3 {
struct Hv3 {
  const FrozenParts& fp;
  const Belief3& belief;
  do1::Choice choose(const Seat& seat) const {
    const auto& h=seat.history;
    expect_value(h.view.viewer==h.view.turn && seat.dark==fp.dark,"personal decision required");
    auto root=fp.root(h,seat.trace);
    const auto prior=fp.dark ? do2::predict(h,fp.prior) : fp.prior.predict(h);
    belief.apply(root,h,seat.trace,prior,fp.dark);
    Search search{fp.policy.cfg,fp.policy.options,h.view.viewer,team_of(h.view.viewer),fp.dark};
    return search.choose(root);
  }
};

// Swapping hidden enemy (and, four-dark, partner) layouts behind an identical
// observation prefix must not change HV3's choice. Reuses HV1's prefix builder.
inline int isolation(const Hv3& player,int seed,int cases) {
  const auto& p=player.fp.policy;
  int contacts=0;
  for (int i=0;i<cases;++i) {
    const int viewer=i%kSeats;
    Rng rng(mix_seed(seed,i));
    int8_t ranks[kSeats][kPiecesPerSeat];
    for (auto& r:ranks) generate_layout(r,rng);
    State a,b;
    const auto visibility=mode(p.dark);
    const int first=(viewer+1)%4;
    init_state(a,ranks,first,p.cfg.rules);
    const bool only=p.dark && i%3==0;
    for (int s=0;s<kSeats;++s) {
      const bool replace=only ? s==(viewer^2) : (p.dark && i%3==2 ? s!=viewer : team_of(s)!=team_of(viewer));
      if (replace) generate_layout(ranks[s],rng);
    }
    init_state(b,ranks,first,p.cfg.rules);
    Seat x(observe(a,viewer,visibility),p.dark),y(observe(b,viewer,visibility),p.dark);
    contacts+=common_prefix(a,b,x,y,p,viewer,visibility,rng,1+4*(1+i%3))>0;
    expect_value(a.to_move==viewer && same_observation(x.history.view,y.history.view),"prefix mismatch");
    const auto u=player.choose(x),v=player.choose(y);
    expect_value(identical(u,v) && is_legal(a,u.move) && is_legal(b,u.move),"HV3 truth substitution changed a choice");
  }
  expect_value(contacts>0,"no collision in isolation prefixes");
  return contacts;
}
} // namespace hv3
