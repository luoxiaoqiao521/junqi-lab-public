// C1 referee-side training extraction for double-open under HV6's own root belief (HV1 root + b3-0, as in
// Hv2::choose with no diagnosis environment). Same rows as tests/hv2/extract.cpp; only the root belief differs.
// Each viewer's Position comes from that viewer's own Seat (Observation history only); labels come from the
// finished record only.
// Usage: extract_do <out.f32> <stride> <workers> <b3_model> <dir>:<begin>:<end>...
#include "player.h"
#include "record.h"
#include <deque>
#include <future>

namespace c1 {
using namespace hv2;
constexpr int kExtra=6;
constexpr int kRow=kFeatures+kExtra;

inline std::vector<std::array<int,2>> flag_losses(const Panel& panel,const Record& r) {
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

// HV6's root: Hv2::choose without NO_REFINE / BELIEF_TAU / READER_PUB / truth (none set in play).
inline Position hv6_root(const FrozenParts& fp,const Belief3& b3,const Seat& seat) {
  const auto& h=seat.history;
  auto root=fp.root(h,seat.trace);
  const auto prior=fp.prior.predict(h);
  b3.apply(root,h,seat.trace,prior,false);
  return root;
}

inline std::vector<float> extract(const Panel& panel,const FrozenParts& fp,const Belief3& b3,const Record& r,int stride) {
  const auto next=flag_losses(panel,r);
  const auto d=panel.deal(r.split,r.index);
  const auto& cfg=panel.cfg;
  State s;
  init_state(s,d.ranks,d.first,cfg.rules);
  std::vector<Seat> seats;
  seats.reserve(kSeats);
  for (int j=0;j<kSeats;++j) seats.emplace_back(observe(s,j,mode(false)),false);
  std::vector<float> out;
  const int win=r.result==int(Result::Team0Wins) ? 0 : r.result==int(Result::Team1Wins) ? 1 : -1;
  for (size_t t=0;t<r.moves.size();++t) {
    if (int(t)%stride==0) {
      const int v=s.to_move;
      const auto root=hv6_root(fp,b3,seats[v]);
      const double own=do1::evaluate(root,team_of(v),cfg,false);
      for (int team:{team_of(v),team_of(v)^1}) {
        const double hand=team==team_of(v) ? own : -own;
        const auto f=features(root,team,v,hand,cfg.value.values);
        out.insert(out.end(),f.begin(),f.end());
        const float extra[kExtra]={float(std::min(next[t][team]-int(t),1<<20)),
          float(win<0 ? 0 : win==team ? 1 : -1),float(r.index),float(t),float(v),float(team)};
        out.insert(out.end(),extra,extra+kExtra);
      }
    }
    const auto e=step(s,r.moves[t],cfg.rules);
    for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(false)),e.move,e.outcome,fp.policy);
  }
  return out;
}

int run(int argc,char** argv) {
  expect_value(argc>=6,"out stride workers b3_model dir:begin:end...");
  const int stride=std::stoi(argv[2]),workers=std::stoi(argv[3]);
  const Panel panel;
  const FrozenParts fp(panel,false);
  const Belief3 b3(argv[4],0.);
  std::vector<Record> list;
  for (int k=5;k<argc;++k) {
    std::stringstream ss(argv[k]);
    std::string dir,lo,hi;
    std::getline(ss,dir,':'); std::getline(ss,lo,':'); std::getline(ss,hi,':');
    for (int i=std::stoi(lo);i<std::stoi(hi);++i) {
      const auto file=Record::path(dir,0,i);
      if (std::filesystem::exists(file)) list.push_back(Record::load(file));
    }
  }
  for (const auto& r:list) expect_value(r.dark==0 && r.split==0,"double-open split-0 records only");
  std::ofstream out(argv[1],std::ios::binary);
  std::deque<std::future<std::vector<float>>> active;
  size_t next=0,rows=0;
  while (true) {
    while (int(active.size())<workers && next<list.size())
      active.push_back(std::async(std::launch::async,[&,k=next++] { return extract(panel,fp,b3,list[k],stride); }));
    if (active.empty()) break;
    const auto block=active.front().get();
    active.pop_front();
    out.write(reinterpret_cast<const char*>(block.data()),std::streamsize(block.size()*sizeof(float)));
    rows+=block.size()/kRow;
  }
  out.close();
  expect_value(bool(out),"feature stream");
  std::cout<<"{\"games\":"<<list.size()<<",\"rows\":"<<rows<<",\"width\":"<<kRow<<"}"<<std::endl;
  return 0;
}
} // namespace c1

int main(int argc,char** argv) {
  try { return c1::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
