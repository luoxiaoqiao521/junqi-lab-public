#pragma once
#include "../sim/opening_prior_file.h"
#include "../sim/public_reply_history.h"

namespace jq {
struct BombOpportunity {
  int roots=0, contact_roots=0, opportunities=0, selected=0, selected_qualified=0;
  int active_bombs=0, active_large=0, opportunity_large=0, comparisons=0;
  double chosen_mass=0, alternative_mass=0, best_mass=0;

  static std::array<bool,kNodes> targets(const Observation& view) {
    std::array<bool,kNodes> reachable{};
    std::vector<Move> legal;
    const int seat=view.viewer;
    for (int node=0;node<kNodes;++node) {
      if (view.seat_at(node)!=seat || view.rank_at(node)!=Bomb) continue;
      legal.clear();
      gen_piece_moves(view,seat,node,legal);
      for (auto move:legal) {
        const int owner=view.seat_at(move.to);
        if (owner>=0 && view.team(owner)!=view.team(seat)) reachable[move.to]=true;
      }
    }
    return reachable;
  }

  void record(const Observation& view, const PublicReplyHistory& history, const OpeningPrior& prior,
              Move move, bool removed_large) {
    ++roots;
    const auto reachable=targets(view);
    const bool bomb=view.rank_at(move.from)==Bomb && reachable[move.to];
    active_bombs+=bomb;
    active_large+=bomb && removed_large;
    if (std::none_of(reachable.begin(),reachable.end(),[](bool value){return value;})) return;
    ++contact_roots;
    const auto support=history.public_support(view);
    double best=0, chosen=0, alt=0;
    int alternatives=0;
    for (int target=0;target<kNodes;++target) if (reachable[target]) {
      const auto posterior=prior.conditioned(support.origin[target],compatible_rank_mask(view,support,target));
      const double mass=posterior[Marshal]+posterior[Corps];
      best=std::max(best,mass);
      if (bomb && target==move.to) chosen=mass;
      else { alt+=mass; ++alternatives; }
    }
    if (best==0) return;
    ++opportunities;
    selected+=bomb;
    selected_qualified+=bomb && chosen>0;
    opportunity_large+=bomb && removed_large;
    if (bomb && alternatives) {
      ++comparisons;
      chosen_mass+=chosen;
      alternative_mass+=alt/alternatives;
      best_mass+=best;
    }
  }

  void print(std::ostream& out) const {
    for (int n:{roots,contact_roots,opportunities,selected,selected_qualified,
                active_bombs,active_large,opportunity_large,comparisons}) out<<' '<<n;
    out<<' '<<chosen_mass<<' '<<alternative_mass<<' '<<best_mass;
  }
};
}
