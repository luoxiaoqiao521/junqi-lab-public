#pragma once
#include "judge.h"

namespace forge {
struct Sample { double value,score; bool hold; };
using Phases=std::array<std::vector<Sample>,3>;

// Fit P(win | evaluation)=logistic(b * evaluation). Team-swap symmetry fixes the intercept at zero.
inline double probability(double value,double slope) {
  return 1./(1.+std::exp(-std::clamp(value*slope,-40.,40.)));
}
inline double fit_slope(const std::vector<Sample>& data) {
  const double ridge=pos(options(),"ridge_micro")/1e6;
  double slope=0;
  for (int i=0;i<pos(options(),"fit_iterations");++i) {
    double grad=-ridge*slope,curvature=ridge;
    for (auto r:data) if (!r.hold) {
      const double p=probability(r.value,slope);
      grad+=r.value*(r.score-p);
      curvature+=r.value*r.value*p*(1.-p);
    }
    const double step=grad/curvature;
    slope+=step;
    if (std::abs(step)<1e-10) break;
  }
  return slope;
}
inline void calibrate(std::istream& in) {
  int seed,n,hold;
  Phases data;
  while (in>>seed>>n>>hold) {
    require(n>0 && (hold==0 || hold==1),"invalid calibration game");
    auto s=Deal(seed).start;
    std::vector<double> values;
    while (s.ply<n) {
      values.push_back(evaluate(visible(full_view(s)),0,true));
      advance(s,Decision{read_move(in)});
    }
    const double score=team_score(s.result,0);
    for (int i=0;i<n;++i) data[phase(i)].push_back({values[i],score,hold!=0});
  }
  require(in.eof(),"bad calibration input");
  for (int p=0;p<3;++p) {
    const double slope=fit_slope(data[p]);
    double error=0; int held=0;
    for (auto r:data[p]) if (r.hold) {
      const double delta=probability(r.value,slope)-r.score;
      error+=delta*delta; ++held;
    }
    require(held && size_t(held)<data[p].size(),"empty calibration phase");
    std::cout<<"{\"phase\":"<<p<<",\"slope\":"<<slope<<",\"train\":"<<data[p].size()-held
             <<",\"held\":"<<held<<",\"brier\":"<<error/held<<"}\n";
  }
}
} // namespace forge
