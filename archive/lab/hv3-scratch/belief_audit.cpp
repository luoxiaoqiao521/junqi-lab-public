// Diagnosis only: accuracy of HV1's root beliefs about hidden pieces, by category and phase.
// Usage: belief_audit <dir> <dark> <begin> <end>
#include "record.h"
#include "frozen_parts.h"

namespace hv2 {
struct Cell { double loss=0,top=0,mass=0; long long n=0; };

int run(int argc,char** argv) {
  expect_value(argc==5,"dir dark begin end");
  const Panel panel;
  const bool dark=std::stoi(argv[2])!=0;
  const FrozenParts fp(panel,dark);
  // category: 0 flag, 1 mine/bomb, 2 engineer, 3 platoon-battalion, 4 regiment-brigade, 5 division+; x enemy/partner; x phase
  Cell cell[6][2][3];
  const auto category=[](int r) { return r==Flag ? 0 : r==Mine || r==Bomb ? 1 : r==Engineer ? 2 :
                                         r<=Battalion ? 3 : r<=Brigade ? 4 : 5; };
  for (int i=std::stoi(argv[3]);i<std::stoi(argv[4]);++i) {
    const auto file=Record::path(argv[1],dark,i);
    if (!std::filesystem::exists(file)) continue;
    const auto r=Record::load(file);
    const auto d=panel.deal(r.split,r.index);
    State s;
    init_state(s,d.ranks,d.first,panel.cfg.rules);
    std::vector<Seat> seats;
    for (int j=0;j<kSeats;++j) seats.emplace_back(observe(s,j,mode(dark)),dark);
    for (size_t t=0;t<r.moves.size();++t) {
      if (t%4==0) {
        const int v=s.to_move;
        const auto root=fp.root(seats[v].history,seats[v].trace);
        const int phase=t<60 ? 0 : t<160 ? 1 : 2;
        for (int n=0;n<kNodes;++n) {
          const int seat=s.seat_at[n];
          if (seat<0 || seat==v || (!dark && seat==(v^2))) continue;
          const auto& row=root.at(n);
          const int truth=s.rank_at[n];
          auto& c=cell[category(truth)][seat==(v^2)][phase];
          c.loss+=-std::log(std::max(row[truth],1e-9));
          c.mass+=row[truth];
          c.top+=std::max_element(row.begin(),row.end())-row.begin()==truth;
          ++c.n;
        }
      }
      const auto e=step(s,r.moves[t],panel.cfg.rules);
      for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(dark)),e.move,e.outcome,fp.policy);
    }
  }
  const char* names[6]={"flag","mine_bomb","engineer","platoon_battalion","regiment_brigade","division_plus"};
  for (int c=0;c<6;++c) for (int who=0;who<2;++who) for (int ph=0;ph<3;++ph) {
    const auto& x=cell[c][who][ph];
    if (!x.n) continue;
    std::cout<<"{\"cat\":\""<<names[c]<<"\",\"who\":\""<<(who ? "partner" : "enemy")<<"\",\"phase\":"<<ph
             <<",\"n\":"<<x.n<<",\"logloss\":"<<x.loss/x.n<<",\"p_true\":"<<x.mass/x.n<<",\"top1\":"<<x.top/x.n<<"}"<<std::endl;
  }
  return 0;
}
} // namespace hv2

int main(int argc,char** argv) {
  try { return hv2::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
