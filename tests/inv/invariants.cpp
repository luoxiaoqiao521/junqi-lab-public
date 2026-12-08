#include "referee.h"
#include "proofs.h"

int main(int argc,char** argv) {
  try {
    jq::Rules rules;
    std::string error;
    jq::expect_value(argc==2 && jq::parse_rules(jq::read_text(argv[1]),rules,error),"invalid INV rule setup");
    inv::retirement(rules);
    jq::selfplay_elimination_cases();
    std::cout<<"PASS exhaustively enumerated contact steps="<<inv::exhaust_contacts(rules)<<"\n";
    inv::random_referee(rules,10000);
    inv::sampler_proof(rules,240);
    inv::random_tactical(rules,10000);
    return 0;
  } catch (const std::exception& error) {
    std::cerr<<"INV FAIL: "<<error.what()<<"\n";
    return 1;
  }
}
