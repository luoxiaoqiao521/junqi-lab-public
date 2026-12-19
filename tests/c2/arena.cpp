// C2 referee harness (double-open), adapted from tests/b7/fie/arena*.{h,cpp}
// and the HV6 arena. Emits aggregates only: no layouts, ranks or move lists.
// Usage:
//   arena clone <split> <begin> <pairs>                  HV6 clone vs HV1 (m1a.exe parity)
//   arena selfplay <begin> <end>                         HV6 self-play, split 1, data/derived/hv2/c2d
//   arena parity <net.bin> <ref.bin>                     native vs Python posterior on dev roots
//   arena activation <net.bin>                           isolation, repeat, visible control, move change
//   arena play <net.bin> <split> <start> <pairs> <hv6|hv1>
#include "c2.h"
#include <atomic>
#include <future>
#include <iomanip>
#include <numeric>

namespace c2 {
const auto Vis=mode(false);

template<class T,class F> std::vector<T> parallel(int n,F run) {
  std::atomic<int> next{0};
  std::vector<T> rows(n);
  std::vector<std::future<void>> jobs;
  for (int w=0;w<32;++w) jobs.push_back(std::async(std::launch::async,[&] {
    for (;;) {
      const int i=next.fetch_add(1);
      if (i>=n) break;
      rows[i]=run(i);
    }
  }));
  for (auto& job:jobs) job.get();
  return rows;
}

struct Side {
  double ms=0;
  long long nodes=0;
  int moves=0,fallbacks=0;
  template<class F> Move play(F choose) {
    const int before=fallbacks_now();
    const auto start=Clock::now();
    const auto x=choose();
    ms+=hv::ms(start);
    nodes+=x.nodes; ++moves;
    fallbacks+=fallbacks_now()-before;
    expect_value(std::isfinite(x.value) && x.nodes>0,"invalid choice");
    return x.move;
  }
  static int fallbacks_now() { return ::b7::fallbacks; }
  void add(const Side& x) { ms+=x.ms; nodes+=x.nodes; moves+=x.moves; fallbacks+=x.fallbacks; }
  void emit() const { std::cout<<'['<<moves<<','<<ms<<','<<nodes<<','<<fallbacks<<']'; }
};

struct Parts {
  const Panel panel;
  const FrozenParts fp{panel,false};
  const Belief3 b3{B30,0.};
  const hv2::Value term{"v1-0-gbdt",.01*TermCenti};
  const Hv6 hv6{fp,b3,term};
  Parts() { check_term(term); }
};

// ---- HV6 clone vs HV1, same fields as data/derived/hv2/m1a.exe play ----
struct Clone { int pair=0,swap=0,result=0,plies=0,units=0,first_loss=-1; Side side[2]; };
Clone clone_game(const Parts& P,const hv::Bundle& hv1,int split,int index,int swap) {
  Clone g; g.pair=index; g.swap=swap;
  const auto d=P.panel.deal(split,index);
  State s;
  init_state(s,d.ranks,d.first,P.panel.cfg.rules);
  std::vector<Seat> mine;
  std::vector<hv::Player> theirs;
  mine.reserve(kSeats); theirs.reserve(kSeats);
  for (int j=0;j<kSeats;++j) { const auto v=observe(s,j,Vis); mine.emplace_back(v,false); theirs.emplace_back(hv1,v); }
  const auto ours=[&](int seat){return team_of(seat)==swap;};
  while (s.result==Result::Ongoing) {
    const int a=s.to_move,k=ours(a) ? 0 : 1;
    const auto m=g.side[k].play([&]{return k==0 ? P.hv6.choose(mine[a]) : theirs[a].choose();});
    expect_value(is_legal(s,m),"illegal match move");
    const auto e=step(s,m,P.panel.cfg.rules);
    for (int j=0;j<kSeats;++j) {
      const auto v=observe(s,j,Vis);
      if (ours(j)) mine[j].advance(v,e.move,e.outcome,P.fp.policy); else theirs[j].advance(v,e.move,e.outcome);
      if (e.exit_reason[j]==ExitReason::FlagRemoved && g.first_loss<0) g.first_loss=ours(j) ? 0 : 1;
    }
  }
  g.plies=s.ply; g.result=int(s.result);
  const bool decided=s.result==Result::Team0Wins || s.result==Result::Team1Wins;
  g.units=!decided ? 1 : 2*int((s.result==Result::Team0Wins)==(swap==0));
  return g;
}

// ---- HV6 self-play (dev records) ----
struct SelfGame { Record r; Side side; };
SelfGame selfplay_game(const Parts& P,int index) {
  SelfGame g;
  g.r.dark=0; g.r.split=1; g.r.index=index;
  const auto d=P.panel.deal(1,index);
  State s;
  init_state(s,d.ranks,d.first,P.panel.cfg.rules);
  std::vector<Seat> seats;
  seats.reserve(kSeats);
  for (int j=0;j<kSeats;++j) seats.emplace_back(observe(s,j,Vis),false);
  while (s.result==Result::Ongoing) {
    const auto m=g.side.play([&]{return P.hv6.choose(seats[s.to_move]);});
    expect_value(is_legal(s,m),"illegal self-play move");
    const auto e=step(s,m,P.panel.cfg.rules);
    for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,Vis),e.move,e.outcome,P.fp.policy);
    g.r.moves.push_back(m);
  }
  g.r.result=int(s.result);
  return g;
}

// ---- Replay of a dev record (HV6 self-play) for parity and activation ----
struct Replay {
  const Parts& P;
  Record tape;
  State state;
  std::vector<View> views;
  std::vector<Seat> seats;
  Replay(const Parts& p,int index) : P(p) {
    expect_value(index>=13500 && index<13900,"dev record range");
    const auto path=Record::path("c2d",0,index);
    tape=Record::load(path);
    expect_value(tape.index==index && tape.dark==0 && tape.split==1 &&
                 std::filesystem::file_size(path)==20+sizeof(Move)*tape.moves.size(),"dev record schema");
    const auto deal=P.panel.deal(1,index);
    init_state(state,deal.ranks,deal.first,P.panel.cfg.rules);
    views.reserve(kSeats); seats.reserve(kSeats);
    for (int j=0;j<kSeats;++j) { const auto o=observe(state,j,Vis); views.emplace_back(o,false); seats.emplace_back(o,false); }
  }
  void seek(int t) {
    expect_value(t>=int(state.ply) && t<int(tape.moves.size()),"replay at non-decision");
    while (int(state.ply)<t) {
      const auto m=tape.moves[state.ply];
      expect_value(state.result==Result::Ongoing && is_legal(state,m),"illegal prefix move");
      const auto e=step(state,m,P.panel.cfg.rules);
      for (int j=0;j<kSeats;++j) {
        const auto o=observe(state,j,Vis);
        views[j].advance(o,m,e.outcome,P.fp.policy); seats[j].advance(o,m,e.outcome,P.fp.policy);
      }
    }
  }
};

struct Reference { int id,ply,viewer; std::vector<Prob> p; };
std::vector<Reference> references(const std::string& file) {
  std::ifstream in(file,std::ios::binary);
  int count=0;
  in.read(reinterpret_cast<char*>(&count),sizeof(count));
  expect_value(in && count==192,"reference count");
  std::vector<Reference> rows;
  for (int k=0;k<count;++k) {
    std::array<int,4> key{};
    in.read(reinterpret_cast<char*>(key.data()),sizeof(key));
    const auto [id,ply,viewer,n]=key;
    expect_value(in && id>=13500 && id<13900 && viewer>=0 && viewer<4 && ply>=0 && n>0 && n<=50,"reference header");
    expect_value(rows.empty() || rows.back().id<id,"reused parity game");
    Reference r{id,ply,viewer,{}};
    r.p.resize(n);
    for (auto& a:r.p) read_weight(in,a);
    rows.push_back(std::move(r));
  }
  expect_value(in.peek()==std::char_traits<char>::eof(),"trailing reference bytes");
  return rows;
}

struct ParityRow { double maximum=0; int rows=0,phase=0,fallbacks=0; };
ParityRow check_root(const Parts& P,const Player& a,const Reference& ref) {
  Replay game(P,ref.id);
  game.seek(ref.ply);
  const auto& v=game.views[game.state.to_move];
  expect_value(v.history.view.viewer==ref.viewer,"viewer drift");
  const int before=::b7::fallbacks;
  Position pos;
  a.root(v,pos);
  ParityRow out;
  out.fallbacks=::b7::fallbacks-before;
  for (int i=0;i<Tokens;++i) {
    const int n=v.path.node[absolute(i,ref.viewer)];
    if (n<0 || v.history.view.rank_at(n)!=Unknown) continue;
    expect_value(i/K!=1,"partner piece hidden in double-open");
    expect_value(out.rows<int(ref.p.size()),"extra live row");
    const auto& expected=ref.p[out.rows++];
    const auto& row=pos.at(n);
    for (int r=0;r<RankCount;++r) {
      expect_value(std::isfinite(row[r]) && (expected[r]>0)==(row[r]>0),"reference support");
      out.maximum=std::max(out.maximum,std::abs(row[r]-expected[r]));
    }
  }
  expect_value(out.rows==int(ref.p.size()),"missing live row");
  out.phase=3*ref.viewer+ref.ply*3/int(game.tape.moves.size());
  return out;
}

void parity(const Parts& P,const Player& a,const std::string& file) {
  const auto ref=references(file);
  const auto tested=parallel<ParityRow>(int(ref.size()),[&](int i){return check_root(P,a,ref[i]);});
  std::array<int,12> counts{};
  int rows=0,fb=0;
  double worst=0;
  for (const auto& r:tested) { ++counts.at(r.phase); rows+=r.rows; fb+=r.fallbacks; worst=std::max(worst,r.maximum); }
  for (int n:counts) expect_value(n==16,"missing stratum");
  std::cout<<std::setprecision(12)<<"{\"parity_roots\":"<<tested.size()<<",\"rows\":"<<rows
           <<",\"max_probability_error\":"<<worst<<",\"per_view_phase\":16,\"b3_fallbacks\":"<<fb<<"}"<<std::endl;
}

// Swap hidden enemy layouts behind an identical double-open observation prefix.
// Classes: right enemy only, left enemy only, both enemies. The partner is visible.
template<class Make,class Check> int swapped(const Parts& P,int i,Make make,Check check) {
  const int viewer=i%4,first=(viewer+1)%4;
  Rng rng(mix_seed(P.panel.params.at("isolation").integer(),i));
  int8_t ranks[kSeats][kPiecesPerSeat];
  for (auto& r:ranks) generate_layout(r,rng);
  State a,b;
  init_state(a,ranks,first,P.panel.cfg.rules);
  for (int s=0;s<4;++s) {
    const bool change=i%3==0 ? s==(viewer+1)%4 : i%3==1 ? s==(viewer+3)%4 : team_of(s)!=team_of(viewer);
    if (!change) continue;
    generate_layout(ranks[s],rng);
    expect_value(!std::equal(ranks[s],ranks[s]+K,a.rank_of+s*K),"swap not applied");
  }
  init_state(b,ranks,first,P.panel.cfg.rules);
  auto x=make(observe(a,viewer,Vis)),y=make(observe(b,viewer,Vis));
  expect_value(same_observation(x.history.view,y.history.view),"initial mismatch");
  const int hits=common_prefix(a,b,x,y,P.fp.policy,viewer,Vis,rng,1+4*(i%3));
  expect_value(a.to_move==viewer && same_observation(x.history.view,y.history.view),"public prefix mismatch");
  check(x,y,a,b);
  return int(hits>0);
}

template<class Choose> int visible(const Parts& P,int i,Choose choose) {
  const int viewer=i%4;
  Rng rng(mix_seed(P.panel.params.at("isolation").integer()+1,i));
  int8_t ranks[kSeats][kPiecesPerSeat];
  for (auto& r:ranks) generate_layout(r,rng);
  State s,t;
  init_state(s,ranks,viewer,P.panel.cfg.rules);
  generate_layout(ranks[viewer],rng);
  init_state(t,ranks,viewer,P.panel.cfg.rules);
  const auto x=observe(s,viewer,Vis),y=observe(t,viewer,Vis);
  expect_value(!same_observation(x,y),"visible intervention missing");
  const auto p=choose(x),q=choose(y);
  expect_value(is_legal(s,p.move) && is_legal(t,q.move),"visible move");
  return int(!(p.move==q.move));
}

struct Activation { Side a,b; int changed=0; };
Activation decisions(const Parts& P,const Player& a,int id) {
  Replay game(P,id);
  Activation st;
  for (int k=0;k<4;++k) {
    const int ply=(2*k+1)*int(game.tape.moves.size())/8;
    game.seek(ply);
    const int v=game.state.to_move;
    const auto ca=[&]{return a.choose(game.views[v]);};
    const auto cb=[&]{return P.hv6.choose(game.seats[v]);};
    Move x,y;
    if ((id+k)%2) { x=st.a.play(ca); y=st.b.play(cb); } else { y=st.b.play(cb); x=st.a.play(ca); }
    expect_value(is_legal(game.state,x) && y==game.tape.moves[ply],"illegal candidate or HV6 drift from its self-play record");
    st.changed+=!(x==y);
  }
  return st;
}

void activation(const Parts& P,const Player& a) {
  const auto view=[](const Observation& o){return View(o,false);};
  const auto seat=[](const Observation& o){return Seat(o,false);};
  const auto cand=parallel<int>(48,[&](int i){return swapped(P,i,view,[&](View& x,View& y,State& s,State& t){
    expect_value(x.path.events==y.path.events && x.own==y.own,"public tape mismatch");
    Position one,two;
    a.root(x,one); a.root(y,two);
    expect_value(one.p==two.p && one.pub==two.pub,"truth-dependent belief");
    const auto u=a.choose(x),w=a.choose(y),z=a.choose(x);
    expect_value(identical(u,w) && identical(u,z) && is_legal(s,u.move) && is_legal(t,w.move),"candidate isolation or repeat");
  });});
  const auto champ=parallel<int>(48,[&](int i){return swapped(P,i,seat,[&](Seat& x,Seat& y,State& s,State& t){
    const auto u=P.hv6.choose(x),w=P.hv6.choose(y);
    expect_value(identical(u,w) && is_legal(s,u.move) && is_legal(t,w.move),"HV6 isolation");
  });});
  const auto ctl=parallel<int>(32,[&](int i){return visible(P,i,[&](const Observation& o){return a.choose(View(o,false));});});
  const int hits=std::accumulate(cand.begin(),cand.end(),0),hv6_hits=std::accumulate(champ.begin(),champ.end(),0);
  const int control=std::accumulate(ctl.begin(),ctl.end(),0);
  expect_value(hits>0 && hv6_hits>0 && control>0,"isolation controls");
  const auto rows=parallel<Activation>(64,[&](int i){return decisions(P,a,13500+i);});
  Side x,y;
  int changed=0,affected=0;
  for (const auto& r:rows) { x.add(r.a); y.add(r.b); changed+=r.changed; affected+=int(r.changed>0); }
  expect_value(x.moves==256 && y.moves==256,"activation coverage");
  double sum=0,rate=changed/256.;
  for (const auto& r:rows) sum+=std::pow(r.changed/4.-rate,2);
  std::cout<<std::setprecision(12)<<"{\"isolation\":48,\"per_class\":16,\"repeat\":48,\"contacts\":"<<hits
    <<",\"hv6_cases\":48,\"hv6_contacts\":"<<hv6_hits<<",\"visible\":32,\"visible_changed\":"<<control
    <<",\"hv6_record_agreements\":256,\"changed\":"<<changed<<",\"rate\":"<<rate<<",\"games_changed\":"<<affected
    <<",\"games\":64,\"se\":"<<std::sqrt(sum/63./64.)<<",\"a\":";
  x.emit(); std::cout<<",\"b\":"; y.emit(); std::cout<<"}"<<std::endl;
}

// ---- Matches: candidate (a) vs HV6 clone or frozen HV1 (b) ----
struct Played { int result=0,units=0,plies=0,first_out=-1,first_ply=-1; Side a,b; };
Played match(const Parts& P,const Player& a,const hv::Bundle* hv1,int split,int index,int swap) {
  const auto d=P.panel.deal(split,index);
  State s;
  init_state(s,d.ranks,d.first,P.panel.cfg.rules);
  std::vector<View> views;
  std::vector<Seat> seats;
  std::vector<hv::Player> original;
  views.reserve(4); seats.reserve(4); original.reserve(4);
  const auto ours=[&](int actor){return team_of(actor)==swap;};
  for (int v=0;v<kSeats;++v) {
    const auto o=observe(s,v,Vis);
    views.emplace_back(o,false); seats.emplace_back(o,false);
    if (hv1) original.emplace_back(*hv1,o);
  }
  Played g;
  while (s.result==Result::Ongoing) {
    const int v=s.to_move;
    const auto m=ours(v) ? g.a.play([&]{return a.choose(views[v]);}) :
      g.b.play([&]{return hv1 ? original[v].choose() : P.hv6.choose(seats[v]);});
    expect_value(is_legal(s,m),"illegal match move");
    const auto e=step(s,m,P.panel.cfg.rules);
    for (int j=0;j<kSeats;++j) {
      const auto o=observe(s,j,Vis);
      if (ours(j)) views[j].advance(o,m,e.outcome,P.fp.policy);
      else if (hv1) original[j].advance(o,m,e.outcome);
      else seats[j].advance(o,m,e.outcome,P.fp.policy);
      if (g.first_ply<0 && (e.eliminated_mask & (1<<j))) { g.first_ply=s.ply; g.first_out=int(ours(j)); }
    }
  }
  g.result=int(s.result); g.plies=s.ply;
  const bool won=s.result==Result::Team0Wins || s.result==Result::Team1Wins;
  g.units=won ? 2*int((s.result==Result::Team0Wins)==(swap==0)) : 1;
  expect_value(g.a.moves+g.b.moves==g.plies && g.result>0,"incomplete game");
  return g;
}

bool registered(int split,int start,int pairs,bool anchor) {
  if (anchor) return split==1 && start==14950 && pairs==150;
  if (split==2) return start==7500 && pairs==450;
  if (split!=1) return false;
  if (pairs==32) return start==13868;  // locked timing on the tail of the dev block (not scored)
  return pairs==150 && (start==14000 || start==14150 || start==14300);
}

int run(int argc,char** argv) {
  expect_value(argc>=3,"see usage");
  const std::string stage=argv[1];
  const Parts P;
  if (stage=="clone" && argc==5) {
    const int split=std::stoi(argv[2]),begin=std::stoi(argv[3]),pairs=std::stoi(argv[4]);
    expect_value(split==1 && begin==6850 && pairs>0 && pairs<=32,"clone parity range (HV6 timing deals)");
    const hv::Bundle hv1(false);
    const auto rows=parallel<Clone>(2*pairs,[&](int i){return clone_game(P,hv1,split,begin+i/2,i%2);});
    for (const auto& g:rows) {
      std::cout<<"{\"pair\":"<<g.pair<<",\"swap\":"<<g.swap<<",\"result\":"<<g.result<<",\"plies\":"<<g.plies
        <<",\"units\":"<<g.units<<",\"first_loss\":"<<g.first_loss;
      for (int k=0;k<2;++k) std::cout<<",\""<<(k ? "hv1" : "hv2")<<"\":["<<g.side[k].moves<<','<<g.side[k].nodes<<','<<g.side[k].fallbacks<<']';
      std::cout<<"}"<<std::endl;
    }
    return 0;
  }
  if (stage=="selfplay" && argc==4) {
    const int begin=std::stoi(argv[2]),end=std::stoi(argv[3]);
    expect_value(begin>=13500 && end<=13900 && begin<end,"dev allocation");
    const auto rows=parallel<SelfGame>(end-begin,[&](int i){return selfplay_game(P,begin+i);});
    for (const auto& g:rows) {
      g.r.save("c2d");
      std::cout<<std::setprecision(10)<<"{\"index\":"<<g.r.index<<",\"result\":"<<g.r.result<<",\"plies\":"<<g.r.moves.size()
        <<",\"ms_per_move\":"<<g.side.ms/g.side.moves<<",\"nodes_per_move\":"<<double(g.side.nodes)/g.side.moves
        <<",\"fallbacks\":"<<g.side.fallbacks<<"}"<<std::endl;
    }
    return 0;
  }
  expect_value(argc>=3,"net.bin required");
  const Native net(argv[2]);
  const Player a(P.fp,P.b3,net,P.term);
  if (stage=="parity" && argc==4) parity(P,a,argv[3]);
  else if (stage=="activation" && argc==3) activation(P,a);
  else if (stage=="play" && argc==7) {
    const int split=std::stoi(argv[3]),start=std::stoi(argv[4]),pairs=std::stoi(argv[5]);
    const std::string side=argv[6];
    const bool anchor=side=="hv1";
    expect_value((anchor || side=="hv6") && registered(split,start,pairs,anchor),"unregistered comparison");
    std::unique_ptr<hv::Bundle> hv1;
    if (anchor) hv1=std::make_unique<hv::Bundle>(false);
    const auto rows=parallel<Played>(2*pairs,[&](int i){return match(P,a,hv1.get(),split,start+i/2,i%2);});
    for (int i=0;i<2*pairs;++i) {
      const auto& g=rows[i];
      std::cout<<std::setprecision(12)<<"{\"split\":"<<split<<",\"pair\":"<<start+i/2<<",\"swap\":"<<i%2
        <<",\"opponent\":\""<<side<<"\",\"result\":"<<g.result<<",\"units\":"<<g.units<<",\"plies\":"<<g.plies
        <<",\"first_out_a\":"<<g.first_out<<",\"first_out_ply\":"<<g.first_ply<<",\"a\":";
      g.a.emit(); std::cout<<",\"b\":"; g.b.emit(); std::cout<<"}\n";
    }
  } else throw std::runtime_error("unknown stage or arguments");
  return 0;
}
} // namespace c2

int main(int argc,char** argv) {
  try { return c2::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
