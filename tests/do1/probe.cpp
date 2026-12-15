#include "fixtures.h"
#include "../../sim/private_player.h"
#include <iostream>
#include <set>
#include <chrono>

namespace do1 {
using Clock=std::chrono::steady_clock;
using Layout=std::array<int8_t,kPiecesPerSeat>;

// C3 single-seat template key. Keep orientation for estimating native slots.
Layout family(const int8_t* row) {
  const auto& board=Board::get();
  Layout direct{},mirror{};
  std::copy_n(row,kPiecesPerSeat,direct.begin());
  for (int i=0;i<kPiecesPerSeat;++i) {
    const auto& n=board.node(layout_slot_node(0,i));
    const int reflected=board.seat_node(0,n.r,4-n.c);
    for (int j=0;j<kPiecesPerSeat;++j) if (layout_slot_node(0,j)==reflected) mirror[i]=row[j];
  }
  return std::min(direct,mirror);
}

struct Panel {
  std::vector<v5::Deal> probe,pilot;
  OpeningPrior::Counts counts{};
  int used=0,excluded=0;
  size_t families=0;
  Panel(const Settings& cfg,const Json& j) {
    const auto& path=cfg.value.library;
    std::set<Layout> held;
    auto reserve=[&](int first,int count,std::vector<v5::Deal>& deals) {
      for (int i=0;i<count;++i) {
        deals.push_back(v5::deal(path,first+i,cfg.rules));
        for (auto& row:deals.back().ranks) held.insert(family(row));
      }
    };
    reserve(j.at("probe_seed").integer(),j.at("probe_reserve").integer(),probe);
    reserve(j.at("pilot_seed").integer(),j.at("screen_cap").integer(),pilot);
    families=held.size();
    std::ifstream in(path);
    for (std::string line;std::getline(in,line);) {
      std::istringstream input(line);
      int8_t layout[kPiecesPerSeat]{};
      for (auto& r:layout) {
        int rank;
        expect_value(bool(input>>rank) && rank>=Flag && rank<RankCount,"bad library row");
        r=static_cast<int8_t>(rank);
      }
      expect_value(valid_layout(layout),"invalid library row");
      if (held.count(family(layout))) { ++excluded; continue; }
      for (int i=0;i<kPiecesPerSeat;++i) ++counts[i][layout[i]];
      ++used;
    }
    expect_value(used && excluded && used+excluded==1615 && pilot.size()==200 && probe.size()==50,"panel split");
  }
};

struct Timing {
  int n=0;
  double ms=0,peak=0;
  void add(Clock::time_point start) {
    const auto elapsed=std::chrono::duration<double,std::milli>(Clock::now()-start).count();
    ++n; ms+=elapsed; peak=std::max(peak,elapsed);
  }
  void print(const char* label) const {
    std::cout<<",\""<<label<<"\":{\"n\":"<<n<<",\"ms\":"<<ms<<",\"max_ms\":"<<peak<<'}';
  }
};

struct Stats {
  Timing d1,v3;
  int depth2=0,max_nodes=0,changed=0,proof_calls=0,proof_moves=0,extensions=0;
  int64_t nodes=0;
  void print() const {
    d1.print("d1"); v3.print("gate");
    std::cout<<",\"depth2\":"<<depth2<<",\"nodes\":"<<nodes<<",\"max_nodes\":"<<max_nodes
             <<",\"extensions\":"<<extensions<<",\"vs_zero_changed\":"<<changed
             <<",\"proof_calls\":"<<proof_calls<<",\"proof_moves\":"<<proof_moves;
  }
};

struct Table {
  const Settings& cfg;
  const BeliefPackage& model;
  State state;
  PublicReplyHistory proof;
  PrivatePlayers players;
  std::vector<History> streams;
  Stats stats;

  static State opening(const v5::Deal& deal,const Rules& rules) {
    State s;
    init_state(s,deal.ranks,deal.first,rules);
    return s;
  }
  Table(const v5::Deal& deal,const Settings& c,const BeliefPackage& b) :
      cfg(c),model(b),state(opening(deal,c.rules)),proof(state,true,true),
      players(true,c.rules,state.match==MatchKind::FourSeats && dual==IdentityVisibility::AllyAndPublic) {
    proof.refine_live_opening();
    for (int i=0;i<kSeats;++i) streams.emplace_back(observe(state,i,dual));
  }
  Move candidate(bool control) {
    const auto& h=streams[state.to_move];
    const auto start=Clock::now();
    const auto r=choose(h,model,cfg);
    stats.d1.add(start);
    expect_value(stats.d1.peak<=2000,"D1 exceeded two seconds");
    expect_value(r.nodes<=cfg.nodes && is_legal(state,r.move),"bad candidate move");
    stats.depth2+=r.depth==2;
    stats.nodes+=r.nodes;
    stats.max_nodes=std::max(stats.max_nodes,r.nodes);
    stats.extensions+=r.extensions;
    if (control) {
      const auto z=choose(h,model,cfg,true);
      expect_value(z.nodes==r.nodes && z.depth==r.depth && z.extensions==r.extensions,"zero-leaf work mismatch");
      stats.changed+=!(z.move==r.move);
    }
    return r.move;
  }
  Move gate() {
    const auto& v=streams[state.to_move].view;
    const auto start=Clock::now();
    Move m;
    expect_value(players.choose(v,m),"practice engine failed");
    const auto result=dark_proof::pick(v,proof,cfg.rules,cfg.proof);
    stats.v3.add(start);
    stats.proof_calls+=result.attempted;
    stats.proof_moves+=result.move.has_value();
    return result.move.value_or(m);
  }
  StepInfo play(Move m) {
    expect_value(is_legal(state,m),"illegal move");
    const auto before=state;
    const auto e=step(state,m,cfg.rules);
    players.observe({state.ply,e.seat,m,e.outcome,e.revealed_mask,e.eliminated_mask,e.skipped_mask});
    proof.advance_live(before,state,e,cfg.rules);
    for (auto& h:streams) h.advance(observe(state,h.view.viewer,dual),m,e.outcome,cfg.rules);
    return e;
  }
};

void probe(const Settings& cfg,const Json& j,const BeliefPackage& model,const Panel& panel) {
  int left=j.at("probe_positions").integer(),stride=j.at("probe_stride").integer();
  const int per=j.at("probe_per_deal").integer();
  expect_value(left==200 && stride>0 && per>0,"invalid probe size");
  int index=0;
  for (const auto& deal:panel.probe) {
    Table t(deal,cfg,model);
    while (t.state.result==Result::Ongoing && t.stats.d1.n<per && left) {
      if (t.state.ply%stride==0) {
        t.candidate(true);
        --left;
      }
      t.play(t.gate());
    }
    std::cout<<"{\"probe\":"<<index++<<",\"plies\":"<<t.state.ply;
    t.stats.print();
    std::cout<<"}"<<std::endl;
    if (!left) break;
  }
  expect_value(!left,"insufficient probe positions");
}

void game(int index,int team,const v5::Deal& deal,const Settings& cfg,const BeliefPackage& model) {
  Table t(deal,cfg,model);
  auto& s=t.state;
  EndReason end=EndReason::None;
  int first_flag=kNone,flags[2]{},contacts[2]{},retired[2]{},reveal[2]{};
  unsigned actors=0;
  while (s.result==Result::Ongoing) {
    const int side=team_of(s.to_move)==team ? 0 : 1;
    actors|=1u<<s.to_move;
    const auto e=t.play(side==0 ? t.candidate(false) : t.gate());
    contacts[side]+=e.outcome!=Outcome::Move;
    end=e.end_reason;
    for (int seat=0;seat<kSeats;++seat) {
      const int victim=team_of(seat)==team ? 0 : 1;
      reveal[victim]+=(e.revealed_mask>>seat)&1;
      if (e.exit_reason[seat]==ExitReason::FlagRemoved) {
        ++flags[victim];
        if (first_flag==kNone) first_flag=victim;
      } else if (e.exit_reason[seat]!=ExitReason::None) ++retired[victim];
    }
  }
  expect_value(t.stats.d1.n+t.stats.v3.n==s.ply && end!=EndReason::None,"incomplete match");
  std::cout<<"{\"deal\":"<<index<<",\"team\":"<<team<<",\"first\":"<<deal.first
           <<",\"actors\":"<<actors<<",\"plies\":"<<s.ply<<",\"result\":"<<int(s.result)
           <<",\"end_reason\":"<<int(end)<<",\"first_flag_lost_by\":"<<first_flag;
  std::cout<<",\"flags_lost\":"; array_json(std::cout,flags,2);
  std::cout<<",\"contacts\":"; array_json(std::cout,contacts,2);
  std::cout<<",\"retirements\":"; array_json(std::cout,retired,2);
  std::cout<<",\"reveals\":"; array_json(std::cout,reveal,2);
  t.stats.print();
  std::cout<<"}"<<std::endl;
}

int run(int argc,char** argv) {
  expect_value(argc>=2,"missing stage");
  const std::string stage=argv[1];
  const auto j=parse_json(read_text("tests/do1/plan.json"));
  const Settings cfg(j);
  const Panel panel(cfg,j);
  const BeliefPackage model{OpeningPrior(panel.counts,cfg.alpha)};
  fixtures(cfg,model);
  std::cout<<std::setprecision(15)<<"{\"isolation\":16,\"rules\":\""<<rules_hash(cfg.rules)
           <<"\",\"observation\":\""<<cfg.obs_hash<<"\",\"prior\":\""<<fnv1a(&panel.counts,sizeof(panel.counts))
           <<"\",\"training\":"<<panel.used<<",\"purged\":"<<panel.excluded<<",\"families\":"<<panel.families<<"}"<<std::endl;
  if (stage=="probe") probe(cfg,j,model,panel);
  else if (stage=="pilot" && argc==4) {
    const int start=std::stoi(argv[2]),stop=std::stoi(argv[3]);
    expect_value(start>=0 && stop>start && stop<=j.at("pilot_deals").integer() && stop<=20,"pilot only");
    for (int i=start;i<stop;++i) for (int team=0;team<2;++team)
      game(i,team,panel.pilot.at(i),cfg,model);
  }
  else expect_value(stage=="test","unknown stage");
  return 0;
}
}
int main(int argc,char** argv) {
  try { return do1::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
