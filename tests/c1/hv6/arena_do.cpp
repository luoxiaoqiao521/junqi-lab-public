// C1 double-open arena: HV6 with only the HV2 leaf-term model swapped (A) against HV6 itself (B), or against
// frozen HV1 for the anchor. HV6 = Hv2 (snapshot of the m1a sources) + b3-0 root belief + cap 1250; here both
// are bound per instance instead of HV3_MODEL / OPT_CAP. `check` proves the per-instance HV6 equals the env path
// of m1a (run it with HV3_MODEL=data/derived/hv3/b3-0.bin OPT_CAP=1250), runs isolation and the move-change rate.
// Referee only; aggregate rows. Usage:
//   arena_do check <model> <k_centi>
//   arena_do play <split> <start> <pairs> <model> <k_centi> <hv6|hv1>
#include "player.h"
#include "record.h"
#include "../../hv1/frozen.h"
#include <atomic>
#include <future>
#include <iomanip>
#include <numeric>

namespace c1 {
using namespace hv2;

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
  int moves=0;
  void add(const do1::Choice& x,double t) { ms+=t; nodes+=x.nodes; ++moves; }
  void emit() const { std::cout<<'['<<moves<<','<<ms<<','<<nodes<<']'; }
};

struct Game { int pair=0,swap=0,units=0,plies=0; Side a,b; };

inline Game play_hv6(const Panel& panel,const Hv2& a,const Hv2& b,int split,int index,int swap) {
  Game g; g.pair=index; g.swap=swap;
  const auto d=panel.deal(split,index);
  State s;
  init_state(s,d.ranks,d.first,panel.cfg.rules);
  std::vector<Seat> seats;
  seats.reserve(kSeats);
  for (int j=0;j<kSeats;++j) seats.emplace_back(observe(s,j,mode(false)),false);
  while (s.result==Result::Ongoing) {
    const int who=s.to_move;
    const bool ours=team_of(who)==swap;
    const auto t=Clock::now();
    const auto x=ours ? a.choose(seats[who]) : b.choose(seats[who]);
    (ours ? g.a : g.b).add(x,ms(t));
    expect_value(is_legal(s,x.move),"illegal match move");
    const auto e=step(s,x.move,panel.cfg.rules);
    for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(false)),e.move,e.outcome,a.fp.policy);
  }
  g.plies=s.ply;
  const bool won=s.result==Result::Team0Wins || s.result==Result::Team1Wins;
  g.units=won ? 2*int((s.result==Result::Team0Wins)==(swap==0)) : 1;
  return g;
}

inline Game play_hv1(const Panel& panel,const Hv2& a,const Bundle& hv1,int split,int index,int swap) {
  Game g; g.pair=index; g.swap=swap;
  const auto d=panel.deal(split,index);
  State s;
  init_state(s,d.ranks,d.first,panel.cfg.rules);
  std::vector<Seat> mine;
  std::vector<Player> theirs;
  mine.reserve(kSeats); theirs.reserve(kSeats);
  for (int j=0;j<kSeats;++j) {
    const auto v=observe(s,j,mode(false));
    mine.emplace_back(v,false); theirs.emplace_back(hv1,v);
  }
  while (s.result==Result::Ongoing) {
    const int who=s.to_move;
    const bool ours=team_of(who)==swap;
    const auto t=Clock::now();
    const auto x=ours ? a.choose(mine[who]) : theirs[who].choose();
    (ours ? g.a : g.b).add(x,ms(t));
    expect_value(is_legal(s,x.move),"illegal match move");
    const auto e=step(s,x.move,panel.cfg.rules);
    for (int j=0;j<kSeats;++j) {
      const auto v=observe(s,j,mode(false));
      if (team_of(j)==swap) mine[j].advance(v,e.move,e.outcome,a.fp.policy);
      else theirs[j].advance(v,e.move,e.outcome);
    }
  }
  g.plies=s.ply;
  const bool won=s.result==Result::Team0Wins || s.result==Result::Team1Wins;
  g.units=won ? 2*int((s.result==Result::Team0Wins)==(swap==0)) : 1;
  return g;
}

// Allocated ranges only (ops/deals.json, C1): screen split 1 12500-12949 in 150-pair waves, confirm split 2
// 6500-6949 (450 pairs), anchor vs HV1 from the anchor pool's second block 14650-14799.
inline bool registered(int split,int start,int pairs,const std::string& opp) {
  if (opp=="hv1") return split==1 && start==14650 && pairs==150;
  if (opp!="hv6") return false;
  if (split==2) return start==6500 && pairs==450;
  return split==1 && pairs==150 && (start==12500 || start==12650 || start==12800);
}

// Decision points from development replays (h7: split 1, 4800-5099, double-open HV1 self-play).
template<class F> std::array<int,2> at_replay(const Panel& panel,const FrozenParts& fp,int index,F compare) {
  const auto r=Record::load(Record::path("h7",0,index));
  expect_value(r.dark==0 && r.split==1 && r.index==index,"h7 schema");
  const auto d=panel.deal(1,index);
  State s;
  init_state(s,d.ranks,d.first,panel.cfg.rules);
  std::vector<Seat> seats;
  seats.reserve(kSeats);
  for (int j=0;j<kSeats;++j) seats.emplace_back(observe(s,j,mode(false)),false);
  std::array<int,2> c{};
  const int n=int(r.moves.size());
  for (int t=0;t<n;++t) {
    if (t==n/8 || t==3*n/8 || t==5*n/8 || t==7*n/8) { c[0]+=compare(seats[s.to_move],s); c[1]+=1; }
    const auto e=step(s,r.moves[t],panel.cfg.rules);
    for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(false)),e.move,e.outcome,fp.policy);
  }
  return c;
}

int run(int argc,char** argv) {
  expect_value(argc>=4,"check model k | play split start pairs model k opponent");
  const std::string stage=argv[1];
  const Panel panel;
  const FrozenParts fp(panel,false);
  const Belief3 b3("data/derived/hv3/b3-0.bin",0.);
  Options cap=fp.policy.options;
  cap.cap=1250;
  const Value v1("v1-0-gbdt",.01*1995);
  expect_value(v1.fingerprint==8822806070878741848ull,"not the HV6 leaf term");
  Hv2 hv6{fp,v1};
  hv6.b3=&b3; hv6.opt=&cap;
  if (stage=="check" && argc==4) {
    const Value term(argv[2],.01*std::stoi(argv[3]));
    Hv2 a{fp,term};
    a.b3=&b3; a.opt=&cap;
    const Hv2 env{fp,v1};  // m1a's own path: HV3_MODEL + OPT_CAP from the environment
    expect_value(hv3_belief()!=nullptr,"run check with HV3_MODEL and OPT_CAP set as for m1a");
    const auto par=parallel<std::array<int,2>>(16,[&](int i) {
      return at_replay(panel,fp,4800+i,[&](const Seat& v,const State&) { return int(!identical(env.choose(v),hv6.choose(v))); });
    });
    const auto ch=parallel<std::array<int,2>>(64,[&](int i) {
      return at_replay(panel,fp,4816+i,[&](const Seat& v,const State& s) {
        const auto x=a.choose(v),y=hv6.choose(v);
        expect_value(is_legal(s,x.move) && is_legal(s,y.move),"check legality");
        return int(!(x.move==y.move));
      });
    });
    int mism=0,par_n=0,changed=0,total=0,games=0;
    for (const auto& c:par) { mism+=c[0]; par_n+=c[1]; }
    for (const auto& c:ch) { changed+=c[0]; total+=c[1]; games+=c[0]>0; }
    expect_value(mism==0,"per-instance HV6 differs from m1a's env path");
    const int contacts=isolation(a,panel.params.at("isolation").integer()+7,32);
    std::cout<<"{\"model_fnv\":\""<<term.fingerprint<<"\",\"k\":"<<term.k<<",\"type\":"<<term.type<<",\"cap\":"<<cap.cap
      <<",\"env_parity\":"<<par_n<<",\"isolation\":32,\"contacts\":"<<contacts<<",\"changed\":"<<changed
      <<",\"decisions\":"<<total<<",\"games_changed\":"<<games<<"}"<<std::endl;
    return 0;
  }
  expect_value(stage=="play" && argc==8,"play split start pairs model k opponent");
  const int split=std::stoi(argv[2]),start=std::stoi(argv[3]),pairs=std::stoi(argv[4]);
  const std::string opp=argv[7];
  expect_value(registered(split,start,pairs,opp),"unregistered comparison");
  const Value term(argv[5],.01*std::stoi(argv[6]));
  Hv2 a{fp,term};
  a.b3=&b3; a.opt=&cap;
  const Bundle hv1(false);
  const auto rows=parallel<Game>(2*pairs,[&](int i) {
    return opp=="hv6" ? play_hv6(panel,a,hv6,split,start+i/2,i%2) : play_hv1(panel,a,hv1,split,start+i/2,i%2);
  });
  for (const auto& g:rows) {
    std::cout<<std::setprecision(12)<<"{\"split\":"<<split<<",\"pair\":"<<g.pair<<",\"swap\":"<<g.swap
      <<",\"opponent\":\""<<opp<<"\",\"units\":"<<g.units<<",\"plies\":"<<g.plies<<",\"a\":";
    g.a.emit(); std::cout<<",\"b\":"; g.b.emit(); std::cout<<"}\n";
  }
  return 0;
}
} // namespace c1

int main(int argc,char** argv) {
  try { return c1::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
