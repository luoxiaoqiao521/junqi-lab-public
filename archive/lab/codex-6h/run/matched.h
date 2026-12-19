#pragma once
// Diagnostic-only support closure. This function has no access to the referee.
// A partial reveal can pin ranks elsewhere. Propagate only the private masks.
namespace hv2 {
inline int close_support(Position& p,int viewer) {
  const auto before=p.p,public_before=p.pub;
  for (int s=0;s<kSeats;++s) if (team_of(s)!=team_of(viewer)) {
    const auto* first=p.board.seat_at;
    if (std::find(first,first+kNodes,s)!=first+kNodes) p.constrain(s,false);
  }
  int changed=0;
  for (int n=0;n<kNodes;++n) if (p.board.seat_at[n]>=0) {
    const auto old=do1::mask(before[p.board.id_at[n]]),now=do1::mask(p.at(n));
    expect_value(now && !(now&~old),"closure expanded rank support");
    changed+=(old!=now);
  }
  expect_value(p.pub==public_before,"private evidence entered public support");
  return changed;
}

inline void closure_fixture() {
  // Synthetic two-HQ example. One known nonflag forces the other HQ to be
  // the flag. Before closure the other HQ can spuriously survive as a unit.
  Position p{};
  std::fill_n(p.board.seat_at,kNodes,int8_t(kNone));
  const int l=bd1::hq(1,0),r=bd1::hq(1,1);
  p.board.seat_at[l]=p.board.seat_at[r]=1;
  p.board.id_at[l]=0; p.board.id_at[r]=1;
  p.p[0]=do1::certain(Mine);
  p.p[1][Flag]=p.p[1][Engineer]=.5;
  p.pub[1]=p.p[1];
  auto impossible=p;
  impossible.p[1]=do1::certain(Engineer);
  bool rejected=false;
  try { impossible.constrain(1,false); }
  catch (const std::exception& e) { rejected=std::string(e.what())=="inconsistent simulated inventory"; }
  expect_value(rejected && close_support(p,0)==1 && p.at(r)[Flag]==1. && p.shared(r)[Flag]==.5 &&
               close_support(p,0)==0,"partial truth support fixture");
}

struct Closure { int calls=0,pruned=0,invalid_before=0; };
inline Move partial_move(const Hv2& base,const Seat& seat,const State& state,Closure& c) {
  const auto& h=seat.history;
  const int v=h.view.viewer;
  auto root=base.fp.root(h,seat.trace);
  base.b3->apply(root,h,seat.trace,do2::predict(h,base.fp.prior),true);
  reveal(root,state,h);
  const int removed=close_support(root,v);
  ++c.calls;
  if (!removed) return base.choose(seat,&state).move;
  ++c.pruned;
  expect_value(close_support(root,v)==0,"support not closed");
  // Count counterexamples to the old diagnostic only. Its move never enters
  // the scored continuation. A failure of the new search still aborts.
  try { (void)base.choose(seat,&state); }
  catch (const std::exception& e) {
    if (std::string(e.what())!="inconsistent simulated inventory") throw;
    ++c.invalid_before;
  }
  Search search{base.fp.policy.cfg,base.fp.policy.options,v,team_of(v),true,&base.value};
  return search.choose(root).move;
}
} // namespace hv2
