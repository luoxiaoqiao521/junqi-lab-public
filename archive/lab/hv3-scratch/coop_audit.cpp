// Diagnosis: team cooperation in recorded games (referee side, aggregates only). Per game prints
// winner, first elimination (ply, seat, by which team), captures per (team, enemy seat), and
// the plies at which each seat left the game.
// Usage: coop_audit <dir> <dark> <begin> <end>
#include "record.h"
#include <filesystem>

namespace hv2 {
int run(int argc,char** argv) {
  expect_value(argc==5,"dir dark begin end");
  const Panel panel;
  const bool dark=std::stoi(argv[2])!=0;
  for (int i=std::stoi(argv[3]);i<std::stoi(argv[4]);++i) {
    const auto file=Record::path(argv[1],dark,i);
    if (!std::filesystem::exists(file)) continue;
    const auto r=Record::load(file);
    const auto d=panel.deal(r.split,r.index);
    State s;
    init_state(s,d.ranks,d.first,panel.cfg.rules);
    int captures[2][kSeats]{};      // team -> enemy seat captured from
    int strong[2][kSeats]{};        // captures of division+ pieces
    int out_ply[kSeats]={-1,-1,-1,-1};
    int out_reason[kSeats]{};
    for (const Move m:r.moves) {
      if (s.result!=Result::Ongoing) break;
      const int actor=s.to_move,team=team_of(actor);
      const int defender=s.seat_at[m.to];
      const int drank=defender>=0 ? s.rank_at[m.to] : -1;
      const auto e=step(s,m,panel.cfg.rules);
      if (defender>=0 && defender<kSeats && team_of(defender)!=team &&
          (e.outcome==Outcome::AttackerWins || e.outcome==Outcome::BothRemoved)) {
        ++captures[team][defender];
        strong[team][defender]+=drank>=Division;
      }
      for (int j=0;j<kSeats;++j) if (e.exit_reason[j]!=ExitReason{} && out_ply[j]<0) {
        out_ply[j]=s.ply; out_reason[j]=int(e.exit_reason[j]);
      }
    }
    std::cout<<"{\"game\":"<<i<<",\"result\":"<<int(s.result)<<",\"plies\":"<<s.ply<<",\"out\":[";
    for (int j=0;j<kSeats;++j) std::cout<<(j ? "," : "")<<out_ply[j];
    std::cout<<"],\"reason\":[";
    for (int j=0;j<kSeats;++j) std::cout<<(j ? "," : "")<<out_reason[j];
    std::cout<<"],\"cap\":[";
    for (int t=0;t<2;++t) for (int j=0;j<kSeats;++j) std::cout<<(t||j ? "," : "")<<captures[t][j];
    std::cout<<"],\"strong\":[";
    for (int t=0;t<2;++t) for (int j=0;j<kSeats;++j) std::cout<<(t||j ? "," : "")<<strong[t][j];
    std::cout<<"]}\n";
  }
  return 0;
}
} // namespace hv2

int main(int argc,char** argv) {
  try { return hv2::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
