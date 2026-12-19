#pragma once
// Expert-iteration data v2 (Gemini review, verified): per-square features carry only state that varies (fixed square
// features move to a static table used by the policy head); public-belief channels; globals add revealed flags,
// the no-progress clock and the side to move; candidates carry exact combat odds from the rules core.
#include "netdata.h"

namespace hv2 {
constexpr int kNodeF2=24, kGlobals2=17, kPosCols2=8+kNodes*kNodeF2+kGlobals2, kCandCols2=16;

inline void encode_nodes2(const Position& root,const History& h,const Activity& trace,float* out) {
  const int v=h.view.viewer;
  const auto& rot=Rotation::get().rot[v];
  for (int n=0;n<kNodes;++n) {
    float* f=out+size_t(rot[n])*kNodeF2;
    std::fill(f,f+kNodeF2,0.f);
    const int s=root.board.seat_at[n];
    if (s<0) continue;
    f[s==v ? 0 : s==(v^2) ? 1 : s==(v+1)%kSeats ? 2 : 3]=1.f;
    const auto& r=root.at(n);
    for (int q=0;q<RankCount;++q) f[4+q]=float(r[q]);
    const auto& pub=root.shared(n);
    f[16]=float(pub[Flag]); f[17]=float(pub[Mine]); f[18]=float(pub[Bomb]); f[19]=float(pub[Engineer]); f[20]=float(top_mass(pub));
    f[21]=float(h.shared.moved[n]);
    f[22]=float(std::min(trace.at[n].moves,10))/10.f;
    f[23]=float(std::min(trace.at[n].hits+trace.at[n].defences,5))/5.f;
  }
}

inline void encode_globals2(const Position& root,const History& h,float* g) {
  const int v=h.view.viewer;
  float base[kGlobals]{};
  encode_globals(root,h,base);  // ply, seats out (4), material own / enemy / diff
  g[0]=base[0];
  for (int k=0;k<kSeats;++k) {
    const int s=(v+k)%kSeats;
    g[1+k]=base[1+k];
    g[5+k]=float((h.view.revealed_flags>>s)&1u);
    g[10+k]=float(root.board.to_move==s);
  }
  g[9]=float(std::min(h.view.quiet_clock,70))/70.f;
  g[14]=base[5]; g[15]=base[6]; g[16]=base[7];
}

// Exact combat odds of one candidate under our rows: P(win), P(lose), P(both removed), P(capture a flag), E[value change].
inline std::array<float,5> combat(const Position& root,Move m,const Rules& rules) {
  std::array<float,5> out{};
  if (root.board.seat_at[m.to]<0) return out;
  static const double values[RankCount]={0,0,0,1,1,2,3,4,5,6,8,10};
  const auto& a=root.at(m.from);
  const auto& d=root.at(m.to);
  double win=0,lose=0,both=0,flag=0,ev=0;
  for (int x=Bomb;x<RankCount;++x) if (a[x]>0) for (int y=Flag;y<RankCount;++y) if (d[y]>0) {
    const double w=a[x]*d[y];
    const auto o=resolve(x,y,rules);
    if (o==Outcome::AttackerWins) { win+=w; flag+=y==Flag ? w : 0; ev+=w*values[y]; }
    else if (o==Outcome::DefenderWins) { lose+=w; ev-=w*values[x]; }
    else if (o==Outcome::BothRemoved) { both+=w; ev+=w*(values[y]-values[x]); }
  }
  out={float(win),float(lose),float(both),float(flag),float(ev/10.)};
  return out;
}
} // namespace hv2
