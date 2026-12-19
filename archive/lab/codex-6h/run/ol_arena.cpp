// Both seats share the same HV3 belief and search. Only A has the learned leaf.
#include "leafnet.h"
#include <numeric>
#include "arena.h"

namespace hv2 {
int run(int argc,char** argv) {
  expect_value(argc==7,"probe|play champion leaf start pairs workers");
  const Panel panel;
  const FrozenParts fp(panel,true);
  const Value zero("v1-1-gbdt",0);
  const Belief3 champion(argv[2],0.);
  const LeafModel model(argv[3]);
  const std::function<std::unique_ptr<LeafHook>(const Position&,const History&,const Activity&,int)> factory=
    [&](const Position& root,const History& h,const Activity& t,int seat) -> std::unique_ptr<LeafHook> {
      return std::make_unique<LeafNetHook>(model,root,h,t,seat);
    };
  Hv2 a{fp,zero},b{fp,zero};
  a.b3=b.b3=&champion;
  a.opt=b.opt=&fp.policy.options;
  a.leaf_factory=&factory;
  const int start=std::stoi(argv[4]),count=std::stoi(argv[5]),workers=std::stoi(argv[6]);
  if (std::string(argv[1])=="probe") probe(panel,a,b,workers);
  else {
    expect_value(std::string(argv[1])=="play" && start>=0 && count>0,"invalid panel");
    arena(panel,a,b,start,count,workers);
  }
  return 0;
}
} // namespace hv2
int main(int argc,char** argv) {
  try { return hv2::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
