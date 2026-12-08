#pragma once
#include "inventory.h"
#include "behaviour.h"

namespace jq {

// Three identical copies is the largest rank stock in the standard layout.
using RemainingCountLaw=std::array<double,4>;
struct SeatRankSummary {
  RankCountRange on_board;
  double expected=0;
  RemainingCountLaw count{};
};

struct SeatPosterior {
  std::array<int,kPiecesPerSeat> nodes{};
  std::array<RankProbabilities,kPiecesPerSeat> independent{}, posterior{};
  std::array<SeatRankSummary,RankCount> ranks{};
  size_t unknown=0;
  bool used_matching_fallback=false;

  double bomb_available() const { return 1-ranks[Bomb].count[0]; }
  double marshal_present() const { return 1-ranks[Marshal].count[0]; }
  double corps_present() const { return 1-ranks[Corps].count[0]; }
  double expected_engineers() const { return ranks[Engineer].expected; }
  const RemainingCountLaw& mines() const { return ranks[Mine].count; }
};

namespace seat_posterior_detail {
using Counts=std::array<int,RankCount>;
using Ranges=std::array<RankCountRange,RankCount>;

inline RankProbabilities local_prior(const OpeningPrior& prior,int origin,int seat,unsigned mask) {
  expect_value(mask!=0,"unknown piece has no compatible ranks");
  if (prior.supports(origin) && Board::get().node(origin).seat==seat) return prior.conditioned(origin,mask);
  RankProbabilities weights{};
  double total=0;
  for (int rank=Flag;rank<RankCount;++rank) if (mask&(1u<<rank)) {
    weights[rank]=kRankCount[rank];
    total+=weights[rank];
  }
  for (auto& value:weights) value/=total;
  return weights;
}

// Partition at most eight rows into rank subsets. Each partition has one
// categorical weight per row, with no multiplicity for identical copies.
class ExactCounts {
  static constexpr unsigned kSubsets=1u<<8;
  using Mass=std::array<double,kSubsets>;
  struct Choice { unsigned rows,count; double weight; };

  std::array<Mass,RankCount+1> prefix_{};
  std::array<std::vector<Choice>,RankCount> choices_{};
  SeatPosterior& seat_;
  const unsigned all_;

  template<class Action> static void subsets(unsigned mask,Action action) {
    for (unsigned subset=mask;;subset=(subset-1)&mask) {
      action(subset);
      if (!subset) break;
    }
  }

  void prepare(int rank,RankCountRange bounds) {
    auto& choices=choices_[rank];
    if (!bounds.maximum) { choices.push_back({0,0,1}); return; }
    Mass weight{};
    std::array<int,kSubsets> counts{};
    weight[0]=1;
    for (size_t row=0;row<seat_.unknown;++row) {
      const unsigned bit=1u<<row;
      const double p=seat_.independent[row][rank];
      if (!p) continue;
      for (unsigned subset=0;subset<bit;++subset) if (weight[subset] && counts[subset]<bounds.maximum) {
        counts[bit|subset]=counts[subset]+1;
        weight[bit|subset]=p*weight[subset];
      }
    }
    for (unsigned subset=0;subset<=all_;++subset)
      if (weight[subset] && counts[subset]>=bounds.minimum)
        choices.push_back({subset,static_cast<unsigned>(counts[subset]),weight[subset]});
  }

  void add_rank(int rank,int known,double normalizer,Mass& suffix) {
    auto& stock=seat_.ranks[rank];
    if (choices_[rank].size()==1 && choices_[rank][0].rows==0) {
      stock.count[known]=1;
      return;
    }
    Mass next{};
    for (const auto& choice:choices_[rank]) {
      const unsigned available=all_^choice.rows;
      double weight=0;
      subsets(available,[&](unsigned used) {
        const double term=suffix[used]*choice.weight;
        next[used|choice.rows]+=term;
        weight+=term*prefix_[rank][available^used];
      });
      const double probability=weight/normalizer;
      stock.count[known+choice.count]+=probability;
      for (size_t row=0;row<seat_.unknown;++row)
        if (choice.rows&(1u<<row)) seat_.posterior[row][rank]+=probability;
    }
    if (stock.on_board.minimum==stock.on_board.maximum) stock.count[stock.on_board.minimum]=1;
    suffix=next;
  }

 public:
  ExactCounts(SeatPosterior& seat,const Ranges& bounds) : seat_(seat),all_((1u<<seat.unknown)-1) {
    prefix_[0][0]=1;
    for (int r=Flag;r<RankCount;++r) {
      prepare(r,bounds[r]);
      if (choices_[r].size()==1 && choices_[r][0].rows==0) { prefix_[r+1]=prefix_[r]; continue; }
      for (const auto& choice:choices_[r]) subsets(all_^choice.rows,[&](unsigned used) {
        prefix_[r+1][used|choice.rows]+=prefix_[r][used]*choice.weight;
      });
    }
  }

  void solve(const Counts& known) {
    const double normalizer=prefix_[RankCount][all_];
    expect_value(normalizer>0,"no compatible seat posterior");
    Mass suffix{};
    suffix[0]=1;
    for (int rank=RankCount-1;rank>=Flag;--rank) add_rank(rank,known[rank],normalizer,suffix);
    for (size_t row=0;row<seat_.unknown;++row) {
      auto& weights=seat_.posterior[row];
      const auto positive=[](double value) { return value>0; };
      if (std::count_if(weights.begin(),weights.end(),positive)==1)
        *std::find_if(weights.begin(),weights.end(),positive)=1;
    }
  }
};

inline void normalize_rows(SeatPosterior& seat,RankProbabilities& totals) {
  totals.fill(0);
  for (size_t row=0;row<seat.unknown;++row) {
    auto& weights=seat.posterior[row];
    double sum=0;
    for (double value:weights) sum+=value;
    expect_value(sum>0,"seat posterior normalization lost row support");
    for (int rank=Flag;rank<RankCount;++rank) totals[rank]+=(weights[rank]/=sum);
  }
}

inline bool project_intervals(SeatPosterior& seat,const Ranges& bounds) {
  seat.posterior=seat.independent;
  for (auto& row:seat.posterior) for (int r=Flag;r<RankCount;++r)
    if (!bounds[r].maximum) row[r]=0;
  RankProbabilities correction;
  correction.fill(1);
  for (int iteration=0;iteration<256;++iteration) {
    RankProbabilities totals{};
    normalize_rows(seat,totals);
    bool feasible=true;
    for (int r=Flag;r<RankCount;++r) {
      const double clamped=std::clamp(totals[r],double(bounds[r].minimum),double(bounds[r].maximum));
      feasible&=std::abs(clamped-totals[r])<=1e-9;
    }
    if (feasible) return true;
    // KL Dykstra projection onto bounded column sums. Row corrections
    // cancel at the next row normalization, so only column corrections remain.
    for (int r=Flag;r<RankCount;++r) if (totals[r]>0) {
      const double corrected=totals[r]*correction[r];
      const double target=std::clamp(corrected,double(bounds[r].minimum),double(bounds[r].maximum));
      const double multiplier=target/totals[r];
      correction[r]=corrected/target;
      for (size_t row=0;row<seat.unknown;++row) seat.posterior[row][r]*=multiplier;
    }
  }
  return false;
}

inline void match_supported(SeatPosterior& seat,const SeatRankInventory& inventory,
                            const std::array<size_t,kPiecesPerSeat>& rows) {
  const size_t pieces=inventory.live+inventory.lost;
  auto witness=inventory.matching;
  expect_value(witness.match(pieces),"no matching seat posterior support");
  const auto supports=witness.supported_ranks();
  std::array<int,kPiecesPerSeat> unknown_row;
  unknown_row.fill(kNone);
  for (size_t i=0;i<seat.unknown;++i) unknown_row[rows[i]]=static_cast<int>(i);
  seat.posterior={};
  seat.used_matching_fallback=true;
  double total=0;
  // Mix one feasible witness per supported edge, weighted by that edge's
  // independent probability. This retains support on degenerate boundaries.
  for (size_t i=0;i<seat.unknown;++i) for (int r=Flag;r<RankCount;++r) {
    if (!(supports[rows[i]]&(1u<<r))) continue;
    auto pinned=inventory.matching;
    pinned.allowed[rows[i]]=1u<<r;
    expect_value(pinned.match(pieces),"unsupported seat posterior witness");
    const auto weight=seat.independent[i][r];
    total+=weight;
    Counts live{};
    for (int slot=0;slot<kPiecesPerSeat;++slot) {
      const int piece=pinned.piece_for_slot[slot], rank=pinned.slot_rank[slot];
      if (piece<0 || static_cast<size_t>(piece)>=inventory.live) continue;
      ++live[rank];
      if (unknown_row[piece]!=kNone) seat.posterior[unknown_row[piece]][rank]+=weight;
    }
    for (int rank=Flag;rank<RankCount;++rank) seat.ranks[rank].count[live[rank]]+=weight;
  }
  expect_value(total>0,"no positive seat posterior witness");
  for (auto& row:seat.posterior) for (double& p:row) p/=total;
  for (auto& summary:seat.ranks) for (double& p:summary.count) p/=total;
}

// A log-linear tilt of a uniform count law over the hard interval. This
// matches the projected mean while making no further dependence assumption.
inline RemainingCountLaw count_law(RankCountRange bounds,double mean) {
  RemainingCountLaw result{};
  const auto lo=bounds.minimum, hi=bounds.maximum;
  if (mean<=lo+1e-9 || mean>=hi-1e-9) {
    result[mean<=lo+1e-9 ? lo : hi]=1;
    return result;
  }
  double left=-24,right=24;
  for (int iteration=0;iteration<40;++iteration) {
    const auto tilt=(left+right)/2;
    double mass=0,moment=0;
    for (int k=lo;k<=hi;++k) {
      result[k]=std::exp(tilt*(k-(tilt<0?lo:hi)));
      mass+=result[k];
      moment+=k*result[k];
    }
    for (int k=lo;k<=hi;++k) result[k]/=mass;
    if (moment/mass<mean) left=tilt;
    else right=tilt;
  }
  return result;
}
}

inline SeatPosterior seat_posterior(const Observation& view,const OpeningMarks& marks,
                                    int seat,const OpeningPrior& prior,
                                    const BehaviourEvidence* behaviour=nullptr) {
  using namespace seat_posterior_detail;
  const SeatRankInventory inventory(view,marks,seat);
  SeatPosterior result;
  Counts known{};
  Ranges bounds{};
  std::array<size_t,kPiecesPerSeat> rows{};
  for (size_t i=0;i<inventory.live;++i) {
    const int node=inventory.nodes[i], rank=view.rank_at(node);
    if (rank!=Unknown) { ++known[rank]; continue; }
    rows[result.unknown]=i;
    result.nodes[result.unknown]=node;
    auto& weights=result.independent[result.unknown++];
    weights=local_prior(prior,marks.origin[node],seat,inventory.matching.allowed[i]);
    if (behaviour) behaviour->condition(node,weights);
  }
  for (int r=Flag;r<RankCount;++r) {
    const auto hard=result.unknown ? category_rank_count(inventory,r,0,inventory.live)
                                  : RankCountRange{known[r],known[r]};
    result.ranks[r].on_board=hard;
    bounds[r]={hard.minimum-known[r],hard.maximum-known[r]};
  }
  if (result.unknown<=8) ExactCounts(result,bounds).solve(known);
  else if (!project_intervals(result,bounds)) match_supported(result,inventory,rows);
  for (int rank=Flag;rank<RankCount;++rank) {
    auto& summary=result.ranks[rank];
    summary.expected=known[rank];
    for (size_t row=0;row<result.unknown;++row) summary.expected+=result.posterior[row][rank];
    if (result.unknown>8 && !result.used_matching_fallback)
      summary.count=count_law(summary.on_board,summary.expected);
  }
  return result;
}
}
