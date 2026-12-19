// Both players receive the same observation type. Only A has the learned joint residual.
#include "joint_model.h"
#include "arena.h"
namespace hv2 {
int run(int argc,char** argv) {
  expect_value(argc==7,"probe|play champion joint start pairs workers");
  const Panel panel;
  const FrozenParts fp(panel,true);
  const Value zero("v1-1-gbdt",0.);
  const Belief3 champ(argv[2],0.);
  const JointModel model(argv[3]);
  const JointPlayer a{fp,champ,model};
  Hv2 b{fp,zero};
  b.b3=&champ; b.opt=&fp.policy.options;
  const int start=std::stoi(argv[4]),pairs=std::stoi(argv[5]),workers=std::stoi(argv[6]);
  if (std::string(argv[1])=="probe") probe(panel,a,b,workers);
  else {
    expect_value(std::string(argv[1])=="play" && start==3250 && pairs==200,"unregistered panel");
    arena(panel,a,b,start,pairs,workers);
  }
  return 0;
}
} // namespace hv2

int main(int argc,char** argv) {
  try { return hv2::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
