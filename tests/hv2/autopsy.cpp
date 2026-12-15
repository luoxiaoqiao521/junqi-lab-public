// Diagnosis only (referee side, finished games): for every flag capture, was it
// preventable by the losing team's last decision, and how long was the warning?
// Usage: autopsy <dir> <dark> <begin> <end>
#include "record.h"

namespace hv2 {
struct Tally {
  int captures=0,preventable=0,checked=0,warning[4]{};  // warning: 0-1, 2-4, 5-8, 9+ own-team decisions
};

// After the defender plays m from s, can the next seat (an attacker) capture a flag at once?
inline bool flag_exposed(const State& s,Move m,const Rules& rules) {
  State q=s;
  step(q,m,rules);
  if (q.result!=Result::Ongoing) return false;
  std::vector<Move> replies;
  legal_moves(q,replies);
  for (Move r:replies) {
    State t=q;
    const auto e=step(t,r,rules);
    for (int j=0;j<kSeats;++j) if (e.exit_reason[j]==ExitReason::FlagRemoved && team_of(j)!=team_of(q.to_move)) return true;
  }
  return false;
}

inline void inspect(const Panel& panel,const Record& r,Tally& tally) {
  const auto d=panel.deal(r.split,r.index);
  const auto& rules=panel.cfg.rules;
  std::vector<State> states;
  State s;
  init_state(s,d.ranks,d.first,rules);
  for (Move m:r.moves) {
    states.push_back(s);
    const int piece=s.id_at[m.from];
    const auto e=step(s,m,rules);
    for (int j=0;j<kSeats;++j) {
      if (e.exit_reason[j]!=ExitReason::FlagRemoved || team_of(j)==team_of(states.back().to_move)) continue;
      ++tally.captures;
      const int t=int(states.size())-1;
      // Last decision by the losing team before the capture (the previous ply).
      const auto& before=states[std::max(t-1,0)];
      if (t>=1 && team_of(before.to_move)==team_of(j)) {
        ++tally.checked;
        std::vector<Move> options;
        legal_moves(before,options);
        for (Move o:options) if (!flag_exposed(before,o,rules)) { ++tally.preventable; break; }
      }
      // Warning: own-team decisions while the capturing piece stood within 2 steps of an HQ of seat j.
      int own=0;
      const auto& dist=v5::detail::move_dist();
      for (int u=t;u>=0;--u) {
        int at=-1;
        for (int n=0;n<kNodes;++n) if (states[u].id_at[n]==piece) at=n;
        if (at<0 || std::min(dist.piece[at][bd1::hq(j,0)],dist.piece[at][bd1::hq(j,1)])>2) break;
        own+=team_of(states[u].to_move)==team_of(j);
      }
      ++tally.warning[own<=1 ? 0 : own<=4 ? 1 : own<=8 ? 2 : 3];
    }
  }
}

int run(int argc,char** argv) {
  expect_value(argc==5,"dir dark begin end");
  const Panel panel;
  const bool dark=std::stoi(argv[2])!=0;
  Tally tally;
  int games=0;
  for (int i=std::stoi(argv[3]);i<std::stoi(argv[4]);++i) {
    const auto file=Record::path(argv[1],dark,i);
    if (!std::filesystem::exists(file)) continue;
    inspect(panel,Record::load(file),tally);
    ++games;
  }
  std::cout<<"{\"games\":"<<games<<",\"flag_captures\":"<<tally.captures<<",\"checked_prev_ply\":"<<tally.checked
           <<",\"preventable_prev_ply\":"<<tally.preventable<<",\"warning_0_1\":"<<tally.warning[0]
           <<",\"warning_2_4\":"<<tally.warning[1]<<",\"warning_5_8\":"<<tally.warning[2]
           <<",\"warning_9plus\":"<<tally.warning[3]<<"}"<<std::endl;
  return 0;
}
} // namespace hv2

int main(int argc,char** argv) {
  try { return hv2::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
