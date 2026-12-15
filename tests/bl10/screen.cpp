// Build as a test-only DLL. Reuse the native dealer, prefix controls and
// both D1 arms verbatim. The included CLI main is never an entry point.
#include "../do1/screen/match.cpp"
#include "diagnostic.h"

namespace bl10 {
struct Experiment {
  Json plan=parse_json(read_text("tests/bl10/plan.json"));
  Json original=parse_json(read_text("tests/do1/plan.json"));
  Settings cfg{original};
  Panel panel{cfg,original};
  BeliefPackage base{OpeningPrior(panel.counts,cfg.alpha)};
  screen::Fresh sample(const char* key) const {
    return {panel,cfg,plan.at("seeds").at(key).integer(),plan.at("cap").integer()};
  }
};
inline const Experiment& experiment() {
  static const Experiment e;
  return e;
}

void probe(std::ostream& out,const Experiment& x) {
  const auto& cfg=x.cfg;
  fixtures(cfg,x.base);
  const auto changed=screen::isolation(cfg,x.base);
  int count=0,flips=0;
  Timing cost;
  double variation=0;
  for (const auto& deal:x.panel.probe) {
    Table t(deal,cfg,x.base);
    while (t.state.result==Result::Ongoing && t.state.ply<80 && count<x.plan.at("probe").integer()) {
      if (t.state.ply%8==0) {
        const auto& h=t.streams[t.state.to_move];
        const auto b=choose(h,x.base,cfg);
        const auto root=x.base.predict(h);
        const auto start=Clock::now();
        flips+=sensitivity(root,b,cfg,[&](int,double w){variation+=w;});
        cost.add(start);
        const auto pos=hindsight(root,t.state);
        const auto c=oracle(pos,cfg);
        expect_value(is_legal(t.state,c.move) && c.depth==2 &&
          std::abs(fixed(pos,find_action(pos,c.move,cfg),cfg)-c.value)<1e-7,"oracle value parity");
        ++count;
      }
      t.play(t.gate());
    }
    if (count==x.plan.at("probe").integer()) break;
  }
  expect_value(variation>0 && count==100,"inactive sensitivity");
  out<<"{\"B_isolation\":16,\"L_isolation\":16,\"L_value_changes\":"<<changed
     <<",\"rules\":\""<<rules_hash(cfg.rules)<<"\",\"observation\":\""<<cfg.obs_hash
     <<"\",\"prior\":\""<<fnv1a(&x.panel.counts,sizeof(x.panel.counts))
     <<"\",\"flips\":"<<flips<<",\"swing\":"<<variation;
  out<<",\"ms\":"<<cost.ms<<",\"max_ms\":"<<cost.peak<<",\"decisions\":"<<cost.n<<"}";
}

void contest(std::ostream& out,const Experiment& x,int arm,int i,int team) {
  static const auto practice=x.sample("practice"),against_b=x.sample("B");
  const auto& [seed,deal]=(arm ? against_b : practice).deals.at(i);
  Table t(deal,x.cfg,x.base);
  const auto& s=t.state;
  auto& st=t.stats;
  int first=kNone,nodes_b=0,top_b=0,full_b=0;
  unsigned actors=0;
  EndReason end=EndReason::None;
  while (s.result==Result::Ongoing) {
    actors|=1u<<s.to_move;
    const auto& h=t.streams[s.to_move];
    const bool diagnostic=team_of(s.to_move)==team;
    Move m;
    if (!diagnostic && !arm) m=t.gate();
    else {
      const auto start=Clock::now();
      const auto c=diagnostic ? oracle(hindsight(x.base.predict(h),s),x.cfg) : choose(h,x.base,x.cfg);
      (diagnostic ? st.d1 : st.v3).add(start);
      if (diagnostic) {
        st.depth2+=c.depth==2; st.nodes+=c.nodes; st.extensions+=c.extensions;
        st.max_nodes=std::max(st.max_nodes,c.nodes);
      } else {
        nodes_b+=c.nodes; top_b=std::max(top_b,c.nodes); full_b+=c.depth==2;
      }
      m=c.move;
    }
    const auto r=t.play(m);
    end=r.end_reason;
    for (int k=0;k<kSeats;++k) if (first<0 && r.exit_reason[k]==ExitReason::FlagRemoved)
      first=int(team_of(k)!=team);
  }
  out<<"{\"seed\":"<<seed<<",\"deal\":"<<i<<",\"team\":"<<team<<",\"first\":"<<deal.first
     <<",\"result\":"<<int(s.result)<<",\"end_reason\":"<<int(end)<<",\"plies\":"<<s.ply
     <<",\"actors\":"<<actors<<",\"first_flag_lost_by\":"<<first
     <<",\"nodes_B\":"<<nodes_b<<",\"top_B\":"<<top_b<<",\"full_B\":"<<full_b;
  for (auto key:{"d1","gate"}) {
    const auto& timer=key[0]=='d' ? st.d1 : st.v3;
    out<<",\""<<key<<"\":{\"n\":"<<timer.n<<",\"ms\":"<<timer.ms<<",\"max_ms\":"<<timer.peak<<"}";
  }
  out<<",\"nodes\":"<<st.nodes<<",\"max_nodes\":"<<st.max_nodes<<",\"depth2\":"<<st.depth2
     <<",\"extensions\":"<<st.extensions<<",\"proof_calls\":"<<st.proof_calls
     <<",\"proof_moves\":"<<st.proof_moves<<",\"vs_zero_changed\":0";
  out<<"}";
}

extern "C" __declspec(dllexport) const char* bl_screen(int arm,int index,int team) noexcept {
  thread_local std::string result;
  try {
    std::ostringstream out;
    out<<std::setprecision(16);
    const auto& x=experiment();
    if (arm<0) probe(out,x);
    else contest(out,x,arm,index,team);
    result=out.str();
    return result.c_str();
  } catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return nullptr; }
  catch (...) { return nullptr; }
}
}
