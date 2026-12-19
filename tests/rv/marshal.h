#pragma once
// LM1 marshal placement and fate (referee-side, aggregates only). Included by tests/rv/review.cpp.
// For every seat: the marshal's starting distance to the nearest enemy piece (v5 piece move distance, i.e. how many
// moves an enemy piece needs to reach it), then whether and when it died, whether it was attacking or defending, and
// the killer's rank. Grouped by distance bucket and by layout source.
namespace rv {
struct MarshalStats {
  long long n[6]{},dead5[6]{},dead40[6]{},defending[6]{},by_bomb[6]{},by_marshal[6]{},by_other[6]{};
  long long team_win[6]{},team_games[6]{};
  void add(const MarshalStats& o) {
    const long long* y=reinterpret_cast<const long long*>(&o); long long* x=reinterpret_cast<long long*>(this);
    for (size_t i=0;i<sizeof(MarshalStats)/sizeof(long long);++i) x[i]+=y[i];
  }
};
inline int dbucket(int d) { return d<=1 ? 0 : d==2 ? 1 : d==3 ? 2 : d<=5 ? 3 : d<=8 ? 4 : 5; }

inline void marshal_game(const Panel& panel,const Game& g,MarshalStats& m) {
  const auto d=panel.deal(g.split,g.index);
  int8_t ranks[kSeats][kPiecesPerSeat];
  for (int s=0;s<kSeats;++s) {
    if (g.ids[s]<0) std::copy(d.ranks[s],d.ranks[s]+kPiecesPerSeat,ranks[s]);
    else std::copy(panel.rows[g.ids[s]].begin(),panel.rows[g.ids[s]].end(),ranks[s]);
  }
  const auto& rules=panel.cfg.rules;
  State s;
  init_state(s,ranks,d.first,rules);
  const auto& dist=v5::detail::move_dist();
  int bucket[kSeats];
  for (int seat=0;seat<kSeats;++seat) {
    int node=-1;
    for (int n=0;n<kNodes;++n) if (s.seat_at[n]==seat && s.rank_at[n]==Marshal) node=n;
    int best=99;
    for (int n=0;n<kNodes;++n) {
      const int o=s.seat_at[n];
      if (o<0 || team_of(o)==team_of(seat) || s.rank_at[n]==Flag || s.rank_at[n]==Mine) continue;
      best=std::min(best,int(dist.piece[n][node]));
    }
    bucket[seat]=dbucket(best);
    ++m.n[bucket[seat]];
    const int win=g.result==int(Result::Team0Wins) ? 0 : g.result==int(Result::Team1Wins) ? 1 : -1;
    ++m.team_games[bucket[seat]];
    m.team_win[bucket[seat]]+=win==team_of(seat);
  }
  bool dead[kSeats]{};
  for (size_t t=0;t<g.moves.size();++t) {
    const auto mv=g.moves[t];
    const int def=s.seat_at[mv.to];
    const int ar=s.rank_at[mv.from],dr=def>=0 ? s.rank_at[mv.to] : -1;
    const int att=s.to_move;
    const auto e=step(s,mv,rules);
    if (def<0) continue;
    auto record=[&](int seat,bool defending,int killer) {
      if (dead[seat]) return;
      dead[seat]=true;
      const int b=bucket[seat];
      m.dead5[b]+=t<=5; m.dead40[b]+=t<40; m.defending[b]+=defending;
      (killer==Bomb ? m.by_bomb : killer==Marshal ? m.by_marshal : m.by_other)[b]+=1;
    };
    if (dr==Marshal && (e.outcome==Outcome::AttackerWins || e.outcome==Outcome::BothRemoved)) record(def,true,ar);
    if (ar==Marshal && (e.outcome==Outcome::DefenderWins || e.outcome==Outcome::BothRemoved)) record(att,false,dr);
  }
}

inline void emit_marshal(const std::string& name,const MarshalStats& m) {
  const char* lab[6]={"<=1","2","3","4-5","6-8",">8"};
  std::cout<<"{\"group\":\""<<name<<"\",\"buckets\":[";
  for (int b=0;b<6;++b) {
    const double c=double(std::max(1LL,m.n[b]));
    std::cout<<(b?",":"")<<"{\"dist\":\""<<lab[b]<<"\",\"seats\":"<<m.n[b]<<",\"dead_by5\":"<<m.dead5[b]/c
      <<",\"dead_by40\":"<<m.dead40[b]/c<<",\"killed_defending\":"<<m.defending[b]/c<<",\"by_bomb\":"<<m.by_bomb[b]/c
      <<",\"by_marshal\":"<<m.by_marshal[b]/c<<",\"by_other\":"<<m.by_other[b]/c
      <<",\"team_win\":"<<double(m.team_win[b])/std::max(1LL,m.team_games[b])<<"}";
  }
  std::cout<<"]}"<<std::endl;
}
} // namespace rv
