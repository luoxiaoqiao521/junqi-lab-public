// Compiled against both the C1 tree and the current tree to compare the null-evidence scores.
#include "flag_objective.h"
#include "filter.h"
#include "layout.h"
#include <iostream>

using namespace jq;

int main(int argc, char** argv) {
  if (argc!=2) return 2;
  Rules rules;
  rules.marshal_reveals_flag=std::string(argv[1])=="reveal";
  for (uint64_t seed=12062400;seed<12062408;++seed) {
    Rng opening(seed), policy(mix_seed(seed,1));
    int8_t layouts[kSeats][kPiecesPerSeat]{};
    for (auto& row:layouts) generate_layout(row,opening);
    State state;
    init_state(state,layouts,static_cast<int>(seed%kSeats),rules);
    while (state.result==Result::Ongoing && state.ply<160) {
      const auto view=observe(state,state.to_move);
      FlagObjective objective(view);
      std::vector<Move> moves;
      gen_moves(view,view.viewer,moves);
      for (const auto move:moves) {
        const auto score=objective.score(view,move,rules);
        std::cout<<seed<<' '<<state.ply<<' '<<int(move.from)<<' '<<int(move.to)<<' '
                 <<score.objective<<' '<<score.position<<' '<<score.exposure<<'\n';
      }
      Move move;
      if (!random_move(view,policy,move)) return 1;
      step(state,move,rules);
    }
  }
}
