// Referee-side training rows for the HV3 belief: per hidden piece at sampled
// decision points, belief.h's observation-only features plus the finished-game
// label. Labels never reach a player.
// Usage: dump <dir> <dark> <begin> <end> <stride> <workers> <out.f32>
//   records are read from data/derived/hv2/<dir>/ (tests/hv2/record.h)
#include "belief.h"
#include "../hv2/record.h"
#include <deque>
#include <future>

namespace hv3 {
inline std::vector<float> dump(const Panel& panel,const FrozenParts& fp,const Record& r,int stride) {
  const auto d=panel.deal(r.split,r.index);
  State s;
  init_state(s,d.ranks,d.first,panel.cfg.rules);
  std::vector<Seat> seats;
  seats.reserve(kSeats);
  for (int j=0;j<kSeats;++j) seats.emplace_back(observe(s,j,mode(fp.dark)),fp.dark);
  std::vector<float> out;
  for (size_t t=0;t<r.moves.size();++t) {
    if (t%stride==0 && s.result==Result::Ongoing) {
      const auto& seat=seats[s.to_move];
      const auto& h=seat.history;
      const int v=h.view.viewer;
      const auto root=fp.root(h,seat.trace);
      const auto prior=fp.dark ? do2::predict(h,fp.prior) : fp.prior.predict(h);
      for (int x=0;x<kSeats;++x) {
        if (x==v || (!fp.dark && x==(v^2))) continue;
        std::vector<int> peers;
        for (int n=0;n<kNodes;++n) if (h.view.seat_at(n)==x && h.view.rank_at(n)==Unknown) peers.push_back(n);
        for (int n:peers) {
          auto f=piece_features(h,seat.trace,root,prior,n,x==(v^2) ? 2 : 1,fp.dark,peers);
          f[0]=float(r.index); f[4]=float(s.rank_at[n]);
          out.insert(out.end(),f.begin(),f.end());
        }
      }
    }
    const auto e=step(s,r.moves[t],panel.cfg.rules);
    for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(fp.dark)),e.move,e.outcome,fp.policy);
  }
  return out;
}

int run(int argc,char** argv) {
  expect_value(argc==8,"dir dark begin end stride workers out");
  const Panel panel;
  const bool dark=std::stoi(argv[2])!=0;
  const FrozenParts fp(panel,dark);
  const int begin=std::stoi(argv[3]),end=std::stoi(argv[4]),stride=std::stoi(argv[5]),workers=std::stoi(argv[6]);
  std::ofstream out(argv[7],std::ios::binary);
  std::deque<std::future<std::vector<float>>> active;
  int next=begin,games=0;
  long long rows=0;
  while (true) {
    while (int(active.size())<workers && next<end) {
      const auto file=Record::path(argv[1],dark,next++);
      if (!std::filesystem::exists(file)) continue;
      active.push_back(std::async(std::launch::async,[&,file] { return dump(panel,fp,Record::load(file),stride); }));
    }
    if (active.empty()) break;
    const auto x=active.front().get();
    active.pop_front();
    out.write(reinterpret_cast<const char*>(x.data()),std::streamsize(x.size()*sizeof(float)));
    rows+=x.size()/kCols; ++games;
  }
  std::cout<<"{\"games\":"<<games<<",\"rows\":"<<rows<<",\"cols\":"<<kCols<<"}"<<std::endl;
  return 0;
}
} // namespace hv3

int main(int argc,char** argv) {
  try { return hv3::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
