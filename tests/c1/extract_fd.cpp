// C1 referee-side training extraction for four-dark under HV5's own root belief (B7 a01vote over HV3 b3-1).
// Same rows as tests/hv2/extract.cpp (side to move at every stride-th ply, both team perspectives,
// 37 observation-only features + 6 label/key columns); only the root belief differs: each viewer's
// Position comes from b7::Candidate::root on that viewer's own View (Observation history only).
// Labels (plies to own flag loss, result) come from the finished record only.
// Usage: extract_fd <out.f32> <stride> <workers> <hv3_model> <b7_net> <dir>:<begin>:<end>...
#include "native_model.h"
#include "../hv2/record.h"
#include "../hv2/features.h"
#include <deque>
#include <future>

namespace c1 {
using namespace b7;
constexpr int kExtra=6;
constexpr int kRow=hv2::kFeatures+kExtra;

inline std::vector<std::array<int,2>> flag_losses(const Panel& panel,const hv2::Record& r) {
  const auto d=panel.deal(r.split,r.index);
  State s;
  init_state(s,d.ranks,d.first,panel.cfg.rules);
  std::vector<std::array<int,2>> next(r.moves.size()+1,{1<<20,1<<20});
  std::vector<int> loss[2];
  for (size_t t=0;t<r.moves.size();++t) {
    expect_value(s.result==Result::Ongoing && is_legal(s,r.moves[t]),"record replay");
    const auto e=step(s,r.moves[t],panel.cfg.rules);
    for (int j=0;j<kSeats;++j) if (e.exit_reason[j]==ExitReason::FlagRemoved) loss[team_of(j)].push_back(int(t));
  }
  expect_value(int(s.result)==r.result,"record result");
  for (int side=0;side<2;++side) {
    size_t k=0;
    for (size_t t=0;t<next.size();++t) {
      while (k<loss[side].size() && loss[side][k]<int(t)) ++k;
      if (k<loss[side].size()) next[t][side]=loss[side][k];
    }
  }
  return next;
}

struct Out { std::vector<float> rows; int failed=0; };

inline Out extract(const Panel& panel,const Candidate& a,const hv2::Record& r,int stride) {
  Out out;
  fallbacks=0;
  try {
    const auto next=flag_losses(panel,r);
    const auto d=panel.deal(r.split,r.index);
    const auto& cfg=panel.cfg;
    State s;
    init_state(s,d.ranks,d.first,cfg.rules);
    std::vector<View> seats;
    seats.reserve(kSeats);
    for (int j=0;j<kSeats;++j) seats.emplace_back(observe(s,j,mode(true)));
    const int win=r.result==int(Result::Team0Wins) ? 0 : r.result==int(Result::Team1Wins) ? 1 : -1;
    for (size_t t=0;t<r.moves.size();++t) {
      if (int(t)%stride==0) {
        const int v=s.to_move;
        expect_value(seats[v].history.view.viewer==v && seats[v].history.view.turn==v,"decision view");
        Position root;
        a.root(seats[v],root);
        const double own=do1::evaluate(root,team_of(v),cfg,false);
        for (int team:{team_of(v),team_of(v)^1}) {
          const double hand=team==team_of(v) ? own : -own;
          const auto f=hv2::features(root,team,v,hand,cfg.value.values);
          out.rows.insert(out.rows.end(),f.begin(),f.end());
          const float extra[kExtra]={float(std::min(next[t][team]-int(t),1<<20)),
            float(win<0 ? 0 : win==team ? 1 : -1),float(r.index),float(t),float(v),float(team)};
          out.rows.insert(out.rows.end(),extra,extra+kExtra);
        }
      }
      const auto m=r.moves[t];
      const auto e=step(s,m,cfg.rules);
      for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(true)),m,e.outcome,a.fp.policy);
    }
  } catch (const std::exception&) {
    out.rows.clear();
    out.failed=1;  // whole game dropped (e.g. a constrain fallback); counted, never partially kept
  }
  fallbacks=0;
  return out;
}

int run(int argc,char** argv) {
  expect_value(argc>=7,"out stride workers hv3_model b7_net dir:begin:end...");
  const int stride=std::stoi(argv[2]),workers=std::stoi(argv[3]);
  const Panel panel;
  const FrozenParts fp(panel,true);
  const auto& opt=fp.policy.options;
  expect_value(fp.policy.variant=="long_dark" && opt.cap==1930 && opt.depth==8 && opt.width==2 &&
               opt.roots==18 && panel.cfg.nodes==65536 && fp.policy.shrink==1.1,"profile mismatch");
  const Belief3 champ(argv[4],0.);
  const Native net(argv[5]);
  const Candidate a{fp,champ,net};
  std::vector<hv2::Record> list;
  for (int k=6;k<argc;++k) {
    std::stringstream ss(argv[k]);
    std::string dir,lo,hi;
    std::getline(ss,dir,':'); std::getline(ss,lo,':'); std::getline(ss,hi,':');
    for (int i=std::stoi(lo);i<std::stoi(hi);++i) {
      const auto file=hv2::Record::path(dir,1,i);
      if (std::filesystem::exists(file)) list.push_back(hv2::Record::load(file));
    }
  }
  for (const auto& r:list) expect_value(r.dark==1 && r.split==0,"four-dark split-0 records only");
  std::ofstream out(argv[1],std::ios::binary);
  std::deque<std::future<Out>> active;
  size_t next=0,rows=0;
  int failed=0;
  while (true) {
    while (int(active.size())<workers && next<list.size())
      active.push_back(std::async(std::launch::async,[&,k=next++] { return extract(panel,a,list[k],stride); }));
    if (active.empty()) break;
    const auto block=active.front().get();
    active.pop_front();
    failed+=block.failed;
    out.write(reinterpret_cast<const char*>(block.rows.data()),std::streamsize(block.rows.size()*sizeof(float)));
    rows+=block.rows.size()/kRow;
  }
  out.close();
  expect_value(bool(out),"feature stream");
  std::cout<<"{\"games\":"<<list.size()<<",\"failed\":"<<failed<<",\"rows\":"<<rows<<",\"width\":"<<kRow<<"}"<<std::endl;
  return 0;
}
} // namespace c1

int main(int argc,char** argv) {
  try { return c1::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
