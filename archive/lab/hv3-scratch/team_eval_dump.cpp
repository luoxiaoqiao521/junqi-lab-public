// Offline gate for a learned team evaluation: at sampled decisions, the viewer's root belief Position,
// HV1's hand evaluation and team-synergy features; label = the viewer's team won (referee side).
// Usage: team_eval_dump <dir> <dark> <begin> <end> <stride> <workers> <out.f32>
#include "record.h"
#include "frozen_parts.h"
#include <deque>
#include <future>

namespace hv2 {
constexpr int kTeamCols=48;

// Attack features against one seat's HQs from pieces of the other team, and defence features of that seat.
inline void seat_features(const Position& p,int seat,std::array<float,kTeamCols>& f,int& k) {
  const auto& dist=v5::detail::move_dist();
  double force=0,strong=0,engineer=0,bomb=0,near1=0,mines=0,guards=0,flag_left=0;
  const int h0=bd1::hq(seat,0),h1=bd1::hq(seat,1);
  for (int n=0;n<kNodes;++n) {
    const int s=p.board.seat_at[n];
    if (s<0) continue;
    const auto& r=p.at(n);
    const int d=std::min(int(dist.piece[n][h0]),int(dist.piece[n][h1]));
    const int de=std::min(int(dist.engineer[n][h0]),int(dist.engineer[n][h1]));
    if (team_of(s)!=team_of(seat)) {
      const double mov=1-r[Flag]-r[Mine];
      if (d<=3) force+=mov*(4-d)/3.;
      if (d<=2) strong+=r[Regiment]+r[Brigade]+r[Division]+r[Corps]+r[Marshal];
      if (de<=3) engineer+=r[Engineer];
      if (d<=3) bomb+=r[Bomb];
      if (d<=1) near1+=mov;
    } else if (s==seat) {
      if (d==1) { mines+=r[Mine]; guards+=1-r[Mine]-r[Flag]; }
      if (n==h0 || n==h1) flag_left+=r[Flag];
    }
  }
  for (double x:{force,strong,engineer,bomb,near1,mines,guards,double(p.board.out[seat]),flag_left,
                 double(p.board.flag_revealed[seat])}) f[k++]=float(x);
}

inline std::vector<float> game_rows(const Panel& panel,const FrozenParts& fp,const Record& r,int stride) {
  const auto d=panel.deal(r.split,r.index);
  State s;
  init_state(s,d.ranks,d.first,panel.cfg.rules);
  std::vector<Seat> seats;
  seats.reserve(kSeats);
  for (int j=0;j<kSeats;++j) seats.emplace_back(observe(s,j,mode(fp.dark)),fp.dark);
  std::vector<float> out;
  const int winner=r.result==int(Result::Team0Wins) ? 0 : r.result==int(Result::Team1Wins) ? 1 : -1;
  for (size_t t=0;t<r.moves.size() && s.result==Result::Ongoing;++t) {
    if (t%stride==0) {
      const int v=s.to_move,team=team_of(v);
      const auto root=fp.root(seats[v].history,seats[v].trace);
      std::array<float,kTeamCols> f{};
      int k=0;
      for (double x:{double(r.index),double(t),double(v),double(winner<0 ? 2 : winner==team),
                     do1::evaluate(root,team,fp.policy.cfg,false)}) f[k++]=float(x);
      // own seat, partner seat, then the two enemy seats (lower index first)
      for (int seat:{v,v^2,(v+1)%4,(v+3)%4}) seat_features(root,seat,f,k);
      expect_value(k<=kTeamCols,"team width");
      out.insert(out.end(),f.begin(),f.end());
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
  int next=begin;
  long long rows=0;
  while (true) {
    while (int(active.size())<workers && next<end) {
      const auto file=Record::path(argv[1],dark,next++);
      if (!std::filesystem::exists(file)) continue;
      active.push_back(std::async(std::launch::async,[&,file] { return game_rows(panel,fp,Record::load(file),stride); }));
    }
    if (active.empty()) break;
    const auto x=active.front().get();
    active.pop_front();
    out.write(reinterpret_cast<const char*>(x.data()),std::streamsize(x.size()*sizeof(float)));
    rows+=x.size()/kTeamCols;
  }
  std::cout<<"{\"rows\":"<<rows<<"}"<<std::endl;
  return 0;
}
} // namespace hv2

int main(int argc,char** argv) {
  try { return hv2::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
