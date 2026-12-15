#pragma once
#include "variants.h"
#include <cstring>

namespace forge {
inline const Json& settings2() { return cfg.j.at("round2"); }

// Reusable storage for each live ply. No rules or position-dependent move shortcuts here.
struct Pieces {
  std::array<std::array<uint8_t,kPiecesPerSeat>,kSeats> at{};
  std::array<int,kSeats> count{};
  void reset(const State& s) {
    count.fill(0);
    for (int n=0;n<kNodes;++n) if (s.seat_at[n]>=0) {
      const int e=s.seat_at[n];
      at[e][count[e]++]=uint8_t(n);
    }
  }
  void erase(int seat,int n) {
    if (seat<0) return;
    auto begin=at[seat].begin(),end=begin+count[seat];
    auto it=std::lower_bound(begin,end,n);
    require(it!=end && *it==n,"piece index mismatch");
    std::move(it+1,end,it); --count[seat];
  }
  void update(const State& s,Move m,const State& c) {
    erase(s.seat_at[m.from],m.from);
    erase(s.seat_at[m.to],m.to);
    const int e=c.seat_at[m.to];
    if (e>=0) {
      auto begin=at[e].begin(),end=begin+count[e];
      auto it=std::lower_bound(begin,end,m.to);
      std::move_backward(it,end,end+1); *it=m.to; ++count[e];
    }
    for (int seat=0;seat<kSeats;++seat) if (c.out[seat]) count[seat]=0;
  }
  void generate(const State& s,std::vector<Move>& moves) const {
    moves.clear();
    for (int i=0;i<count[s.to_move];++i)
      gen_piece_moves(StateView{s},s.to_move,at[s.to_move][i],moves);
  }
};
struct Buffers {
  std::array<Pieces,64> pieces{};
  std::array<std::vector<Move>,64> lists;
  std::array<double,kPiecesPerSeat*kNodes> keys{};
  std::vector<Move> scratch;
  Buffers() {
    scratch.reserve(kNodes);
    for (auto& list:lists) list.reserve(keys.size());
  }
  template<class Key>
  void order(std::vector<Move>& list,Key key) {
    for (size_t i=0;i<list.size();++i) {
      const auto m=list[i]; const double k=key(m);
      auto j=i;
      while (j && keys[j-1]<k) { keys[j]=keys[j-1]; list[j]=list[j-1]; --j; }
      keys[j]=k; list[j]=m;
    }
  }
};
inline Buffers& buffers() { static Buffers instance; return instance; }

// Cache only transitions already evaluated by the core. A slot is a hint, never an identity.
struct Transition {
  State parent{},child{};
  Move move{};
  uint32_t gen{};
};
inline bool cached_step(const State& s,Move m,State& c,const Rules& rules,uint32_t generation) {
  static std::vector<Transition> slots(pos(settings2(),"cache_entries"));
  const unsigned key=unsigned(s.ply)*65537u+unsigned(s.no_progress)*131u+m.from*257u+m.to;
  auto& entry=slots[key%slots.size()];
  if (entry.gen==generation && entry.move==m && std::memcmp(&s,&entry.parent,sizeof(s))==0) {
    c=entry.child;
    return true;
  }
  c=s;
  step(c,m,rules);
  entry.parent=s; entry.move=m; entry.child=c; entry.gen=generation;
  return false;
}
} // namespace forge
