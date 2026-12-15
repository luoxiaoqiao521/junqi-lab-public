#pragma once
#include "search.h"
#include "../do1/controls.h"

namespace do2 {
inline bool same(const ResultChoice& a,const ResultChoice& b) {
  return a.move==b.move && a.value==b.value && a.depth==b.depth && a.nodes==b.nodes &&
         a.extensions==b.extensions && a.partners==b.partners && a.visits==b.visits && a.hits==b.hits;
}

inline void two_reveals(Position pos,const Config& cfg) {
  // Both unseen commanders disappear in a single public event.
  for (const auto& a:actions(pos,false,cfg)) {
    const auto m=a.move;
    const int attacker=pos.board.to_move,defender=pos.board.seat_at[m.to];
    if (defender<0 || !(a.route&(1u<<Marshal)) || Board::get().node(m.to).kind==NodeKind::HQ) continue;
    pos.p=pos.pub;
    for (int n:{m.from,m.to}) {
      const int id=pos.board.id_at[n];
      pos.p[id]=pos.pub[id]=do1::certain(Marshal);
    }
    const auto branches=contacts(pos,a,cfg.rules);
    expect_value(branches.size()==1,"marshal contact");
    double mass=0;
    unsigned combinations=0;
    expand(pos,m,branches.front(),cfg.rules,[&](const Position& child,double w) {
      unsigned index=0;
      for (int seat:{attacker,defender}) {
        const int left=bd1::hq(seat,0),right=bd1::hq(seat,1);
        const double l=child.at(left)[Flag];
        expect_value(child.board.flag_revealed[seat] && (l==0 || l==1) && child.at(right)[Flag]==1-l &&
          child.shared(left)[Flag]==l && child.shared(right)[Flag]==1-l,"double reveal heads");
        index=index*2+unsigned(l);
      }
      combinations|=1u<<index; mass+=w;
    });
    expect_value(combinations==15 && std::abs(1-mass)<1e-9,"missing joint reveal branch");
    return;
  }
  throw std::runtime_error("missing marshal fixture");
}

inline void policy_check(Position root,const Config& cfg,int viewer,bool uniform) {
  // Alter every private row and every proxy rank. Observe exactly the
  // same public partner move support, weights and order.
  root.board.to_move=static_cast<int8_t>(viewer^2);
  const auto expected=partner_moves(root,cfg,uniform);
  const auto flat=partner_moves(root,cfg,true);
  expect_value(flat.size()==expected.size() && !flat.empty(),"uniform support");
  bool varied=false;
  for (size_t k=0;k<flat.size();++k) {
    expect_value(flat[k].move==expected[k].move && flat[k].weight==1,"ablation routes");
    varied|=expected[k].weight!=expected.front().weight;
  }
  expect_value(varied!=uniform,"public softmax inactive");
  for (int n=0;n<kNodes;++n) if (root.board.seat_at[n]>=0) {
    root.p[root.board.id_at[n]]=do1::certain(Marshal);
    dark_proof::assign(root.board,n,Marshal);
  }
  const auto actual=partner_moves(root,cfg,uniform);
  expect_value(expected.size()==actual.size() && !actual.empty(),"partner support");
  for (size_t k=0;k<actual.size();++k)
    expect_value(expected[k].move==actual[k].move && expected[k].weight==actual[k].weight &&
                 actual[k].weight>0,"partner reads private ranks");
}

inline void double_open_check(const State& start,int viewer,Move m,const Config& cfg,
                              const do1::BeliefPackage& model) {
  auto s=start;
  do1::History h(observe(s,viewer,do1::dual));
  const auto e=step(s,m,cfg.rules);
  h.advance(observe(s,viewer,do1::dual),m,e.outcome,cfg.rules);
  const auto expected=do1::choose(h,model,cfg);
  const auto actual=select(h,model,cfg,false,false,do1::dual);
  expect_value(actual.move==expected.move && actual.value==expected.value && actual.depth==expected.depth &&
               actual.nodes==expected.nodes && actual.extensions==expected.extensions &&
               actual.partners==0,"D1 double-open parity");
}

inline void fixtures(const Config& cfg,const do1::BeliefPackage& model,bool uniform) {
  int reached=0;
  for (int i=0;i<16;++i) {
    const int viewer=i%4,first=(viewer+1)%4;
    Rng rng(cfg.isolation_seed+i);
    int8_t layouts[kSeats][kPiecesPerSeat];
    for (auto& row:layouts) generate_layout(row,rng);
    State a,b;
    init_state(a,layouts,first,cfg.rules);
    for (int s=0;s<kSeats;++s) if (s!=viewer) {
      generate_layout(layouts[s],rng);
      expect_value(valid_layout(layouts[s]) &&
        !std::equal(layouts[s],layouts[s]+kPiecesPerSeat,a.rank_of+s*kPiecesPerSeat),"hidden swap");
    }
    init_state(b,layouts,first,cfg.rules);
    std::vector<Move> moves;
    legal_moves(a,moves);
    const auto quiet=std::find_if(moves.begin(),moves.end(),[&](Move m) {
      return a.seat_at[m.to]<0 && is_legal(b,m);
    });
    expect_value(quiet!=moves.end(),"common quiet route");
    double_open_check(a,viewer,*quiet,cfg,model);
    do1::History h(observe(a,viewer,dark)),alt(observe(b,viewer,dark));
    expect_value(same_observation(h.view,alt.view),"initial isolation");
    for (auto pair:{std::pair{&a,&h},std::pair{&b,&alt}}) {
      const auto e=step(*pair.first,*quiet,cfg.rules);
      pair.second->advance(observe(*pair.first,viewer,dark),*quiet,e.outcome,cfg.rules);
    }
    expect_value(same_observation(h.view,alt.view) && h.view.turn==viewer,"prefix isolation");
    const auto x=select(h,model,cfg,uniform),y=select(alt,model,cfg,uniform),z=select(h,model,cfg,uniform);
    expect_value(same(x,y) && same(x,z) && is_legal(a,x.move) && is_legal(b,x.move),"search isolation");
    reached+=x.partners>0;
    auto root=predict(h,model);
    if (i==0) {
      do1::controls(root,cfg);
      two_reveals(root,cfg);
      Tree t{cfg,viewer,uniform,false};
      const auto v=t.value(root,1,kNone);
      const int used=t.nodes;
      expect_value(t.value(root,1,kNone)==v && used==t.nodes && t.hits==1,"warm table");
      const auto key=signature(root);
      const int id=root.board.id_at[x.move.from];
      auto other=root;
      other.p[id]={};
      expect_value(signature(other)!=key,"private key");
      other=root; other.pub[id]={};
      expect_value(signature(other)!=key,"public key");
    }
    policy_check(root,cfg,viewer,uniform);
  }
  expect_value(reached>0,"partner never reached");
}
}
