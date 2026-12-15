#pragma once
#include "measure.h"

namespace bd1 {
inline bool equal(const Forecasts& a,const Forecasts& b) {
  for (int i=0;i<Arms;++i)
    if (a[i].attacker!=b[i].attacker || a[i].defender!=b[i].defender || a[i].outcome!=b[i].outcome ||
        a[i].headquarters!=b[i].headquarters || a[i].lose!=b[i].lose) return false;
  return true;
}

inline void swap_nodes(State& state,int a,int b) {
  std::swap(state.rank_at[a],state.rank_at[b]);
  std::swap(state.rank_of[state.id_at[a]],state.rank_of[state.id_at[b]]);
}

inline bool isolation_pair(State start,Move quiet,Move attack,int viewer,IdentityVisibility mode,
                           const Rules& rules,const Parameters& params) {
  const int owner=start.seat_at[attack.to];
  if (owner<0 || start.rank_at[attack.to]<Engineer || start.rank_at[attack.from]<Engineer) return false;
  auto alt=start;
  for (int slot=0;slot<kPiecesPerSeat;++slot) {
    const int other=layout_slot_node(owner,slot);
    if (other==quiet.from || other==attack.to || start.rank_at[other]<Engineer) continue;
    if (resolve(start.rank_at[attack.from],start.rank_at[other],rules)==
        resolve(start.rank_at[attack.from],start.rank_at[attack.to],rules)) continue;
    swap_nodes(alt,attack.to,other);
    break;
  }
  if (alt.rank_at[attack.to]==start.rank_at[attack.to]) return false;
  if (mode==IdentityVisibility::OwnAndPublic) {
    const int ally=(viewer+2)%4;
    for (int slot=1;slot<5;++slot) if (alt.rank_at[layout_slot_node(ally,slot)]!=alt.rank_at[layout_slot_node(ally,0)]) {
      swap_nodes(alt,layout_slot_node(ally,slot),layout_slot_node(ally,0));
      break;
    }
  }
  Prefix a(observe(start,viewer,mode)),b(observe(alt,viewer,mode));
  expect_value(same_observation(a.view,b.view),"fixture opening");
  const auto x=step(start,quiet,rules), y=step(alt,quiet,rules);
  a.advance(observe(start,viewer,mode),x,rules);
  b.advance(observe(alt,viewer,mode),y,rules);
  expect_value(x.outcome==Outcome::Move && y.outcome==x.outcome && same_observation(a.view,b.view) &&
               is_legal(start,attack) && is_legal(alt,attack),"fixture prefix");
  const auto f=predict(a.view,a.marks,a.history,attack,rules,params);
  const auto g=predict(b.view,b.marks,b.history,attack,rules,params);
  expect_value(equal(f,g),"hidden swap changed prediction");
  a.view.ranks[attack.to]=start.rank_at[attack.to];
  b.view.ranks[attack.to]=alt.rank_at[attack.to];
  expect_value(!equal(predict(a.view,a.marks,a.history,attack,rules,params),
                      predict(b.view,b.marks,b.history,attack,rules,params)),"positive control");
  expect_value(step(start,attack,rules).outcome!=step(alt,attack,rules).outcome,"unchanged outcome");
  return true;
}

inline void fixtures(const Rules& rules,const Parameters& params,IdentityVisibility mode) {
  for (int test=0;test<16;++test) {
    const int viewer=test%kSeats;
    bool found=false;
    Rng rng(20261213+test);
    for (int trial=0;trial<20 && !found;++trial) {
      int8_t layouts[kSeats][kPiecesPerSeat]{};
      for (auto& layout:layouts) generate_layout(layout,rng);
      State start;
      init_state(start,layouts,(viewer+1)%kSeats,rules);
      std::vector<Move> moves;
      legal_moves(start,moves);
      for (auto quiet:moves) {
        if (start.seat_at[quiet.to]!=kNone) continue;
        auto next=start;
        step(next,quiet,rules);
        std::vector<Move> candidates;
        legal_moves(next,candidates);
        for (auto attack:candidates) if (attack.to!=quiet.to && next.seat_at[attack.to]!=kNone &&
            isolation_pair(start,quiet,attack,viewer,mode,rules,params)) { found=true; break; }
        if (found) break;
      }
    }
    expect_value(found,"no synthetic pair");
  }
  Cell cell{};
  categorical(cell,std::array<double,3>{.1,.7,.2},1);
  expect_value(cell[0]==1 && std::abs(cell[1]+std::log(.7))<1e-12 &&
               std::abs(cell[2]-.14)<1e-12 && std::abs(cell[12]+.3)<1e-12,"metric fixture");
  binary(cell,.7,true,true);
  expect_value(cell[0]==1 && category(Bomb,Flag,Outcome::BothRemoved)==BombHit &&
               category(Engineer,Mine,Outcome::AttackerWins)==MineHit,"threshold and class priority");
}
}
