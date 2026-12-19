// Referee-side training data v2 for expert iteration (same-depth labels: 8 roots kept to the final depth): at sampled decisions of recorded games, the viewer's
// observation-only encoding (netdata.h) and the judge search's score for every root move; labels from the
// judge and the finished game. Usage: net_dump <dir> <dark> <begin> <end> <stride> <workers> <pos.f32> <cand.f32>
#include "netdata2.h"
#include "record.h"
#include <deque>
#include <filesystem>
#include <future>

namespace hv2 {
struct Rows { std::vector<float> pos,cand; };

inline Rows dump_game(const Panel& panel,const FrozenParts& fp,const Options& judge,const Record& r,int stride) {
  const auto d=panel.deal(r.split,r.index);
  State s;
  init_state(s,d.ranks,d.first,panel.cfg.rules);
  std::vector<Seat> seats;
  seats.reserve(kSeats);
  for (int j=0;j<kSeats;++j) seats.emplace_back(observe(s,j,mode(fp.dark)),fp.dark);
  Rows out;
  int k=0;
  const int winner=r.result==int(Result::Team0Wins) ? 0 : r.result==int(Result::Team1Wins) ? 1 : -1;
  for (size_t t=0;t<r.moves.size() && s.result==Result::Ongoing;++t) {
    const Move played=r.moves[t];
    if (t%stride==0) {
      const int v=s.to_move;
      const auto& h=seats[v].history;
      auto root=fp.root(h,seats[v].trace);
      if (const auto* b=hv3_belief()) {
        const auto prior=fp.dark ? do2::predict(h,fp.prior) : fp.prior.predict(h);
        b->apply(root,h,seats[v].trace,prior,fp.dark);
      }
      Search js{fp.policy.cfg,judge,v,team_of(v),fp.dark};
      js.record_roots=true;
      const auto best=js.choose(root);
      const float pos_id=float(r.index*1000+k++);
      std::vector<float> row(kPosCols2,0.f);
      const float final=winner<0 ? .5f : float(winner==team_of(v));
      const float head[8]={pos_id,float(r.index),float(t),float(v),float(fp.dark),float(js.roots_out.size()),float(best.value),final};
      std::copy(head,head+8,row.begin());
      encode_nodes2(root,h,seats[v].trace,row.data()+8);
      encode_globals2(root,h,row.data()+8+kNodes*kNodeF2);
      out.pos.insert(out.pos.end(),row.begin(),row.end());
      const auto& rot=Rotation::get().rot[v];
      for (const auto& c:js.roots_out) {
        const auto odds=combat(root,c.move,panel.cfg.rules);
        const float cand[kCandCols2]={pos_id,float(rot[c.move.from]),float(rot[c.move.to]),float(c.score),float(c.depth),
                                      float(c.move==best.move),float(c.capture),float(c.move==played),odds[0],odds[1],odds[2],odds[3],odds[4],0,0,0};
        out.cand.insert(out.cand.end(),cand,cand+kCandCols2);
      }
    }
    const auto e=step(s,played,panel.cfg.rules);
    for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(fp.dark)),e.move,e.outcome,fp.policy);
  }
  return out;
}

int run(int argc,char** argv) {
  expect_value(argc==9,"dir dark begin end stride workers pos.f32 cand.f32");
  const Panel panel;
  const bool dark=std::stoi(argv[2])!=0;
  const FrozenParts fp(panel,dark);
  Options judge=fp.policy.options;
  judge.cap=4000; judge.depth=10; judge.width=3; judge.roots=8; judge.reduce=0;  // same-depth labels
  const int begin=std::stoi(argv[3]),end=std::stoi(argv[4]),stride=std::stoi(argv[5]),workers=std::stoi(argv[6]);
  std::ofstream pos(argv[7],std::ios::binary),cand(argv[8],std::ios::binary);
  std::deque<std::future<Rows>> active;
  int next=begin;
  long long np=0,nc=0,games=0,missing=0;
  while (true) {
    while (int(active.size())<workers && next<end) {
      const auto file=Record::path(argv[1],dark,next++);
      if (!std::filesystem::exists(file)) { ++missing; continue; }
      active.push_back(std::async(std::launch::async,[&,file] { return dump_game(panel,fp,judge,Record::load(file),stride); }));
    }
    if (active.empty()) break;
    const auto x=active.front().get();
    active.pop_front();
    pos.write(reinterpret_cast<const char*>(x.pos.data()),std::streamsize(x.pos.size()*sizeof(float)));
    cand.write(reinterpret_cast<const char*>(x.cand.data()),std::streamsize(x.cand.size()*sizeof(float)));
    np+=x.pos.size()/kPosCols2; nc+=x.cand.size()/kCandCols2; ++games;
  }
  std::cout<<"{\"games\":"<<games<<",\"missing_files\":"<<missing<<",\"positions\":"<<np<<",\"candidates\":"<<nc<<",\"pos_cols\":"<<kPosCols2<<",\"cand_cols\":"<<kCandCols2<<"}"<<std::endl;
  return 0;
}
} // namespace hv2

int main(int argc,char** argv) {
  try { return hv2::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
