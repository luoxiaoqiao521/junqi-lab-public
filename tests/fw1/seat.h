#pragma once
// Flywheel r1 (N11 per-seat part): per-seat imbalance features of a belief Position, appended to HV2's 37
// team-summed features. Observation-only like tests/hv2/features.h: rank laws of the Position and the public board.
// For each side, "next" = the side's first seat in play order from the seat to move, "other" = its partner:
//   d_material, |d_material|, d_strong, d_army, d_closest  (next minus other; closest = expected distance of the
//   nearest movable enemy piece to that seat's flag, as in side_features' worst_min, 99 when out or unknown).
#include "../hv2/features.h"

namespace fw1 {
using namespace hv2;

constexpr int kSeatSide=5;
constexpr int kSeat=2*kSeatSide;
constexpr int kAll=kFeatures+kSeat;

struct SeatSums { double material=0,strong=0,army=0,closest=99; };

inline SeatSums seat_sums(const Position& pos,int seat,const Values& values) {
  const auto& s=pos.board;
  const auto& dist=v5::detail::move_dist();
  SeatSums r;
  if (s.out[seat]) return r;
  for (int n=0;n<kNodes;++n) {
    if (s.seat_at[n]!=seat) continue;
    const auto& q=pos.at(n);
    r.material+=std::inner_product(q.begin()+Engineer,q.end(),values.begin()+Engineer,0.);
    r.strong+=q[Division]+q[Corps]+q[Marshal];
    r.army+=1.-q[Flag]-q[Mine]-q[Bomb];
  }
  int hq[2];
  double prob[2];
  for (int j=0;j<2;++j) {
    hq[j]=bd1::hq(seat,j);
    prob[j]=s.seat_at[hq[j]]==seat ? pos.at(hq[j])[Flag] : 0.;
  }
  const double z=prob[0]+prob[1];
  if (z<=0) return r;
  for (double& x:prob) x/=z;
  for (int n=0;n<kNodes;++n) {
    const int owner=s.seat_at[n];
    if (owner<0 || team_of(owner)==team_of(seat)) continue;
    const auto& q=pos.at(n);
    if (1.-q[Flag]-q[Mine]<=.5) continue;
    for (int j=0;j<2;++j) if (prob[j]>0)
      r.closest=std::min(r.closest,prob[j]*dist.piece[n][hq[j]]+(1-prob[j])*99.);
  }
  return r;
}

inline int next_seat(const Position& pos,int side) {
  const auto& s=pos.board;
  for (int k=0;k<kSeats;++k) {
    const int seat=(s.to_move+k)%kSeats;
    if (team_of(seat)==side && !s.out[seat]) return seat;
  }
  return side;
}

inline void side_seat(const Position& pos,int side,const Values& values,float* f) {
  const int a=next_seat(pos,side),b=a^2;
  const auto x=seat_sums(pos,a,values),y=seat_sums(pos,b,values);
  const float out[kSeatSide]={float(x.material-y.material),float(std::abs(x.material-y.material)),
    float(x.strong-y.strong),float(x.army-y.army),float(x.closest-y.closest)};
  std::copy(out,out+kSeatSide,f);
}

// HV2's 37 columns (unchanged order) then [us per-seat 5][them per-seat 5].
inline std::array<float,kAll> features(const Position& pos,int team,int viewer,double hand,const Values& values) {
  std::array<float,kAll> f{};
  const auto base=hv2::features(pos,team,viewer,hand,values);
  std::copy(base.begin(),base.end(),f.begin());
  side_seat(pos,team,values,f.data()+kFeatures);
  side_seat(pos,team^1,values,f.data()+kFeatures+kSeatSide);
  return f;
}
} // namespace fw1
