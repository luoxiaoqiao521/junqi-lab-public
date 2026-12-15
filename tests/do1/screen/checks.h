#pragma once
#include "learned.h"

namespace do1::screen {
inline bool same(const Choice& a,const Choice& b) {
  return a.move==b.move && a.value==b.value && a.nodes==b.nodes &&
         a.extensions==b.extensions && a.depth==b.depth;
}

inline auto fixture_stream(State s,int viewer,Move m,const Settings& cfg) {
  const auto before=observe(s,viewer,dual);
  History h(before);
  bd3::History prefix(before);
  const auto event=step(s,m,cfg.rules);
  h.advance(observe(s,viewer,dual),m,event.outcome,cfg.rules);
  advance(prefix,before,h,m,event.outcome,cfg.rules);
  return std::make_pair(h,prefix);
}

inline int isolation(const Settings& cfg,const BeliefPackage& base) {
  int affected=0,queried=0;
  for (int i=0;i<16;++i) {
    const int viewer=i%4,first=(viewer+1)%4;
    Rng rng(cfg.isolation_seed+i);
    int8_t rows[kSeats][kPiecesPerSeat];
    for (auto& row:rows) generate_layout(row,rng);
    State a,b;
    init_state(a,rows,first,cfg.rules);
    for (int s:{first,first^2}) {
      for (int j=1;j<5;++j) if (rows[s][j]!=rows[s][0]) {
        std::swap(rows[s][0],rows[s][j]); break;
      }
      expect_value(valid_layout(rows[s]),"bad hidden permutation");
    }
    init_state(b,rows,first,cfg.rules);
    expect_value(state_hash(a)!=state_hash(b),"unchanged hidden layout");
    std::vector<Move> moves;
    legal_moves(a,moves);
    const auto it=std::find_if(moves.begin(),moves.end(),[&](Move m){
      return a.seat_at[m.to]<0 && is_legal(b,m);
    });
    expect_value(it!=moves.end(),"missing common prefix");
    auto [h,p]=fixture_stream(a,viewer,*it,cfg);
    auto [alt,q]=fixture_stream(b,viewer,*it,cfg);
    expect_value(same_observation(h.view,alt.view),"different observation");
    const auto old=choose(h,base,cfg);
    const auto plain=select(h,p,base,cfg,false);
    expect_value(same(old,plain.choice),"pilot B root parity");
    const auto x=select(h,p,base,cfg,true);
    const auto y=select(alt,q,base,cfg,true);
    const auto z=select(h,p,base,cfg,true);
    expect_value(same(x.choice,y.choice) && same(x.choice,z.choice) && x.queries==y.queries,"L isolation");
    const auto control=select(h,p,base,cfg,true,true);
    expect_value(control.choice.nodes==x.choice.nodes && control.choice.extensions==x.choice.extensions,
                 "L zero-leaf work");
    queried+=x.queries;
    affected+=old.value!=x.choice.value;
  }
  expect_value(queried>0 && affected>0,"L inactive in isolation panel");
  return affected;
}
}
