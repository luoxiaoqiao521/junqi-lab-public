#pragma once
// Move-pattern counters for the play-logic review (referee-side, aggregates only). Included by tests/rv/review.cpp.
// For every move of every game: who attacks whom (rank class, whether the target's rank was visible to the mover),
// how marshals leave, moves into mines, what bombs hit, immediate back-and-forth shuffles, and whether a revealed
// enemy flag gets attacked. Printed as one JSON object per group; no game ids, layouts or per-piece answers.

namespace rv {
// 0 small (engineer, platoon, company), 1 mid (battalion..brigade), 2 big (division, corps, marshal), 3 bomb
inline int cls(int r) { return r==Bomb ? 3 : r>=Division ? 2 : r>=Battalion ? 1 : 0; }
inline int phase(int ply) { return ply<40 ? 0 : ply<100 ? 1 : ply<180 ? 2 : 3; }

struct Beh {
  long long games=0,plies=0,draws=0,moves=0;
  long long att[4][4][2][4]{};     // [phase][attacker class][defender visible][outcome 1 win,2 lose,3 both]
  long long marshal_first_attack_ply_sum=0,marshal_first_attack_n=0,marshal_attack_unknown_first20=0;
  long long marshal_lost[4]{};     // by: 0 bomb, 1 marshal, 2 mine, 3 other
  long long marshal_lost_attacking_unknown=0,marshal_lost_ply_lt40=0,marshal_lost_total=0;
  long long into_mine[4]{},into_mine_engineer=0;  // attacker class (non-engineer) / engineer clears
  long long bomb_hits[3]{};        // bomb attack on small/mid/big defenders (wasted vs worth)
  long long bomb_hit_by[3]{};      // pieces that ran into a hidden bomb, by class
  long long shuffle[4]{},quiet[4]{},shuffle_draw=0,quiet_draw=0;
  long long flag_open_plies=0,flag_attack=0,flag_captured=0;
  void add(const Beh& o) {
    const long long* y=reinterpret_cast<const long long*>(&o); long long* x=reinterpret_cast<long long*>(this);
    for (size_t i=0;i<sizeof(Beh)/sizeof(long long);++i) x[i]+=y[i];
  }
};

inline void behavior(const Panel& panel,const Game& g,Beh& b) {
  const auto d=panel.deal(g.split,g.index);
  int8_t ranks[kSeats][kPiecesPerSeat];
  for (int s=0;s<kSeats;++s) {
    if (g.ids[s]<0) std::copy(d.ranks[s],d.ranks[s]+kPiecesPerSeat,ranks[s]);
    else std::copy(panel.rows[g.ids[s]].begin(),panel.rows[g.ids[s]].end(),ranks[s]);
  }
  const auto& rules=panel.cfg.rules;
  const auto vis=mode(g.dark==1);
  State s;
  init_state(s,ranks,d.first,rules);
  Move last[kSeats]{};
  bool has_last[kSeats]{};
  bool marshal_attacked[kSeats]{};
  ++b.games; b.plies+=long long(g.moves.size());
  const bool draw=g.result==int(Result::Draw);
  b.draws+=draw;
  for (size_t t=0;t<g.moves.size();++t) {
    const auto m=g.moves[t];
    const int v=s.to_move,ph=phase(int(t));
    const int def=s.seat_at[m.to];
    const int ar=s.rank_at[m.from],dr=def>=0 ? s.rank_at[m.to] : -1;
    const auto o=observe(s,v,vis);
    const bool seen=def>=0 && o.ranks[m.to]!=Unknown;
    // enemy flag visible and alive somewhere: count plies when it is open
    for (int e:{(v+1)%kSeats,(v+3)%kSeats}) if (!s.out[e] && s.flag_revealed[e]) { ++b.flag_open_plies; break; }
    if (def>=0 && s.flag_revealed[def] && dr==Flag) ++b.flag_attack;
    const auto e=step(s,m,rules);
    ++b.moves;
    if (def<0) {
      const bool undo=has_last[v] && m.from==last[v].to && m.to==last[v].from;
      b.shuffle[ph]+=undo; ++b.quiet[ph];
      if (draw) { b.shuffle_draw+=undo; ++b.quiet_draw; }
      last[v]=m; has_last[v]=true;
      continue;
    }
    has_last[v]=false;
    const int out=int(e.outcome);
    if (ar!=Mine && ar!=Flag && dr>=0) b.att[ph][cls(ar)][seen][out]+=1;
    if (ar==Marshal && !marshal_attacked[v]) {
      marshal_attacked[v]=true; b.marshal_first_attack_ply_sum+=long long(t); ++b.marshal_first_attack_n;
      if (t<20 && !seen) ++b.marshal_attack_unknown_first20;
    }
    const bool att_lost=e.outcome==Outcome::DefenderWins || e.outcome==Outcome::BothRemoved;
    const bool def_lost=e.outcome==Outcome::AttackerWins || e.outcome==Outcome::BothRemoved;
    auto marshal_out=[&](int by,bool attacking,bool unknown) {
      ++b.marshal_lost_total; b.marshal_lost[by==Bomb ? 0 : by==Marshal ? 1 : by==Mine ? 2 : 3]+=1;
      b.marshal_lost_ply_lt40+=t<40; b.marshal_lost_attacking_unknown+=attacking && unknown;
    };
    if (ar==Marshal && att_lost) marshal_out(dr,true,!seen);
    if (dr==Marshal && def_lost) marshal_out(ar,false,false);
    if (dr==Mine) { if (ar==Engineer) ++b.into_mine_engineer; else b.into_mine[cls(ar)]+=1; }
    if (ar==Bomb && dr!=Mine && dr!=Flag) b.bomb_hits[dr==Bomb ? 0 : cls(dr)>2 ? 2 : cls(dr)]+=1;
    if (dr==Bomb && ar!=Bomb && !seen) b.bomb_hit_by[cls(ar)>2 ? 2 : cls(ar)]+=1;
    if (dr==Flag && def_lost) ++b.flag_captured;
  }
}

inline void emit(const std::string& name,const Beh& b) {
  std::cout<<std::setprecision(6)<<"{\"group\":\""<<name<<"\",\"games\":"<<b.games<<",\"draws\":"<<b.draws
    <<",\"plies\":"<<b.plies<<",\"att\":[";
  for (int p=0;p<4;++p) { std::cout<<(p?",":"")<<"["; for (int c=0;c<4;++c) { std::cout<<(c?",":"")<<"[";
    for (int k=0;k<2;++k) { std::cout<<(k?",":"")<<"["<<b.att[p][c][k][1]<<','<<b.att[p][c][k][2]<<','<<b.att[p][c][k][3]<<"]"; }
    std::cout<<"]"; } std::cout<<"]"; }
  std::cout<<"],\"marshal_first_attack_mean_ply\":"<<double(b.marshal_first_attack_ply_sum)/std::max(1LL,b.marshal_first_attack_n)
    <<",\"marshal_attack_unknown_first20\":"<<b.marshal_attack_unknown_first20<<",\"marshal_lost\":["<<b.marshal_lost[0]
    <<','<<b.marshal_lost[1]<<','<<b.marshal_lost[2]<<','<<b.marshal_lost[3]<<"],\"marshal_lost_total\":"<<b.marshal_lost_total
    <<",\"marshal_lost_before_40\":"<<b.marshal_lost_ply_lt40<<",\"marshal_lost_attacking_unknown\":"<<b.marshal_lost_attacking_unknown
    <<",\"into_mine_by_class\":["<<b.into_mine[0]<<','<<b.into_mine[1]<<','<<b.into_mine[2]<<"],\"engineer_into_mine\":"<<b.into_mine_engineer
    <<",\"bomb_hits_small_mid_big\":["<<b.bomb_hits[0]<<','<<b.bomb_hits[1]<<','<<b.bomb_hits[2]<<"],\"ran_into_hidden_bomb\":["
    <<b.bomb_hit_by[0]<<','<<b.bomb_hit_by[1]<<','<<b.bomb_hit_by[2]<<"],\"shuffle_rate_by_phase\":[";
  for (int p=0;p<4;++p) std::cout<<(p?",":"")<<double(b.shuffle[p])/std::max(1LL,b.quiet[p]);
  std::cout<<"],\"shuffle_rate_draw_games\":"<<double(b.shuffle_draw)/std::max(1LL,b.quiet_draw)
    <<",\"flag_open_plies\":"<<b.flag_open_plies<<",\"flag_attacks\":"<<b.flag_attack<<",\"flags_captured\":"<<b.flag_captured
    <<",\"cells\":\"att[phase][small,mid,big,bomb][hidden,visible]=[wins,losses,both]\"}"<<std::endl;
}
} // namespace rv
