#pragma once
#include "judge.h"
#include <set>

namespace forge {
struct Example { Features x; bool selected; };
struct Group { size_t begin,end; bool hold; };

inline Features train_weights(const std::vector<Group>& groups,const std::vector<Example>& data,int train,size_t examples) {
  Features w{};
  w[0]=std::log(double(train)/double(examples-train));
  const double rate=pos(third(),"step_milli")/1000.,l2=pos(options(),"ridge_micro")/1e6;
  for (int iter=0;iter<pos(third(),"iterations");++iter) {
    Features grad{};
    for (const auto& g:groups) if (!g.hold) for (size_t i=g.begin;i<g.end;++i) {
      const auto& r=data[i];
      const auto e=double(r.selected)-logistic(logit(w,r.x));
      for (size_t j=0;j<w.size();++j) grad[j]+=e*r.x[j];
    }
    for (size_t j=0;j<w.size();++j) w[j]+=rate*(grad[j]/train-l2*w[j]);
  }
  return w;
}

// One positive per root, all other legal moves are negatives. Never train on a held deal.
inline void fit_policy(std::istream& input) {
  std::set<int> deals;
  std::vector<Group> groups;
  std::vector<Example> data;
  int seed,n,hold,train=0,held=0;
  size_t examples=0;
  while (input>>seed>>n>>hold) {
    require(deals.insert(seed).second && n>0 && (hold==0 || hold==1),"bad policy sample");
    State actual=Deal(seed).start;
    for (int i=0;i<n;++i) {
      const auto s=visible(full_view(actual));
      const auto played=read_move(input);
      const auto f=flags(s);
      std::vector<Move> legal; legal_moves(s,legal);
      const size_t begin=data.size();
      for (auto m:legal) data.push_back({features(s,m,f,move_dist()),m==played});
      groups.push_back({begin,data.size(),hold!=0});
      if (hold) ++held;
      else { ++train; examples+=legal.size(); }
      advance(actual,Decision{played});
    }
    require(actual.result!=Result::Ongoing,"short policy replay");
  }
  require(input.eof() && held && train && examples>size_t(train),"empty split");
  const auto w=train_weights(groups,data,train,examples);
  int hits=0;
  double brier=0,null_error=0;
  const double prior=double(train)/examples;
  for (const auto& g:groups) if (g.hold) {
    std::vector<std::pair<double,size_t>> ordered;
    for (size_t i=g.begin;i<g.end;++i) {
      const auto value=logit(w,data[i].x),y=double(data[i].selected);
      ordered.emplace_back(-value,i);
      brier+=std::pow(logistic(value)-y,2);
      null_error+=std::pow(prior-y,2);
    }
    std::sort(ordered.begin(),ordered.end());
    const auto size=std::min(size_t(pos(third(),"top_k")),ordered.size());
    for (size_t i=0;i<size;++i) hits+=data[ordered[i].second].selected;
  }
  std::cout<<"{\"train\":"<<train<<",\"held\":"<<held<<",\"top_hits\":"<<hits
           <<",\"train_moves\":"<<examples<<",\"held_moves\":"<<data.size()-examples
           <<",\"brier\":"<<brier/(data.size()-examples)<<",\"null\":"<<null_error/(data.size()-examples)
           <<",\"weights\":[";
  for (size_t i=0;i<w.size();++i) { if (i) std::cout<<','; std::cout<<w[i]; }
  std::cout<<"]}\n";
}
} // namespace forge
