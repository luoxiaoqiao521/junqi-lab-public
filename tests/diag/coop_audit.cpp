// Referee-side cooperation audit. Counts both captures and mutual removals.
#include "diagnosis.h"

namespace diag {
struct Game {
  int plies=0;
  Result result=Result::Ongoing;
  std::array<int,2*kSeats> captures{},strong{};
  std::array<int,kSeats> exit{},reason{};

  void play(State& state,Move move,const Rules& rules) {
    expect_value(is_legal(state,move),"illegal replay move");
    const int team=team_of(state.to_move),defender=state.seat_at[move.to],rank=state.rank_at[move.to];
    const auto e=step(state,move,rules);
    if (defender>=0 && defender<kSeats && team_of(defender)!=team &&
        (e.outcome==Outcome::AttackerWins || e.outcome==Outcome::BothRemoved)) {
      const int k=team*kSeats+defender;
      ++captures[k];
      strong[k]+=rank>=Division;
    }
    for (int j=0;j<kSeats;++j) if (e.exit_reason[j]!=ExitReason::None && !exit[j]) {
      exit[j]=state.ply;
      reason[j]=int(e.exit_reason[j]);
    }
    plies=state.ply;
    result=state.result;
  }
};

struct Cooperation {
  int games=0,plies=0,simultaneous=0,no_exit=0,first_ply_sum=0;
  std::array<int,4> results{},first_outcomes{};
  std::array<int,2*kSeats> captures{},strong{};
  std::array<int,kSeats> exits{},exit_ply_sum{},first_seat{};
  std::array<int,int(ExitReason::Count)> reasons{};

  void add(const Game& g) {
    ++games;
    plies+=g.plies;
    ++results[int(g.result)-1];
    for (size_t i=0;i<captures.size();++i) {
      captures[i]+=g.captures[i];
      strong[i]+=g.strong[i];
    }
    int first=-1;
    for (int j=0;j<kSeats;++j) if (g.exit[j]) {
      ++exits[j];
      exit_ply_sum[j]+=g.exit[j];
      ++reasons[g.reason[j]];
      if (first<0 || g.exit[j]<g.exit[first]) first=j;
    }
    if (first<0) { ++no_exit; return; }
    if (std::count(g.exit.begin(),g.exit.end(),g.exit[first])>1) { ++simultaneous; return; }
    ++first_seat[first];
    first_ply_sum+=g.exit[first];
    // Perspective of the team opposite the first eliminated seat, regardless of exit reason.
    if (g.result==Result::Draw) ++first_outcomes[1];
    else if (g.result==Result::Truncated) ++first_outcomes[3];
    else ++first_outcomes[(int(g.result)-1)==team_of(first) ? 2 : 0];
  }

  void print() const {
    std::cout<<",\"games\":"<<games<<",\"plies\":"<<plies<<",\"results\":"; array(results);
    std::cout<<",\"cap\":"; array(captures);
    std::cout<<",\"strong\":"; array(strong);
    std::cout<<",\"exits\":"; array(exits);
    std::cout<<",\"exit_ply_sum\":"; array(exit_ply_sum);
    std::cout<<",\"reasons\":"; array(reasons);
    std::cout<<",\"first_seat\":"; array(first_seat);
    std::cout<<",\"first_wdlt\":"; array(first_outcomes);
    std::cout<<",\"first_ply_sum\":"<<first_ply_sum<<",\"simultaneous\":"<<simultaneous
             <<",\"no_exit\":"<<no_exit<<"}\n";
  }
};

void run(Arguments& args) {
  const Range range(args);
  const auto dir=args.take("--dir","h1");
  args.finish();
  const Panel panel;
  Cooperation totals;
  ordered(range.end-range.begin,range.workers,[&](int i) {
    const auto r=record(dir,range.dark,range.begin+i);
    auto state=deal(panel,r.index);
    Game game;
    for (auto m:r.moves) game.play(state,m,panel.cfg.rules);
    complete(state,r);
    return game;
  },[&](const Game& g){ totals.add(g); });
  header("cooperation",range,panel);
  totals.print();
}
} // namespace diag

int main(int argc,char** argv) { return diag::execute(argc,argv,diag::run); }
