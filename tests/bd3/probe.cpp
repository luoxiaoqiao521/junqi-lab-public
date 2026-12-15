// Referee-side tests only. The package itself has no dependency on this file.
#include "package.h"
#include "../bd2/replay.cpp"
#ifdef BD3_WEIGHTS
#include "weights.h"
#else
namespace bd3::weights { extern const Model learned; }
#endif

namespace bd3 {
// Regenerate the public one-move prefix for BD2's synthetic fixtures. Neither
// the alternate layout nor the contact result enters the history.
History prefix(int test,int mode,const Observation& target) {
  Rng rng(20261213+test);
  for (int trial=0;trial<20;++trial) {
    int8_t layouts[kSeats][kPiecesPerSeat]{};
    for (auto& layout:layouts) generate_layout(layout,rng);
    State s;
    init_state(s,layouts,(target.viewer+1)%kSeats,rules);
    const auto initial=observe(s,target.viewer,modes[mode]);
    std::vector<Move> moves;
    legal_moves(s,moves);
    for (auto quiet:moves) {
      if (s.seat_at[quiet.to]!=kNone) continue;
      auto next=s;
      const auto event=step(next,quiet,rules);
      if (!same_observation(target,observe(next,target.viewer,modes[mode]))) continue;
      History history(initial);
      history.advance(initial,target,quiet,event.outcome,rules);
      return history;
    }
  }
  throw std::runtime_error("synthetic prefix");
}

void check_rows(const Prediction& p,const Observation& v,Sample& sample,double* out,bool baseline) {
  for (int n=0;n<kNodes;++n) {
    double sum=0;
    for (double x:p.ranks[n]) { expect_value(x>=0,"negative probability"); sum+=x; }
    expect_value(std::abs(sum-int(v.seat_at(n)>=0))<1e-9,"piece normalization");
    if (v.rank_at(n)!=Unknown) expect_value(p.ranks[n][v.rank_at(n)]==1,"known rank");
  }
  for (int h=0;h<Heads;++h) for (int i=0;i<sample.heads[h].count();++i) {
    const auto* row=sample.heads[h].row(i);
    const int n=int(row[4]);
    for (int j=0;j<sizes[h];++j) {
      const double value=h==Attack ? p.outcome[j] : h==Piece ? p.ranks[n][j] : j ? p.left[n] : 1-p.left[n];
      if (baseline) expect_value(std::abs(value-row[metadata+j])<=1e-6,"B parity");
      *out++=value;
    }
  }
}

BD_API int bd3_fixture(Sample* sample,const int* prior,int test,int mode,double* b,double* l) noexcept {
  try {
    const auto library=read_prior(prior);
    const auto& frame=sample->frames.at(0);
    const auto v=observe(frame.before,frame.viewer,modes[mode]);
    const auto history=prefix(test,mode,v);
    for (bool use:{false,true}) {
      const BeliefPackage package{library,rules,!mode,use ? &weights::learned : nullptr};
      const auto pred=package.predict(v,history,frame.event.move);
      expect_value(pred==package.predict(v,history,frame.event.move),"non-deterministic package");
      check_rows(pred,v,*sample,use?l:b,!use);
      auto revealed=v;
      int seat=(v.viewer+1)%kSeats;
      if (seat==v.seat_at(frame.event.move.from) || seat==v.seat_at(frame.event.move.to))
        seat=(v.viewer+3)%kSeats;
      int side=0;
      if (frame.before.rank_at[hq(seat,0)]!=Flag) side=1;
      // The public reveal also excludes a live marshal. Keep the synthetic
      // inventory consistent and leave the announced contact unchanged.
      auto after_loss=history;
      for (int n=0;n<kNodes;++n) if (v.seat_at(n)==seat && frame.before.rank_at[n]==Marshal) {
        revealed.seats[n]=kNone;
        revealed.ranks[n]=Unknown;
        after_loss.marks.removed[seat].add(1u<<Marshal);
      }
      revealed.ranks[hq(seat,side)]=Flag;
      revealed.revealed_flags|=uint8_t(1u<<seat);
      const auto known=package.predict(revealed,after_loss,frame.event.move);
      expect_value(known.left[seat]==1-side && known.ranks[hq(seat,side)][Flag]==1,"reveal");
      for (int n=0;n<kNodes;++n) if (revealed.seat_at(n)==seat) {
        revealed.seats[n]=kNone;
        revealed.ranks[n]=Unknown;
      }
      const auto eliminated=package.predict(revealed,after_loss,frame.event.move);
      expect_value(eliminated.left[seat]==-1,"eliminated flag");
    }
    return 1;
  } catch (const std::exception& e) {
    std::fprintf(stderr,"Synthetic fixture %d in mode %d: %s\n",test,mode,e.what());
    return 0;
  } catch (...) { return 0; }
}

BD_API int bd3_infer(Sample* sample,double* pred) noexcept {
  try {
    const auto rows=weights::learned.infer(*sample,sample->dark);
    for (const auto& head:rows) pred=std::copy(head.begin(),head.end(),pred);
    return 1;
  } catch (...) { return 0; }
}
}
