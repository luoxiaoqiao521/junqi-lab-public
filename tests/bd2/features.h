#pragma once
#include "../bd1/predict.h"

// This header consumes a single observation and its public prefix only.
namespace bd2 {
using namespace bd1;
struct Track {
  int moves=0, first=-1, last=-1, turns=0, camps=0, attacks=0, defences=0;
  int approach=0, retreat=0, strongest=0;
};
struct Guard {
  int arrivals=0, departures=0, blocks=0, threats=0, moved=0;
};

inline int distance(int a,int b) {
  const auto& board=Board::get();
  const auto& p=board.node(a);
  const auto& q=board.node(b);
  return std::abs(p.gr-q.gr)+std::abs(p.gc-q.gc);
}

struct Trace {
  std::array<Track,kNodes> pieces{};
  std::array<Guard,kNodes> guards{};

  void advance(const Observation& v,const OpeningMarks& marks,Move m,Outcome outcome) {
    auto p=pieces[m.from];
    const int actor=v.seat_at(m.from);
    if (!p.moves++) p.first=v.ply;
    p.last=v.ply;
    p.turns+=public_route_ranks(v,m)==(1u<<Engineer);
    p.camps+=Board::get().node(m.to).kind==NodeKind::Camp;
    for (int n=0;n<kNodes;++n) {
      const int owner=v.seat_at(n);
      if (owner<0 || v.team(owner)==v.team(actor)) continue;
      const unsigned mask=compatible_rank_mask(v,marks,n);
      if (!mask || (mask&((1u<<Engineer)-1))) continue;
      int lower=Engineer;
      while (!(mask&(1u<<lower))) ++lower;
      if (lower==Engineer && (mask&(mask-1))) continue;
      const int a=distance(n,m.from),b=distance(n,m.to);
      if (b<a && b<=2) { ++p.approach; p.strongest=std::max(p.strongest,lower); }
      if (a<b && a<=2) ++p.retreat;
    }
    for (int seat=0;seat<kSeats;++seat) for (int side:{0,1}) {
      const int n=hq(seat,side);
      auto& g=guards[n];
      const bool own=v.team(actor)==v.team(seat);
      g.moved|=m.from==n && actor==seat;
      g.arrivals+=own && distance(n,m.to)<=2;
      g.departures+=own && distance(n,m.from)<=2;
      g.blocks+=own && distance(n,m.to)==1 && outcome==Outcome::Move;
      g.threats+=!own && distance(n,m.to)<=2;
    }
    p.attacks+=outcome==Outcome::AttackerWins;
    if (outcome==Outcome::Move || outcome==Outcome::AttackerWins) pieces[m.to]=p;
    else if (outcome==Outcome::DefenderWins) ++pieces[m.to].defences;
    else pieces[m.to]={};
    pieces[m.from]={};
  }
};

struct Features {
  std::vector<float> values;
  void add(std::initializer_list<int> items) {
    for (int x:items) values.push_back(static_cast<float>(x));
  }
  template<size_t N> void append(const std::array<double,N>& items) {
    for (double x:items) values.push_back(static_cast<float>(x));
  }
  void piece(const Observation& v,const OpeningMarks& marks,const Trace& trace,int n) {
    const auto& board=Board::get();
    const auto& start=board.node(marks.origin[n]);
    const auto& now=board.node(n);
    const auto& p=trace.pieces[n];
    add({start.r,start.c,now.r,now.c,now.rail,int(now.kind),v.rank_at(n),p.moves,p.first,
         p.last<0 ? v.ply : v.ply-p.last,p.moves?0:v.ply,p.turns,p.camps,p.attacks,p.defences,
         p.approach,p.retreat,p.strongest});
  }
  void flank(const Observation& v,const Trace& trace,int seat,int side,Move m) {
    const int n=hq(seat,side);
    const auto& g=trace.guards[n];
    int allies=0,foes=0,blocked=0;
    for (int i:Board::get().road(n)) if (v.seat_at(i)>=0) {
      const bool own=v.team(v.seat_at(i))==v.team(seat);
      allies+=own;
      foes+=!own;
      blocked+=own && !trace.pieces[i].moves;
    }
    add({allies,foes,blocked,g.arrivals,g.departures,g.blocks,g.threats,g.moved,
         v.seat_at(n)==seat,distance(n,m.from),distance(n,m.to)});
  }
};

enum Head { Attack, Piece, Headquarters, Heads };
constexpr int metadata=5;
struct Rows {
  std::vector<float> data;
  int width=0;
  int count() const { return width ? static_cast<int>(data.size())/width : 0; }
  float* row(int index) { return data.data()+size_t(index)*width; }

  template<size_t N> void put(int ply,int rel,int tag,int node,const std::array<double,N>& base,
                              const Features& x) {
    const int columns=metadata+int(N+x.values.size());
    expect_value(!width || width==columns,"row width");
    width=columns;
    data.insert(data.end(),{-1.f,float(ply),float(rel),float(tag),float(node)});
    for (double p:base) data.push_back(float(p));
    data.insert(data.end(),x.values.begin(),x.values.end());
  }
};

struct Stock {
  int offset=0,count=0,left=-1,right=-1,flag=-1;
  seat_posterior_detail::Ranges ranges{};
  std::array<unsigned,kPiecesPerSeat> rest{};
};

struct Inputs {
  std::array<Rows,Heads> heads;
  std::vector<Stock> stocks;

  void seat_rows(const Observation& v,const OpeningMarks& marks,const Trace& trace,Move m,
                 int seat,const OpeningPrior& prior,const Forecast& base,const Features& common) {
    const int rel=(seat-v.viewer+kSeats)%kSeats;
    Stock group;
    auto& ranks=heads[Piece];
    group.offset=ranks.count();
    const auto joint=seat_posterior(v,marks,seat,prior);
    std::array<int,RankCount> known{};
    int other=0;
    for (int n=0;n<kNodes;++n) if (v.seat_at(n)==seat && v.rank_at(n)!=Unknown) {
      ++known[v.rank_at(n)];
      group.rest[other++]=1u<<v.rank_at(n);
    }
    const auto& lost=marks.removed[seat];
    for (int i=0;i<lost.size;++i) group.rest[other++]=lost.masks[i];
    for (int r=Flag;r<RankCount;++r) {
      const auto b=joint.ranks[r].on_board;
      group.ranges[r]={b.minimum-known[r],b.maximum-known[r]};
    }
    for (size_t i=0;i<joint.unknown;++i) {
      const int n=joint.nodes[i];
      if (n==hq(seat,0)) group.left=group.count;
      if (n==hq(seat,1)) group.right=group.count;
      const int role=n==m.from ? 1 : n==m.to ? 2 : 0;
      Features x=common;
      x.add({rel,role,distance(n,m.from),distance(n,m.to)});
      x.piece(v,marks,trace,n);
      if (role) x.append(role==1 ? base.defender : base.attacker);
      else x.append(RankProbabilities{});
      ranks.put(v.ply,rel,role,n,joint.posterior[i],x);
      ++group.count;
    }
    if (base.headquarters[seat]>=0) {
      auto x=common;
      x.add({rel});
      for (int side:{0,1}) x.flank(v,trace,seat,side,m);
      const auto p=base.headquarters[seat];
      group.flag=heads[Headquarters].count();
      heads[Headquarters].put(v.ply,rel,0,seat,std::array<double,2>{1-p,p},x);
    }
    expect_value(group.count+other<=kPiecesPerSeat,"inventory overflow");
    if (group.count) stocks.push_back(group);
  }

  void emit(const Observation& v,OpeningMarks marks,const Trace& trace,Move m,bool dark,
            const OpeningPrior& prior,const Forecast& base) {
    marks.ranks[m.from]&=public_route_ranks(v,m);
    const auto rel=[&](int n){return (v.seat_at(n)-v.viewer+kSeats)%kSeats;};
    Features common;
    common.add({dark,v.ply,v.quiet_clock,rel(m.from),rel(m.to),distance(m.from,m.to),
                public_route_ranks(v,m)==(1u<<Engineer),v.revealed_flags});
    auto x=common;
    for (int n:{m.from,m.to}) x.piece(v,marks,trace,n);
    x.append(base.attacker);
    x.append(base.defender);
    heads[Attack].put(v.ply,rel(m.from),0,0,base.outcome,x);
    for (int seat=0;seat<kSeats;++seat) {
      if (seat==v.viewer || (!dark && v.team(seat)==v.team(v.viewer))) continue;
      bool live=false;
      for (int n=0;n<kNodes;++n) live|=v.seat_at(n)==seat;
      if (!live) continue;
      constrain_rank_inventory(v,marks,seat);
      seat_rows(v,marks,trace,m,seat,prior,base,common);
    }
  }
};
}
