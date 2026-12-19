#pragma once
#include "player.h"
#include "panel.h"
#include "../do2/fixtures.h"

namespace hv {
inline bool identical(const do1::Choice& a,const do1::Choice& b) {
  return a.move==b.move && a.value==b.value && a.depth==b.depth && a.nodes==b.nodes &&
         a.extensions==b.extensions && a.hits==b.hits;
}

// Advance both worlds by the same public moves, preferring collisions, while
// the viewer's observations stay identical. Returns the number of collisions.
template<class SeatT,class Visibility>
inline int common_prefix(State& a,State& b,SeatT& x,SeatT& y,const Policy& p,int viewer,Visibility visibility,
                         Rng& rng,int steps) {
  int hits=0;
  for (int k=0;k<steps;++k) {
    std::vector<Move> ma,mb;
    legal_moves(a,ma); legal_moves(b,mb);
    const int offset=int(rng.below(uint32_t(ma.size())));
    std::rotate(ma.begin(),ma.begin()+offset,ma.end());
    bool found=false;
    for (int pass=0;pass<2 && !found;++pass) for (Move m:ma) {
      if (int(a.seat_at[m.to]==kNone)!=pass ||
          std::find(mb.begin(),mb.end(),m)==mb.end()) continue;
      auto q=a,r=b;
      const auto l=step(q,m,p.cfg.rules),t=step(r,m,p.cfg.rules);
      auto u=observe(q,viewer,visibility),v=observe(r,viewer,visibility);
      if (l.outcome!=t.outcome || !same_observation(u,v) || q.result!=Result::Ongoing ||
          r.result!=Result::Ongoing || l.eliminated_mask!=t.eliminated_mask || l.skipped_mask!=t.skipped_mask)
        continue;
      x.advance(u,m,l.outcome,p); y.advance(v,m,t.outcome,p);
      hits+=l.outcome!=Outcome::Move;
      a=q; b=r; found=true; break;
    }
    expect_value(found,"common observation prefix");
  }
  return hits;
}

// Change the evaluator's hidden world before the first observation.
// Keep public actions, results and both observation streams equal through a
// collision whenever feasible. Also exercise a partner-only substitution.
inline void isolation(const Policy& p,int seed,int cases) {
  int contacts=0,changed=0,partner_only=0,enemy_only=0,altered=0;
  double candidate=0,reference=0;
  for (int i=0;i<cases;++i) {
    const int viewer=i%kSeats;
    Rng rng(mix_seed(seed,i));
    int8_t ranks[kSeats][kPiecesPerSeat];
    for (auto& r:ranks) generate_layout(r,rng);
    State a,b;
    const auto visibility=p.dark ? do2::dark : do1::dual;
    const int first=(viewer+1)%4;
    init_state(a,ranks,first,p.cfg.rules);
    const bool only=p.dark && i%3==0;
    const bool enemies=!p.dark || i%3==1;
    partner_only+=only; enemy_only+=enemies;
    for (int s=0;s<kSeats;++s) {
      const bool replace=only ? s==(viewer^2) : (enemies ? team_of(s)!=team_of(viewer) : s!=viewer);
      if (!replace) continue;
      generate_layout(ranks[s],rng);
      expect_value(valid_layout(ranks[s]) &&
        !std::equal(ranks[s],ranks[s]+kPiecesPerSeat,a.rank_of+s*kPiecesPerSeat),"unchanged swap");
      ++altered;
    }
    init_state(b,ranks,first,p.cfg.rules);
    Seat x(observe(a,viewer,visibility),p.dark),y(observe(b,viewer,visibility),p.dark);
    expect_value(same_observation(x.history.view,y.history.view),"initial visibility");
    const int hits=common_prefix(a,b,x,y,p,viewer,visibility,rng,1+4*(1+i%3));
    contacts+=hits>0;
    expect_value(a.to_move==viewer && same_observation(x.history.view,y.history.view),"prefix mismatch");
    const auto start=do2::Clock::now();
    const auto u=x.choose(p);
    candidate+=ms(start);
    const auto v=y.choose(p),repeat=x.choose(p);
    expect_value(identical(u,v) && identical(u,repeat) && is_legal(a,u.move) && is_legal(b,u.move),
                 "truth substitution, work or repeatability failed");
    const auto tick=do2::Clock::now();
    const auto baseline=champion(x.history,p.prior,p.cfg,p.dark);
    reference+=ms(tick);
    changed+=!(baseline.move==u.move);
    if (!p.learning() && p.variant=="belief") expect_value(identical(u,baseline),"zero-shift parity");
    if (!i) {
      auto pos=p.dark ? do2::predict(x.history,p.prior) : p.prior.predict(x.history);
      if (p.dark) do2::policy_check(pos,p.cfg,viewer,false);
      auto ctrl=original_tree(pos,viewer,p.cfg,p.dark);
      expect_value(identical(baseline,ctrl),"champion parity");
    }
  }
  expect_value(contacts>0 && (!p.dark || partner_only>0),"missing intervention");
  std::cout<<"{\"event\":0,\"isolation\":"<<cases<<",\"collision_prefix\":"<<contacts
    <<",\"changed\":"<<changed<<",\"swaps\":"<<altered<<",\"ally_only\":"<<partner_only<<",\"enemies_only\":"<<enemy_only
    <<",\"a_ms\":"<<candidate/cases<<",\"b_ms\":"<<reference/cases<<"}"<<std::endl;
}
}
