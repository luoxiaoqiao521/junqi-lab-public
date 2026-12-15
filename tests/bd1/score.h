#pragma once
#include "predict.h"
#include "../../core/state.h"

namespace bd1 {
enum Task { Contact, Rank1, Rank2, Rank3, Flag1, Flag2, Flag3, Reveal1, Reveal2, Reveal3,
            HighBomb, HighFlag, HighLose, HighRankBomb, HighRankFlag, HighHQ, Overall, After15,
            Tasks };
constexpr int bins=10, width=5+bins, phases=3;
using Cell=std::array<double,width>;
using Scores=std::array<std::array<std::array<Cell,Tasks>,Arms>,phases>;

inline void accumulate(Cell& cell,double probability,double brier,double confidence,int correct) {
  expect_value(probability>0 && probability<=1+1e-7 && std::isfinite(brier),"zero or invalid probability");
  cell[0]+=1;
  cell[1]-=std::log(std::min(1.,probability));
  cell[2]+=brier;
  cell[3]+=confidence;
  cell[4]+=correct;
  cell[5+std::min(9,int(10*confidence))]+=confidence-correct;
}

template<size_t N> inline void categorical(Cell& cell,const std::array<double,N>& p,int label) {
  double sum=0,brier=0;
  for (size_t i=0;i<N;++i) {
    expect_value(p[i]>=0,"negative mass");
    sum+=p[i];
    const double error=p[i]-(static_cast<int>(i)==label);
    brier+=error*error;
  }
  expect_value(std::abs(sum-1)<1e-7,"unscaled forecast");
  const auto best=std::max_element(p.begin(),p.end());
  accumulate(cell,p[label],brier,*best,best-p.begin()==label);
}

inline void binary(Cell& cell,double p,bool positive,bool high=false) {
  if (high && p<=.7) return;
  const double error=p-positive;
  accumulate(cell,positive?p:1-p,error*error,high?p:std::max(p,1-p),high?positive:(p>=.5)==positive);
}

inline void score(std::array<Cell,Tasks>& cells,const Forecast& f,const State& before,
                  const StepInfo& event,int viewer,bool dark) {
  const auto m=event.move;
  const auto label=category(before.rank_at[m.from],before.rank_at[m.to],event.outcome);
  categorical(cells[Contact],f.outcome,label);
  binary(cells[HighBomb],f.outcome[BombHit],label==BombHit,true);
  binary(cells[HighFlag],f.outcome[FlagHit],label==FlagHit,true);
  binary(cells[HighLose],f.lose,event.outcome==Outcome::DefenderWins,true);
  const auto pool=[&](const auto& add) {
    add(cells[Overall]);
    if (before.ply>15) add(cells[After15]);
  };
  pool([&](Cell& cell){categorical(cell,f.outcome,label);});
  for (int node:{m.from,m.to}) {
    const int seat=before.seat_at[node], rel=(seat-viewer+kSeats)%kSeats;
    if (rel==0 || (rel==2 && !dark)) continue;
    const auto& p=node==m.from ? f.attacker : f.defender;
    const int rank=before.rank_at[node];
    categorical(cells[Rank1+rel-1],p,rank);
    if (rel==2) continue;
    pool([&](Cell& cell){categorical(cell,p,rank);});
    binary(cells[HighRankBomb],p[Bomb],rank==Bomb,true);
    binary(cells[HighRankFlag],p[Flag],rank==Flag,true);
  }
  for (int seat=0;seat<kSeats;++seat) {
    const double p=f.headquarters[seat];
    const int rel=(seat-viewer+kSeats)%kSeats;
    if (p<0) {
      expect_value(!(event.revealed_mask&(1u<<seat)) || rel==0 || (!dark && rel==2),"unscored reveal");
      continue;
    }
    const int left=hq(seat,0),right=hq(seat,1);
    const bool here=before.seat_at[left]==seat && before.rank_at[left]==Flag;
    expect_value(here || (before.seat_at[right]==seat && before.rank_at[right]==Flag),"flag label");
    binary(cells[Flag1+rel-1],p,here);
    if (event.revealed_mask&(1u<<seat)) binary(cells[Reveal1+rel-1],p,here);
    if (rel==2) continue;
    pool([&](Cell& cell){binary(cell,p,here);});
    binary(cells[HighHQ],std::max(p,1-p),(p>=.5)==here,true);
  }
}
}
