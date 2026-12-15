#pragma once
// Observation-only features of a belief Position, from one team's perspective.
// Inputs are the Position's rank laws (private p and public pub) and the
// public board; no referee state is read. Cheap enough for search leaves.
#include "../../tests/hv1/panel.h"

namespace hv2 {
using namespace hv;

constexpr int kSide=16;
constexpr int kFeatures=2*kSide+5;

// Flag-safety and army features of `side`'s seats against the other team.
using Values=std::array<double,RankCount>;

inline void side_features(const Position& pos,int side,const Values& values,float* f) {
  const auto& s=pos.board;
  const auto& dist=v5::detail::move_dist();
  double worst_min=99,threat[4]{},engineers=0,defenders=0,mines=0,pinned=0,revealed=0;
  double material=0,strong=0,army=0,bombs=0,eng=0,alive=0,marshal=0;
  for (int i=0;i<2;++i) {
    const int seat=side+2*i;
    if (s.out[seat]) continue;
    ++alive;
    revealed+=s.flag_revealed[seat];
    int hq[2];
    double prob[2],pub[2];
    for (int j=0;j<2;++j) {
      hq[j]=bd1::hq(seat,j);
      const bool own=s.seat_at[hq[j]]==seat;
      prob[j]=own ? pos.at(hq[j])[Flag] : 0.;
      pub[j]=own ? pos.shared(hq[j])[Flag] : 0.;
    }
    const double z=prob[0]+prob[1],zp=pub[0]+pub[1];
    if (z<=0) continue;
    for (double& x:prob) x/=z;
    pinned+=zp>0 ? std::max(pub[0],pub[1])/zp : 1.;
    double closest=99;
    for (int n=0;n<kNodes;++n) {
      const int owner=s.seat_at[n];
      if (owner<0) continue;
      const auto& q=pos.at(n);
      const double movable=1.-q[Flag]-q[Mine];
      for (int j=0;j<2;++j) {
        if (prob[j]<=0) continue;
        const int dp=dist.piece[n][hq[j]],de=dist.engineer[n][hq[j]];
        if (team_of(owner)!=side) {
          if (movable>.5) closest=std::min(closest,prob[j]*dp+(1-prob[j])*99.);
          const int k[4]={1,2,3,5};
          for (int t=0;t<4;++t) threat[t]+=prob[j]*movable*(dp<=k[t]);
          engineers+=prob[j]*q[Engineer]*(de<=3);
        } else {
          defenders+=prob[j]*movable*(dp<=2 && n!=hq[j]);
          mines+=prob[j]*q[Mine]*(dp==1);
        }
      }
    }
    worst_min=std::min(worst_min,closest);
  }
  for (int n=0;n<kNodes;++n) {
    const int owner=s.seat_at[n];
    if (owner<0 || team_of(owner)!=side) continue;
    const auto& q=pos.at(n);
    material+=std::inner_product(q.begin()+Engineer,q.end(),values.begin()+Engineer,0.);
    strong+=q[Division]+q[Corps]+q[Marshal];
    army+=1.-q[Flag]-q[Mine]-q[Bomb];
    bombs+=q[Bomb]; eng+=q[Engineer]; marshal+=q[Marshal];
  }
  const float out[kSide]={float(worst_min),float(threat[0]),float(threat[1]),float(threat[2]),float(threat[3]),
    float(engineers),float(defenders),float(mines),float(pinned),float(revealed),float(material),
    float(strong),float(army),float(bombs+eng),float(alive),float(marshal)};
  std::copy(out,out+kSide,f);
}

inline void global_features(const Position& pos,int team,int viewer,double hand,float* g) {
  const auto& s=pos.board;
  g[0]=float(s.ply);
  g[1]=float(team_of(s.to_move)==team);
  g[2]=float(team_of(viewer)==team);
  g[3]=float(std::clamp(hand,-250.,250.));
  g[4]=float(s.to_move==(viewer^2));
}

// `team` is the perspective; `viewer` owns the beliefs. Hand is HV1's leaf evaluation.
inline std::array<float,kFeatures> features(const Position& pos,int team,int viewer,double hand,const Values& values) {
  std::array<float,kFeatures> f{};
  side_features(pos,team,values,f.data());
  side_features(pos,team^1,values,f.data()+kSide);
  global_features(pos,team,viewer,hand,f.data()+2*kSide);
  return f;
}

// Both perspectives at once, each side computed once: identical to two features() calls.
inline void both_features(const Position& pos,int team,int viewer,double hand,const Values& values,
                          std::array<float,kFeatures>& us,std::array<float,kFeatures>& them) {
  side_features(pos,team,values,us.data());
  side_features(pos,team^1,values,us.data()+kSide);
  std::copy(us.begin(),us.begin()+kSide,them.begin()+kSide);
  std::copy(us.begin()+kSide,us.begin()+2*kSide,them.begin());
  global_features(pos,team,viewer,hand,us.data()+2*kSide);
  global_features(pos,team^1,viewer,-hand,them.data()+2*kSide);
}
} // namespace hv2
