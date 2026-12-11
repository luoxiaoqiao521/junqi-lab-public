#include "../../sim/ladder.h"

int main(int argc,char** argv) {
  using namespace jq;
  if (argc!=5) return 2;
  try {
    Rules rules;
    std::string error;
    expect_value(parse_rules(read_text(argv[1]),rules,error) && !rules.ccw,
                 "ladder probe requires CW rules");
    const auto prior=load_opening_prior(argv[2]);
    expect_value(prior.has_value(),"ladder probe requires C3");
    const std::string level=argv[3];
    expect_value(level=="1" || level=="2","invalid ladder level");
    const int count=parse_json(argv[4]).integer();
    expect_value(count>0 && count<=10000,"invalid ladder count");
    return ladder::run_panel(nullptr,rules,simulation_policy("flag-route-belief"),&prior->weights,
                             20261208,count,level=="2","{\"level\":"+level);
  } catch (const std::exception& error) {
    std::cerr<<error.what()<<'\n';
    return 1;
  }
}
