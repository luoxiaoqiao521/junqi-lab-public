// Bind the *unchanged*, hash-sealed s1 referee and root to a second player.
// The cap is an immutable compile argument. No environment or truth inputs.
#include "native_model.h"
#include "../../hv2/search.h"

#ifndef B7_SEARCH_CAP
#define B7_SEARCH_CAP 1930
#endif

namespace b7 {
struct WithTerm : Candidate {
  hv::Options options;
  hv2::Value term{"v1-1-gbdt",.01*3022};
  WithTerm(const FrozenParts& p,const Belief3& c,const Native& n)
    : Candidate{p,c,n},options(p.policy.options) {
    expect_value(p.dark && options.cap==1930 && options.depth==8 && options.width==2 &&
                 options.roots==18 && p.policy.cfg.nodes==65536,"full search profile");
    static_assert(B7_SEARCH_CAP>=100 && B7_SEARCH_CAP<5000);
    options.cap=B7_SEARCH_CAP;
    expect_value(term.type==1 && term.fingerprint==4661974933284045632ull,"not the HV2 four-dark value");
  }
  do1::Choice choose(const View& v) const {
    Position p;
    root(v,p);
    int s=v.history.view.viewer;
    expect_value(s==v.history.view.turn,"personal decision required");
    hv2::Search search{fp.policy.cfg,options,s,team_of(s),true,&term};
    return search.choose(p);
  }
};
} // namespace b7

// The earlier run's input hashes include both arena.cpp and arena_checks.h.
// Reuse every match, isolation, activation and parity check with the type bound
// only inside this translation unit. Keep the original entry for those checks.
#define Candidate WithTerm
#define main single_run_main
#include "arena.cpp"
#undef main
#undef Candidate

namespace b7 {
int term_control(const Panel& panel,const WithTerm& a) {
  // Compare HV2 without its term to HV1 at the same adjusted cap.
  const auto changed=parallel<int>(64,[&](int i) {
    Replay g(panel,a.fp.policy,2400+i);
    const auto& v=g.seek(int((2*(i%4)+1)*g.tape.moves.size()/8));
    Position p;
    a.root(v,p);
    int s=v.history.view.viewer;
    hv::Search baseline{a.fp.policy.cfg,a.options,s,team_of(s),true};
    hv2::Search zero{a.fp.policy.cfg,a.options,s,team_of(s),true,nullptr};
    auto b=baseline.choose(p);
    auto z=zero.choose(p);
    expect_value(identical(b,z),"term-off not identical to same-cap HV1 search");
    return int(!(a.choose(v).move==z.move));
  });
  int moves=std::accumulate(changed.begin(),changed.end(),0);
  expect_value(moves>0 && a.fp.policy.options.cap==1930 && !fallbacks,"term not active or profile mutated");
  std::cout<<"{\"term_changed\":"<<moves<<",\"zero_parity\":64,\"cap\":"<<a.options.cap
           <<",\"opponent_cap\":1930,\"fallbacks\":0}"<<std::endl;
  return 0;
}

int extra(int argc,char** argv) {
  const Panel p;
  const FrozenParts fp(p,true);
  const Belief3 champ(argv[2],0.);
  const Native net(argv[3]);
  const WithTerm player{fp,champ,net};
  if (argc==4) return term_control(p,player);
  const int first=std::stoi(argv[5]),pairs=std::stoi(argv[6]);
  expect_value(std::string(argv[4])=="1" && std::string(argv[7])=="hv3","extra panel protocol");
  expect_value(pairs==32 && (first==16864 || first==16896),"unregistered extra panel");
  const hv3::Hv3 b{fp,champ};
  const hv::Bundle hv1(true);
  const Match match{p,player,b,hv1,1,false};
  const auto rows=parallel<Played>(2*pairs,[&](int i){return match.play(first+i/2,i%2);});
  for (int i=0;i<2*pairs;++i) rows[i].emit(1,first+i/2,i%2,false);
  return 0;
}
} // namespace b7

int main(int argc,char** argv) {
  try {
    if ((argc==4 && std::string(argv[1])=="control") ||
        (argc==8 && std::string(argv[1])=="play" && std::stoi(argv[5])>=16864))
      return b7::extra(argc,argv);
    return single_run_main(argc,argv);
  } catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
