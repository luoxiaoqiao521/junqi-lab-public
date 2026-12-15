// Referee-side training extraction. Replays finished games through four
// independent HV1 listeners; features come from each viewer's own belief
// Position, labels from the finished game only.
// Usage: extract <out.f32> <dark 0|1> <stride> <workers> <source>...
//   source = hv2:<dir>:<begin>:<end> (HV2 records) or hv1:<begin>:<end> (HV1 train-<i>.bin)
#include "record.h"
#include "features.h"
#include "frozen_parts.h"
#include <deque>
#include <future>

namespace hv2 {
constexpr int kExtra=6;  // plies to own flag loss, result, game, ply, viewer, team
constexpr int kRow=kFeatures+kExtra;

inline Record hv1_record(int index) {
  std::ifstream in("data/derived/hv1/train-"+std::to_string(index)+".bin",std::ios::binary);
  Record r{index%2,0,index,0,{}};
  in.read(reinterpret_cast<char*>(&r.result),sizeof(r.result));
  expect_value(bool(in) && r.result>0,"hv1 record");
  for (Move m;in.read(reinterpret_cast<char*>(&m),sizeof(m));) r.moves.push_back(m);
  return r;
}

// For every ply, the next ply at which each team loses a seat to a flag capture.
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

inline std::vector<float> extract(const Panel& panel,const FrozenParts& fp,const Record& r,int stride) {
  const auto next=flag_losses(panel,r);
  const auto d=panel.deal(r.split,r.index);
  const auto& cfg=panel.cfg;
  State s;
  init_state(s,d.ranks,d.first,cfg.rules);
  std::vector<Seat> seats;
  seats.reserve(kSeats);
  for (int j=0;j<kSeats;++j) seats.emplace_back(observe(s,j,mode(fp.dark)),fp.dark);
  std::vector<float> out;
  const int win=r.result==int(Result::Team0Wins) ? 0 : r.result==int(Result::Team1Wins) ? 1 : -1;
  for (size_t t=0;t<r.moves.size();++t) {
    // Beliefs exist at a seat's own decision points: sample the side to move.
    if (int(t)%stride==0) {
      const int v=s.to_move;
      const auto root=fp.root(seats[v].history,seats[v].trace);
      const double own=do1::evaluate(root,team_of(v),cfg,false);
      expect_value(std::abs(own+do1::evaluate(root,team_of(v)^1,cfg,false))<1e-6*(1+std::abs(own)),
                   "hand evaluation antisymmetry");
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
    for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(fp.dark)),e.move,e.outcome,fp.policy);
  }
  return out;
}

inline std::vector<Record> sources(int argc,char** argv,bool dark) {
  std::vector<Record> list;
  for (int a=5;a<argc;++a) {
    std::stringstream ss(argv[a]);
    std::string kind,dir,lo,hi;
    std::getline(ss,kind,':');
    if (kind=="hv2") std::getline(ss,dir,':');
    std::getline(ss,lo,':'); std::getline(ss,hi,':');
    for (int i=std::stoi(lo);i<std::stoi(hi);++i) {
      if (kind=="hv1") { if (i%2==int(dark)) list.push_back(hv1_record(i)); continue; }
      const auto file=Record::path(dir,dark,i);
      if (std::filesystem::exists(file)) list.push_back(Record::load(file));
    }
  }
  return list;
}

int run(int argc,char** argv) {
  expect_value(argc>=6,"out dark stride workers source...");
  const bool dark=std::stoi(argv[2])!=0;
  const int stride=std::stoi(argv[3]),workers=std::stoi(argv[4]);
  const Panel panel;
  const FrozenParts fp(panel,dark);
  const auto list=sources(argc,argv,dark);
  std::ofstream out(argv[1],std::ios::binary);
  std::deque<std::future<std::vector<float>>> active;
  size_t next=0,rows=0;
  while (true) {
    while (int(active.size())<workers && next<list.size())
      active.push_back(std::async(std::launch::async,[&,k=next++] { return extract(panel,fp,list[k],stride); }));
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
} // namespace hv2

int main(int argc,char** argv) {
  try { return hv2::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
