#pragma once
#include "evidence.h"
#include <array>
#include <cmath>

namespace jq {
using RankProbabilities=std::array<double,RankCount>;

class OpeningPrior {
  std::array<RankProbabilities,kNodes> weights_{};
public:
  using Counts=std::array<std::array<int,RankCount>,kPiecesPerSeat>;
  OpeningPrior(const Counts& counts,int alpha) {
    expect_value(alpha>0,"opening prior smoothing must be positive");
    for (int slot=0;slot<kPiecesPerSeat;++slot) {
      const int origin=layout_slot_node(0,slot);
      int stock=0;
      for (int rank=Flag;rank<RankCount;++rank)
        if (deployment_rank_allowed(origin,rank)) stock+=kRankCount[rank];
      RankProbabilities weights{};
      for (int rank=Flag;rank<RankCount;++rank) {
        const bool allowed=deployment_rank_allowed(origin,rank);
        expect_value(counts[slot][rank]>=0 && (allowed || counts[slot][rank]==0),"invalid opening count");
        if (allowed) weights[rank]=counts[slot][rank]+double(alpha)*kRankCount[rank]/stock;
      }
      for (int seat=0;seat<kSeats;++seat) weights_[layout_slot_node(seat,slot)]=weights;
    }
  }

  bool supports(int node) const {
    return node>=0 && node<kNodes && Board::get().node(node).seat>=0 &&
           Board::get().node(node).kind!=NodeKind::Camp;
  }

  RankProbabilities conditioned(int node,unsigned mask) const {
    expect_value(supports(node) && mask!=0 && !(mask&~all_evidence_ranks),"invalid opening prior query");
    RankProbabilities p{};
    double total=0;
    for (int rank=Flag;rank<RankCount;++rank) if (mask&(1u<<rank)) {
      p[rank]=weights_[node][rank];
      expect_value(p[rank]>0,"opening prior has zero mass for a compatible rank");
      total+=p[rank];
    }
    for (auto& value:p) value/=total;
    return p;
  }
};
}
