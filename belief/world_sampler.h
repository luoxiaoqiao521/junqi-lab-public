#pragma once
#include "public_history.h"
#include "seat_posterior.h"
#include "../core/rng.h"

namespace jq {
namespace world_sampler_detail {

inline int draw_rank(const RankProbabilities& weights,unsigned support,Rng& rng) {
  double mass=0;
  for (int rank=Flag;rank<RankCount;++rank) if (support&(1u<<rank)) mass+=weights[rank];
  if (!mass) return Unknown;
  double remaining=static_cast<double>(rng.next()>>11)*0x1p-53*mass;
  int last=Unknown;
  for (int rank=Flag;rank<RankCount;++rank) if ((support&(1u<<rank)) && weights[rank]>0) {
    last=rank;
    if ((remaining-=weights[rank])<0) break;
  }
  return last;
}

struct SeatSampler {
  int seat;
  SeatRankInventory inventory;
  SeatPosterior posterior;

  SeatSampler(const Observation& view,const OpeningMarks& marks,int s,
              const OpeningPrior& prior,const BehaviourEvidence& behaviour)
      : seat(s),inventory(view,marks,s),posterior(seat_posterior(view,marks,s,prior,&behaviour)) {}

  bool fill(Observation& world,const OpeningMarks& marks,const OpeningPrior& prior,
            const BehaviourEvidence& behaviour,Rng& rng) const {
    auto matching=inventory.matching;
    size_t row=0;
    for (size_t piece=0;piece<inventory.live;++piece) {
      const int node=inventory.nodes[piece];
      if (world.rank_at(node)!=Unknown) continue;
      if (!matching.match(inventory.live+inventory.lost)) return false;
      const auto support=matching.supported_ranks()[piece];
      // Conditioning by each previous draw retains the exact law in K1's small-seat domain.
      const auto weights=posterior.unknown<=8 && row>0
          ? seat_posterior(world,marks,seat,prior,&behaviour).posterior[0]
          : posterior.posterior[row];
      const int rank=draw_rank(weights,support,rng);
      if (rank==Unknown) return false;
      world.ranks[node]=static_cast<int8_t>(rank);
      matching.allowed[piece]=1u<<rank;
      ++row;
    }
    return true;
  }
};
}

struct WorldSampling {
  unsigned worlds, attempts, proof_nodes;
};

// The returned observations contain hypotheses. History verification always receives the original view.
inline std::vector<Observation> sample_public_worlds(const Observation& view,const OpeningMarks& actor,
    const PublicEvidenceHistory& history,const OpeningPrior& prior,const BehaviourEvidence& behaviour,
    Rng rng,WorldSampling limits) {
  unsigned hidden=0;
  for (int node=0;node<kNodes;++node)
    if (view.seat_at(node)>=0 && view.rank_at(node)==Unknown) hidden|=1u<<view.seat_at(node);
  if (!hidden) return {view};

  const auto marks=history.for_actor(view,actor);
  std::vector<world_sampler_detail::SeatSampler> seats;
  for (int seat=0;seat<kSeats;++seat)
    if (hidden&(1u<<seat)) seats.emplace_back(view,marks,seat,prior,behaviour);
  std::vector<Observation> worlds;
  worlds.reserve(limits.worlds);
  for (unsigned attempt=0;attempt<limits.attempts && worlds.size()<limits.worlds;++attempt) {
    auto sampled=view;
    if (std::all_of(seats.begin(),seats.end(),[&](const auto& seat) {
      return seat.fill(sampled,marks,prior,behaviour,rng);
    }) && history.check_candidate(view,actor,sampled.ranks,limits.proof_nodes)==CaptureCompatibility::Consistent)
      worlds.push_back(sampled);
  }
  if (worlds.size()!=limits.worlds) worlds.clear();
  return worlds;
}
}
