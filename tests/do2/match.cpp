#include "fixtures.h"
// Reuse D1's exact mirror-family key and measurement schema.
#define main do1_pilot_main
#include "../do1/probe.cpp"
#undef main

namespace do2 {
struct Panel {
  OpeningPrior::Counts counts{};
  int used=0,purged=0;
  size_t families=0;
  std::vector<v5::Deal> probe,pilot;
  Panel(const Config& cfg,const Json& j) {
    std::set<do1::Layout> held;
    auto reserve=[&](int first,int count,std::vector<v5::Deal>* out) {
      for (int i=0;i<count;++i) {
        const auto d=v5::deal(cfg.value.library,first+i,cfg.rules);
        if (out) out->push_back(d);
        for (auto& row:d.ranks) held.insert(do1::family(row));
      }
    };
    reserve(j.at("trigger_seed").integer(),j.at("trigger_games").integer(),nullptr);
    reserve(j.at("probe_seed").integer(),j.at("probe_reserve").integer(),&probe);
    reserve(j.at("pilot_seed").integer(),j.at("screen_cap").integer(),&pilot);
    reserve(j.at("ablation_seed").integer(),j.at("ablation_cap").integer(),nullptr);
    families=held.size();
    std::ifstream in(cfg.value.library);
    for (std::string line;std::getline(in,line);) {
      std::istringstream input(line);
      int8_t row[kPiecesPerSeat];
      for (auto& r:row) {
        int rank;
        expect_value(bool(input>>rank) && rank>=Flag && rank<RankCount,"library rank");
        r=static_cast<int8_t>(rank);
      }
      expect_value(valid_layout(row),"invalid library layout");
      if (held.count(do1::family(row))) { ++purged; continue; }
      ++used;
      for (int slot=0;slot<kPiecesPerSeat;++slot) ++counts[slot][row[slot]];
    }
    expect_value(used>0 && used+purged==1615 && purged>=int(families) && probe.size()==50 &&
                 pilot.size()==150,"prior partition");
  }
};

struct Match : Table {
  const do1::BeliefPackage& model;
  std::vector<do1::History> streams;
  do1::Stats stats;
  int64_t partners=0,visits=0;
  int active=0,changed=0,different=0;
  Match(const v5::Deal& d,const Config& c,const do1::BeliefPackage& b) : Table(d,c),model(b) {
    for (int i=0;i<kSeats;++i) streams.emplace_back(observe(state,i,dark));
  }
  StepInfo apply(Move m) {
    const auto e=play(m);
    for (auto& h:streams) h.advance(observe(state,h.view.viewer,dark),m,e.outcome,cfg.rules);
    return e;
  }
  Move pick(bool uniform,bool control) {
    const auto& h=streams[state.to_move];
    const auto start=Clock::now();
    const auto x=select(h,model,cfg,uniform);
    stats.d1.add(start);
    if (stats.d1.peak>2000) {
      std::cerr<<"two second stop: ply="<<state.ply<<" depth="<<x.depth
               <<" nodes="<<x.nodes<<" ms="<<stats.d1.peak<<std::endl;
      throw std::runtime_error("cost guard");
    }
    expect_value(x.nodes<=cfg.nodes && is_legal(state,x.move),"candidate budget/legality");
    stats.depth2+=x.depth==2; stats.nodes+=x.nodes; stats.extensions+=x.extensions;
    stats.max_nodes=std::max(stats.max_nodes,x.nodes);
    partners+=x.partners; visits+=x.visits; active+=x.visits>0;
    if (control) {
      const auto z=select(h,model,cfg,uniform,true);
      expect_value(z.nodes==x.nodes && z.depth==x.depth && z.extensions==x.extensions &&
                   z.visits==x.visits,"zero leaf work");
      stats.changed+=!(z.move==x.move);
      if (!uniform) {
        const auto flat=select(h,model,cfg,true);
        expect_value(flat.nodes==x.nodes && flat.depth==x.depth && flat.visits==x.visits,"unequal ablation");
        changed+=!(flat.move==x.move);
        different+=flat.value!=x.value;
        if (!(flat.move==x.move) && changed==1)
          std::cerr<<"root difference: ply="<<state.ply<<" uniform="<<int(flat.move.from)<<"-"<<int(flat.move.to)
                   <<" weighted="<<int(x.move.from)<<"-"<<int(x.move.to)<<" nodes="<<x.nodes<<std::endl;
      }
    }
    return x.move;
  }
  void print() {
    stats.proof_calls=calls; stats.proof_moves=wins;
    stats.v3={gate.n,gate.ms,gate.peak};
    stats.print();
    std::cout<<",\"partner_turns\":"<<partners<<",\"partner_children\":"<<visits
             <<",\"vs_uniform_changed\":"<<changed<<",\"vs_uniform_value\":"<<different
             <<",\"partner_active\":"<<active<<"}"<<std::endl;
  }
};

void probe(const Json& j,const Config& cfg,const Panel& panel,const do1::BeliefPackage& model,bool uniform) {
  int left=j.at("probe_positions").integer(),stride=j.at("probe_stride").integer();
  const int per=j.at("probe_per_deal").integer();
  expect_value(left==200 && stride>0 && per>0,"cost panel");
  int index=0;
  for (const auto& d:panel.probe) {
    Match t(d,cfg,model);
    std::cerr<<"probe seed="<<j.at("probe_seed").integer()+index<<std::endl;
    while (t.state.result==Result::Ongoing && t.stats.d1.n<per && left) {
      if (t.state.ply%stride==0) {
        t.pick(uniform,true);
        --left;
      }
      t.apply(t.practice());
    }
    std::cout<<"{\"probe\":"<<index<<",\"seed\":"<<j.at("probe_seed").integer()+index
             <<",\"plies\":"<<t.state.ply;
    t.print();
    ++index;
    if (!left) break;
  }
  expect_value(!left,"insufficient roots");
}

void game(const Config& cfg,const do1::BeliefPackage& model,const v5::Deal& d,int seed,int index,int team) {
  Match t(d,cfg,model);
  const auto& s=t.state;
  EndReason end=EndReason::None;
  int first_flag=kNone,flags[2]{},contacts[2]{},retired[2]{},reveals[2]{};
  unsigned actors=0;
  while (s.result==Result::Ongoing) {
    const int side=int(team_of(s.to_move)!=team);
    actors|=1u<<s.to_move;
    const auto e=t.apply(side ? t.practice() : t.pick(false,false));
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
  expect_value(end!=EndReason::None && t.stats.d1.n+t.gate.n==s.ply,"match coverage");
  std::cout<<"{\"deal\":"<<index<<",\"seed\":"<<seed<<",\"team\":"<<team<<",\"first\":"<<d.first
           <<",\"actors\":"<<actors<<",\"plies\":"<<s.ply<<",\"result\":"<<int(s.result)
           <<",\"end_reason\":"<<int(end)<<",\"first_flag_lost_by\":"<<first_flag;
  std::cout<<",\"flags_lost\":"; array_json(std::cout,flags,2);
  std::cout<<",\"contacts\":"; array_json(std::cout,contacts,2);
  std::cout<<",\"retirements\":"; array_json(std::cout,retired,2);
  std::cout<<",\"reveals\":"; array_json(std::cout,reveals,2);
  t.print();
}

int run(int argc,char** argv) {
  expect_value(argc>=2,"missing stage");
  const std::string stage=argv[1];
  const auto j=plan();
  const Config cfg(j);
  const Panel panel(cfg,j);
  const do1::BeliefPackage model{OpeningPrior(panel.counts,cfg.alpha)};
  const bool uniform=stage=="prototype";
  const bool playing=stage=="pilot" && argc==4;
  fixtures(cfg,model,uniform);
  std::cout<<std::setprecision(15)<<"{\"isolation\":16,\"rules\":\""<<rules_hash(cfg.rules)
           <<"\",\"observation\":\""<<cfg.obs_hash<<"\",\"prior\":\""<<fnv1a(&panel.counts,sizeof(panel.counts))
           <<"\",\"training\":"<<panel.used<<",\"purged\":"<<panel.purged<<",\"families\":"<<panel.families
           <<",\"uniform\":"<<int(uniform)<<"}"<<std::endl;
  if (uniform || stage=="probe") probe(j,cfg,panel,model,uniform);
  else if (stage=="screen" && argc==3) {
    const int i=std::stoi(argv[2]);
    expect_value(i>=j.at("pilot_deals").integer() && i<j.at("screen_cap").integer(),"continuation only");
    for (int team=0;team<2;++team)
      game(cfg,model,panel.pilot.at(i),j.at("pilot_seed").integer()+i,i,team);
  }
  else if (playing) {
    const int begin=std::stoi(argv[2]),end=std::stoi(argv[3]);
    expect_value(begin>=0 && end>begin && end<=j.at("pilot_deals").integer() && end<=20,"pilot only");
    for (int i=begin;i<end;++i) for (int team=0;team<2;++team)
      game(cfg,model,panel.pilot.at(i),j.at("pilot_seed").integer()+i,i,team);
  }
  else expect_value(stage=="test","unknown stage");
  return 0;
}
}

int main(int argc,char** argv) {
  try { return do2::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
