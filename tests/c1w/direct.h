#pragma once
// C1w leaf term: a direct win GBDT on HV2's 37 observation-only features (both
// sides + hand), turned into a correction r over the hand evaluation
// (tests/c1w/prereg.json). Leaf value = u + k*r replaces u + k*(g(them)-g(us)).
//   form O: r = D(x_us) - (a + b*hand/10)
//   form S: r = 0.5*(D(x_us) - D(x_them)) - b*hand/10
// hand = x_us[35] = clamp(u,-250,250). The trees use HV2's .model format and
// reader (hv2::Value::logit, clipped to +-12); only Positions are read.
#include "../hv2/value.h"

namespace c1w {
using namespace hv2;

struct Direct {
  Value model;
  char form;
  double a,b,k;
  Direct(const std::string& name,char f,double a_hand,double b_hand,int k_centi)
    : model(name,1.),form(f),a(a_hand),b(b_hand),k(.01*k_centi) {
    expect_value(model.type==1 && (form=='O' || form=='S') && std::isfinite(a) && std::isfinite(b) && b>0 &&
                 k_centi>0,"direct win term");
  }
  double r(const std::array<float,kFeatures>& us,const std::array<float,kFeatures>& them) const {
    const double h=us[2*kSide+3]/10.;
    if (form=='O') return model.logit(us)-(a+b*h);
    return .5*(model.logit(us)-model.logit(them))-b*h;
  }
  double term(const Position& p,int team,int viewer,double hand,const Values& values) const {
    std::array<float,kFeatures> us,them;
    both_features(p,team,viewer,hand,values,us,them);
    return k*r(us,them);
  }
};
} // namespace c1w
