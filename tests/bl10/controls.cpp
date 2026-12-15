#include "replay.cpp"

namespace bl10 {
BD_API int bl_expected_samples(int game,int plies,int stride) noexcept {
  const auto seed=mix_seed(experiment().plan.at("sample_seed").integer(),game);
  int total=0;
  for (int ply=0;ply<plies;++ply) total+=mix_seed(seed,ply)%stride==0;
  return total;
}

BD_API int bl_controls() noexcept {
  try {
    const auto& x=experiment();
    fixtures(x.cfg,x.base);
    expect_value(screen::isolation(x.cfg,x.base)>0,"silent L");
    const Row exact=certain(Bomb);
    Row prior{};
    prior[Bomb]=.04; prior[Mine]=.96;
    expect_value(tag(prior,Bomb,mask(exact),prior,exact,5)==7 &&
                 tag(prior,Bomb,mask(exact),exact,prior,5)==11 &&
                 tag(prior,Bomb,mask(exact),exact,exact,5)==3 &&
                 tag(prior,Bomb,mask(prior),prior,prior,4)==0,"cause tags");
    Table t(x.panel.probe.front(),x.cfg,x.base);
    const auto& h=t.streams[t.state.to_move];
    const auto root=x.base.predict(h);
    const auto signature_before=signature(root);
    const auto diag=hindsight(root,t.state);
    expect_value(diag.pub==root.pub && diag.p!=root.p,"public policy drift or ineffective oracle");
    for (int n=0;n<kNodes;++n) if (t.state.seat_at[n]>=0)
      expect_value(diag.at(n)==certain(t.state.rank_at[n]),"oracle identity");
    const auto b=choose(h,x.base,x.cfg);
    const auto c=oracle(diag,x.cfg);
    expect_value(std::abs(fixed(diag,find_action(diag,c.move,x.cfg),x.cfg)-c.value)<1e-7,"oracle Q");
    int positive=0;
    const int flips=sensitivity(root,b,x.cfg,[&](int,double w){positive+=w>0;});
    expect_value(positive>0 && flips==2*kPiecesPerSeat && signature(root)==signature_before &&
                 screen::same(b,choose(h,x.base,x.cfg)),"sensitivity contaminated B");
    return 1;
  } catch (...) { return 0; }
}
}
