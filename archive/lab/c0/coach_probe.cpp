// C0 coaching-layer headroom (diagnosis): from a recorded four-dark HV3 position, the mover's team finishes the game
// under one coaching intent (search knobs only: attack = focus, retreat = risk-averse, recover = risk-seeking,
// coordinate = protect partner) or a null intent (tiny seeded noise, the chaos baseline); the other team is HV3.
// Arm 0 (no intent) must reproduce the recorded result. Output: one JSON line per (case, arm).
// Arm 9 (positive control, diagnosis only): the mover's team chooses with the true identities (truth path, VOI_MASK=0).
// Usage: coach_probe <model.bin> <cases.txt> <workers> [arms, e.g. 0,9]   cases: "<dir> <index> <ply>" per line
#include "player.h"
#include "record.h"
#include <deque>
#include <future>
#include <sstream>

namespace hv2 {
struct Case { std::string dir; int index=0,ply=0; };

inline std::vector<Hv2::Intent> arms() {
  std::vector<Hv2::Intent> a(9);
  a[1].focus=1.5;      // attack: concentrate force on one enemy seat
  a[2].risk_c=-.05;    // retreat: avoid variance at contacts
  a[3].risk_c=.05;     // recover losses: seek variance at contacts
  a[4].partner=.5;     // coordinate: protect the partner's material
  for (int k=5;k<9;++k) { a[k].noise=1.; a[k].seed=uint64_t(k)*0x9e3779b97f4a7c15ull; }  // null intents
  return a;
}

struct Out { int mover=-1,result=0,changed=0,plies=0; std::array<int,kSeats> pieces{}; int quiet=0; };

inline Out play(const Panel& panel,const Hv2& base,const Hv2& coached,const Case& c,bool oracle=false) {
  const auto r=Record::load(Record::path(c.dir,1,c.index));
  const auto d=panel.deal(r.split,r.index);
  State s;
  init_state(s,d.ranks,d.first,panel.cfg.rules);
  std::vector<Seat> seats;
  seats.reserve(kSeats);
  for (int j=0;j<kSeats;++j) seats.emplace_back(observe(s,j,mode(true)),true);
  const auto advance=[&](Move m) {
    const auto e=step(s,m,panel.cfg.rules);
    for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(true)),e.move,e.outcome,base.fp.policy);
  };
  for (int t=0;t<c.ply && s.result==Result::Ongoing;++t) advance(r.moves[size_t(t)]);
  Out o;
  if (s.result!=Result::Ongoing) return o;
  o.mover=s.to_move;
  o.quiet=s.no_progress;
  for (int n=0;n<kNodes;++n) if (s.seat_at[n]>=0 && s.seat_at[n]<kSeats) ++o.pieces[size_t(s.seat_at[n])];  // public: piece counts
  const int team=team_of(o.mover);
  bool first=true;
  while (s.result==Result::Ongoing) {
    const int who=s.to_move;
    const auto x=team_of(who)==team ? (oracle ? coached.choose(seats[who],&s) : coached.choose(seats[who])) : base.choose(seats[who]);
    if (first) { o.changed=!(x.move==r.moves[size_t(c.ply)]); first=false; }
    advance(x.move);
    ++o.plies;
  }
  o.result=int(s.result);
  return o;
}

int run(int argc,char** argv) {
  expect_value(argc==4 || argc==5,"model cases workers [arms]");
  const Panel panel;
  const FrozenParts fp(panel,true);
  const Value zero("v1-1-gbdt",0);
  const Belief3 belief(argv[1],0.);
  const auto intents=arms();
  std::vector<Hv2> players;
  players.reserve(intents.size());
  for (size_t k=0;k<intents.size();++k) {
    players.push_back(Hv2{fp,zero});
    players.back().b3=&belief; players.back().opt=&fp.policy.options;
    if (k>0) players.back().intent=&intents[k];
  }
  const Hv2& base=players[0];
  std::ifstream in(argv[2]);
  std::vector<Case> cases;
  for (Case c;in>>c.dir>>c.index>>c.ply;) cases.push_back(c);
  const int workers=std::stoi(argv[3]);
  struct Task { size_t c,k; };
  std::vector<Task> tasks;
  std::vector<size_t> pick;
  if (argc==5) { std::stringstream a(argv[4]); for (std::string x;std::getline(a,x,',');) pick.push_back(size_t(std::stoi(x))); }
  else for (size_t k=0;k<intents.size();++k) pick.push_back(k);
  for (size_t c=0;c<cases.size();++c) for (size_t k:pick) tasks.push_back({c,k});
  std::deque<std::future<std::pair<Task,Out>>> active;
  size_t next=0;
  while (true) {
    while (int(active.size())<workers && next<tasks.size())
      active.push_back(std::async(std::launch::async,[&,t=tasks[next++]] {
        return std::make_pair(t,play(panel,base,t.k==9 ? players[0] : players[t.k],cases[t.c],t.k==9)); }));
    if (active.empty()) break;
    const auto [t,o]=active.front().get();
    active.pop_front();
    const auto& c=cases[t.c];
    std::cout<<"{\"dir\":\""<<c.dir<<"\",\"index\":"<<c.index<<",\"ply\":"<<c.ply<<",\"arm\":"<<t.k<<",\"mover\":"<<o.mover
             <<",\"result\":"<<o.result<<",\"changed\":"<<o.changed<<",\"plies\":"<<o.plies<<",\"quiet\":"<<o.quiet
             <<",\"pieces\":["<<o.pieces[0]<<','<<o.pieces[1]<<','<<o.pieces[2]<<','<<o.pieces[3]<<"]}"<<std::endl;
  }
  return 0;
}
} // namespace hv2

int main(int argc,char** argv) {
  try { return hv2::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
