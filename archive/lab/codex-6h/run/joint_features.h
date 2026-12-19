#pragma once
// Only a Seat (observation history and public trace) reaches the player.
// Each item carries the deployed HV3 probabilities in its first 12 columns.
// The referee owns node-to-label lookup in a separate translation unit.
#include "player.h"

namespace hv2 {
constexpr int JCols=320, JSeats=3, JSlots=JSeats*kPiecesPerSeat;
using JFeatures=std::array<float,JCols>;
struct JItem { int slot,node; JFeatures x; };
using JItems=std::vector<JItem>;

inline double high_mass(const Row& r) { return r[Division]+r[Corps]+r[Marshal]; }

inline JFeatures joint_features(const Seat& seat,const Position& root,const Position& hand,
                                const Position& prior,int n,int rel,const std::vector<int>& peers) {
  const auto& h=seat.history;
  const auto& v=h.view;
  const auto& a=seat.trace.at[n];
  const auto& p=root.at(n);
  const int owner=v.seat_at(n);
  const auto& b=Board::get();
  expect_value(h.shared.origin[n]>=0 && h.shared.origin[n]<kNodes,"missing public origin");
  const auto& from=b.node(h.shared.origin[n]);
  const auto& here=b.node(n);
  JFeatures x{};
  int j=0;
  auto put=[&](double y){
    expect_value(j<JCols && std::isfinite(y),"nonfinite or oversized joint feature");
    x[j++]=float(y);
  };
  for (const Row* q:{&p,&hand.at(n),&prior.at(n),&root.shared(n)})
    for (double y:*q) put(y);
  for (int r=0;r<RankCount;++r) put(p[r]>0);
  for (int r=0;r<RankCount;++r) put(std::log(std::max(p[r],1e-7)/std::max(hand.at(n)[r],1e-7)));
  // Signed log scaling keeps both rare large evidence and frequent small updates.
  for (const Row* z:{&a.chosen,&a.regret,&a.gap,&a.missed,&a.high,&a.low,&a.support,&a.defend,
                     &a.selection,&a.omission,&a.last_choice,&a.worst_pass,&a.peak,&a.min_regret,
                     &a.win_law,&a.loss_law,&a.favored})
    for (int r=Bomb;r<RankCount;++r) put(std::copysign(std::log1p(std::abs((*z)[r])),(*z)[r]));
  put(v.ply); put(rel==1); put(rel==2); put(rel==3); put(h.shared.moved[n]);
  put(a.moves); put(a.hits); put(a.defences); put(a.quiet); put(a.first); put(a.last<0 ? -1 : v.ply-a.last);
  put(a.waiting); put(a.attack_value); put(a.bomb); put(a.mine); put(a.delta); put(a.threat);
  put(a.mobility/std::max(a.moves,1)); put(a.surprise); put(a.attack_strength);
  for (int k=0;k<6;++k) put(from.r==k);
  for (int k=0;k<5;++k) put(from.c==k);
  put(std::abs(from.c-2)); put(here.seat==owner); put(here.r); put(here.c); put(here.rail);
  put(here.kind==NodeKind::HQ); put(here.kind==NodeKind::Camp); put(here.kind==NodeKind::Center);
  put((v.revealed_flags>>owner)&1); put(double(peers.size()));
  // Relative standing within the seat: stronger alternatives, competition for
  // scarce ranks, and the concentration of the remaining uncertainty.
  int more=0,active=0; Row best{},mass{};
  for (int m:peers) if (m!=n) {
    const auto& q=root.at(m);
    more+=high_mass(q)>high_mass(p);
    active+=h.shared.moved[m];
    for (int r=0;r<RankCount;++r) { best[r]=std::max(best[r],q[r]); mass[r]+=q[r]; }
  }
  put(more); put(active);
  for (int r:{int(Flag),int(Mine),int(Bomb),int(Engineer),int(Division),int(Corps),int(Marshal)}) {
    put(best[r]); put(mass[r]);
  }
  const auto& dist=v5::detail::move_dist().piece;
  int nearest=99,front=99,friendly=0;
  Row short_range{},nearby{};
  for (int m=0;m<kNodes;++m) {
    const int who=v.seat_at(m);
    if (who<0 || m==n) continue;
    const int steps=dist[n][m];
    if (team_of(who)==team_of(owner)) { friendly+=steps<=2; continue; }
    nearest=std::min(nearest,steps);
    if (h.shared.moved[m]) front=std::min(front,steps);
    if (steps>2) continue;
    auto& z=steps==1 ? short_range : nearby;
    for (int r=0;r<RankCount;++r) z[r]+=root.at(m)[r];
  }
  put(std::min(nearest,9)); put(std::min(front,9)); put(friendly);
  for (const Row* z:{&short_range,&nearby}) {
    put(std::accumulate(z->begin(),z->end(),0.));
    put(high_mass(*z)); put((*z)[Marshal]); put((*z)[Bomb]); put((*z)[Mine]); put((*z)[Engineer]);
  }
  expect_value(j==314,"joint feature width");
  return x;
}

inline JItems joint_root(const FrozenParts& fp,const Belief3& champion,const Seat& seat,Position& root) {
  const auto& h=seat.history;
  const auto& v=h.view;
  expect_value(seat.dark && v.turn==v.viewer,"joint personal view");
  const auto prior=do2::predict(h,fp.prior);
  const auto hand=fp.root(h,seat.trace);
  root=hand;
  champion.apply(root,h,seat.trace,prior,true);
  JItems items;
  items.reserve(JSlots);
  for (int rel=1;rel<=3;++rel) {
    const int s=(v.viewer+rel)%kSeats;
    std::vector<int> peers;
    for (int n=0;n<kNodes;++n)
      if (v.seat_at(n)==s && v.rank_at(n)==Unknown) peers.push_back(n);
    expect_value(peers.size()<=kPiecesPerSeat,"too many hidden items");
    int slot=(rel-1)*kPiecesPerSeat;
    for (int n:peers)
      items.push_back({slot++,n,joint_features(seat,root,hand,prior,n,rel,peers)});
  }
  return items;
}
} // namespace hv2
