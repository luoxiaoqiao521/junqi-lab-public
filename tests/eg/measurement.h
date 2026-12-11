#pragma once
#include "../../sim/config.h"
#include "../../sim/tactical_search.h"
#include "../../sim/visible_terminal.h"
#include "../../belief/inventory.h"

namespace jq::endgame_play {

struct Limits {
  uint64_t oracle_nodes;
  uint64_t tactical_nodes;
  int max_distance;
};

inline Limits parse_limits(const Json& data) {
  const int oracle=data.at("oracle_nodes").integer();
  const int tactical=data.at("tactical_nodes").integer();
  const int depth=data.at("max_distance").integer();
  expect_value(data.at("schema_version").integer()==1 && oracle>0 && oracle<=2000000 &&
               tactical>0 && tactical<=250000 && (depth==0 || depth==3 || depth==5 || depth==8),
               "invalid EG proof limits");
  return {static_cast<uint64_t>(oracle),static_cast<uint64_t>(tactical),depth};
}

inline int live_count(const Observation& view) {
  return static_cast<int>(std::count_if(std::begin(view.seats),std::end(view.seats),
                                        [](int seat){return seat>=0;}));
}

// For four-dark, mask even the mover's own ranks and use only the public ledger.
inline Observation public_projection(Observation view) {
  view.viewer=kNone;
  for (int node=0;node<kNodes;++node) {
    const int seat=view.seat_at(node);
    if (seat<0 || view.rank_at(node)!=Flag || !(view.revealed_flags&(1u<<seat)))
      view.ranks[node]=Unknown;
  }
  return view;
}

inline std::optional<State> singleton_board(Observation view,const OpeningMarks& marks) {
  for (int node=0;node<kNodes;++node) {
    if (view.seat_at(node)<0 || view.rank_at(node)!=Unknown) continue;
    const auto mask=compatible_rank_mask(view,marks,node)&all_evidence_ranks;
    if (!mask || (mask&(mask-1))) return {};
    for (int rank=Flag;rank<RankCount;++rank)
      if (mask==(1u<<rank)) view.ranks[node]=static_cast<int8_t>(rank);
  }
  return visible_terminal_board(view);
}

inline bool oracle_eligible(const State& board,const Rules& rules,int count) {
  return count<=review_endgame::oracle_pieces && rules.no_progress_limit>0 &&
         board.ply+(count+1ll)*rules.no_progress_limit<rules.truncation_cap;
}

inline int level(int distance) {
  return distance<2 || distance>8 ? -1 : distance<=3 ? 1 : distance<=5 ? 2 : 3;
}

inline int horizon(int tier) {
  constexpr int depths[]={0,3,5,8};
  return depths[tier];
}

inline int winner_sign(const State& board) {
  return team_of(board.to_move,board.match)==0 ? 1 : -1;
}

inline bool proven_win(const tactical::Analysis& result,int sign) {
  return result.value==sign && result.terminal_distance.has_value();
}
}
