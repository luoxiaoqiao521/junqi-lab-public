#pragma once
// Referee-side test harness adapted from c6h arena.h. No layouts or per-rank
// answers leave this harness. Each player has its own Observation history.
#include "native_model.h"
#include "../../hv2/record.h"
#include "../../hv1/frozen.h"
#include <atomic>
#include <future>
#include <iomanip>
#include <numeric>

namespace b7 {
template<class T,class F> std::vector<T> parallel(int n,F run) {
  std::atomic<int> next{0};
  std::vector<T> rows(n);
  std::vector<std::future<void>> jobs;
  for (int w=0;w<32;++w) jobs.push_back(std::async(std::launch::async,[&] {
    for (;;) {
      const int i=next.fetch_add(1);
      if (i>=n) break;
      rows[i]=run(i);
      expect_value(fallbacks==0,"observed HV3 constrain fallback");
    }
  }));
  for (auto& job:jobs) job.get();
  return rows;
}

struct Reference {
  int id,ply,viewer;
  std::vector<Prob> p;
};
inline std::vector<Reference> references(const std::string& file) {
  std::ifstream in(file,std::ios::binary);
  int count=0;
  in.read(reinterpret_cast<char*>(&count),sizeof(count));
  expect_value(in && count==192,"reference count");
  std::vector<Reference> rows;
  for (int k=0;k<count;++k) {
    std::array<int,4> key{};
    in.read(reinterpret_cast<char*>(key.data()),sizeof(key));
    const auto [id,ply,viewer,n]=key;
    expect_value(in && id>=2400 && id<2800 && viewer>=0 && viewer<4 && ply>=0 && n>0 && n<=75,"reference header");
    expect_value(rows.empty() || rows.back().id<id,"reused parity game");
    Reference r{id,ply,viewer,{}};
    r.p.resize(n);
    for (auto& a:r.p) read_weight(in,a);
    rows.push_back(std::move(r));
  }
  expect_value(in.peek()==std::char_traits<char>::eof(),"trailing reference bytes");
  return rows;
}

struct Replay {
  const Panel& panel;
  const Policy& policy;
  Record tape;
  State state;
  std::vector<View> seats;
  Replay(const Panel& p,const Policy& pol,int index) : panel(p),policy(pol) {
    const auto path=Record::path("h5",1,index);
    tape=Record::load(path);
    expect_value(tape.index==index && tape.dark==1 && tape.split==1 &&
       std::filesystem::file_size(path)==20+sizeof(Move)*tape.moves.size(),"h5 schema");
    const auto deal=panel.deal(1,index);
    init_state(state,deal.ranks,deal.first,panel.cfg.rules);
    seats.reserve(kSeats);
    for (int j=0;j<4;++j) seats.emplace_back(observe(state,j,mode(true)));
  }
  const View& seek(int t) {
    expect_value(t>=int(state.ply) && t<int(tape.moves.size()),"replay at non-decision");
    while (int(state.ply)<t) {
      const auto m=tape.moves[state.ply];
      expect_value(state.result==Result::Ongoing && is_legal(state,m),"illegal prefix move");
      const auto e=step(state,m,panel.cfg.rules);
      for (int j=0;j<kSeats;++j) seats[j].advance(observe(state,j,mode(true)),m,e.outcome,policy);
    }
    return seats[state.to_move];
  }
};

struct Parity { double maximum; int rows,phase; };
inline Parity check_root(const Panel& panel,const Candidate& a,const Reference& ref) {
  Replay game(panel,a.fp.policy,ref.id);
  const auto& v=game.seek(ref.ply);
  expect_value(v.history.view.viewer==ref.viewer,"viewer drift");
  Position p;
  a.root(v,p);
  int count=0;
  double diff=0;
  for (int i=0;i<Tokens;++i) {
    const int n=v.path.node[absolute(i,ref.viewer)];
    if (n<0 || v.history.view.rank_at(n)!=Unknown) continue;
    expect_value(count<int(ref.p.size()),"extra live row");
    const auto& expected=ref.p[count++];
    const auto& row=p.at(n);
    for (int r=0;r<RankCount;++r) {
      expect_value(std::isfinite(row[r]) && (expected[r]>0)==(row[r]>0),"reference support");
      diff=std::max(diff,std::abs(row[r]-expected[r]));
    }
  }
  expect_value(count==int(ref.p.size()),"missing live row");
  return {diff,count,3*ref.viewer+ref.ply*3/int(game.tape.moves.size())};
}

inline void parity(const Panel& panel,const Candidate& a,const std::string& file) {
  const auto ref=references(file);
  const auto tested=parallel<Parity>(int(ref.size()),[&](int i){return check_root(panel,a,ref[i]);});
  std::array<int,12> counts{};
  int rows=0;
  double worst=0;
  for (const auto& r:tested) {
    ++counts.at(r.phase); rows+=r.rows;
    worst=std::max(worst,r.maximum);
  }
  for (int n:counts) expect_value(n==16,"missing stratum");
  std::cout<<std::setprecision(12)<<"{\"parity_roots\":"<<tested.size()<<",\"rows\":"<<rows
           <<",\"max_probability_error\":"<<worst<<",\"per_view_phase\":16,\"fallbacks\":0}"<<std::endl;
}

inline int swapped(const Panel& panel,const Candidate& player,int i) {
  const int viewer=i%4,first=(viewer+1)%4;
  Rng rng(mix_seed(panel.params.at("isolation").integer(),i));
  int8_t ranks[kSeats][kPiecesPerSeat];
  for (auto& r:ranks) generate_layout(r,rng);
  State a,b;
  init_state(a,ranks,first,panel.cfg.rules);
  for (int s=0;s<4;++s) {
    const bool change=i%3==0 ? s==(viewer^2) : i%3==1 ? team_of(s)!=team_of(viewer) : s!=viewer;
    if (!change) continue;
    generate_layout(ranks[s],rng);
    expect_value(!std::equal(ranks[s],ranks[s]+K,a.rank_of+s*K),"swap not applied");
  }
  init_state(b,ranks,first,panel.cfg.rules);
  const auto vis=mode(true);
  View x(observe(a,viewer,vis)),y(observe(b,viewer,vis));
  expect_value(same_observation(x.history.view,y.history.view),"initial mismatch");
  const int hits=common_prefix(a,b,x,y,player.fp.policy,viewer,vis,rng,1+4*(i%3));
  expect_value(a.to_move==viewer && same_observation(x.history.view,y.history.view) &&
    x.path.events==y.path.events && x.own==y.own,"public prefix mismatch");
  Position one,two;
  player.root(x,one); player.root(y,two);
  expect_value(one.p==two.p && one.pub==two.pub,"truth-dependent belief");
  const auto u=player.choose(x),w=player.choose(y),z=player.choose(x);
  expect_value(identical(u,w) && identical(u,z) && is_legal(a,u.move) && is_legal(b,w.move),"isolation or repeat");
  return int(hits>0);
}

inline int visible(const Panel& panel,const Candidate& a,int i) {
  const int viewer=i%4;
  Rng rng(mix_seed(panel.params.at("isolation").integer()+1,i));
  int8_t ranks[kSeats][kPiecesPerSeat];
  for (auto& r:ranks) generate_layout(r,rng);
  State s,t;
  init_state(s,ranks,viewer,panel.cfg.rules);
  generate_layout(ranks[viewer],rng);
  init_state(t,ranks,viewer,panel.cfg.rules);
  const auto x=observe(s,viewer,mode(true)),y=observe(t,viewer,mode(true));
  expect_value(!same_observation(x,y),"visible intervention missing");
  const auto p=a.choose(View(x)),q=a.choose(View(y));
  expect_value(is_legal(s,p.move) && is_legal(t,q.move),"visible move");
  return int(!(p.move==q.move));
}

struct Side {
  double ms=0;
  long long nodes=0;
  int moves=0;
  template<class F> Move play(F choose) {
    const auto start=Clock::now();
    const auto x=choose();
    ms+=hv::ms(start);
    nodes+=x.nodes; ++moves;
    expect_value(std::isfinite(x.value) && x.nodes>0 && !fallbacks,"invalid choice or fallback");
    return x.move;
  }
  void add(const Side& x) { ms+=x.ms; nodes+=x.nodes; moves+=x.moves; }
  void emit() const { std::cout<<'['<<moves<<','<<ms<<','<<nodes<<']'; }
};

struct Activation { Side a,b; int changed=0; };
inline Activation decisions(const Panel& panel,const Candidate& a,const hv3::Hv3& b,int id) {
  Replay game(panel,a.fp.policy,id);
  Activation stats;
  for (int k=0;k<4;++k) {
    const int ply=(2*k+1)*int(game.tape.moves.size())/8;
    const auto& view=game.seek(ply);
    const auto ca=[&]{return a.choose(view);};
    const auto cb=[&]{return b.choose(view);};
    Move x,y;
    if ((id+k)%2) { x=stats.a.play(ca); y=stats.b.play(cb); }
    else { y=stats.b.play(cb); x=stats.a.play(ca); }
    expect_value(is_legal(game.state,x) && y==game.tape.moves[ply],"activation legality or frozen HV3 drift");
    stats.changed+=!(x==y);
  }
  return stats;
}

inline void activation(const Panel& panel,const Candidate& a,const hv3::Hv3& b) {
  const int hv3_hits=hv3::isolation(b,panel.params.at("isolation").integer()+7,48);
  expect_value(!fallbacks,"HV3 isolation fallback");
  const auto s=parallel<int>(48,[&](int i){return swapped(panel,a,i);});
  const auto c=parallel<int>(32,[&](int i){return visible(panel,a,i);});
  const int hits=std::accumulate(s.begin(),s.end(),0),control=std::accumulate(c.begin(),c.end(),0);
  expect_value(hits>0 && control>0,"isolation controls");
  const auto rows=parallel<Activation>(64,[&](int i){return decisions(panel,a,b,2400+i);});
  Side x,y;
  int changed=0,affected=0;
  for (const auto& r:rows) {
    x.add(r.a); y.add(r.b); changed+=r.changed; affected+=int(r.changed>0);
  }
  expect_value(x.moves==256 && y.moves==256,"activation coverage");
  double sum=0,rate=changed/256.;
  for (const auto& r:rows) sum+=std::pow(r.changed/4.-rate,2);
  std::cout<<std::setprecision(12)<<"{\"isolation\":48,\"per_class\":16,\"repeat\":48,\"contacts\":"<<hits
    <<",\"hv3_cases\":48,\"hv3_contacts\":"<<hv3_hits<<",\"visible\":32,\"visible_changed\":"<<control
    <<",\"baseline_agreements\":256,\"changed\":"<<changed<<",\"rate\":"<<rate<<",\"games_changed\":"<<affected
    <<",\"games\":64,\"se\":"<<std::sqrt(sum/63./64.)<<",\"fallbacks\":0,\"a\":";
  x.emit(); std::cout<<",\"b\":"; y.emit(); std::cout<<"}"<<std::endl;
}
} // namespace b7
