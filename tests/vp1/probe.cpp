#include "../fgr0/study.h"
#include "../full_information_fixtures.h"
#include "../../sim/v5_search.h"
#include "../../sim/decision.h"
#include "../../sim/dark_proof.h"

namespace vp {
using namespace forge;
const auto plan=parse_json(read_text("tests/vp1/plan.json"));
const auto product=v5::load("config/v5-search.json");
// Linked from the dispatch revision by run.py. No alternate product implementation in the tree.
v5::Choice original(const Observation& view,const Rules& rules);
const auto proof=dark_proof::load_limits("config/dp-practice.json");

void compare(const Observation& view,const v5::Choice& actual) {
  const auto ref=original(view,cfg.rules);
  require(actual.move==ref.move && actual.nodes==ref.nodes && actual.depth==ref.depth &&
          actual.value==ref.value,"20k product choices differ");
}

// Non-retirement profiles permit the defending seat to survive a lost flag.
void lost_flag() {
  auto rules=c5::oracle_rules(cfg.rules,71);
  rules.flag_eliminates=false;
  auto s=c5::known_win();
  c5::put(s,0,2,c5::point(0,0,0),Engineer);
  const Move hit{uint8_t(c5::point(1,4,1)),uint8_t(c5::point(1,5,1))};
  v5::detail::Nearest table;
  table.prepare(s);
  require(is_legal(s,hit),"non-retirement fixture lacks a capture");
  step(s,hit,rules);
  require(s.result==Result::Ongoing && !s.out[1] && s.rank_at[hit.to]!=Flag,"non-retirement fixture");
  for (int side:{0,1})
    require(v5::detail::evaluate(s,side,product,false,table)==v5::detail::evaluate(s,side,product,false),
            "removed flag remained in leaf cache");
}

void pilot_panel(bool extra) {
  int seed,ply; uint64_t hash;
  std::vector<Observation> views;
  while (std::cin>>seed>>ply>>hash) {
    const auto view=full_view(prefix(seed,ply,std::cin));
    require(state_hash(visible(view))==hash,"bank position mismatch");
    views.push_back(view);
  }
  require(std::cin.eof() && views.size()==200,"incomplete pilot");
  auto config=product;
  config.nodes=cfg.nodes;
  v5::choose(views.front(),cfg.rules,config);
  for (const auto& b:plan.at("budgets").array) {
    config.nodes=b.integer();
    if ((config.nodes>160000)!=extra) continue;
    for (const auto& view:views) {
      const auto start=Clock::now();
      const auto c=v5::choose(view,cfg.rules,config);
      const double ms=1000*seconds(start);
      require(is_legal(visible(view),c.move) && c.nodes<=config.nodes,"invalid search");
      std::cout<<"{\"budget\":"<<config.nodes<<",\"ms\":"<<ms<<",\"choice\":";
      v5::root_json(std::cout,view.ply,view.turn,c);
      std::cout<<"}\n";
      if (config.nodes==cfg.nodes) compare(view,c);
    }
    std::cout.flush();
  }
}

void replay(int seed) {
  const auto d=v5::deal(product.library,seed,cfg.rules);
  State s;
  init_state(s,d.ranks,d.first,cfg.rules);
  auto control=product;
  control.nodes=cfg.nodes;
  uint64_t digest=0,nodes=0;
  int reveals=0,retirements=0;
  while (s.result==Result::Ongoing) {
    const auto view=full_view(s);
    const auto next=v5::choose(view,cfg.rules,control);
    compare(view,next);
    const auto event=advance(s,Decision{next.move}).event;
    reveals+=event.revealed_mask!=0;
    retirements+=event.eliminated_mask!=0;
    digest=mix_seed(digest,state_hash(s));
    nodes+=next.nodes;
  }
  std::cout<<"{\"seed\":"<<seed<<",\"plies\":"<<s.ply<<",\"trace\":\""<<digest<<"\",\"nodes\":"<<nodes
           <<",\"reveals\":"<<reveals<<",\"retirements\":"<<retirements<<",\"result\":"<<int(s.result)
           <<",\"first\":"<<d.first<<",\"layouts\":";
  array_json(std::cout,d.indices.data(),kSeats); std::cout<<"}\n";
}

void puzzles() {
  int seed,ply; uint64_t hash;
  while (std::cin>>seed) {
    Case x{};
    x.deal=seed;
    x.read(std::cin);
    require(bool(std::cin>>ply>>hash) && x.hash(ply)==hash && x.defence(ply),"dev mismatch");
    auto config=product;
    for (int budget:{cfg.nodes,product.nodes}) {
      config.nodes=budget;
      const auto view=full_view(x.states.at(ply));
      const auto c=v5::choose(view,cfg.rules,config);
      require(is_legal(x.states.at(ply),c.move),"illegal puzzle move");
      int spent=0;
      const int pass=judge(x,ply,x.end+2,spent,nullptr,nullptr,&c.move);
      std::cout<<"{\"seed\":"<<seed<<",\"budget\":"<<budget<<",\"pass\":"<<pass
               <<",\"spent\":"<<spent<<",\"choice\":";
      v5::root_json(std::cout,ply,view.turn,c); std::cout<<"}\n";
    }
  }
  require(std::cin.eof(),"bad puzzle input");
}
} // namespace vp

// Test-only policy wiring. Public history and the stateful v3 sessions follow sim/main.cpp.
namespace vp {
using namespace forge;

struct Sample {
  Move move;
  int actor, budget;
  unsigned nodes;
  bool attempted, exhausted, override_move;
  double ms;
};
Sample select(const Observation& view,bool candidate) {
  auto config=product;
  if (!candidate) config.nodes=cfg.nodes;
  const auto start=Clock::now();
  const auto c=v5::choose(view,cfg.rules,config);
  return {c.move,view.turn,config.nodes,unsigned(c.nodes),false,false,false,1000*seconds(start)};
}
Sample select_dark(const Observation& view,bool candidate,v3m::NativeLineup& players,const DecisionHistory& history) {
  auto limits=proof;
  if (candidate) limits.nodes=unsigned(pos(plan,"proof_nodes"));
  const auto start=Clock::now();
  const Move base=players.choose(view);
  const auto result=dark_proof::pick(view,history,cfg.rules,limits);
  const auto move=result.move.value_or(base);
  return {move,view.turn,int(limits.nodes),result.nodes,result.attempted,result.budget,!(base==move),1000*seconds(start)};
}

void leg(State s,int team,bool dark) {
  v3m::NativeLineup players(dark,cfg.rules);
  auto mode=simulation_policy("v3-native-proof");
  mode.live_belief=true;
  std::optional<DecisionHistory> history;
  if (dark) history.emplace(s,mode,cfg.rules);
  std::vector<Sample> log;
  while (s.result==Result::Ongoing) {
    const bool trial=team_of(s.to_move)==team;
    const auto view=observe(s,s.to_move,dark ? IdentityVisibility::OwnAndPublic : IdentityVisibility::AllIdentities);
    const auto choice=dark ? select_dark(view,trial,players,*history) : select(view,trial);
    require(is_legal(s,choice.move),"illegal match move");
    log.push_back(choice);
    const State before=s;
    const auto event=step(s,choice.move,cfg.rules);
    if (dark) {
      players.observe(s.ply,event);
      history->advance(before,s,event,cfg.rules);
    }
  }
  std::cout<<"{\"team\":"<<team<<",\"result\":"<<int(s.result)<<",\"score\":"<<forge::team_score(s.result,team)
           <<",\"plies\":"<<s.ply<<",\"moves\":[";
  int i=0;
  for (const auto& r:log) {
    if (i) std::cout<<',';
    std::cout<<"{\"ply\":"<<i++<<",\"actor\":"<<r.actor<<",\"budget\":"<<r.budget<<",\"nodes\":"<<r.nodes
             <<",\"attempted\":"<<r.attempted<<",\"exhausted\":"<<r.exhausted<<",\"overrode\":"<<r.override_move
             <<",\"ms\":"<<r.ms<<",\"move\":";
    print_move(r.move); std::cout<<'}';
  }
  std::cout<<"]}";
}

void pair(int seed,bool dark) {
  require(product.nodes>cfg.nodes && proof.nodes==250000 && proof.depth==5 && proof.time.count()==0 &&
          pos(plan,"proof_nodes")==500000,"wrong treatment or control");
  if (dark) require(validate_observation(read_text("config/observation-reveal.json"),cfg.rules)==
                    IdentityVisibility::OwnAndPublic,"dark visibility");
  const auto d=v5::deal(product.library,seed,cfg.rules);
  State start; init_state(start,d.ranks,d.first,cfg.rules);
  std::cout<<"{\"seed\":"<<seed<<",\"first\":"<<d.first<<",\"layouts\":";
  array_json(std::cout,d.indices.data(),kSeats);
  std::cout<<",\"games\":[";
  leg(start,0,dark); std::cout<<','; leg(start,1,dark); std::cout<<"]}\n";
}

void sequential(bool dark) {
  auto test=plan.at("test");
  test.object["cap"]=plan.at(dark ? "dark_cap" : "full_cap");
  forge::replay(Test(test),std::cin);
}
} // namespace vp

int main(int argc,char** argv) try {
  using namespace vp;
  settings();
  require(argc>=2 && cfg.nodes==20000,"usage: vp1 mode [seed]");
  std::cout<<std::setprecision(17);
  const std::string mode=argv[1];
  if (mode=="lost-flag") { lost_flag(); std::cout<<"{\"passed\":true}\n"; }
  else if (mode=="pilot" || mode=="extra") pilot_panel(mode=="extra");
  else if (mode=="replay" && argc==3) replay(std::stoi(argv[2]));
  else if (mode=="dev") puzzles();
  else if (mode=="sprt" && argc==3) sequential(std::string_view(argv[2])=="dark");
  else if ((mode=="full" || mode=="dark") && argc==3) vp::pair(std::stoi(argv[2]),mode=="dark");
  else throw std::runtime_error("unknown VP1 command");
  return 0;
} catch (const std::exception& e) {
  std::cerr<<e.what()<<'\n'; return 1;
}
