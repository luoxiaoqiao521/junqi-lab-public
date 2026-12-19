#pragma once
// Public trajectory and a single viewer's descriptors. No record, result, deal or State.
#include "../../hv3/player.h"
namespace hv2 { using hv3::Belief3; }
#include "../../../archive/lab/codex-6h/run/joint_features.h"
#include <array>
#include <cstdint>

namespace b7 {
using namespace hv2;
static_assert(sizeof(Move)==2 && kPieces==100 && RankCount==12);
constexpr int Empty=-1, K=25;
using Event=std::array<int16_t,9>;
using Token=std::array<int16_t,8>;
using Own=std::array<int8_t,K>;
inline int absolute(int rel_slot,int viewer) { return (rel_slot+(viewer+1)*K)%100; }
inline int relative(int id,int viewer) { return id<0 ? Empty : (id+(3-viewer)*K)%100; }
inline Own own_start(const Observation& v) {
  Own own{};
  expect_value(v.ply==0,"opening observation required");
  for (int k=0;k<K;++k) {
    const int r=v.rank_at(layout_slot_node(v.viewer,k));
    expect_value(r>=0 && r<RankCount,"unknown own layout");
    own[k]=int8_t(r);
  }
  return own;
}

struct Trace {
  std::array<int,kNodes> at{};
  std::array<int,kPieces> lost{},moved{},origin{},node{};
  int losses[4]{};
  std::vector<Event> events;
  Trace() {
    at.fill(Empty); lost.fill(Empty);
    for (int i=0;i<100;++i) {
      origin[i]=node[i]=layout_slot_node(i/K,i%K);
      at[node[i]]=i;
    }
  }
  void advance(const Observation& after,Move m,Outcome outcome) {
    const int a=at[m.from],d=at[m.to];
    expect_value(a>=0 && (d<0)==(outcome==Outcome::Move),"public contact");
    const bool ad=outcome==Outcome::DefenderWins || outcome==Outcome::BothRemoved;
    const bool dd=d>=0 && outcome!=Outcome::DefenderWins;
    ++moved[a];
    if (ad) { lost[a]=losses[a/K]++; node[a]=Empty; }
    if (dd) { lost[d]=losses[d/K]++; node[d]=Empty; }
    at[m.from]=Empty;
    if (dd) at[m.to]=Empty;
    if (!ad) { at[m.to]=a; node[a]=m.to; }
    int retired=0;
    for (int n=0;n<kNodes;++n) {
      const int id=at[n];
      if (id>=0 && after.seat_at(n)<0) {
        retired|=1<<(id/K); node[id]=Empty; at[n]=Empty;
      }
      expect_value((at[n]<0 ? Empty : at[n]/K)==after.seat_at(n),"public token drift");
    }
    events.push_back({int16_t(a),int16_t(d),int16_t(m.from),int16_t(m.to),int16_t(outcome),
                      int16_t(after.revealed_flags),int16_t(retired),int16_t(after.quiet_clock),int16_t(after.turn)});
  }
};
struct Root {
  std::array<Token,100> info{};
  std::array<JFeatures,75> live{};
};
static_assert(sizeof(Root)==100*16+75*320*4);

inline Root features(const Seat& seat,const Own& own,const Trace& t,const Position& root,const JItems& items) {
  const auto& h=seat.history;
  const auto& v=h.view;
  Root out{};
  expect_value(size_t(v.ply)==t.events.size(),"wrong event prefix");
  bool active[4]{};
  for (int n=0;n<kNodes;++n) if (v.seat_at(n)>=0) active[v.seat_at(n)]=true;
  for (int i=0;i<100;++i) {
    const int id=absolute(i,v.viewer),s=id/K,n=t.node[id];
    const int known=s==v.viewer ? int(own[id%K]) : n>=0 ? v.rank_at(n) : int(Unknown);
    unsigned bits=0;
    if (known>=0) bits=1u<<known;
    else if (n>=0) bits=do1::mask(root.at(n));
    else if (t.lost[id]>=0) {
      const auto& m=h.personal.removed[s];
      expect_value(t.lost[id]<m.size,"casualty order");
      bits=m.masks[t.lost[id]];
      if (active[s]) bits&=~(1u<<Flag);
    }
    // A retired seat has no player-side predictions. Never fill it from the referee.
    if (active[s]) expect_value(bits!=0,"empty active support");
    out.info[i]={int16_t(n),int16_t(t.origin[id]),int16_t(bits),int16_t(t.moved[id]),
                 int16_t(known),int16_t(active[s]),int16_t(t.lost[id]),int16_t(v.quiet_clock)};
  }
  for (const auto& item:items) {
    const int i=relative(t.at[item.node],v.viewer);
    expect_value(i>=0 && i<75 && out.info[i][4]<0 && t.origin[t.at[item.node]]==h.shared.origin[item.node],
                 "opening token mismatch");
    out.live[i]=item.x;
  }
  return out;
}
inline Root observe_root(const Seat& seat,const Own& own,const Trace& t,const FrozenParts& fp,const Belief3& champ) {
  Position p;
  const auto items=joint_root(fp,champ,seat,p);
  return features(seat,own,t,p,items);
}
} // namespace b7
