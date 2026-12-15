// Per-move evidence rows (referee side): for every move, the change in the mover's public trace
// footprint as seen by an enemy observer, plus context; label = mover's true rank. The piece is
// keyed by (seat, origin) so evidence can be summed per piece. Observation-only features.
// Usage: move_dump <dir> <dark> <begin> <end> <workers> <out.f32>
#include "record.h"
#include "frozen_parts.h"
#include <deque>
#include <future>

namespace hv2 {
constexpr int kMoveCols=80;

inline void put_delta(std::array<float,kMoveCols>& f,int& k,const Row& a,const Row& b) {
  for (int r=Engineer;r<RankCount;++r) f[k++]=float(b[r]-a[r]);
}

inline std::vector<float> moves(const Panel& panel,const FrozenParts& fp,const Record& r) {
  const auto d=panel.deal(r.split,r.index);
  State s;
  init_state(s,d.ranks,d.first,panel.cfg.rules);
  std::vector<Seat> seats;
  seats.reserve(kSeats);
  for (int j=0;j<kSeats;++j) seats.emplace_back(observe(s,j,mode(fp.dark)),fp.dark);
  std::vector<float> out;
  for (size_t t=0;t<r.moves.size();++t) {
    const Move m=r.moves[t];
    const int actor=s.to_move,o=(actor+1)%kSeats;
    const auto before=seats[o].trace.at[m.from];
    const int origin=seats[o].history.shared.origin[m.from],rank=s.rank_at[m.from],ply=s.ply;
    const auto e=step(s,m,panel.cfg.rules);
    for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(fp.dark)),e.move,e.outcome,fp.policy);
    const bool alive=e.outcome==Outcome::Move || e.outcome==Outcome::AttackerWins;
    const auto after=alive ? seats[o].trace.at[m.to] : before;
    std::array<float,kMoveCols> f{};
    int k=0;
    const auto& on=Board::get().node(origin>=0 ? origin : m.from);
    for (double x:{double(r.index),double(ply),double(actor),double(on.r*100+on.c),double(rank),double(int(e.outcome)),
                   double(before.moves),double(after.attack_value-before.attack_value),double(after.threat-before.threat),
                   double(after.delta-before.delta),double(after.mobility-before.mobility),double(after.bomb-before.bomb),
                   double(after.mine-before.mine),double(after.surprise-before.surprise)}) f[k++]=float(x);
    const auto& a=Board::get().node(m.from);
    const auto& b=Board::get().node(m.to);
    for (double x:{double(a.gr),double(a.gc),double(b.gr),double(b.gc),double(std::abs(a.gr-b.gr)+std::abs(a.gc-b.gc)),
                   double(a.rail && b.rail),double(b.seat==actor),double(b.kind)}) f[k++]=float(x);
    put_delta(f,k,before.chosen,after.chosen);
    put_delta(f,k,before.regret,after.regret);
    put_delta(f,k,before.gap,after.gap);
    put_delta(f,k,before.selection,after.selection);
    put_delta(f,k,before.support,after.support);
    put_delta(f,k,before.favored,after.favored);
    expect_value(k<=kMoveCols,"move width");
    out.insert(out.end(),f.begin(),f.end());
    if (s.result!=Result::Ongoing) break;
  }
  return out;
}

int run(int argc,char** argv) {
  expect_value(argc==7,"dir dark begin end workers out");
  const Panel panel;
  const bool dark=std::stoi(argv[2])!=0;
  const FrozenParts fp(panel,dark);
  const int begin=std::stoi(argv[3]),end=std::stoi(argv[4]),workers=std::stoi(argv[5]);
  std::ofstream out(argv[6],std::ios::binary);
  std::deque<std::future<std::vector<float>>> active;
  int next=begin,games=0;
  long long rows=0;
  while (true) {
    while (int(active.size())<workers && next<end) {
      const auto file=Record::path(argv[1],dark,next++);
      if (!std::filesystem::exists(file)) continue;
      active.push_back(std::async(std::launch::async,[&,file] { return moves(panel,fp,Record::load(file)); }));
    }
    if (active.empty()) break;
    const auto x=active.front().get();
    active.pop_front();
    out.write(reinterpret_cast<const char*>(x.data()),std::streamsize(x.size()*sizeof(float)));
    rows+=x.size()/kMoveCols; ++games;
  }
  std::cout<<"{\"games\":"<<games<<",\"rows\":"<<rows<<",\"cols\":"<<kMoveCols<<"}"<<std::endl;
  return 0;
}
} // namespace hv2

int main(int argc,char** argv) {
  try { return hv2::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
