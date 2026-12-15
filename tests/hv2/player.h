#pragma once
// HV2 player: HV1's listener and root beliefs, HV2's search. Input is the
// seat's own observation history only.
#include "search.h"

namespace hv2 {
struct Hv2 {
  const FrozenParts& fp;
  const Value& value;
  // `truth` is for the diagnosis-only oracle arena (identities replaced by the referee's);
  // a player never receives it.
  do1::Choice choose(const Seat& seat,const State* truth=nullptr) const {
    const auto& h=seat.history;
    expect_value(h.view.viewer==h.view.turn && seat.dark==fp.dark,"personal decision required");
    auto root=fp.root(h,seat.trace);
    if (truth) for (int n=0;n<kNodes;++n) if (root.board.seat_at[n]>=0) {
      Row r{};
      r[truth->rank_at[n]]=1;
      root.p[root.board.id_at[n]]=r;
      root.refresh(n);
    }
    Search search{fp.policy.cfg,fp.policy.options,h.view.viewer,team_of(h.view.viewer),fp.dark,&value};
    return search.choose(root);
  }
};

// Swapping hidden enemy (and, four-dark, partner) layouts behind an identical
// observation prefix must not change HV2's choice. Reuses HV1's prefix builder.
inline int isolation(const Hv2& player,int seed,int cases) {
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
    expect_value(identical(u,v) && is_legal(a,u.move) && is_legal(b,u.move),"HV2 truth substitution changed a choice");
  }
  expect_value(contacts>0,"no collision in isolation prefixes");
  return contacts;
}
} // namespace hv2
