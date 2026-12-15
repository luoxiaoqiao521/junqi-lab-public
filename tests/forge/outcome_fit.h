#pragma once
#include "judge.h"

namespace forge {
struct OutcomeRow { Blend x; double y; bool hold; };
inline double outcome_logit(const Blend& x,const Blend& weights) {
  return std::inner_product(x.begin(),x.end(),weights.begin(),0.);
}

// Cyclic Newton updates for penalized Bernoulli log likelihood. Every feature is
// scaled in its current units, so the shrinkage centre is one, not zero.
inline Blend train_outcome(const std::vector<OutcomeRow>& examples) {
  const double ridge=pos(round_four(),"shrink_milli")/1000.;
  Blend w{}; w.fill(1.);
  std::vector<double> predictions;
  for (const auto& r:examples) predictions.push_back(outcome_logit(r.x,w));
  for (int it=0;it<pos(options(),"fit_iterations");++it) {
    for (size_t j=0;j<w.size();++j) {
      double g=ridge*(1-w[j]),h=ridge;
      for (size_t i=0;i<examples.size();++i) if (!examples[i].hold) {
        const auto& r=examples[i];
        const double p=logistic(predictions[i]);
        g+=r.x[j]*(r.y-p);
        h+=r.x[j]*r.x[j]*p*(1-p);
      }
      const double step=std::clamp(g/h,-1.,1.);
      w[j]+=step;
      for (size_t i=0;i<examples.size();++i) predictions[i]+=step*examples[i].x[j];
    }
  }
  return w;
}

inline Move opening(const State& s,Rng& rng) {
  const auto& spec=round_four();
  if (s.ply>=pos(spec,"opening_plies") || int(rng.below(100))>=pos(spec,"opening_percent")) return {255,255};
  std::vector<Move> legal; legal_moves(s,legal);
  legal.erase(std::remove_if(legal.begin(),legal.end(),[&](Move m){return s.seat_at[m.to]>=0;}),legal.end());
  if (legal.empty()) return {255,255};
  return legal[rng.below(uint32_t(legal.size()))];
}
inline void self_game(int seed,int budget) {
  Deal deal(seed);
  Rng rng(seed);
  auto actual=deal.start;
  Player champion{"v51pack"};
  std::vector<Move> played;
  int random=0;
  while (actual.result==Result::Ongoing) {
    const auto view=full_view(actual);
    auto m=opening(visible(view),rng);
    if (m.from==255) m=champion.choose(view,cfg.rules,{budget});
    else ++random;
    advance(actual,Decision{m});
    played.push_back(m);
  }
  std::cout<<"{\"deal\":"<<seed<<",\"nodes\":"<<budget<<",\"first\":"<<deal.first<<",\"layouts\":";
  array_json(std::cout,deal.pick.data(),kSeats);
  std::cout<<",\"random\":"<<random<<",\"result\":"<<int(actual.result)<<",\"plies\":"<<actual.ply<<",\"moves\":[";
  for (size_t i=0;i<played.size();++i) { if (i) std::cout<<','; print_move(played[i]); }
  std::cout<<"]}\n";
}
inline void sample_game(std::istream& input,int seed,int n,int hold,std::vector<OutcomeRow>& examples) {
  auto actual=Deal(seed).start;
  const auto& spec=round_four();
  const int count=pos(spec,"quiet_samples");
  const double scale=pos(spec,"logit_milli")/1000.;
  std::vector<Blend> quiet,noncapture;
  Blend current{}; current.fill(1.);
  for (int i=0;i<n;++i) {
    const auto m=read_move(input);
    const auto s=visible(full_view(actual));
    if (i>=pos(spec,"opening_plies") && s.seat_at[m.to]<0) {
      Nearest lookup; lookup.prepare(s);
      const auto v=outcome_features(s,0,lookup);
      require(std::abs(v.value(current)-evaluate(s,0,true,true,&lookup))<1e-8,"G7 prior differs");
      if (reverse_hits(s,lookup.root)==std::array<int,kSeats>{}) {
        noncapture.push_back(v.design(scale));
        if (s.no_progress>0) quiet.push_back(v.design(scale));
      }
    }
    advance(actual,Decision{m});
  }
  if (quiet.size()<4) quiet=std::move(noncapture);
  require(quiet.size()>=4,"too few quiet positions");
  const double y=team_score(actual.result,0);
  const auto use=std::min(quiet.size(),size_t(count));
  for (size_t i=0;i<use;++i) examples.push_back({quiet[(2*i+1)*quiet.size()/(2*use)],y,hold!=0});
}
inline void fit_outcome(std::istream& input) {
  std::vector<OutcomeRow> examples;
  std::vector<size_t> counts;
  int seed,n,hold;
  while (input>>seed>>n>>hold) {
    const size_t before=examples.size();
    sample_game(input,seed,n,hold,examples);
    counts.push_back(examples.size()-before);
  }
  require(input.eof(),"bad G7 replay");
  const auto w=train_outcome(examples);
  Blend base{}; base.fill(1.);
  int held=0;
  double loss=0,prior=0;
  for (const auto& r:examples) if (r.hold) {
    ++held;
    loss+=std::pow(logistic(outcome_logit(r.x,w))-r.y,2);
    prior+=std::pow(logistic(outcome_logit(r.x,base))-r.y,2);
  }
  require(held>0 && size_t(held)<examples.size(),"empty G7 split");
  std::cout<<"{\"train\":"<<examples.size()-held<<",\"held\":"<<held<<",\"brier\":"<<loss/held
           <<",\"prior\":"<<prior/held<<",\"weights\":[";
  for (size_t i=0;i<w.size();++i) { if (i) std::cout<<','; std::cout<<w[i]; }
  std::cout<<"],\"counts\":[";
  for (size_t i=0;i<counts.size();++i) { if (i) std::cout<<','; std::cout<<counts[i]; }
  std::cout<<"]}\n";
}
} // namespace forge
