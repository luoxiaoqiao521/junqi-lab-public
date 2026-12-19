// Diagnosis only. Same intervention and runner-up as convert_test.cpp.
// Match the recorded HV3 seat throughout. A changed decision gets up to
// four more masked moves by that seat. No later intervention if unchanged.
#pragma warning(disable:4996)
#include "player.h"
#include "record.h"
#include "matched.h"
#include <atomic>
#include <future>

namespace hv2 {
struct Case { std::string dir; int index=0,ply=0; };
struct Out { int mover=-1, changed=0, result=0, follow=0, plies=0; Closure support{}; };

Move runner(const Hv2& base,const Seat& seat,Move recorded) {
  const auto& h=seat.history;
  const int v=h.view.viewer;
  auto root=base.fp.root(h,seat.trace);
  base.b3->apply(root,h,seat.trace,do2::predict(h,base.fp.prior),true);
  Search search{base.fp.policy.cfg,base.fp.policy.options,v,team_of(v),true};
  search.record_roots=true;
  const auto best=search.choose(root);
  expect_value(best.move==recorded && identical(best,base.choose(seat)),"runner-up search disagrees with recorded HV3");
  Move alt=recorded;
  int depth=-1;
  double score=-1e300;
  for (const auto& x:search.roots_out) {
    if (x.move==recorded || x.depth<depth || (x.depth==depth && x.score<=score)) continue;
    alt=x.move; depth=x.depth; score=x.score;
  }
  return alt;
}

Out run_case(const Panel& panel,const Hv2& base,const Case& c,bool oracle,bool control) {
  const auto r=Record::load(Record::path(c.dir,1,c.index));
  expect_value(r.index==c.index && r.dark==1 && r.split==1 && c.ply>=0 && size_t(c.ply)<r.moves.size(),"case mismatch");
  const auto d=panel.deal(1,r.index);
  State s;
  init_state(s,d.ranks,d.first,panel.cfg.rules);
  std::vector<Seat> seats;
  seats.reserve(kSeats);
  for (int j=0;j<kSeats;++j) seats.emplace_back(observe(s,j,mode(true)),true);
  const auto advance=[&](Move m) {
    expect_value(s.result==Result::Ongoing && is_legal(s,m),"illegal continuation");
    const auto e=step(s,m,panel.cfg.rules);
    for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(true)),e.move,e.outcome,base.fp.policy);
  };
  for (int t=0;t<c.ply;++t) advance(r.moves[t]);
  const Move recorded=r.moves.at(c.ply);
  Out out{s.to_move,0,r.result};
  if (control) {
    for (size_t t=c.ply;t<r.moves.size();++t) {
      const auto x=base.choose(seats[s.to_move]);
      expect_value(x.move==r.moves[t],"A/A move mismatch");
      advance(x.move);
    }
    expect_value(int(s.result)==r.result,"A/A result mismatch");
    out.plies=s.ply-c.ply;
    return out;
  }
  const auto& seat=seats[out.mover];
  const auto choose_revealed=[&](const Seat& player) {
    return voi_mask()>=3 && voi_mask()<=5 ? partial_move(base,player,s,out.support) : base.choose(player,&s).move;
  };
  const Move first=oracle ? choose_revealed(seat) : runner(base,seat,recorded);
  if (first==recorded) return out;
  out.changed=1;
  advance(first);
  while (s.result==Result::Ongoing) {
    const bool reveal_now=oracle && s.to_move==out.mover && out.follow<4;
    out.follow+=reveal_now;
    advance(reveal_now ? choose_revealed(seats[s.to_move]) : base.choose(seats[s.to_move]).move);
  }
  out.result=int(s.result);
  out.plies=s.ply-c.ply;
  return out;
}

bool flag(const char* key,const char* value="1") {
  const auto x=std::getenv(key);
  return x && std::string(x)==value;
}
int run(int argc,char** argv) {
  expect_value(argc==4 && std::string(argv[1])=="1","dark cases workers");
  const bool oracle=flag("TRUTH_SUB"),control=flag("AA");
  const int workers=std::stoi(argv[3]);
  closure_fixture();
  expect_value(int(oracle)+int(control)+int(flag("RUNNERUP"))==1 && workers==32 && hv3_belief(),"arm, workers or HV3");
  if (oracle) expect_value(flag("FOLLOW","4") && flag("FOLLOW_TRUTH") && std::getenv("VOI_MASK") &&
      voi_mask()>=0 && voi_mask()<=6 && voi_alpha()==1. && voi_wrong()==0.,"oracle configuration");
  const Panel panel;
  const FrozenParts fp(panel,true);
  const Value zero("v1-1-gbdt",0);
  Hv2 base{fp,zero};
  base.b3=hv3_belief(); base.opt=&fp.policy.options;
  std::ifstream in(argv[2]);
  std::vector<Case> cases;
  for (Case c; in>>c.dir>>c.index>>c.ply;) cases.push_back(c);
  expect_value(in.eof() && cases.size()==500,"incomplete cases");
  if (control) cases.resize(32);
  std::vector<Out> rows(cases.size());
  std::atomic<size_t> next{0};
  std::vector<std::future<void>> pool;
  for (int w=0;w<workers;++w) pool.push_back(std::async(std::launch::async,[&] {
    for (;;) {
      const auto i=next.fetch_add(1);
      if (i>=cases.size()) return;
      rows[i]=run_case(panel,base,cases[i],oracle,control);
    }
  }));
  for (auto& f:pool) f.get();
  for (size_t i=0;i<cases.size();++i) {
    const auto& c=cases[i]; const auto& o=rows[i];
    std::cout<<"{\"dir\":\""<<c.dir<<"\",\"index\":"<<c.index<<",\"ply\":"<<c.ply<<",\"mover\":"<<o.mover
             <<",\"changed\":"<<o.changed<<",\"result\":"<<o.result<<",\"follow\":"<<o.follow
             <<",\"continuation\":"<<o.plies<<",\"calls\":"<<o.support.calls<<",\"pruned\":"<<o.support.pruned
             <<",\"invalid_before\":"<<o.support.invalid_before<<"}\n";
  }
  return 0;
}
} // namespace hv2
int main(int argc,char** argv) {
  try { return hv2::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
