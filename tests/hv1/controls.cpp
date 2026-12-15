// Objective invariants for the belief update and reply model.
#include "panel.h"
#include "isolation.h"

namespace hv {
void same_law(const ReplyLaw& x,const ReplyLaw& y) {
  expect_value(x.list.size()==y.list.size() && !x.list.empty(),"reply support drift");
  for (size_t i=0;i<x.list.size();++i) {
    const auto& a=x.list[i];
    const auto& b=y.list[i];
    expect_value(a.action.move==b.action.move && a.action.weight==b.action.weight &&
                 a.action.route==b.action.route && a.conditional==b.conditional,
                 "hidden policy uses private target");
  }
}
void law_check(Position p,const Config& cfg,int viewer) {
  p.board.to_move=int8_t(viewer^2);
  const ReplyLaw partner(p,cfg,true,.35);
  Position q=p;
  for (int n=0;n<kNodes;++n) if (p.board.seat_at[n]>=0) {
    q.p[p.board.id_at[n]]=do1::certain(Marshal);
    dark_proof::assign(q.board,n,Marshal);
  }
  same_law(partner,ReplyLaw(q,cfg,true,.35));
  const int enemy=(viewer+1)%4;
  p.board.to_move=q.board.to_move=int8_t(enemy);
  for (int n=0;n<kNodes;++n) if (p.board.seat_at[n]==enemy)
    q.p[p.board.id_at[n]]=p.at(n);
  const ReplyLaw x(p,cfg,false,.35),y(q,cfg,false,.35);
  same_law(x,y);
  Omission e{x.list.front().action.move};
  const ReplyLaw conditioned(p,cfg,false,.35,&e);
  same_law(x,conditioned);
  if (e.normalizer>1e-10) for (int i=0;i<x.size;++i) {
    const auto& piece=x.pieces[i];
    if (piece.node==e.observed.from) continue;
    const double z=std::inner_product(piece.alpha.begin(),piece.alpha.end(),
                                      e.likelihood[piece.node].begin(),0.);
    expect_value(std::abs(z-e.normalizer)<1e-8,"counterfactual opportunity mass");
  }
  double z=0;
  for (const auto& m:x.list) {
    expect_value(m.action.weight>0 && std::abs(mass(m.conditional,m.action.route)-1)<1e-8,
                 "invalid routed law");
    expect_value((do1::mask(m.conditional)&~do1::mask(p.at(m.action.move.from)))==0,
                 "invented rank");
    z+=m.action.weight;
  }
  expect_value(std::abs(z-1)<1e-8,"unnormalized choice probabilities");
}

// If two engineers are already pinned, a new turning route can consume
// the third slot. Using the post-choice support as the settlement parent
// would fail to remove that rank from the remaining hidden pieces.
bool forced_route(Position p,const Config& cfg) {
  const auto seat=p.board.to_move;
  p.p=p.pub;
  for (auto a:do1::actions(p,false,cfg)) {
    const auto m=a.move;
    if (a.route!=(1u<<Engineer) || p.board.seat_at[m.to]>=0) continue;
    auto base=p;
    int pins=0,other=kNone;
    for (int n=0;n<kNodes;++n) {
      if (p.board.seat_at[n]!=seat || n==m.from || !p.at(n)[Engineer] || p.at(n)[Flag]>0) continue;
      if (pins<2) {
        const int id=p.board.id_at[n];
        base.p[id]=base.pub[id]=do1::certain(Engineer);
        base.refresh(n); ++pins;
      } else other=n;
    }
    expect_value(pins==2 && other>=0,"turn fixture");
    base.constrain(seat,false); base.constrain(seat,true);
    expect_value(base.at(other)[Engineer]>0,"pre-route inventory");
    auto altered=base;
    altered.p[p.board.id_at[m.from]]=do1::certain(Engineer);
    const Options opt("cycle");
    Search search{cfg,opt,seat,team_of(seat),true};
    const double one=search.outcomes(base,a,[&](const Position& child,double) {
      expect_value(child.at(m.to)[Engineer]==1 && child.shared(m.to)[Engineer]==1 &&
                   child.at(other)[Engineer]==0 && child.shared(other)[Engineer]==0,"unpropagated route");
      return 1.;
    },&altered);
    expect_value(std::abs(one-1)<1e-9 && base.at(other)[Engineer]>0,"modified parent");
    return true;
  }
  return false;
}

// Observations carrying private identities or impossible public flags are rejected.
static void reject_unfiltered(const State& s,int viewer,const Seat& seat,bool dark) {
  const auto& h=seat.history;
  for (auto extra:{IdentityVisibility::AllIdentities,IdentityVisibility::AllyAndPublic}) {
    if (!dark && extra==IdentityVisibility::AllyAndPublic) continue;
    bool rejected=false;
    try { checked_view(observe(s,viewer,extra),dark); }
    catch (const std::runtime_error& e) { rejected=std::string(e.what())=="unfiltered observation"; }
    expect_value(rejected,"accepted excess private identities");
  }
  const int enemy=(viewer+1)%kSeats;
  for (int duplicate=0;duplicate<2;++duplicate) {
    auto bad=h.view;
    bad.revealed_flags|=uint8_t(1u<<enemy);
    if (duplicate) for (int j=0;j<2;++j) bad.ranks[bd1::hq(enemy,j)]=Flag;
    bool rejected=false;
    try { checked_view(bad,dark); }
    catch (const std::runtime_error& e) { rejected=std::string(e.what())=="inconsistent flag observation"; }
    expect_value(rejected,"inconsistent public flag accepted");
  }
}

void check(int count,const Forest& forest) {
  const Panel panel; panel.print();
  const auto& cfg=panel.cfg;
  int turns=0,compared=0,hits=0,laws=0;
  for (int i=0;i<count;++i) {
    const bool dark=i%2!=0;
    const auto model=panel.model(dark);
    const auto d=panel.deal(0,i);
    State s;
    init_state(s,d.ranks,d.first,cfg.rules);
    const int viewer=s.to_move;
    Seat seat(observe(s,viewer,mode(dark)),dark);
    reject_unfiltered(s,viewer,seat,dark);
    const auto& h=seat.history;
    auto root=dark ? do2::predict(h,model) : model.predict(h);
    const auto previous=root;
    refine(root,h,seat.trace,forest,dark,1.1);
    for (int n=0;n<kNodes;++n) if (s.seat_at[n]>=0) {
      const auto& r=root.at(n);
      expect_value(std::abs(std::accumulate(r.begin(),r.end(),0.)-1)<1e-9 &&
                   do1::mask(r)==do1::mask(previous.at(n)),"rank support or normalization");
      if (h.view.rank_at(n)!=Unknown) expect_value(r==previous.at(n),"changed visible identity");
      expect_value(root.shared(n)==previous.shared(n),"residuals touched public policy");
    }
    law_check(root,cfg,viewer);
    if (i<8) {
      const Options opt(i%4<2 ? "soft" : "learned");
      Search cached{cfg,opt,viewer,team_of(viewer),dark},direct{cfg,opt,viewer,team_of(viewer),dark};
      direct.reuse=false;
      const auto x=cached.choose(root),y=direct.choose(root);
      expect_value(identical(x,y) && !direct.reused && cached.reused>0,"branch cache drift");
      ++compared; hits+=cached.reused; laws+=cached.laws;
    }
    turns+=forced_route(root,cfg);
    if (!i) {
      do1::controls(previous,cfg);
      do2::two_reveals(previous,cfg);
      const auto parity=original_tree(previous,viewer,cfg,dark);
      expect_value(identical(parity,champion(h,model,cfg,dark)),"DO1 parity");
    }
  }
  expect_value(turns>0,"missing forced route test");
  std::cout<<"{\"event\":0,\"checks\":"<<count<<",\"forced_routes\":"<<turns
           <<",\"cache_parity\":"<<compared<<",\"cache_hits\":"<<hits<<",\"law_calls\":"<<laws
           <<",\"public_invariance\":"<<count<<",\"simultaneous_reveals\":1}"<<std::endl;
}
}
int main(int argc,char** argv) {
  try {
    jq::expect_value(argc==3,"count and model");
    hv::check(std::stoi(argv[1]),hv::Forest(argv[2]));
    return 0;
  } catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
