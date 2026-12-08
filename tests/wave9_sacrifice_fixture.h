#pragma once
#include "../sim/arena_protocol.h"

namespace jq {
inline int sacrifice_fixture(const Rules& rules,const int8_t layout[kSeats][kPiecesPerSeat],int quiet) {
  State s; init_state(s,layout,0,rules);
  for(int n=0;n<kNodes;++n)s.seat_at[n]=s.id_at[n]=s.rank_at[n]=kNone;
  for(int id=0;id<kPieces;++id){s.alive[id]=false;s.node_of[id]=255;}
  const auto add=[&](int seat,int n,Rank rank) {
    int id=seat*kPiecesPerSeat;
    while(id<(seat+1)*kPiecesPerSeat && (s.alive[id] || s.rank_of[id]!=rank))++id;
    if(id==(seat+1)*kPiecesPerSeat)throw std::runtime_error("fixture rank unavailable");
    s.id_at[n]=int8_t(id); s.rank_at[n]=rank; s.seat_at[n]=int8_t(seat);
    s.alive[id]=true; s.node_of[id]=uint8_t(n);
  };
  add(0,26,Flag);add(0,23,Bomb);add(0,20,Platoon);
  for(int seat=1;seat<4;++seat)add(seat,seat*30+26,Flag);
  const int enemy=next_seat(0,rules);
  add(enemy,21,Marshal);add(enemy,enemy*30+24,Regiment);
  add(2,62,Company);add(4-enemy,(4-enemy)*30+4,Company);
  s.ply=50;s.no_progress=quiet;
  std::cout<<"{\"turn\":"<<arena_development_turn(seat_decision(s),{},1)<<",\"tokens\":[";
  for(int n=0;n<kNodes;++n){if(n)std::cout<<',';std::cout<<int(s.id_at[n]);}
  std::cout<<"],\"alternatives\":[";
  std::vector<Move> moves;legal_moves(s,moves);
  bool comma=false;
  for(auto m:moves) {
    State t=s;step(t,m,rules);
    if(comma)std::cout<<',';
    comma=true;std::cout<<'['<<int(m.from)<<','<<int(m.to)<<','<<int(t.result)<<','<<t.no_progress<<']';
  }
  std::cout<<"]}\n";return 0;
}
}
