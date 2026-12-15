#pragma once
#include "search.h"

namespace do1 {
inline void inventory_controls(Position pos,int seat,int contact) {
  pos.constrain(seat,false);
  pos.constrain(seat,true);
  for (int n=0;n<kNodes;++n) if (n!=contact && pos.board.seat_at[n]==seat)
    expect_value(pos.at(n)[Marshal]==0 && pos.shared(n)[Marshal]==0,"duplicate surviving marshal");
  const int left=bd1::hq(seat,0),right=bd1::hq(seat,1);
  pos.p[pos.board.id_at[left]][Flag]=0;
  pos.constrain(seat,false);
  expect_value(pos.at(right)[Flag]==1 && pos.shared(right)[Flag]<1,"live HQ support or private inference leak");
}

// Force public event classes on an arbitrary contact. The endpoint ranks
// below are synthetic probability rows, never library identities.
inline void controls(const Position& root,const Settings& cfg) {
  Search search{cfg,team_of(root.board.to_move),false};
  const double cold=search.value(root,1,kNone);
  const int used=search.nodes;
  expect_value(search.value(root,1,kNone)==cold && search.nodes==used && search.hits==1,"cache replay");
  const auto before=signature(root);
  bool found=false;
  for (auto a:actions(root,false,cfg)) {
    const auto m=a.move;
    const int enemy=root.board.seat_at[m.to];
    if (enemy<0 || Board::get().node(m.to).kind==NodeKind::HQ || !(a.route&(1u<<Company))) continue;
    Position pos=root;
    const int from=pos.board.id_at[m.from],to=pos.board.id_at[m.to];
    pos.p[from]=pos.pub[from]=certain(Company);
    auto& row=pos.p[to];
    row={};
    for (int r:{Bomb,Mine,Platoon,Company,Marshal}) row[r]=0.2;
    pos.pub[to]=row;
    const auto branches=contacts(pos,a,cfg.rules);
    expect_value(branches.size()==3,"merge indistinguishable contact classes");
    std::array<double,bd1::Classes> mass{};
    for (const auto& b:branches) {
      for (int k=0;k<bd1::Classes;++k) mass[k]+=b.classes[k];
      if (b.seen.result==Outcome::DefenderWins)
        expect_value(std::abs(b.survivor[Mine]-.5)<1e-9 && b.survivor[Marshal]==b.survivor[Mine],
                     "surviving defender posterior");
    }
    for (int k=0;k<bd1::FlagHit;++k) expect_value(std::abs(mass[k]-.2)<1e-9,"class probabilities");
    pos.p[from]=pos.pub[from]=certain(Bomb);
    pos.p[to]=pos.pub[to]=certain(Marshal);
    inventory_controls(pos,enemy,m.to);
    const auto reveal=contacts(pos,a,cfg.rules);
    double z=0;
    int outcomes=0;
    settle(pos,m,reveal.at(0),cfg.rules,[&](const Position& child,double weight) {
      const auto left=flag_mass(child,enemy,bd1::hq(enemy,0));
      const auto right=flag_mass(child,enemy,bd1::hq(enemy,1));
      expect_value(child.board.flag_revealed[enemy] && left+right==1 && (left==0)!=(right==0),"flag reveal");
      z+=weight; ++outcomes;
    });
    expect_value(outcomes==2 && std::abs(z-1)<1e-9,"HQ split");
    pos.p[from]=pos.pub[from]=certain(Engineer);
    pos.p[to]=pos.pub[to]=certain(Flag);
    const auto flag=contacts(pos,a,cfg.rules);
    expect_value(flag.at(0).classes[bd1::FlagHit]==1,"flag contact");
    settle(pos,m,flag.at(0),cfg.rules,[&](const Position& child,double w) {
      expect_value(child.board.out[enemy] && w==1,"core flag elimination");
    });
    found=true;
    break;
  }
  expect_value(found && signature(root)==before,"contact fixture or branch isolation");
}
}
