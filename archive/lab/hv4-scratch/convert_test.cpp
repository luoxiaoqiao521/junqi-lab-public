// Conversion effect test (diagnosis): replay a recorded HV1 self-play game to a given ply, substitute the judge's move
// (same judge as the v2 labels) for the side to move, then let frozen HV1 play every seat to the end.
// Input lines: "<dir> <index> <ply>"; output one JSON line per case with the new result.
// Usage: convert_test <dark> <cases.txt> <workers>
#pragma warning(disable:4996)
#include "player.h"
#include "record.h"
#include "../../tests/hv1/frozen.h"
#include <deque>
#include <filesystem>
#include <future>

namespace hv2 {
struct Case { std::string dir; int index=0,ply=0; };
struct Out { Case c; int mover=-1,changed=0,result=0; };

inline Out run_case(const Panel& panel,const FrozenParts& fp,const Bundle& bundle,const Options& judge,Case c) {
  Out o{c};
  const auto r=Record::load(Record::path(c.dir,fp.dark,c.index));
  const auto d=panel.deal(r.split,r.index);
  State s;
  init_state(s,d.ranks,d.first,panel.cfg.rules);
  std::vector<Seat> seats;
  std::vector<Player> players;
  seats.reserve(kSeats); players.reserve(kSeats);
  for (int j=0;j<kSeats;++j) { const auto v=observe(s,j,mode(fp.dark)); seats.emplace_back(v,fp.dark); players.emplace_back(bundle,v); }
  const auto advance=[&](Move m) {
    const auto e=step(s,m,panel.cfg.rules);
    for (int j=0;j<kSeats;++j) {
      const auto v=observe(s,j,mode(fp.dark));
      seats[j].advance(v,e.move,e.outcome,fp.policy);
      players[j].advance(v,e.move,e.outcome);
    }
  };
  for (int t=0;t<c.ply && s.result==Result::Ongoing;++t) advance(r.moves[size_t(t)]);
  if (s.result!=Result::Ongoing) return o;
  o.mover=s.to_move;
  auto root=fp.root(seats[o.mover].history,seats[o.mover].trace);
  if (const auto* b=hv3_belief()) {
    const auto prior=fp.dark ? do2::predict(seats[o.mover].history,fp.prior) : fp.prior.predict(seats[o.mover].history);
    b->apply(root,seats[o.mover].history,seats[o.mover].trace,prior,fp.dark);
  }
  Move jm;
  static const Value zero(std::string("v1-")+(fp.dark ? "1" : "0")+"-gbdt",0);
  if (std::getenv("TRUTH_SUB")) {  // D3: HV1's own move with true identities injected (diagnosis only; VOI_MASK picks the class)
    jm=Hv2{fp,zero}.choose(seats[o.mover],&s).move;
  } else if (std::getenv("RUNNERUP")) {  // chaos baseline: HV1's best move other than the one it played (same depth)
    Search hs{fp.policy.cfg,fp.policy.options,o.mover,team_of(o.mover),fp.dark};
    hs.record_roots=true;
    const auto best=hs.choose(root);
    int depth=-1; double score=-1e300;
    for (const auto& rs:hs.roots_out) if (!(rs.move==r.moves[size_t(c.ply)]) && (rs.depth>depth || (rs.depth==depth && rs.score>score))) {
      depth=rs.depth; score=rs.score; jm=rs.move;
    }
    if (depth<0) jm=best.move;
  } else {
    Search js{fp.policy.cfg,judge,o.mover,team_of(o.mover),fp.dark};
    jm=js.choose(root).move;
  }
  o.changed=!(jm==r.moves[size_t(c.ply)]);
  static const bool keep=std::getenv("NOSUB")!=nullptr;  // control: play the recorded move, keep the same follow-up
  advance(keep ? r.moves[size_t(c.ply)] : jm);
#pragma warning(suppress:4996)
  static const int follow=std::getenv("FOLLOW") ? std::atoi(std::getenv("FOLLOW")) : 0;  // judge keeps the seat for N more moves
  int left=follow;
  while (s.result==Result::Ongoing) {
    if (left>0 && s.to_move==o.mover) {
      auto r2=fp.root(seats[o.mover].history,seats[o.mover].trace);
      if (const auto* b=hv3_belief()) {
        const auto prior=fp.dark ? do2::predict(seats[o.mover].history,fp.prior) : fp.prior.predict(seats[o.mover].history);
        b->apply(r2,seats[o.mover].history,seats[o.mover].trace,prior,fp.dark);
      }
      if (std::getenv("FOLLOW_TRUTH")) advance(Hv2{fp,zero}.choose(seats[o.mover],&s).move);  // oracle keeps the seat
      else { Search j2{fp.policy.cfg,judge,o.mover,team_of(o.mover),fp.dark}; advance(j2.choose(r2).move); }
      --left;
      continue;
    }
    advance(players[s.to_move].choose().move);
  }
  o.result=int(s.result);
  return o;
}

int run(int argc,char** argv) {
  expect_value(argc==4,"dark cases.txt workers");
  const Panel panel;
  const bool dark=std::stoi(argv[1])!=0;
  const FrozenParts fp(panel,dark);
  const Bundle bundle(dark);
  Options judge=fp.policy.options;
  judge.cap=4000; judge.depth=10; judge.width=3; judge.roots=8; judge.reduce=0;
  std::ifstream in(argv[2]);
  std::vector<Case> cases;
  for (Case c;in>>c.dir>>c.index>>c.ply;) cases.push_back(c);
  const int workers=std::stoi(argv[3]);
  std::deque<std::future<Out>> active;
  size_t next=0;
  while (true) {
    while (int(active.size())<workers && next<cases.size())
      active.push_back(std::async(std::launch::async,[&,c=cases[next++]] { return run_case(panel,fp,bundle,judge,c); }));
    if (active.empty()) break;
    const auto o=active.front().get();
    active.pop_front();
    std::cout<<"{\"dir\":\""<<o.c.dir<<"\",\"index\":"<<o.c.index<<",\"ply\":"<<o.c.ply<<",\"mover\":"<<o.mover
             <<",\"changed\":"<<o.changed<<",\"result\":"<<o.result<<"}"<<std::endl;
  }
  return 0;
}
} // namespace hv2

int main(int argc,char** argv) {
  try { return hv2::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
