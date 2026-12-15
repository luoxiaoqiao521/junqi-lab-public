// Diagnosis/training data: per hidden piece at sampled decision points, HV1's
// belief rows, the public trace of that piece, seat-relative context and the
// finished-game label. Features come from the viewer's own History only.
// Usage: probe_dump <dir> <dark> <begin> <end> <stride> <workers> <out.f32>
#include "record.h"
#include "frozen_parts.h"
#include <deque>
#include <future>

namespace hv2 {
constexpr int kCols=160;

inline float pct(const std::vector<double>& xs,double x) {
  if (xs.size()<2) return .5f;
  int below=0;
  for (double y:xs) below+=y<x;
  return float(below)/float(xs.size()-1);
}

inline void piece_row(std::vector<float>& out,int game,const State& s,const Seat& seat,const Position& root,
                      const Position& prior,int n,int rel,bool dark,const std::vector<int>& peers) {
  const auto& h=seat.history;
  const auto& v=h.view;
  const auto& t=seat.trace.at[n];
  std::array<float,kCols> f{};
  int k=0;
  auto put=[&](double x) { f[k++]=float(x); };
  put(game); put(v.ply); put(v.viewer); put(rel); put(s.rank_at[n]); put(dark);
  for (int r=0;r<RankCount;++r) put(root.at(n)[r]);
  for (int r=0;r<RankCount;++r) put(prior.at(n)[r]);
  const double turns=std::max(t.moves,1);
  for (double x:{double(t.moves),double(t.hits),double(t.defences),double(t.first),
                 double(t.last<0 ? -1 : v.ply-t.last),double(t.waiting),t.attack_value,t.bomb,t.mine,t.threat,
                 t.delta,t.mobility/turns,double(t.quiet),t.surprise,t.attack_strength}) put(x);
  const int seat_of=v.seat_at(n),origin=h.shared.origin[n];
  const auto& now=Board::get().node(n);
  const auto& from=Board::get().node(origin>=0 ? origin : n);
  const auto& m=v5::detail::move_dist().piece;
  int distance=99;
  for (int e=team_of(seat_of)^1;e<kSeats;e+=2) for (int j=0;j<2;++j) distance=std::min(distance,int(m[n][bd1::hq(e,j)]));
  for (double x:{double(from.r),double(from.c),double(now.r),double(now.rail),double(now.kind),
                 double(now.seat==seat_of),double(distance),double(h.shared.moved[n])}) put(x);
  for (int r=Engineer;r<RankCount;++r) put(t.selection[r]+t.omission[r]);
  for (const Row* a:{&t.chosen,&t.regret,&t.gap,&t.missed,&t.high,&t.loss_law,&t.win_law,&t.support})
    for (int r=Engineer;r<RankCount;++r) put((*a)[r]);
  for (int r=0;r<RankCount;++r) put(t.defend[r]);
  std::vector<double> mv,av,hv,pm;
  double moved=0,oth[3]{},exp3[3]{};
  for (int q:peers) {
    const auto& u=seat.trace.at[q];
    mv.push_back(u.moves); av.push_back(u.attack_value); hv.push_back(u.hits); pm.push_back(root.at(q)[Marshal]+root.at(q)[Corps]+root.at(q)[Division]);
    moved+=h.shared.moved[q];
    for (int j=0;j<3;++j) {
      exp3[j]+=root.at(q)[Division+j];
      if (q!=n) oth[j]=std::max(oth[j],root.at(q)[Division+j]);
    }
  }
  const double top=root.at(n)[Marshal]+root.at(n)[Corps]+root.at(n)[Division];
  for (double x:{double(peers.size()),moved,double(pct(mv,t.moves)),double(pct(av,t.attack_value)),
                 double(pct(hv,t.hits)),double(pct(pm,top)),exp3[0],exp3[1],exp3[2],oth[0],oth[1],oth[2]}) put(x);
  expect_value(k<=kCols-2,"probe width");
  f[kCols-2]=float(seat_of);
  out.insert(out.end(),f.begin(),f.end());
}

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
      const int v=s.to_move;
      const auto& seat=seats[v];
      const auto& h=seat.history;
      const auto root=fp.root(h,seat.trace);
      const auto prior=fp.dark ? do2::predict(h,fp.prior) : fp.prior.predict(h);
      for (int x=0;x<kSeats;++x) {
        if (x==v || (!fp.dark && x==(v^2))) continue;
        std::vector<int> peers;
        for (int n=0;n<kNodes;++n) if (h.view.seat_at(n)==x && h.view.rank_at(n)==Unknown) peers.push_back(n);
        for (int n:peers) piece_row(out,r.index,s,seat,root,prior,n,x==(v^2) ? 2 : 1,fp.dark,peers);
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
} // namespace hv2

int main(int argc,char** argv) {
  try { return hv2::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
