#define main do1_pilot_main
#include "../probe.cpp"
#undef main
#include "checks.h"

namespace do1::screen {
struct Fresh {
  std::vector<std::pair<int,v5::Deal>> deals;
  // Pre-filter fresh seed ranges by family only, without changing the
  // original prior. All retained deals are loaded by the product dealer.
  Fresh(const Panel& panel,const Settings& cfg,int first,int cap) {
    std::set<Layout> held;
    for (const auto* block:{&panel.probe,&panel.pilot}) for (const auto& deal:*block)
      for (auto& row:deal.ranks) held.insert(family(row));
    std::ifstream in(cfg.value.library);
    std::vector<bool> eligible;
    for (std::string line;std::getline(in,line);) {
      std::istringstream input(line);
      Layout row{};
      for (auto& r:row) {
        int rank;
        expect_value(bool(input>>rank),"bad row");
        r=static_cast<int8_t>(rank);
      }
      eligible.push_back(held.count(family(row.data()))>0);
    }
    expect_value(std::count(eligible.begin(),eligible.end(),true)==panel.excluded,"holdout mismatch");
    for (int seed=first;int(deals.size())<cap;++seed) {
      expect_value(seed<first+20000,"fresh range exhausted");
      // Only reject early when the first draws already violate the
      // holdout. On a duplicate, let v5::deal do its own redraw.
      Rng rng(seed);
      std::array<int,kSeats> picks{};
      bool skip=false;
      for (int j=0;j<kSeats;++j) {
        const auto index=int(rng.below(int(eligible.size())));
        if (!eligible[index]) { skip=true; break; }
        if (std::find(picks.begin(),picks.begin()+j,index)!=picks.begin()+j) break;
        picks[j]=index;
      }
      if (skip) continue;
      const auto deal=v5::deal(cfg.value.library,seed,cfg.rules);
      if (!std::all_of(deal.indices.begin(),deal.indices.end(),[&](int i){return eligible.at(i);})) continue;
      for (auto& row:deal.ranks) expect_value(held.count(family(row))==1,"prior overlap");
      deals.emplace_back(seed,deal);
    }
  }
};

struct Match : Table {
  std::vector<bd3::History> prefixes;
  int queries[2]{},active[2]{},depth2_opp=0,top_opp=0;
  int64_t nodes_opp=0;
  Match(const v5::Deal& deal,const Settings& c,const BeliefPackage& base) : Table(deal,c,base) {
    for (auto& h:streams) prefixes.emplace_back(h.view);
  }
  Move pick(int side,bool learned) {
    const auto start=Clock::now();
    const auto r=select(streams[state.to_move],prefixes[state.to_move],model,cfg,learned);
    auto& timer=side==0 ? stats.d1 : stats.v3;
    timer.add(start);
    const auto& x=r.choice;
    expect_value(timer.peak<=2000 && x.nodes<=cfg.nodes,"D1 time/node guard");
    queries[side]+=r.queries; active[side]+=r.queries>0;
    if (side==0) {
      stats.depth2+=x.depth==2; stats.nodes+=x.nodes;
      stats.max_nodes=std::max(stats.max_nodes,x.nodes); stats.extensions+=x.extensions;
    } else {
      depth2_opp+=x.depth==2; nodes_opp+=x.nodes;
      top_opp=std::max(top_opp,x.nodes);
    }
    return x.move;
  }
  StepInfo apply(Move m) {
    std::array<Observation,kSeats> before;
    for (int i=0;i<kSeats;++i) before[i]=streams[i].view;
    auto e=play(m);
    for (int i=0;i<kSeats;++i) advance(prefixes[i],before[i],streams[i],m,e.outcome,cfg.rules);
    return e;
  }
};

void match(int index,int team,const Fresh& fresh,const Settings& cfg,const BeliefPackage& model,bool head) {
  const auto& [seed,deal]=fresh.deals.at(index);
  Match t(deal,cfg,model);
  const auto& s=t.state;
  EndReason end=EndReason::None;
  int first_flag=kNone,flags[2]{},contacts[2]{},retired[2]{},reveals[2]{};
  unsigned actors=0;
  while (s.result==Result::Ongoing) {
    const int side=int(team_of(s.to_move)!=team);
    actors|=1u<<s.to_move;
    const auto m=side && !head ? t.gate() : t.pick(side,!head || side==1);
    const auto e=t.apply(m);
    contacts[side]+=e.outcome!=Outcome::Move;
    end=e.end_reason;
    for (int seat=0;seat<kSeats;++seat) {
      const int victim=int(team_of(seat)!=team);
      reveals[victim]+=(e.revealed_mask>>seat)&1;
      if (e.exit_reason[seat]==ExitReason::FlagRemoved) {
        ++flags[victim];
        if (first_flag==kNone) first_flag=victim;
      } else if (e.exit_reason[seat]!=ExitReason::None) ++retired[victim];
    }
  }
  expect_value(end!=EndReason::None && t.stats.d1.n+t.stats.v3.n==s.ply,"match coverage");
  std::cout<<"{\"deal\":"<<index<<",\"seed\":"<<seed<<",\"team\":"<<team<<",\"first\":"<<deal.first
           <<",\"actors\":"<<actors<<",\"plies\":"<<s.ply<<",\"result\":"<<int(s.result)
           <<",\"end_reason\":"<<int(end)<<",\"first_flag_lost_by\":"<<first_flag
           <<",\"nodes_opp\":"<<t.nodes_opp<<",\"max_nodes_opp\":"<<t.top_opp<<",\"depth2_opp\":"<<t.depth2_opp;
  std::cout<<",\"flags_lost\":"; array_json(std::cout,flags,2);
  std::cout<<",\"contacts\":"; array_json(std::cout,contacts,2);
  std::cout<<",\"retirements\":"; array_json(std::cout,retired,2);
  std::cout<<",\"reveals\":"; array_json(std::cout,reveals,2);
  std::cout<<",\"queries\":"; array_json(std::cout,t.queries,2);
  std::cout<<",\"active\":"; array_json(std::cout,t.active,2);
  t.stats.print();
  std::cout<<"}"<<std::endl;
}

int run(const std::string& arm) {
  const bool head=arm=="BL";
  expect_value(head || arm=="L" || arm=="test" || arm=="prior","unknown arm");
  const auto j=parse_json(read_text("tests/do1/plan.json"));
  const Settings cfg(j);
  const Panel panel(cfg,j);
  if (arm=="prior") {
    std::cout<<cfg.alpha;
    for (const auto& row:panel.counts) for (int count:row) std::cout<<','<<count;
    return 0;
  }
  const BeliefPackage model{OpeningPrior(panel.counts,cfg.alpha)};
  const auto affected=isolation(cfg,model);
  const Fresh fresh(panel,cfg,head ? 73160001 : 73140001,head ? 150 : 200);
  std::cout<<std::setprecision(15)<<"{\"isolation\":16,\"rules\":\""<<rules_hash(cfg.rules)
           <<"\",\"observation\":\""<<cfg.obs_hash<<"\",\"prior\":\""<<fnv1a(&panel.counts,sizeof(panel.counts))
           <<"\",\"budget\":"<<cfg.nodes<<",\"B_parity\":16,\"changed_values\":"<<affected
           <<",\"alpha\":"<<bd3::weights::learned.alpha<<"}"<<std::endl;
  if (arm=="test") return 0;
  int index,team;
  while (std::cin>>index>>team) {
    expect_value(index>=0 && (team==0 || team==1),"bad screen request");
    match(index,team,fresh,cfg,model,head);
  }
  return 0;
}
}
int main(int argc,char** argv) {
  try {
    jq::expect_value(argc==2,"arm required");
    return do1::screen::run(argv[1]);
  } catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
