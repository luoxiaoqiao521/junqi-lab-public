#pragma once
// HV2 player: HV1's listener and root beliefs, HV2's search. Input is the
// seat's own observation history only.
#include "search.h"
#include "belief3.h"
#include <cstdlib>
#include <memory>

namespace hv2 {
// Diagnosis only: reveal one category of truth. VOI_MASK selects seats and ranks.
#pragma warning(push)
#pragma warning(disable:4996)
inline int voi_mask() { static const int m=std::getenv("VOI_MASK") ? std::atoi(std::getenv("VOI_MASK")) : 0; return m; }
inline double voi_alpha() { static const double a=std::getenv("VOI_ALPHA") ? std::atof(std::getenv("VOI_ALPHA")) : 1.0; return a; }
#pragma warning(pop)
inline double voi_wrong() {
#pragma warning(suppress:4996)
  static const double w=std::getenv("VOI_WRONG") ? std::atof(std::getenv("VOI_WRONG")) : 0.0;
  return w;
}
inline double voi_unit(long long x) {
  unsigned long long z=static_cast<unsigned long long>(x)+0x9e3779b97f4a7c15ull;
  z=(z^(z>>30))*0xbf58476d1ce4e5b9ull; z=(z^(z>>27))*0x94d049bb133111ebull; z^=z>>31;
  return double(z>>11)*(1.0/9007199254740992.0);
}
inline bool voi_top(int r) { return r>=Division; }

// Rescale the rows that stay hidden toward the counts the belief expected,
// minus what was revealed. Factors are floored so support never changes.
inline void rebalance(Position& root,const std::vector<int>& rest,const Row& target) {
  for (int it=0;it<20;++it) {
    Row col{};
    for (int n:rest) { const auto& r=root.p[root.board.id_at[n]]; for (int q=0;q<RankCount;++q) col[q]+=r[q]; }
    for (int n:rest) {
      auto& r=root.p[root.board.id_at[n]];
      double z=0;
      for (int q=0;q<RankCount;++q) if (r[q]>0) { r[q]*=std::max(target[q],1e-6)/std::max(col[q],1e-12); z+=r[q]; }
      for (double& v:r) v/=z;
    }
  }
}

// Confident-wrong stress: a VOI_WRONG share of enemy top pieces trade labels
// with a fixed mid-rank piece of the same seat (a permutation, so counts hold).
inline void mislabel(const Position& root,const State& truth,const hv::History& h,const std::vector<int>& hidden,
                     std::array<int,kNodes>& label) {
  std::vector<int> used;
  for (int n:hidden) {
    const int t=truth.rank_at[n];
    if (!voi_top(t) || voi_unit(h.shared.origin[n]*7919LL+1)>=voi_wrong()) continue;
    double lower=0;  // a piece already proved top cannot be relabelled
    for (int q=Flag;q<Division;++q) lower+=root.at(n)[q];
    if (lower<=0) continue;
    int best=-1; double key=2;
    for (int m:hidden) {
      const int u=truth.rank_at[m];
      if (u<Engineer || u>Brigade || std::find(used.begin(),used.end(),m)!=used.end()) continue;
      if (root.at(m)[t]<=0) continue;
      const double k=voi_unit(h.shared.origin[m]*104729LL+h.shared.origin[n]*31LL+2);
      if (k<key) { key=k; best=m; }
    }
    if (best<0) continue;
    std::swap(label[n],label[best]);
    used.push_back(best);
  }
}

// 6 enemy moved pieces exact; 7 enemy moved top pieces exact; 8 = mask 5 with mislabels.
inline void reveal_v2(Position& root,const State& truth,const hv::History& h,int mask) {
  const int viewer=h.view.viewer;
  const double a=voi_alpha();
  for (int s=0;s<kSeats;++s) {
    if (team_of(s)==team_of(viewer)) continue;
    std::vector<int> hidden;
    Row expected{},shown{};
    bool before_ok=true;
    const auto saved=root.p;
    try { Position c=root; c.constrain(s,false); } catch (const std::exception&) { before_ok=false; }
    for (int n=0;n<kNodes;++n) if (root.board.seat_at[n]==s && h.view.rank_at(n)==Unknown) {
      hidden.push_back(n);
      for (int q=0;q<RankCount;++q) expected[q]+=root.at(n)[q];
    }
    std::array<int,kNodes> label{};
    for (int n:hidden) label[n]=truth.rank_at[n];
    if (mask==8) mislabel(root,truth,h,hidden,label);
    std::vector<int> rest;
    for (int n:hidden) {
      auto& row=root.p[root.board.id_at[n]];
      const int t=label[n];
      // 11: free-probe oracle, a fixed random share of each seat's pieces revealed, growing one per VOI_RATE plies.
#pragma warning(suppress:4996)
      static const double rate=std::getenv("VOI_RATE") ? std::atof(std::getenv("VOI_RATE")) : 16.;
      const bool free_probe=voi_unit(h.shared.origin[n]*13LL+5)<std::min(1.,h.view.ply/(rate*kPiecesPerSeat));
      const bool show=mask==11 ? free_probe : mask==6 ? h.shared.moved[n] : mask==7 ? h.shared.moved[n] && voi_top(t) : voi_top(t);
      if (show) {
        Row r{}; r[t]=1;
        for (int q=0;q<RankCount;++q) r[q]=a*r[q]+(1-a)*row[q];
        row=r; shown[t]+=a;
        continue;
      }
      rest.push_back(n);
      if (mask!=8) continue;
      Row r=row; double z=0;
      for (int q=Division;q<RankCount;++q) r[q]=0;
      for (double v:r) z+=v;
      if (z>0) { for (double& v:r) v/=z; row=r; }
    }
    if (mask!=8) {
      Row target{};
      for (int q=0;q<RankCount;++q) target[q]=std::max(expected[q]-shown[q],0.);
      rebalance(root,rest,target);
      // A rank whose whole stock is now shown cannot be anywhere else (search reveals would collide).
      for (int q=0;q<RankCount;++q) if (a>=1 && shown[q]>=kRankCount[q]-1e-9) for (int n:rest) {
        auto& row=root.p[root.board.id_at[n]];
        if (row[q]<=0 || row[q]>=1-1e-12) continue;
        row[q]=0;
        double z=0; for (double v:row) z+=v;
        for (double& v:row) v/=z;
      }
    }
    for (int n:hidden) root.refresh(n);
    // Propagate the new certainties through the seat's inventory matching,
    // as the search does after a collision; restore the seat if infeasible.
    if (!hidden.empty()) {
      try { root.constrain(s,false); }
      catch (const std::exception&) {
        for (int n:hidden) { root.p[root.board.id_at[n]]=saved[root.board.id_at[n]]; root.refresh(n); }
        std::cerr<<"VOI restore seat"<<std::endl;
      }
    }
#pragma warning(suppress:4996)
    if (std::getenv("VOI_DEBUG") && !hidden.empty()) {
      int unsupported=0;
      for (int n:hidden) unsupported+=h.view.rank_at(n)==Unknown && root.at(n)[truth.rank_at[n]]<=0;
      try { Position c=root; c.constrain(s,false); }
      catch (const std::exception&) {
        int live=0,shown_n=0; for (int n=0;n<kNodes;++n) live+=root.board.seat_at[n]==s;
        for (double x:shown) shown_n+=int(x+.5);
        std::cerr<<"DEBUG p fails seat "<<s<<" ply "<<h.view.ply<<" live "<<live<<" hidden "<<hidden.size()<<" shown "<<shown_n<<" before_ok "<<before_ok<<" ranks";
        for (int n=0;n<kNodes;++n) if (root.board.seat_at[n]==s) std::cerr<<' '<<int(truth.rank_at[n])<<':'<<do1::mask(root.at(n));
        std::cerr<<std::endl;
      }
      try { Position c=root; c.constrain(s,true); }
      catch (const std::exception&) { std::cerr<<"DEBUG pub fails"<<std::endl; }
      if (unsupported) std::cerr<<"DEBUG truth outside support "<<unsupported<<" ply "<<h.view.ply<<std::endl;
    }
  }
}

inline void reveal(Position& root,const State& truth,const hv::History& h) {
  const int viewer=h.view.viewer;
  if (voi_mask()>=6) { reveal_v2(root,truth,h,voi_mask()); return; }
  const int mask=voi_mask();  // 0 all; 1 enemy all; 2 partner all; 3 enemy flag; 4 enemy mine+bomb; 5 enemy division+
  for (int n=0;n<kNodes;++n) {
    const int seat=root.board.seat_at[n];
    if (seat<0 || seat==viewer) continue;
    const bool enemy=team_of(seat)!=team_of(viewer);
    if ((mask==2 && enemy) || (mask!=0 && mask!=2 && !enemy)) continue;
    auto& row=root.p[root.board.id_at[n]];
    const int t=truth.rank_at[n];
    std::vector<int> c;
    if (mask==3) c={Flag}; else if (mask==4) c={Mine,Bomb}; else if (mask==5) c={Division,Corps,Marshal};
    const bool all=c.empty();
    if (all || std::find(c.begin(),c.end(),t)!=c.end()) {
      Row r{}; r[t]=1;
      const double a=voi_alpha();  // dose-response: blend truth into the belief (stays inventory-consistent)
      for (int q=0;q<RankCount;++q) r[q]=a*r[q]+(1-a)*row[q];
      row=r;
    }
    else {
      Row r=row; double z=0;
      for (int k:c) r[k]=0;
      for (double v:r) z+=v;
      if (z>0) { for (double& v:r) v/=z; row=r; }
    }
    root.refresh(n);
  }
}

// HV3 belief at the root when HV3_MODEL names an exported model (HV3_KEEP: HV1 share).
inline const Belief3* hv3_belief() {
#pragma warning(suppress:4996)
  static const char* file=std::getenv("HV3_MODEL");
#pragma warning(suppress:4996)
  static const char* keep=std::getenv("HV3_KEEP");
  static const std::unique_ptr<Belief3> b=file ? std::make_unique<Belief3>(file,keep ? std::atof(keep) : 0.) : nullptr;
  return b.get();
}

// Anti-reader: what opponents' behaviour reading (HV1's public trace + residual forest) would
// conclude about our seat's top pieces after a quiet move. Public evidence only.
inline double exposure(const FrozenParts& fp,const History& h,const Activity& trace,const std::array<Row,kNodes>& rows,
                       Move m,bool quiet,bool small_pieces=false) {
  Activity a=trace;
  if (quiet) {
    a.advance(h,m,Outcome::Move,fp.prior,fp.policy.cfg,fp.weights.enhanced());
    a.at[m.from]=a.at[m.to];
  }
  const auto v=do1::public_view(h.view);
  const int me=h.view.viewer;
  double total=0;
  for (int n=0;n<kNodes;++n) {
    if (h.view.seat_at(n)!=me) continue;
    const int own=h.view.rank_at(n);
    if (small_pieces ? (own<Engineer || own>=Division) : own<Division) continue;
    const Row& base=rows[n];
    Row p=base;
    double z=0;
    for (int r=Flag;r<RankCount;++r) if (base[r]>0) {
      p[r]*=std::exp(fp.policy.shrink*fp.weights.score(features(v,h.shared,a,n,base,r,fp.dark)));
      z+=p[r];
    }
    if (z>0) total+=(p[Division]+p[Corps]+p[Marshal])/z;
  }
  return total;
}

// Model opponents with what their behaviour reader knows: tilt the public rows of our team's
// pieces by HV1's public trace and residual forest (support unchanged).
inline void reader_public(Position& root,const FrozenParts& fp,const History& h,const Activity& trace) {
  const auto v=do1::public_view(h.view);
  for (int n=0;n<kNodes;++n) {
    const int s=root.board.seat_at[n];
    if (s<0 || team_of(s)!=team_of(h.view.viewer)) continue;
    auto& row=root.pub[root.board.id_at[n]];
    if (*std::max_element(row.begin(),row.end())>=1-1e-9) continue;
    Row q=row;
    double z=0;
    for (int r=Flag;r<RankCount;++r) if (row[r]>0) {
      q[r]*=std::exp(fp.policy.shrink*fp.weights.score(features(v,h.shared,trace,n,row,r,fp.dark)));
      z+=q[r];
    }
    if (z<=0) continue;
    for (double& x:q) x/=z;
    row=q;
    root.refresh(n);
  }
}

// Diagnosis hook set by the arena (perfect-reply ceiling); never set in play.
inline thread_local const std::function<Move(Move)>* g_reply_oracle=nullptr;

// Usefulness-gate hook: builds a per-decision network ranker for our own moves (set once by a net-aware main).
inline const std::function<std::unique_ptr<NetRank>(const Position&,const History&,const Activity&)>* g_net_factory=nullptr;

struct Hv2 {
  const FrozenParts& fp;
  const Value& value;
  bool blind=false;  // diagnosis: ignore behaviour evidence about the other team (unrefined rows for enemy seats)
  const Belief3* b3=nullptr;     // per-instance HV3 belief (mirror arena); else HV3_MODEL
  const Options* opt=nullptr;    // per-instance search options (mirror arena); else env overrides
  // OL1: per-instance leaf value (leafnet.h LeafNetHook), built per decision from the root mover's view.
  const std::function<std::unique_ptr<LeafHook>(const Position&,const History&,const Activity&,int)>* leaf_factory=nullptr;
  // C0: per-instance coaching intent (search knobs only; null by default = HV3).
  struct Intent { double focus=0,risk_c=0,partner=0,noise=0; uint64_t seed=0; };
  const Intent* intent=nullptr;
  // `truth` is for the diagnosis-only oracle arena (identities replaced by the referee's);
  // a player never receives it.
  do1::Choice choose(const Seat& seat,const State* truth=nullptr) const {
    const auto& h=seat.history;
    expect_value(h.view.viewer==h.view.turn && seat.dark==fp.dark,"personal decision required");
#pragma warning(suppress:4996)
    static const bool no_refine=std::getenv("NO_REFINE")!=nullptr;  // concealment-ceiling control
    auto root=no_refine ? (fp.dark ? do2::predict(h,fp.prior) : fp.prior.predict(h)) : fp.root(h,seat.trace);
    if (blind) {
      const auto plain=fp.dark ? do2::predict(h,fp.prior) : fp.prior.predict(h);
      for (int n=0;n<kNodes;++n) {
        const int s=root.board.seat_at[n];
        if (s<0 || team_of(s)==team_of(h.view.viewer)) continue;
        root.p[root.board.id_at[n]]=plain.at(n);
        root.refresh(n);
      }
    }
#pragma warning(suppress:4996)
    static const double tau=std::getenv("BELIEF_TAU") ? std::atof(std::getenv("BELIEF_TAU")) : 1.;
    if (tau!=1.) {  // probe: sharpen (<1) or flatten (>1) hidden rows at the root, support unchanged
      for (int s=0;s<kSeats;++s) {
        if (s==h.view.viewer || (!fp.dark && s==(h.view.viewer^2))) continue;
        std::vector<int> nodes;
        for (int n=0;n<kNodes;++n) if (h.view.seat_at(n)==s && h.view.rank_at(n)==Unknown) nodes.push_back(n);
        if (nodes.empty()) continue;
        const auto saved=root.p;
        for (int n:nodes) {
          auto& row=root.p[root.board.id_at[n]];
          double z=0;
          for (double& x:row) if (x>0) { x=std::pow(x,1./tau); z+=x; }
          for (double& x:row) x/=z;
          root.refresh(n);
        }
        try { root.constrain(s,false); }
        catch (const std::exception&) { for (int n:nodes) { root.p[root.board.id_at[n]]=saved[root.board.id_at[n]]; root.refresh(n); } }
      }
    }
#pragma warning(suppress:4996)
    static const bool reader_pub=std::getenv("READER_PUB")!=nullptr;
    if (reader_pub) reader_public(root,fp,h,seat.trace);
    if (const auto* b=b3 ? b3 : hv3_belief()) {
      const auto prior=fp.dark ? do2::predict(h,fp.prior) : fp.prior.predict(h);
      b->apply(root,h,seat.trace,prior,fp.dark);
    }
    if (truth) reveal(root,*truth,h);
#pragma warning(suppress:4996)
    static const double scale=std::getenv("NODE_SCALE") ? std::atof(std::getenv("NODE_SCALE")) : 1.;
    static const Config scaled=[&] { Config c=fp.policy.cfg; c.nodes=int(c.nodes*scale); return c; }();
    static const Options opts=[&] {  // compute pricing: OPT_DEPTH / OPT_WIDTH override HV1's profile
      Options o=fp.policy.options;
#pragma warning(suppress:4996)
      if (const char* d=std::getenv("OPT_DEPTH")) o.depth=std::atoi(d);
#pragma warning(suppress:4996)
      if (const char* w=std::getenv("OPT_WIDTH")) o.width=std::atoi(w);
#pragma warning(suppress:4996)
      if (const char* c=std::getenv("OPT_CAP")) o.cap=std::atoi(c);
#pragma warning(suppress:4996)
      if (const char* r=std::getenv("OPT_ROOTS")) o.roots=std::atoi(r);
      return o;
    }();
    Search search{scaled,opt ? *opt : opts,h.view.viewer,team_of(h.view.viewer),fp.dark,&value};
#pragma warning(suppress:4996)
    static const char* ik=std::getenv("INFO_K");  // multiple of a platoon's value per nat
#pragma warning(suppress:4996)
    static const char* ic=std::getenv("INFO_CONCEAL");
    std::unique_ptr<Info> info;
#pragma warning(suppress:4996)
    static const char* i2=std::getenv("INFO2_K");  // platoons per fully resolved top-or-not question at p=.16
    std::unique_ptr<Info2> info2;
    if (i2) {
      const double unit=std::atof(i2)*fp.policy.cfg.value.values[Platoon]/(.16*.84);
      info2=std::make_unique<Info2>(root,team_of(h.view.viewer),unit,unit/2);
      search.info2=info2.get();
    }
#pragma warning(suppress:4996)
    static const char* te=std::getenv("TIE_EPS");  // platoons of score given up for information at the root
    std::unique_ptr<Info2> tie;
    if (te) {
      tie=std::make_unique<Info2>(root,team_of(h.view.viewer),1.,.5);
      search.tie=tie.get();
      search.tie_eps=std::atof(te)*fp.policy.cfg.value.values[Platoon];
#pragma warning(suppress:4996)
      search.tie_random=std::getenv("TIE_RANDOM")!=nullptr;
    }
#pragma warning(suppress:4996)
    static const char* ck=std::getenv("CONCEAL_K");  // platoons per unit rise in public top probability
    std::unique_ptr<Conceal> conceal;
    if (ck) {
      conceal=std::make_unique<Conceal>(root,h.view.viewer,std::atof(ck)*fp.policy.cfg.value.values[Platoon]);
      search.conceal=conceal.get();
    }
#pragma warning(suppress:4996)
    static const char* ae=std::getenv("ANTI_EPS");  // platoons of root score given up to hide our top pieces
    std::array<Row,kNodes> pub_rows{};
#pragma warning(suppress:4996)
    static const bool log_exposure=std::getenv("ANTI_LOG")!=nullptr;
    if (log_exposure) {  // diagnosis: what the reader believes about our top pieces right now
      std::array<Row,kNodes> rows{};
      Activity::public_position(h,fp.prior,rows);
      int tops=0;
      for (int n=0;n<kNodes;++n) tops+=h.view.seat_at(n)==h.view.viewer && h.view.rank_at(n)>=Division;
      if (tops) std::cerr<<"EXP "<<h.view.ply<<' '<<exposure(fp,h,seat.trace,rows,Move{},false)/tops<<'\n';
    }
#pragma warning(suppress:4996)
    static const char* be=std::getenv("BLUFF_EPS");  // platoons of root score given up to make small pieces look strong
    if (be) {
      Activity::public_position(h,fp.prior,pub_rows);
      search.prefer_eps=std::atof(be)*fp.policy.cfg.value.values[Platoon];
      search.prefer=[&](const do1::Action& c) {
        const bool quiet=root.board.seat_at[c.move.to]<0;
        return exposure(fp,h,seat.trace,pub_rows,c.move,quiet,true);
      };
    }
    if (ae) {
      Activity::public_position(h,fp.prior,pub_rows);
      search.prefer_eps=std::atof(ae)*fp.policy.cfg.value.values[Platoon];
      search.prefer=[&](const do1::Action& c) {
        const bool quiet=root.board.seat_at[c.move.to]<0;
        return -exposure(fp,h,seat.trace,pub_rows,c.move,quiet);
      };
    }
#pragma warning(suppress:4996)
    if (const char* fk=std::getenv("FOCUS_K")) search.focus=std::atof(fk)*fp.policy.cfg.value.values[Platoon];
#pragma warning(suppress:4996)
    if (const char* te2=std::getenv("THREAT_EXT")) search.threat_ext=std::atoi(te2);
#pragma warning(suppress:4996)
    if (std::getenv("RISK")) {  // fitted slopes of P(win) on eval, by phase (team-eval rows)
      const int ply=h.view.ply;
      const double a[2][3]={{.050,.072,.140},{.044,.087,.200}};
      search.risk_a=a[fp.dark][ply<60 ? 0 : ply<160 ? 1 : 2];
    }
    if (g_reply_oracle) search.actual_reply=*g_reply_oracle;
    std::unique_ptr<NetRank> net_order;
    if (g_net_factory) { net_order=(*g_net_factory)(root,h,seat.trace); search.net_rank=net_order.get(); }
    if (intent) {
      search.focus=intent->focus*fp.policy.cfg.value.values[Platoon];
      search.risk_c=intent->risk_c; search.partner_w=intent->partner;
      search.noise=intent->noise*fp.policy.cfg.value.values[Platoon]; search.noise_seed=intent->seed;
    }
    std::unique_ptr<LeafHook> leaf_hook;
    if (leaf_factory) { leaf_hook=(*leaf_factory)(root,h,seat.trace,h.view.viewer); search.leaf=leaf_hook.get(); }
    if (ik) {
      const double k=std::atof(ik)*fp.policy.cfg.value.values[Platoon];
      info=std::make_unique<Info>(root,team_of(h.view.viewer),h.view.viewer,k,ic && std::atoi(ic)!=0);
      search.info=info.get();
    }
    return search.choose(root);
  }
};

// Swapping hidden enemy (and, four-dark, partner) layouts behind an identical
// observation prefix must not change HV2's choice. Reuses HV1's prefix builder.
inline int isolation(const Hv2& player,int seed,int cases) {
  const auto& p=player.fp.policy;
  int contacts=0;
  for (int i=0;i<cases;++i) {
    const int viewer=i%kSeats;
    Rng rng(mix_seed(seed,i));
    int8_t ranks[kSeats][kPiecesPerSeat];
    for (auto& r:ranks) generate_layout(r,rng);
    State a,b;
    const auto visibility=mode(p.dark);
    const int first=(viewer+1)%4;
    init_state(a,ranks,first,p.cfg.rules);
    const bool only=p.dark && i%3==0;
    for (int s=0;s<kSeats;++s) {
      const bool replace=only ? s==(viewer^2) : (p.dark && i%3==2 ? s!=viewer : team_of(s)!=team_of(viewer));
      if (replace) generate_layout(ranks[s],rng);
    }
    init_state(b,ranks,first,p.cfg.rules);
    Seat x(observe(a,viewer,visibility),p.dark),y(observe(b,viewer,visibility),p.dark);
    contacts+=common_prefix(a,b,x,y,p,viewer,visibility,rng,1+4*(1+i%3))>0;
    expect_value(a.to_move==viewer && same_observation(x.history.view,y.history.view),"prefix mismatch");
    const auto u=player.choose(x),v=player.choose(y);
    expect_value(identical(u,v) && is_legal(a,u.move) && is_legal(b,u.move),"HV2 truth substitution changed a choice");
  }
  expect_value(contacts>0,"no collision in isolation prefixes");
  return contacts;
}
} // namespace hv2
