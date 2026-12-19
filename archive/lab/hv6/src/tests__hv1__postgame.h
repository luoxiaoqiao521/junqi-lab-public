#pragma once
#include "panel.h"

namespace hv {
// Only called after the game is over. This second pass is also a full
// native legality and serialization-independent result check. Never emit
// a rank, a move, a layout index, a human identifier or a private event.
struct Consequences {
  int attacked=0,attack_wins=0,attack_losses=0,mutual=0;
  int survived=0,exposed=0,taken=0;
  int early=0,early_hits=0;
  double early_cost=0;

  static void analyze(const v5::Deal& d,int team,const Config& cfg,const std::vector<Move>& moves,
                      int completed_result,Consequences (&totals)[2]) {
    expect_value(completed_result!=int(Result::Ongoing),"diagnosis before completion");
    State s;
    init_state(s,d.ranks,d.first,cfg.rules);
    for (size_t j=0;j<moves.size();++j) {
      const auto m=moves[j];
      expect_value(is_legal(s,m),"illegal replay");
      const int side=int(team_of(s.to_move)!=team);
      auto& w=totals[side];
      const bool early=j<40;
      const int a=s.rank_at[m.from],v=s.rank_at[m.to];
      const auto e=step(s,m,cfg.rules);
      w.early+=early;
      if (e.outcome!=Outcome::Move) {
        ++w.attacked; w.early_hits+=early;
        w.attack_wins+=e.outcome==Outcome::AttackerWins;
        w.attack_losses+=e.outcome==Outcome::DefenderWins;
        w.mutual+=e.outcome==Outcome::BothRemoved;
        if (early && e.outcome!=Outcome::AttackerWins) w.early_cost+=cfg.value.values[a];
        if (early && e.outcome!=Outcome::DefenderWins) totals[1-side].early_cost+=cfg.value.values[v];
      }
      if (j+1<moves.size() && s.seat_at[m.to]==e.seat && team_of(s.to_move)!=team_of(e.seat)) {
        ++w.survived;
        if (moves[j+1].to==m.to) {
          ++w.exposed;
          auto copy=s;
          expect_value(is_legal(copy,moves[j+1]),"invalid observed response");
          const auto reply=step(copy,moves[j+1],cfg.rules);
          w.taken+=reply.outcome==Outcome::AttackerWins || reply.outcome==Outcome::BothRemoved;
        }
      }
    }
    expect_value(int(s.result)==completed_result && s.ply==int(moves.size()),"replay mismatch");
  }
  void print() const {
    std::cout<<"{\"attacks\":"<<attacked<<",\"won\":"<<attack_wins<<",\"lost\":"<<attack_losses
      <<",\"mutual\":"<<mutual<<",\"survived\":"<<survived<<",\"hit_next\":"<<exposed
      <<",\"lost_next\":"<<taken<<",\"early\":"<<early<<",\"early_hits\":"<<early_hits
      <<",\"early_cost\":"<<early_cost<<"}";
  }
};
}
