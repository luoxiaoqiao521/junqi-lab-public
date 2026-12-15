#pragma once
#include "controls.h"

namespace do1 {
// The arbiter changes both hidden deployments before a common quiet prefix.
// Also perturb the private ranks of the searching team, holding the public
// history fixed, and compare the opponent policy separately.
inline void fixtures(const Settings& cfg,const BeliefPackage& model) {
  for (int i=0;i<16;++i) {
    const int viewer=i%4;
    Rng rng(cfg.isolation_seed+i);
    int8_t layouts[4][kPiecesPerSeat];
    for (auto& row:layouts) generate_layout(row,rng);
    const int first=(viewer+1)%4;
    State original;
    init_state(original,layouts,first,cfg.rules);
    auto alternate=original;
    for (int s:{first,first^2}) {
      for (int j=1;j<5;++j) if (layouts[s][j]!=layouts[s][0]) {
        std::swap(layouts[s][j],layouts[s][0]);
        break;
      }
      expect_value(valid_layout(layouts[s]),"invalid counterfactual");
    }
    init_state(alternate,layouts,first,cfg.rules);
    expect_value(state_hash(original)!=state_hash(alternate),"unchanged hidden ranks");
    auto stream=[&](const State& s) { return History(observe(s,viewer,dual)); };
    auto a=stream(original),b=stream(alternate);
    std::vector<Move> moves;
    legal_moves(original,moves);
    const auto it=std::find_if(moves.begin(),moves.end(),[&](Move m) {
      return original.seat_at[m.to]<0 && is_legal(alternate,m);
    });
    expect_value(it!=moves.end(),"missing common route");
    for (auto pair:{std::pair{&original,&a},std::pair{&alternate,&b}}) {
      const auto e=step(*pair.first,*it,cfg.rules);
      pair.second->advance(observe(*pair.first,viewer,dual),e.move,e.outcome,cfg.rules);
    }
    expect_value(same_observation(a.view,b.view) && a.view.turn==viewer,"counterfactual observation");
    const auto x=choose(a,model,cfg), y=choose(b,model,cfg), z=choose(a,model,cfg);
    for (auto r:{y,z}) expect_value(x.move==r.move && x.value==r.value && x.nodes==r.nodes &&
      x.depth==r.depth && r.depth>0 && is_legal(original,r.move),"search isolation or determinism");
    auto pos=model.predict(a);
    if (!i) controls(pos,cfg);
    const auto key=signature(pos);
    const int id=pos.board.id_at[x.move.from];
    pos.p[id]=certain(pos.p[id][Engineer]==1 ? Bomb : Engineer);
    expect_value(signature(pos)!=key,"belief cache alias");
    pos=model.predict(a);
    pos.board.to_move=static_cast<int8_t>(first);
    auto policy=actions(pos,true,cfg);
    for (int n=0;n<kNodes;++n) if (pos.board.seat_at[n]>=0 && team_of(pos.board.seat_at[n])==team_of(viewer)) {
      pos.p[pos.board.id_at[n]]=certain(Marshal);
      dark_proof::assign(pos.board,n,Marshal);
    }
    auto changed=actions(pos,true,cfg);
    expect_value(policy.size()==changed.size() && !policy.empty(),"enemy options use private ranks");
    for (size_t k=0;k<policy.size();++k)
      expect_value(policy[k].move==changed[k].move && policy[k].weight==changed[k].weight,
                   "enemy scores use private ranks");
  }
}
}
