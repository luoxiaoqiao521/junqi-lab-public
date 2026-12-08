#pragma once
#include "../belief/seat_posterior.h"
#include "../core/state.h"
#include <chrono>
#include <iostream>

namespace k1_replay {
using namespace jq;
constexpr std::array<int,4> plies{40,80,120,160};
inline int checkpoint(int ply) {
  const auto at=std::find(plies.begin(),plies.end(),ply);
  return at==plies.end() ? -1 : static_cast<int>(at-plies.begin());
}

struct Loss {
  int count=0;
  double independent=0,joint=0;
  void record(double old,double next) {
    expect_value(old>0 && next>0,"posterior excluded a scoring label");
    expect_value(old<=1+1e-8 && next<=1+1e-8,"posterior scoring probability exceeds one");
    ++count;
    independent-=std::log(std::min(1.,old));
    joint-=std::log(std::min(1.,next));
  }
  void print() const { std::cout<<' '<<count<<' '<<independent<<' '<<joint; }
};

struct CalibrationBin {
  int n=0;
  double hits=0,mass=0,brier=0;
  void print() const { std::cout<<' '<<n<<' '<<hits<<' '<<mass<<' '<<brier; }
};

using Calibration=std::array<CalibrationBin,10>;
inline void calibrate(Calibration& bins,double p,double label) {
  expect_value(p>=-1e-8 && p<=1+1e-8,"invalid calibrated probability");
  p=std::clamp(p,0.,1.);
  auto& bin=bins[std::min(9,int(10*p))];
  ++bin.n;
  bin.hits+=label;
  bin.mass+=p;
  bin.brier+=(p-label)*(p-label);
}

inline RemainingCountLaw hard_law(RankCountRange bounds) {
  RemainingCountLaw law{};
  for (int k=bounds.minimum;k<=bounds.maximum;++k) law[k]=1./(bounds.maximum-bounds.minimum+1);
  return law;
}

inline void check_posterior(const SeatPosterior& result,const OpeningMarks& marks,
                            const Observation& view,const std::array<int,RankCount>& known) {
  RankProbabilities column{};
  for (size_t row=0;row<result.unknown;++row) {
    double sum=0;
    const unsigned mask=compatible_rank_mask(view,marks,result.nodes[row]);
    for (int r=Flag;r<RankCount;++r) {
      const double value=result.posterior[row][r];
      expect_value(value>=0 && ((mask&(1u<<r)) || value==0),"posterior mask violation");
      sum+=value;
      column[r]+=value;
    }
    expect_value(std::abs(sum-1)<1e-8,"posterior row sum violation");
  }
  for (int r=Flag;r<RankCount;++r) {
    const auto& summary=result.ranks[r];
    const auto bounds=summary.on_board;
    double mass=0,mean=0;
    for (int k=0;k<=3;++k) {
      const double p=summary.count[k];
      expect_value(p>=0 && ((k>=bounds.minimum && k<=bounds.maximum) || p==0),"invalid stock count law");
      mass+=p;
      mean+=k*p;
    }
    expect_value(std::abs(mass-1)<1e-8 && std::abs(mean-summary.expected)<1e-8 &&
                 std::abs(known[r]+column[r]-summary.expected)<1e-8 &&
                 summary.expected>=bounds.minimum-1e-8 && summary.expected<=bounds.maximum+1e-8,
                 "posterior stock interval violation");
  }
}

struct Scoring {
  std::array<bool,4> visited{};
  std::array<std::array<Loss,RankCount>,4> losses{};
  // Presence, count events, and the expected engineer fraction.
  std::array<std::array<Calibration,2>,12> queries{};
  std::array<double,2> engineer_squared{};
  std::array<int64_t,16> timing{};
  std::array<int64_t,4> behaviour_timing{};
  int fallbacks=0, scored_seats=0;
  // Diagnostic only (--seat-posterior-diag): one-vs-rest Brier per rank over all scored pieces,
  // within-seat top-1 hits for Marshal/Corps/Bomb, and the cross-enemy big-piece pick. Arm 0 independent, 1 joint.
  std::array<std::array<std::array<double,2>,RankCount>,4> brier{};
  std::array<int,4> pieces{};
  std::array<std::array<std::array<int,3>,3>,4> top{};  // [index][rank q][n, independent hit, joint hit]
  std::array<std::array<int,3>,4> big{};
  struct BigCandidate { double independent, joint; bool label; };
  std::vector<BigCandidate> view_big;

  void evaluate(const State& truth,const Observation& view,const OpeningMarks& marks,
                const OpeningPrior& prior,int index,const BehaviourEvidence* behaviour=nullptr) {
    visited[index]=true;
    view_big.clear();
    for (int target=0;target<kSeats;++target) {
      const auto start=std::chrono::steady_clock::now();
      const auto result=seat_posterior(view,marks,target,prior);
      timing[index*kSeats+target]=std::chrono::duration_cast<std::chrono::nanoseconds>(
                                  std::chrono::steady_clock::now()-start).count();
      fallbacks+=result.used_matching_fallback;
      std::array<int,RankCount> known{};
      bool occupied=false;
      for (int node=0;node<kNodes;++node)
        if (view.seat_at(node)==target) {
          occupied=true;
          if (view.rank_at(node)!=Unknown) ++known[view.rank_at(node)];
        }
      check_posterior(result,marks,view,known);
      const bool score_target=view.team(target)!=view.team(view.viewer) && occupied;
      if (behaviour) {
        const auto bb_start=std::chrono::steady_clock::now();
        auto adjusted=seat_posterior(view,marks,target,prior,behaviour);
        behaviour_timing[index]+=std::chrono::duration_cast<std::chrono::nanoseconds>(
                                    std::chrono::steady_clock::now()-bb_start).count();
        check_posterior(adjusted,marks,view,known);
        if (score_target) {
          adjusted.independent=result.posterior;
          score(truth,view,adjusted,target,index);
        }
      } else if (score_target) score(truth,view,result,target,index);
    }
    if (std::any_of(view_big.begin(),view_big.end(),[](const BigCandidate& c){return c.label;})) {
      ++big[index][0];
      for (int arm=0;arm<2;++arm) {
        const auto best=std::max_element(view_big.begin(),view_big.end(),[&](const BigCandidate& a,const BigCandidate& b){
          return (arm?a.joint:a.independent)<(arm?b.joint:b.independent);});
        big[index][1+arm]+=best->label;
      }
    }
  }

  void score(const State& truth,const Observation& view,const SeatPosterior& result,int target,int index) {
    ++scored_seats;
    std::array<int,RankCount> actual{};
    for (int node=0;node<kNodes;++node) if (view.seat_at(node)==target) ++actual[truth.rank_at[node]];
    for (size_t row=0;row<result.unknown;++row) {
      const int label=truth.rank_at[result.nodes[row]];
      losses[index][label].record(result.independent[row][label],result.posterior[row][label]);
      ++pieces[index];
      for (int r=Flag;r<RankCount;++r) {
        const double a=result.independent[row][r]-(label==r), b=result.posterior[row][r]-(label==r);
        brier[index][r][0]+=a*a;
        brier[index][r][1]+=b*b;
      }
      view_big.push_back({result.independent[row][Marshal]+result.independent[row][Corps],
                          result.posterior[row][Marshal]+result.posterior[row][Corps],label==Marshal || label==Corps});
    }
    const std::array<int,3> focus{Marshal,Corps,Bomb};
    for (int q=0;q<3;++q) {
      const int r=focus[q];
      bool present=false;
      for (size_t row=0;row<result.unknown;++row) present|=truth.rank_at[result.nodes[row]]==r;
      if (!present) continue;
      ++top[index][q][0];
      for (int arm=0;arm<2;++arm) {
        size_t best=0;
        for (size_t row=1;row<result.unknown;++row)
          if ((arm?result.posterior:result.independent)[row][r]>(arm?result.posterior:result.independent)[best][r]) best=row;
        top[index][q][1+arm]+=truth.rank_at[result.nodes[best]]==r;
      }
    }
    const std::array<int,5> ranks{Bomb,Marshal,Corps,Mine,Engineer};
    for (int q=0;q<int(ranks.size());++q) {
      const int r=ranks[q];
      const auto& summary=result.ranks[r];
      expect_value(actual[r]>=summary.on_board.minimum && actual[r]<=summary.on_board.maximum,
                   "posterior interval excluded scored stock label");
      const auto hard=hard_law(summary.on_board);
      if (q<3) {
        const std::array<double,3> present{result.bomb_available(),result.marshal_present(),result.corps_present()};
        calibrate(queries[q][0],present[q],actual[r]>0);
        calibrate(queries[q][1],1-hard[0],actual[r]>0);
      } else for (int k=0;k<=3;++k) {
        calibrate(queries[(q==3?3:7)+k][0],summary.count[k],actual[r]==k);
        calibrate(queries[(q==3?3:7)+k][1],hard[k],actual[r]==k);
      }
      if (r==Engineer) {
        const double diff=result.expected_engineers()-actual[r];
        const double hard_mean=(summary.on_board.minimum+summary.on_board.maximum)/2.;
        const double ref=hard_mean-actual[r];
        engineer_squared[0]+=diff*diff;
        engineer_squared[1]+=ref*ref;
        calibrate(queries[11][0],result.expected_engineers()/kRankCount[Engineer],
                  double(actual[r])/kRankCount[Engineer]);
        calibrate(queries[11][1],hard_mean/kRankCount[Engineer],double(actual[r])/kRankCount[Engineer]);
      }
    }
  }

  void print_diagnostic(int id,int result,int length,bool behaviour=false) const {
    std::cout<<id<<' '<<result<<' '<<length;
    for (int i=0;i<4;++i) {
      std::cout<<' '<<pieces[i];
      for (const auto& rank:brier[i]) std::cout<<' '<<rank[0]<<' '<<rank[1];
      for (const auto& q:top[i]) std::cout<<' '<<q[0]<<' '<<q[1]<<' '<<q[2];
      std::cout<<' '<<big[i][0]<<' '<<big[i][1]<<' '<<big[i][2];
    }
    if (behaviour) for (int i=0;i<4;++i) {
      int64_t total=0;
      for (int seat=0;seat<kSeats;++seat) total+=timing[i*kSeats+seat];
      std::cout<<' '<<total<<' '<<behaviour_timing[i];
    }
    std::cout<<std::endl;
  }

  void print(int id,int result,int length) const {
    std::cout<<id<<' '<<result<<' '<<length<<' '<<fallbacks<<' '<<scored_seats;
    for (bool seen:visited) std::cout<<' '<<seen;
    for (auto ns:timing) std::cout<<' '<<ns;
    for (const auto& hand:losses) for (const auto& rank:hand) rank.print();
    for (const auto& query:queries) for (const auto& arm:query) for (const auto& bin:arm) bin.print();
    for (auto value:engineer_squared) std::cout<<' '<<value;
    std::cout<<'\n';
  }
};
}
