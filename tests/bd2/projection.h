#pragma once
#include "features.h"
#include "../../core/rng.h"

namespace bd2 {
// Sequential importance sampling on complete assignments. The proposal
// renormalizes each row over ranks still in stock. Dead ends have zero weight.
struct Sampler {
  using Matrix=std::array<RankProbabilities,kPiecesPerSeat>;
  Matrix w{},proposal{},mass{};
  std::array<int,kPiecesPerSeat> order{};
  double total=0,squared=0;

  Sampler(const Stock& group,const double* p,const double* hq_prob) {
    std::array<int,kPiecesPerSeat> support{};
    for (int i=0;i<kPiecesPerSeat;++i) {
      order[i]=i;
      if (i<group.count) {
        std::copy_n(p+i*RankCount,RankCount,w[i].begin());
        if (hq_prob && (i==group.left || i==group.right))
          w[i][Flag]=hq_prob[i==group.left];
      } else {
        const auto mask=group.rest[i-group.count];
        for (int r=0;r<RankCount;++r) w[i][r]=!mask || (mask&(1u<<r)) ? 1. : 0.;
      }
      for (double a:w[i]) support[i]+=a>0;
    }
    std::sort(order.begin(),order.end(),[&](int i,int j){
      return support[i]==support[j] ? i<j : support[i]<support[j];
    });
    // Approximate competition for the unfilled slots. The exact likelihood
    // ratio below corrects this proposal, including interchangeable rank copies.
    RankProbabilities demand{};
    for (auto it=order.rbegin();it!=order.rend();++it) {
      const int i=*it;
      double sum=0;
      for (double a:w[i]) sum+=a;
      expect_value(sum>0,"empty assignment row");
      for (int r=0;r<RankCount;++r) if (w[i][r]) {
        w[i][r]/=sum;
        demand[r]+=w[i][r];
        proposal[i][r]=w[i][r]/demand[r];
      }
    }
  }

  bool draw(Rng& rng) {
    std::array<int,kPiecesPerSeat> assigned{};
    std::array<int,RankCount> stock{};
    std::copy_n(kRankCount,RankCount,stock.begin());
    double weight=1;
    for (int i:order) {
      double sum=0;
      for (int r=0;r<RankCount;++r) sum+=stock[r]*proposal[i][r];
      if (sum<=0) return false;
      const double u=double(rng.next()>>11)*0x1p-53*sum;
      double cdf=0;
      int chosen=kNone;
      for (int r=0;r<RankCount;++r) if (stock[r] && w[i][r]>0) {
        chosen=r;
        cdf+=stock[r]*proposal[i][r];
        if (cdf>u) break;
      }
      expect_value(chosen>=0 && stock[chosen]>0,"assignment support");
      weight*=sum*w[i][chosen]/(stock[chosen]*proposal[i][chosen]);
      --stock[chosen];
      assigned[i]=chosen;
    }
    total+=weight;
    squared+=weight*weight;
    for (int i:order) mass[i][assigned[i]]+=weight;
    return true;
  }
};

inline bool ipf(const Stock& group,double* p) {
  SeatPosterior work;
  work.unknown=group.count;
  for (int i=0;i<group.count;++i)
    std::copy_n(p+i*RankCount,RankCount,work.independent[i].begin());
  const bool ok=seat_posterior_detail::project_intervals(work,group.ranges);
  if (!ok) {
    // Guaranteed feasible fallback from supported edges, including unknown losses.
    Observation empty{};
    std::fill_n(empty.seats,kNodes,int8_t(kNone));
    SeatRankInventory inventory(empty,OpeningMarks(empty,false),0);
    inventory.live=group.count;
    inventory.lost=kPiecesPerSeat-group.count;
    std::array<size_t,kPiecesPerSeat> index{};
    for (int i=0;i<kPiecesPerSeat;++i) {
      index[i]=i;
      auto& mask=inventory.matching.allowed[i];
      mask=0;
      if (i<group.count) {
        for (int r=0;r<RankCount;++r) if (work.independent[i][r]>0) mask|=1u<<r;
      } else {
        mask=group.rest[i-group.count];
        if (!mask) mask=all_evidence_ranks;
      }
    }
    seat_posterior_detail::match_supported(work,inventory,index);
  }
  for (int i=0;i<group.count;++i)
    std::copy_n(work.posterior[i].begin(),RankCount,p+i*RankCount);
  return ok;
}

inline void compare_samples(Inputs& inputs,const Stock& group,const double* p,const double* flags,
                            int draws,Rng& rng,double* stats) {
  const auto* h=group.flag<0 ? nullptr : flags+group.flag*2;
  Sampler sampler(group,p,h);
  for (int i=0;i<draws;++i) stats[2]+=sampler.draw(rng);
  if (!sampler.total) { ++stats[3]; return; }
  stats[4]+=sampler.total*sampler.total/sampler.squared;
  const auto sq=[](double x){return x*x;};
  for (int i=0;i<group.count;++i) {
    const auto* row=inputs.heads[Piece].row(group.offset+i);
    if (!row[3] || row[2]==2) continue;
    ++stats[5];
    for (int r:{Flag,Marshal}) {
      const int k=r==Flag?6:8;
      stats[k]+=sq(p[i*RankCount+r]-(int(row[0])==r));
      stats[k+1]+=sq(sampler.mass[i][r]/sampler.total-(int(row[0])==r));
    }
  }
  if (!h || inputs.heads[Headquarters].row(group.flag)[2]==2) return;
  const double y=inputs.heads[Headquarters].row(group.flag)[0];
  const double left=group.left<0 ? 0. : sampler.mass[group.left][Flag]/sampler.total;
  ++stats[10];
  stats[11]+=sq(left-y)-sq(h[1]-y);
}

inline void project(Inputs& inputs,double* pieces,const double* flags,int draws,double* stats) {
  Rng rng(20261215);
  for (const auto& group:inputs.stocks) {
    auto* p=pieces+group.offset*RankCount;
    ++stats[0];
    stats[1]+=!ipf(group,p);
    if (draws) compare_samples(inputs,group,p,flags,draws,rng,stats);
  }
}
}
