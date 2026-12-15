#pragma once
#include "table.h"
#include "../do1/search.h"

namespace do2 {
using do1::Position;
using do1::Action;
using do1::Row;

// Same B estimator as D1. Only the viewer is known in the private stream.
// The public stream conditions even that seat on the observed prefix.
inline Position predict(const do1::History& h,const do1::BeliefPackage& model) {
  const auto& v=h.view;
  expect_value(v.match==MatchKind::FourSeats && v.viewer==v.turn,"not a four-dark turn");
  const auto shared=do1::public_view(v);
  auto mine=h.personal,common=h.shared;
  auto upper=v;
  std::array<Row,kNodes> p{},pub{};
  for (int seat=0;seat<kSeats;++seat) {
    if (std::find(v.seats,v.seats+kNodes,seat)==v.seats+kNodes) continue;
    constrain_rank_inventory(shared,common,seat);
    const auto open=seat_posterior(shared,common,seat,model.prior);
    SeatPosterior hidden;
    if (seat!=v.viewer) {
      constrain_rank_inventory(v,mine,seat);
      hidden=seat_posterior(v,mine,seat,model.prior);
    }
    for (int n=0;n<kNodes;++n) if (v.seat_at(n)==seat) {
      expect_value(seat==v.viewer ? v.rank_at(n)!=Unknown : v.rank_at(n)==shared.rank_at(n),"hidden input");
      p[n]=bd1::distribution(v,mine,&hidden,n);
      pub[n]=bd1::distribution(shared,common,&open,n);
      const auto bits=do1::mask(p[n]),movers=bits&dark_proof::movable;
      upper.ranks[n]=static_cast<int8_t>(dark_proof::first_bit(movers ? movers : bits));
    }
  }
  const auto board=visible_terminal_board(upper);
  expect_value(board.has_value(),"invalid occupancy");
  Position root{*board};
  for (int n=0;n<kNodes;++n) if (v.seat_at(n)>=0) {
    const int id=root.board.id_at[n];
    root.p[id]=p[n]; root.pub[id]=pub[n];
  }
  return root;
}

// D1 can have at most one unknown HQ on simultaneous loss of commanders.
// Here both may be unknown. Form the product only over public revelations.
template<class Visit>
void expand(const Position& pos,Move move,const do1::Branch& b,const Rules& rules,Visit visit) {
  if (!b.seen.lost_a_marshal || !b.seen.lost_d_marshal) {
    do1::settle(pos,move,b,rules,visit);
    return;
  }
  Position next=pos;
  dark_proof::assign(next.board,move.from,Marshal);
  dark_proof::assign(next.board,move.to,Marshal);
  const auto e=step(next.board,move,rules);
  expect_value(e.outcome==Outcome::BothRemoved,"marshal settlement");
  const auto reveal=[&](auto&& self,const Position& p,int seat,double mass)->void {
    while (seat<kSeats && (p.board.out[seat] || !(e.revealed_mask&(1u<<seat)))) ++seat;
    if (seat==kSeats) { visit(p,mass); return; }
    auto base=p;
    base.constrain_reveal(seat);
    const int hq[]={bd1::hq(seat,0),bd1::hq(seat,1)};
    const double z=flag_mass(base,seat,hq[0])+flag_mass(base,seat,hq[1]);
    expect_value(z>0,"missing live HQ");
    for (int n:hq) if (const auto w=flag_mass(base,seat,n)) {
      auto child=base;
      child.constrain_reveal(seat,n);
      self(self,child,seat+1,mass*w/z);
    }
  };
  reveal(reveal,next,0,b.mass);
}

// One-move change in V5 material and flag pressure on the moving and
// defending endpoints. Freeze other pieces and HQ marginals. As in D1,
// value flag removal at twice the threat weight in a shallow move policy.
inline double shallow(const Position& shared,const do1::Flags& us,const do1::Flags& them,
                      const Action& a,const Config& cfg) {
  const auto m=a.move;
  auto mover=do1::routed(shared.at(m.from),a.route);
  do1::normalize(mover,"empty public route");
  const auto& c=cfg.value;
  const double before=us.pressure(m.from,mover,c);
  if (shared.board.seat_at[m.to]<0) return us.pressure(m.to,mover,c)-before;
  const auto& target=shared.at(m.to);
  Row lost{},captured{};
  for (int i=Bomb;i<RankCount;++i) if (mover[i])
    for (int j=Flag;j<RankCount;++j) if (target[j]) {
      const auto out=resolve(i,j,cfg.rules);
      const double mass=mover[i]*target[j];
      if (out!=Outcome::AttackerWins) lost[i]+=mass;
      if (out!=Outcome::DefenderWins) captured[j]+=mass;
    }
  double delta=2*c.threat*captured[Flag]+cfg.exposure*(captured[Marshal]-lost[Marshal]);
  for (int r=Flag;r<RankCount;++r) {
    delta+=c.values[r]*(captured[r]-lost[r]);
    mover[r]-=lost[r];
  }
  return delta+us.pressure(m.to,mover,c)-before+them.pressure(m.to,captured,c);
}

inline std::vector<Action> partner_moves(const Position& pos,const Config& cfg,bool uniform,int only=kNone) {
  auto shared=pos;
  shared.p=shared.pub;
  // Route enumeration supplies both trial ranks itself. Erase proxy
  // identities so neither enumeration nor scoring can inspect them.
  std::fill_n(shared.board.rank_at,kNodes,int8_t(Unknown));
  std::fill_n(shared.board.rank_of,kPieces,int8_t(Unknown));
  auto moves=do1::actions(shared,false,cfg);
  if (only>=0 && std::none_of(moves.begin(),moves.end(),[&](const Action& a){return a.move.to==only;}))
    return {};  // Every action stands pat at the recapture horizon.
  if (uniform) {
    for (auto& a:moves) a.weight=1;
    return moves;
  }
  const int side=team_of(shared.board.to_move);
  const do1::Flags us(shared,side),them(shared,side^1);
  for (auto& a:moves) a.weight=std::exp(shallow(shared,us,them,a,cfg)/cfg.temperature);
  return moves;  // Normalized by the sum over all public routes in Tree.
}

struct ResultChoice : do1::Choice {
  int partners=0,visits=0;
};

struct Tree {
  const Config& cfg;
  int viewer;
  bool uniform,zero,double_open=false;
  int nodes=0,extensions=0,hits=0,partners=0,visits=0;
  std::unordered_map<uint64_t,double> table{};
  double value(const Position& pos,int depth,int recapture,Move* best=nullptr) {
    const auto& s=pos.board;
    const int team=team_of(viewer);
    if (s.result!=Result::Ongoing || (!depth && recapture<0)) return evaluate(pos,team,cfg,zero);
    const bool partner=!double_open && s.to_move==(viewer^2);
    const bool chance=partner || team_of(s.to_move)!=team;
    const bool quiet=depth==0;
    const double stand=quiet ? evaluate(pos,team,cfg,zero) : -1e10;
    uint64_t key=0;
    if (!best && !quiet) {
      key=mix_seed(signature(pos),depth);
      const auto old=table.find(key);
      if (old!=table.end()) { ++hits; return old->second; }
    }
    const auto moves=partner ? partner_moves(pos,cfg,uniform,quiet ? recapture : kNone) : actions(pos,chance,cfg);
    partners+=partner;
    if (partner && quiet && moves.empty()) return stand;
    expect_value(!moves.empty(),"no supported move");
    double score=chance ? 0 : stand,z=0;
    for (const auto& a:moves) {
      const auto m=a.move;
      double sum=stand;
      if (!quiet || m.to==recapture) {
        // Unavailable to this observer after a hypothetical collision:
        // keep its public policy mass as stand pat at the extension boundary.
        if (partner && !(do1::mask(pos.at(m.from))&a.route)) {
          expect_value(quiet,"unsupported route before horizon");
        } else {
          sum=0;
          const bool hit=s.seat_at[m.to]>=0;
          for (const auto& b:contacts(pos,a,cfg.rules))
            expand(pos,m,b,cfg.rules,[&](const Position& child,double weight) {
              if (nodes==cfg.nodes) throw v5::detail::OutOfNodes{};
              ++nodes; extensions+=quiet; visits+=partner;
              const int extend=depth==1 && hit && child.board.seat_at[m.to]>=0 ? m.to : kNone;
              sum+=weight*value(child,std::max(0,depth-1),extend);
            });
        }
      }
      if (chance) { score+=a.weight*sum; z+=a.weight; }
      else if (sum>score) { score=sum; if (best) *best=m; }
    }
    if (chance) score/=z;
    if (!best && !quiet) table.emplace(key,score);
    return score;
  }
};

inline ResultChoice select(const do1::History& h,const do1::BeliefPackage& model,const Config& cfg,
                           bool uniform,bool zero=false,IdentityVisibility mode=dark) {
  expect_value(mode==dark || mode==do1::dual,"unsupported visibility");
  const auto root=mode==dark ? predict(h,model) : model.predict(h);
  Tree tree{cfg,h.view.viewer,uniform,zero,mode==do1::dual};
  ResultChoice choice{};
  for (int depth=1;depth<=cfg.depth;++depth) {
    Move m;
    try {
      const auto v=tree.value(root,depth,kNone,&m);
      expect_value(std::isfinite(v),"nonfinite score");
      choice.move=m; choice.depth=depth; choice.value=v;
    } catch (const v5::detail::OutOfNodes&) { break; }
  }
  expect_value(choice.depth>0,"budget short of depth one");
  choice.nodes=tree.nodes; choice.extensions=tree.extensions; choice.hits=tree.hits;
  choice.partners=tree.partners; choice.visits=tree.visits;
  return choice;
}
}
