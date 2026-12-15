#pragma once
#include "../../sim/config.h"
#include "../../core/layout.h"
#include "../../sim/visible_terminal.h"
#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <numeric>
#include <optional>

namespace forge {
using namespace jq;
using Clock=std::chrono::steady_clock;
inline double seconds(Clock::time_point t) { return std::chrono::duration<double>(Clock::now()-t).count(); }
inline void require(bool ok,const char* message) { if (!ok) throw std::runtime_error(message); }

inline int pos(const Json& j,const char* key,int maximum=100000000) {
  int value=j.at(key).integer();
  require(value>0 && value<=maximum,"invalid positive setting");
  return value;
}

struct Settings {
  Json j;
  Rules rules{};
  std::array<double,RankCount> value{};
  std::array<double,3> pressure{};
  int nodes{},v4depth{},v5depth{},qdepth{},range{},judge{},multiplier{},window{},loss{},proof{},proof_depth{};
  double advance{},heavy{},win{},ply_cost{},threat_w{};
  bool rail{},threat{},lmr{};
  void check_fourth() const {
    const auto& r=j.at("round4");
    for (auto key:{"defence_nodes","far_road","training_seed","training_deals","opening_plies","split_seed",
                   "shrink_milli","phase_full","candidate_seed","direct_cp","immediate_cp","rail_cp","logit_milli"}) pos(r,key);
    require(pos(r,"defence_plies",16)>=4 && pos(r,"quiet_samples",8)>=4 && pos(r,"opening_percent",99)>0 &&
            r.at("previous").str()=="rv2-hour3" && r.at("model").str()=="data/derived/forge/rv2-hour4/outcome.txt",
            "invalid fourth cycle");
  }
  void check_run_settings() const {
    check_fourth();
    require(j.at("layout_sha256").str().size()==64,"bad layout fingerprint");
    for (auto key:{"library_min","proof_sample","rollout_sample","quick_seconds","workers","aa_deals",
                  "first_aa","first_replay","replay_deals","bootstrap_seed","bootstrap_repeats",
                  "confirmation_pairs","block_seconds","max_lock_seconds"}) pos(j,key);
    const auto& sim=j.at("simulation");
    for (auto key:{"seed","repeats","draw_percent","fixed_pairs"}) pos(sim,key);
    require(sim.at("draw_percent").integer()<100 && !sim.at("elos").array.empty(),"bad simulation");
    for (const auto& e:sim.at("elos").array) e.integer();
    require(j.at("expected_small").type=='a',"expected small-gain list");
    for (const auto& name:j.at("expected_small").array) name.str();
    require(pos(j,"workers")<=12 && pos(j,"block_seconds")<=1150 && pos(j,"max_lock_seconds")<=3600,
            "invalid resource limits");
    const auto& gen=j.at("cycle");
    for (auto key:{"pair_ms","expected_pairs_centi","batch","cap","aa_seed","aa_pairs","known_seed",
                  "known_pairs","anchor_seed","anchor_pairs","double_seed","probe_seed","probe_roots",
                  "candidate_seed","seed_stride","ridge_micro","fit_iterations","judge_games","judge_seed","clock_window"})
      pos(gen,key);
    const auto& bounds=gen.at("phase_ends").array;
    const auto& lengths=gen.at("seconds").array;
    int total=0;
    for (const auto& x:lengths) { require(x.integer()>0,"invalid duration"); total+=x.integer(); }
    require(lengths.size()==5 && total<=3600 && gen.at("candidates").array.size()>=3 &&
            bounds.size()==2 && bounds[0].integer()>0 && bounds[1].integer()>bounds[0].integer(),"bad cycle");
    pos(gen,"proof_share_percent",99); pos(gen,"extensions",4); pos(gen,"hold_percent",99);
    pos(gen,"clock_percent",100);
    const auto& third=j.at("round3");
    for (auto key:{"confirm_seed","timed_seed","double_seed","lower_seed","training_seed","policy_seed",
                   "split_seed","top_k","iterations","step_milli"}) pos(third,key);
    require(pos(third,"confirm_cap",300)<=pos(j.at("C"),"cap") && pos(third,"min_depth",32)>=3 &&
            pos(third,"training_deals",1000)>=10 && third.at("previous").str()=="rv2-hour2" &&
            third.at("model").str()=="data/derived/forge/rv2-hour3/policy.txt","invalid third cycle");
    const auto& r=j.at("round2");
    for (auto key:{"panel_seed","roots","profile_roots","b3_seconds","aspiration_cp","exchange_plies",
                   "speed_floor_percent","seed","slots","cutoff_seconds","cache_entries"}) pos(r,key);
    require(r.at("probe_nodes").array.size()==4 && !r.at("previous").str().empty() &&
            pos(r,"roots")==200 && pos(r,"profile_roots")<=200 && pos(r,"slots")==6 &&
            pos(r,"cutoff_seconds")<3600 && pos(r,"speed_floor_percent")<=100,"invalid second cycle");
    for (const auto& x:r.at("probe_nodes").array) require(x.integer()>0,"invalid B3 budget");
  }
  void load(const std::string& file) {
    j=parse_json(read_text(file));
    require(j.at("schema").integer()==1,"bad schema");
    check_run_settings();
    std::string err;
    require(parse_rules(read_text(j.at("rules").str()),rules,err),"invalid rules");
    require(validate_observation(read_text(j.at("observation").str()),rules)==IdentityVisibility::AllIdentities,
            "forge requires full observation");
    const auto& c=j.at("v5");
    rail=c.at("rail").boolean(); threat=c.at("threat").boolean(); lmr=c.at("lmr").boolean();
    threat_w=pos(c,"threat_weight"); v5depth=pos(c,"depth",32); v4depth=pos(j,"v4_depth",32);
    nodes=pos(j,"nodes"); qdepth=pos(j,"qdepth",16);
    judge=pos(j,"judge_nodes"); multiplier=pos(j,"judge_multiplier",10);
    window=pos(j,"history",24); require(window>=16,"invalid history");
    loss=pos(j,"loss"); proof=pos(j,"proof_nodes"); proof_depth=pos(j,"proof_depth",16);
    const auto& v=j.at("rank_centipoints").array;
    const auto& p=j.at("pressure_centipoints").array;
    require(v.size()==value.size() && p.size()==pressure.size(),"weights shape");
    for (size_t i=0;i<v.size();++i) value[i]=v[i].integer()/100.;
    for (size_t i=0;i<p.size();++i) pressure[i]=p[i].integer()/100.;
    advance=pos(j,"advance_centipoints")/100.; range=pos(j,"advance_range");
    heavy=pos(j,"heavy_percent")/100.; win=pos(j,"terminal_points"); ply_cost=pos(j,"ply_centipoints")/100.;
  }
};
inline Settings cfg;
inline State visible(const Observation& view) {
  require(view.match==MatchKind::FourSeats && view.viewer==view.turn,"invalid actor");
  const auto board=visible_terminal_board(view);
  require(bool(board),"incomplete observation");
  return *board;
}
inline Observation full_view(const State& s) { return observe(s,s.to_move,IdentityVisibility::AllIdentities); }
inline void print_move(Move m) { std::cout<<'['<<int(m.from)<<','<<int(m.to)<<']'; }
} // namespace forge
