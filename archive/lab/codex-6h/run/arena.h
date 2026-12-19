#pragma once
// C6: pair games and test the exact same selection path. No hidden state in choose().
#include "record.h"
#include <atomic>
#include <future>
#include <iomanip>
#include <numeric>

namespace hv2 {
template<class T,class F> std::vector<T> parallel(int n,int workers,F run) {
  expect_value(n>0 && workers==32,"work size");
  std::atomic<int> next{0};
  std::vector<T> rows(n);
  std::vector<std::future<void>> jobs;
  for (int w=0;w<workers;++w) jobs.push_back(std::async(std::launch::async,[&] {
    for (;;) {
      const int i=next.fetch_add(1);
      if (i>=n) return;
      rows[i]=run(i);
    }
  }));
  for (auto& job:jobs) job.get();
  return rows;
}

template<class P> int swapped(const Panel& panel,const P& player,const Policy& policy,int i) {
  const int viewer=i%4, first=(viewer+1)%4;
  Rng rng(mix_seed(panel.params.at("isolation").integer(),i));
  int8_t ranks[kSeats][kPiecesPerSeat];
  for (auto& r:ranks) generate_layout(r,rng);
  State a,b;
  init_state(a,ranks,first,panel.cfg.rules);
  for (int s=0;s<kSeats;++s) {
    const bool change=i%3==0 ? s==(viewer^2) : i%3==1 ? team_of(s)!=team_of(viewer) : s!=viewer;
    if (!change) continue;
    generate_layout(ranks[s],rng);
    expect_value(!std::equal(ranks[s],ranks[s]+kPiecesPerSeat,a.rank_of+s*kPiecesPerSeat),"swap not applied");
  }
  init_state(b,ranks,first,panel.cfg.rules);
  const auto v=mode(true);
  Seat x(observe(a,viewer,v),true),y(observe(b,viewer,v),true);
  expect_value(same_observation(x.history.view,y.history.view),"changed initial observation");
  const int hits=common_prefix(a,b,x,y,policy,viewer,v,rng,1+4*(i%3));
  expect_value(a.to_move==viewer && same_observation(x.history.view,y.history.view),"changed observations");
  const auto u=player.choose(x),w=player.choose(y),z=player.choose(x);
  expect_value(identical(u,w) && identical(u,z) && is_legal(a,u.move) && is_legal(b,w.move),"isolation or repeat");
  return int(hits>0);
}

struct Side {
  double ms=0;
  long long nodes=0;
  int moves=0;
  template<class P> Move play(const P& player,const Seat& seat) {
    const auto start=Clock::now();
    const auto x=player.choose(seat);
    ms+=hv::ms(start);
    nodes+=x.nodes; ++moves;
    expect_value(std::isfinite(x.value),"nonfinite choice");
    return x.move;
  }
  void add(const Side& x) { ms+=x.ms; nodes+=x.nodes; moves+=x.moves; }
};

struct Decision { Side a,b; int changed=0; };
template<class P> int visible_control(const Panel& panel,const P& player,int i) {
  const int viewer=i%kSeats;
  Rng rng(mix_seed(panel.params.at("isolation").integer()+1,i));
  int8_t ranks[kSeats][kPiecesPerSeat];
  for (auto& r:ranks) generate_layout(r,rng);
  State a,b;
  init_state(a,ranks,viewer,panel.cfg.rules);
  generate_layout(ranks[viewer],rng);
  init_state(b,ranks,viewer,panel.cfg.rules);
  const auto x=observe(a,viewer,mode(true)),y=observe(b,viewer,mode(true));
  expect_value(!same_observation(x,y),"visible intervention missing");
  const auto p=player.choose(Seat(x,true)),q=player.choose(Seat(y,true));
  expect_value(is_legal(a,p.move) && is_legal(b,q.move),"visible control choice");
  return int(!(p.move==q.move));
}

template<class A,class B> Decision roots(const Panel& panel,const A& a,const B& b,int index) {
  const auto r=Record::load(Record::path("h5",1,index));
  expect_value(r.split==1 && r.dark==1 && r.index==index && r.moves.size()>=4,"real probe record");
  const auto d=panel.deal(1,index);
  State s;
  init_state(s,d.ranks,d.first,panel.cfg.rules);
  std::vector<Seat> seats;
  for (int j=0;j<kSeats;++j) seats.emplace_back(observe(s,j,mode(true)),true);
  Decision out;
  for (size_t t=0;t<r.moves.size() && out.a.moves<4;++t) {
    if (t==size_t(2*out.a.moves+1)*r.moves.size()/8) {
      const auto& seat=seats[s.to_move];
      Move x,y;
      if ((index+out.a.moves)%2) { x=out.a.play(a,seat); y=out.b.play(b,seat); }
      else { y=out.b.play(b,seat); x=out.a.play(a,seat); }
      expect_value(y==r.moves[t] && is_legal(s,x),"unmodified seat disagrees with frozen HV3, or illegal candidate");
      out.changed+=!(x==y);
    }
    const auto e=step(s,r.moves[t],panel.cfg.rules);
    for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(true)),e.move,e.outcome,b.fp.policy);
  }
  expect_value(out.a.moves==4 && out.b.moves==4,"missing root");
  return out;
}

template<class A,class B> void probe(const Panel& panel,const A& a,const B& b,int workers) {
  const auto swaps=parallel<int>(48,workers,[&](int i){return swapped(panel,a,b.fp.policy,i);});
  const int contacts=std::accumulate(swaps.begin(),swaps.end(),0);
  expect_value(contacts>0,"no collision prefix");
  const auto positive=parallel<int>(32,workers,[&](int i){return visible_control(panel,a,i);});
  const int visible=std::accumulate(positive.begin(),positive.end(),0);
  expect_value(visible>0,"positive control did not change any move");
  const auto rows=parallel<Decision>(64,workers,[&](int i){return roots(panel,a,b,2400+i);});
  int changed=0, affected=0; Side x,y;
  for (const auto& r:rows) { changed+=r.changed; affected+=int(r.changed>0); x.add(r.a); y.add(r.b); }
  double ss=0,rate=double(changed)/x.moves;
  for (const auto& r:rows) ss+=std::pow(r.changed/4.-rate,2);
  std::cout<<std::setprecision(10)<<"{\"isolation\":48,\"swaps_per_class\":16,\"repeat\":48,\"contacts\":"<<contacts
           <<",\"visible_control\":32,\"visible_changed\":"<<visible
           <<",\"champion_agreements\":"<<y.moves<<",\"changed\":"<<changed<<",\"decisions\":"<<x.moves
           <<",\"rate\":"<<rate<<",\"games_changed\":"<<affected<<",\"games\":64,\"se\":"<<std::sqrt(ss/63./64.)
           <<",\"ms_a\":"<<x.ms/x.moves<<",\"ms_b\":"<<y.ms/y.moves<<",\"nodes_a\":"<<x.nodes<<",\"nodes_b\":"<<y.nodes
           <<",\"budget\":"<<panel.cfg.nodes<<",\"seed\":"<<panel.params.at("isolation").integer()
           <<",\"rules\":\""<<rules_hash(panel.cfg.rules)<<"\",\"observation\":\""<<panel.cfg.obs_hash<<"\"}"<<std::endl;
}

struct Game { int result=0,units=0,first_out=-1,first_ply=-1; Side a,b; };
template<class A,class B> Game play(const Panel& panel,const A& a,const B& b,int index,int swap) {
  const auto d=panel.deal(1,index);
  State s;
  init_state(s,d.ranks,d.first,panel.cfg.rules);
  std::vector<Seat> seats;
  for (int j=0;j<kSeats;++j) seats.emplace_back(observe(s,j,mode(true)),true);
  Game g;
  while (s.result==Result::Ongoing) {
    const int v=s.to_move;
    const auto m=team_of(v)==swap ? g.a.play(a,seats[v]) : g.b.play(b,seats[v]);
    expect_value(is_legal(s,m),"illegal arena move");
    const auto e=step(s,m,panel.cfg.rules);
    for (int j=0;j<kSeats;++j) {
      seats[j].advance(observe(s,j,mode(true)),e.move,e.outcome,b.fp.policy);
      if (g.first_ply<0 && (e.eliminated_mask & (1<<j))) {
        g.first_out=int(team_of(j)==swap); g.first_ply=s.ply;
      }
    }
  }
  g.result=int(s.result);
  const bool decided=s.result==Result::Team0Wins || s.result==Result::Team1Wins;
  g.units=decided ? 2*int((s.result==Result::Team0Wins)==(swap==0)) : s.result==Result::Draw ? 1 : 0;
  return g;
}

template<class A,class B> void arena(const Panel& panel,const A& a,const B& b,int start,int pairs,int workers) {
  const auto rows=parallel<Game>(2*pairs,workers,[&](int i){return play(panel,a,b,start+i/2,i%2);});
  int i=0;
  for (const auto& g:rows) {
    std::cout<<std::setprecision(10)<<"{\"pair\":"<<start+i/2<<",\"swap\":"<<i%2<<",\"result\":"<<g.result
             <<",\"units\":"<<g.units<<",\"a\":["<<g.a.moves<<','<<g.a.ms<<','<<g.a.nodes<<"],\"b\":["<<g.b.moves
             <<','<<g.b.ms<<','<<g.b.nodes<<"],\"first_out_a\":"<<g.first_out<<",\"first_out_ply\":"<<g.first_ply<<"}\n";
    ++i;
  }
}
} // namespace hv2
