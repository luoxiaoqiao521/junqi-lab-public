#pragma once
// HV1's selective search (tests/hv1/selective.h) with one change: eval() adds
// the learned term. Everything else is copied verbatim; HV1's Forecast, Cursor,
// Options and reply model are reused from the HV1 headers.
#include "value.h"
#include <functional>
#include <unordered_set>
#include <cstdlib>

namespace hv2 {
// Information term (HV3 experiment). At leaves, credit entropy removed from
// enemy rows since the root, weighted by root top-rank mass, and charge entropy
// removed from the public rows of our team's pieces (what opponents learn),
// weighted by whether the piece is top. Only rows whose support changed count.
struct Info {
  double kappa=0;  // value per nat
  int team=0;
  std::array<unsigned,kPieces> mask0{};
  std::array<double,kPieces> h0{},w{};
  std::array<int8_t,kPieces> kind{};
  static double entropy(const Row& r) {
    double h=0;
    for (double x:r) if (x>0) h-=x*std::log(x);
    return h;
  }
  Info(const Position& root,int our_team,int viewer,double k,bool conceal) : kappa(k),team(our_team) {
    for (int n=0;n<kNodes;++n) {
      const int s=root.board.seat_at[n];
      if (s<0) continue;
      const int id=root.board.id_at[n];
      const bool enemy=team_of(s)!=team;
      if (!enemy && !conceal) continue;
      const Row& r=enemy ? root.at(n) : root.shared(n);
      kind[id]=enemy ? 1 : 2;
      mask0[id]=do1::mask(r);
      h0[id]=entropy(r);
      w[id]=enemy ? r[Division]+r[Corps]+r[Marshal] : (s==viewer && root.at(n)[Division]+root.at(n)[Corps]+root.at(n)[Marshal]>.5 ? 1. : .0);
    }
  }
  double term(const Position& p) const {
    double total=0;
    for (int n=0;n<kNodes;++n) {
      const int s=p.board.seat_at[n];
      if (s<0) continue;
      const int id=p.board.id_at[n];
      if (!kind[id] || w[id]<=0) continue;
      const Row& r=kind[id]==1 ? p.at(n) : p.shared(n);
      if (do1::mask(r)==mask0[id]) continue;
      const double gained=h0[id]-entropy(r);
      total+=(kind[id]==1 ? 1 : -1)*kappa*w[id]*gained;
    }
    return total;
  }
};

// Information term v2. For each enemy piece hidden at the root, credit the drop
// in decision-relevant uncertainty U = p(1-p) for "top" (division+) and "bomb".
// Under the search's own belief dynamics E[U_leaf] <= U_root, so uninformative
// moves earn nothing in expectation. Captured pieces count as resolved.
struct Info2 {
  double k_top=0,k_bomb=0;
  std::vector<int> ids;
  std::vector<double> u0;
  static double top(const Row& r) { return r[Division]+r[Corps]+r[Marshal]; }
  double u(const Row& r) const { const double t=top(r),b=r[Bomb]; return k_top*t*(1-t)+k_bomb*b*(1-b); }
  Info2(const Position& root,int team,double kt,double kb) : k_top(kt),k_bomb(kb) {
    for (int n=0;n<kNodes;++n) {
      const int s=root.board.seat_at[n];
      if (s<0 || team_of(s)==team) continue;
      const double x=u(root.at(n));
      if (x<=1e-9) continue;
      ids.push_back(root.board.id_at[n]); u0.push_back(x);
    }
  }
  double term(const Position& p) const {
    std::array<int,kPieces> where; where.fill(-1);
    for (int n=0;n<kNodes;++n) if (p.board.seat_at[n]>=0) where[p.board.id_at[n]]=n;
    double total=0;
    for (size_t i=0;i<ids.size();++i) {
      const int n=where[ids[i]];
      total+=u0[i]-(n<0 ? 0. : u(p.at(n)));
    }
    return total;
  }
};

// Concealment term (HV3 experiment). For each of the viewer's own division+
// pieces, charge the rise since the root in the public probability that it is
// a top piece (what opponents can infer from our play). Captured pieces drop out
// (material already counts them).
struct Conceal {
  double kappa=0;
  std::vector<int> ids;
  std::vector<double> p0;
  static double top(const Row& r) { return r[Division]+r[Corps]+r[Marshal]; }
  Conceal(const Position& root,int viewer,double k) : kappa(k) {
    for (int n=0;n<kNodes;++n) if (root.board.seat_at[n]==viewer && top(root.at(n))>.5) {
      ids.push_back(root.board.id_at[n]); p0.push_back(top(root.shared(n)));
    }
  }
  double term(const Position& p) const {
    std::array<int,kPieces> where; where.fill(-1);
    for (int n=0;n<kNodes;++n) if (p.board.seat_at[n]>=0) where[p.board.id_at[n]]=n;
    double total=0;
    for (size_t i=0;i<ids.size();++i) if (const int n=where[ids[i]];n>=0) total-=kappa*(top(p.shared(n))-p0[i]);
    return total;
  }
};

// Focus term (experiment): attacking force concentrated near one enemy HQ, beyond its spread over
// both enemy seats, minus the opponents' concentration near one of our HQs. Force near a seat's HQ =
// sum over pieces within 3 steps of either of its HQ nodes of movable mass times (1 + strong mass).
inline double focus_term(const Position& p,int team,double kappa) {
  const auto& dist=v5::detail::move_dist().piece;
  double force[kSeats]{};
  for (int n=0;n<kNodes;++n) {
    const int s=p.board.seat_at[n];
    if (s<0) continue;
    const auto& r=p.at(n);
    const double movable=1-r[Flag]-r[Mine];
    if (movable<=0) continue;
    const double strong=r[Regiment]+r[Brigade]+r[Division]+r[Corps]+r[Marshal];
    for (int e=team_of(s)^1;e<kSeats;e+=2) {
      if (p.board.out[e]) continue;
      const int d=std::min(int(dist[n][bd1::hq(e,0)]),int(dist[n][bd1::hq(e,1)]));
      if (d<=3) force[e]+=movable*(1+strong)*(4-d)/3.;
    }
  }
  const auto spread=[&](int side) {  // force against the two seats of `side`
    const double a=force[side],b=force[side+2];
    return std::abs(a-b)/2;
  };
  // force[e] is force *against* seat e; team t attacks seats of the other parity
  return kappa*(spread(team^1)-spread(team));
}

// Flag-threat test (experiment): a movable piece one road step from an HQ of an opposing seat
// that may hold that seat's flag. Used to extend search along flag races.
inline bool flag_threat(const Position& p) {
  for (int seat=0;seat<kSeats;++seat) {
    if (p.board.out[seat]) continue;
    for (int j=0;j<2;++j) {
      const int hq=bd1::hq(seat,j);
      if (p.board.seat_at[hq]!=seat || p.at(hq)[Flag]<=0) continue;
      for (int from:Board::get().road(hq)) {
        const int a=p.board.seat_at[from];
        if (a<0 || team_of(a)==team_of(seat)) continue;
        const auto& r=p.at(from);
        if (1-r[Flag]-r[Mine]>0) return true;
      }
    }
  }
  return false;
}

// Profiling counters (diagnosis): exclusive time of leaf operations in the search.
struct Prof { double law=0,prices=0,eval=0,contacts=0,actions=0; long long n_law=0,n_eval=0,n_contacts=0,n_law_repeat=0; std::unordered_set<uint64_t> seen; };
inline Prof& prof() { thread_local Prof p; return p; }
struct ProfScope { double& acc; std::chrono::steady_clock::time_point t0=std::chrono::steady_clock::now();
  explicit ProfScope(double& a) : acc(a) {} ~ProfScope() { acc+=std::chrono::duration<double,std::micro>(std::chrono::steady_clock::now()-t0).count(); } };

// Network ordering hook (usefulness gate): ranks our own moves at internal nodes; the logit goes in action.weight,
// which known nodes do not otherwise use. Width, depth and budget are unchanged.
struct NetRank { virtual ~NetRank()=default; virtual void rank(const Position& p,int seat,std::vector<Reply>& moves) const=0; };
// OL1 leaf hook (leafnet.h): replaces or observes the hand evaluation of ongoing leaf positions.
struct LeafHook { virtual ~LeafHook()=default; virtual double leaf(const Position& p,double hand)=0; };

struct Search {
  const Config& cfg;
  const Options& opt;
  int viewer,team;
  bool dark;
  const Value* value=nullptr;
  const Info* info=nullptr;
  const Info2* info2=nullptr;
  const Info2* tie=nullptr;
  const Conceal* conceal=nullptr;
  double tie_eps=0;
  bool tie_random=false;
  std::function<double(const do1::Action&)> prefer;  // root preference among near-best moves
  double prefer_eps=0;
  const Move* only=nullptr;
  // Diagnosis (perfect-reply ceiling): the opponent's actual reply to a root move, used at the first opponent layer.
  std::function<Move(Move)> actual_reply; int reply_k=6;
  std::vector<std::pair<Move,Move>> forced; const Move* current_root=nullptr; int forced_hits=0,forced_misses=0;
  double focus=0;
  double partner_w=0;      // C0 intent: extra weight on the partner seat's expected material (protect the partner)
  double noise=0; uint64_t noise_seed=0;  // C0 null intent: tiny deterministic per-position noise (chaos baseline)
  const NetRank* net_rank=nullptr;
  LeafHook* leaf=nullptr;
  struct RootScore { Move move; double score; int depth; bool capture; };
  bool record_roots=false; std::vector<RootScore> roots_out;  // data: every root move's last score and depth
  int threat_ext=0,ext_used=0;  // flag-race extension budget per line
  const Move* watch=nullptr;  // diagnosis: report this root move's last score and depth
  double watched_score=0; int watched_depth=0;
  int nodes=0,laws=0,extensions=0;
  bool limit=false;
  int first_ply=0;
  bool reuse=true,final_iteration=false;
  int reused=0;

  // A branch is a public result with a marginal for the survivor, never
  // a draw of the remaining board. Use the reference collision grouping,
  // simultaneous HQ reveal and core::step for every actual transition.
  template<class F>
  double outcomes(const Position& p,do1::Action a,F visit,const Position* conditional=nullptr) {
    double sum=0,z=0;
    for (int n:{int(a.move.from),int(a.move.to)}) if (p.board.seat_at[n]>=0)
      expect_value(!(do1::mask(p.at(n))&~do1::mask(p.shared(n))),"private rank outside public support");
    // Use the tilted rank law only for the collision probabilities.
    // Settlement compares against the original pre-route support to
    // propagate newly forced ranks through both inventories.
    std::vector<do1::Branch> branches;
    { ProfScope ps(prof().contacts); ++prof().n_contacts; branches=do1::contacts(conditional ? *conditional : p,a,cfg.rules); }
    for (const auto& b:branches) {
      do2::expand(p,a.move,b,cfg.rules,[&](const Position& child,double w) {
        if (nodes>=cfg.nodes) throw v5::detail::OutOfNodes{};
        ++nodes;
        z+=w; sum+=w*visit(child,w);
      });
    }
    expect_value(std::abs(z-1)<1e-7 && std::isfinite(sum),"outcome mass or finite value");
    return sum;
  }

  // HV2: HV1's leaf evaluation plus the learned flag-risk term (ongoing positions only).
  double eval(const Position& p) const {
    double u;
    { ProfScope ps(prof().eval); ++prof().n_eval; u=do1::evaluate(p,team,cfg,false); }
    if (p.board.result!=Result::Ongoing) return std::clamp(u,-250.,250.);
    if (leaf) { ProfScope ps(prof().eval); u=leaf->leaf(p,u); }
    const double v=value ? u+value->term(p,team,viewer,u,cfg.value.values) : u;
    double extra=0;
    if (partner_w) {
      const int partner=viewer^2;
      for (int n=0;n<kNodes;++n) if (p.board.seat_at[n]==partner) {
        const auto& r=p.at(n);
        for (int q=0;q<RankCount;++q) extra+=partner_w*r[q]*cfg.value.values[q];
      }
    }
    if (noise) {
      uint64_t h=noise_seed;
      for (int n=0;n<kNodes;++n) h=mix_seed(h,uint64_t(p.board.seat_at[n]+2)*131u+uint64_t(n));
      h=mix_seed(h,uint64_t(p.board.ply));
      extra+=noise*(double(h>>11)*(2.0/9007199254740992.0)-1.0);
    }
    return extra+(info ? info->term(p) : 0.)+(info2 ? info2->term(p) : 0.)+(conceal ? conceal->term(p) : 0.)+(focus ? focus_term(p,team,focus) : 0.)+v;
  }

  // Return an expected change relative to this position. Conditional
  // selection of a strong attacker must not itself earn material.
  double follow(const Position& p,const Reply& m,int depth,double start,Cursor* next=nullptr) {
    const auto a=m.action;
    auto parent=p;
    const int id=parent.board.id_at[a.move.from];
    if (parent.p[id]!=m.conditional) {
      parent.p[id]=m.conditional;
      start=eval(parent);
    }
    return outcomes(p,a,[&](const Position& child,double w) {
      const auto immediate=eval(child)-start;
      if (child.board.result!=Result::Ongoing || w<.008) return immediate;
      if (next && ext_used<threat_ext && flag_threat(child)) {
        ++ext_used;
        const double r=immediate+opt.discount*future(child,std::max(depth,2)-0,next->next());
        --ext_used;
        return r;
      }
      if (depth<=1) return immediate;
      return immediate+opt.discount*future(child,depth-1,next->next());
    },&parent);
  }

  void calibrate(ReplyLaw& law,const Position& p) const {
    Context context(p,cfg,law);
    double normalizer=0;
    for (int i=0;i<law.size;++i) {
      const auto& h=law.pieces[i];
      for (int j=h.begin;j<h.end;++j) {
        auto& m=law.list[j];
        Row base=m.conditional;
        temper(base,h.alpha,.5);
        Row adjusted=base;
        if (m.action.weight>=opt.threshold) {
          const auto a=m.action.move;
          const auto delta=context.prices.gain(context.side,a.from,a.to,m.action.route);
          for (int r=Bomb;r<RankCount;++r) if (base[r]>0 && base[r]*m.action.weight>=opt.threshold) {
            const auto x=context.get(h,m,base,delta,r);
            const double log_ratio=std::clamp(opt.calibration->score(x),-4.,4.);
            adjusted[r]*=std::exp(log_ratio*opt.slope);
          }
        }
        m.action.weight*=do1::normalize(adjusted,"calibrated action law");
        m.conditional=adjusted;
        normalizer+=m.action.weight;
      }
    }
    expect_value(normalizer>0,"calibrated move mass");
    for (auto& m:law.list) m.action.weight/=normalizer;
  }

  std::vector<Reply> candidates(const Position& p,bool known,bool partner) {
    const auto& s=p.board;
    std::vector<Reply> moves;
    if (known) {
      for (auto a:do1::actions(p,false,cfg)) {
        const auto& q=p.at(a.move.from);
        moves.push_back({a,q,0});
      }
    } else {
      ++prof().n_law;
      {  // diagnosis: would a position-keyed cache hit? (hash of board and both row arrays)
        uint64_t hsh=fnv1a(&p.board,sizeof(p.board));
        hsh=fnv1a(p.p.data(),sizeof(p.p),hsh); hsh=fnv1a(p.pub.data(),sizeof(p.pub),hsh);
        hsh=hsh*31+uint64_t(partner);
        if (!prof().seen.insert(hsh).second) ++prof().n_law_repeat;
      }
      auto law=[&] { ProfScope ps(prof().law); return ReplyLaw(p,cfg,partner,opt.temp); }();
      if (!partner && opt.calibration && s.ply-first_ply<=opt.calibrated_plies && !law.list.empty()) {
        calibrate(law,p);
      } else for (auto& m:law.list) {
        const int n=m.action.move.from;
        temper(m.conditional,partner ? p.shared(n) : p.at(n),opt.conditional);
      }
      moves=std::move(law.list);
      if (partner) {
        // Policy weights were fixed using public inputs only. For the
        // outcome expectation use the viewer's conditional support.
        for (auto& m:moves) {
          const int n=m.action.move.from;
          const auto& priv=p.at(n);
          const auto& pub=p.shared(n);
          double z=0;
          for (int r=Bomb;r<RankCount;++r) if (m.conditional[r]) {
            m.conditional[r]*=priv[r]/pub[r]; z+=m.conditional[r];
          }
          if (z>0) for (auto& v:m.conditional) v/=z;
          else m.action.route=0;  // unsupported here, retains stand-pat mass
        }
      }
    }
    return moves;
  }

  void forecast(const Position& p,int depth,Forecast& record) {
    const auto& s=p.board;
    const int seat=s.to_move,side=team_of(seat),sign=side==team ? 1 : -1;
    const bool partner=dark && seat==(viewer^2);
    const bool known=sign==1 && !partner;
    auto mine=[&] { ProfScope ps(prof().prices); return Prices(p,cfg,false); }();
    std::vector<Reply> moves=candidates(p,known,partner);
    if (!forced.empty() && current_root && !known && sign==-1 && s.ply==first_ply+1) {
      for (const auto& [root_move,reply]:forced) if (root_move==*current_root) {
        std::vector<Reply> keep;
        for (const auto& m:moves) if (m.action.move==reply) keep.push_back(m);
        if (keep.empty()) { ++forced_misses; break; }
        double z=0; for (const auto& m:keep) z+=m.action.weight;
        for (auto& m:keep) m.action.weight/=z;
        moves=std::move(keep); ++forced_hits;
        break;
      }
    }
    // A posterior may remove the last mobile proxy after core advanced.
    // No supported tactical change is a static horizon, not a made-up pass.
    if (moves.empty()) {
      record.ready=true; record.leaders.clear(); record.estimate=0; return;
    }
    bool specific=false;
    double estimate=known ? -1e9 : 0;
    for (auto& m:moves) {
      if (!m.action.route) continue;
      const int to=m.action.move.to;
      // At the horizon price a possible HQ retirement using the real
      // settlement and its remaining army, when the profile requests it.
      if (opt.finish && depth==1 && s.seat_at[to]>=0 && p.at(to)[Flag]>0) {
        specific=true;
        m.gain=sign*follow(p,m,1,eval(p));
      } else m.gain=benefit(mine,m,side);
      if (known) estimate=std::max(estimate,m.gain);
      else estimate+=m.action.weight*m.gain;
    }
    record.estimate=estimate;
    // Exact HQ settlement is used only at depth one. Never reuse its
    // horizon-specific scores when a later iteration expands this node.
    if (depth==1 && (specific || final_iteration || !reuse)) return;
#pragma warning(suppress:4996)
    static const int known_width=std::getenv("KNOWN_WIDTH") ? std::atoi(std::getenv("KNOWN_WIDTH")) : 0;
    const int count=std::min(known && known_width>0 ? known_width : opt.width,int(moves.size()));
    const bool net_known=known && net_rank;
    if (net_known) net_rank->rank(p,seat,moves);
    const auto priority=[&](const Reply& m) {
      if (partner) return m.action.weight;
      if (net_known) return m.action.weight;
      return known ? m.gain : m.action.weight*(1.+.12*std::min(12.,std::abs(m.gain)));
    };
    std::partial_sort(moves.begin(),moves.begin()+count,moves.end(),[&](const Reply& x,const Reply& y) {
      return priority(x)>priority(y);
    });
    record.leaders.assign(moves.begin(),moves.begin()+count);
    record.ready=true;
  }

  double future(const Position& p,int depth,Forecast& record) {
    // Count identical work units with and without reuse. Cache hits buy
    // time only. They never change which iteration is accepted.
    if (limit && laws>=opt.cap) throw v5::detail::OutOfNodes{};
    ++laws;
    const int seat=p.board.to_move,sign=team_of(seat)==team ? 1 : -1;
    const bool known=sign==1 && !(dark && seat==(viewer^2));
    if (reuse && record.ready) ++reused;
    else forecast(p,depth,record);
    const auto estimate=record.estimate;
    if (depth==1 || record.leaders.empty()) return sign*estimate;
    ++extensions;
    const auto start=eval(p);
    double future_sum=0,mass_sum=0,best=-1e9;
    Cursor cursor{record.below};
    for (const auto& m:record.leaders) {
      if (!m.action.route || (!known && m.action.weight<.001)) continue;
      const double result=follow(p,m,depth,start,&cursor);
      if (known) best=std::max(best,result);
      else {
        // Keep the entire route expectation at the horizon. Estimate
        // only the deeper correction from the selected high-mass replies.
        const double w=m.action.weight;
        future_sum+=w*(result-sign*m.gain);
        mass_sum+=w;
      }
    }
    if (known) return best>-1e8 ? best : estimate;
    return sign*estimate+(mass_sum>0 ? future_sum/std::max(.35,mass_sum) : 0.);
  }

  double risk_a=0;  // experiment: root chance nodes scored by win-probability certainty equivalent
  double risk_c=0;  // C0 intent: root chance nodes scored by exponential utility (c>0 seeks variance, c<0 avoids it)
  double root_score(const Position& root,do1::Action a,int depth,std::vector<Forecast>& memory) {
    Cursor cursor{memory};
    double sig=0,z=0;
    const double raw=outcomes(root,a,[&](const Position& child,double w) {
      const double now=eval(child);
      const double v=child.board.result!=Result::Ongoing ? now : now+opt.discount*future(child,w<.02 ? 1 : depth-1,cursor.next());
      if (risk_a>0) { sig+=w/(1+std::exp(-risk_a*std::clamp(v,-400.,400.))); z+=w; }
      else if (risk_c!=0) { sig+=w*std::exp(risk_c*std::clamp(v,-400.,400.)); z+=w; }
      return v;
    });
    if (risk_c!=0 && risk_a<=0 && z>0) return std::log(sig/z)/risk_c;
    if (risk_a<=0 || z<=0) return raw;
    const double q=std::clamp(sig/z,1e-9,1-1e-9);
    return std::log(q/(1-q))/risk_a;
  }

  do1::Choice choose(const Position& root) {
    first_ply=root.board.ply;
    struct Candidate { do1::Action action; double quick,score; size_t path; };
    std::vector<Candidate> top;
    std::vector<std::vector<Forecast>> memory;
    final_iteration=opt.depth==2;
    for (auto a:do1::actions(root,false,cfg)) {
      if (only && !(a.move==*only)) continue;  // diagnosis: score one forced root move
      const auto score=root_score(root,a,2,memory.emplace_back());
      top.push_back({a,score,score,memory.size()-1});
    }
    expect_value(!top.empty(),"empty known root");
    const int count=std::min(opt.roots,int(top.size()));
    std::stable_sort(top.begin(),top.end(),[](const auto& a,const auto& b){ return a.quick>b.quick; });
    if (watch) for (size_t i=0;i<top.size();++i) if (top[i].action.move==*watch) { watched_score=top[i].quick; watched_depth=2; }
    if (record_roots) {
      roots_out.clear();
      for (const auto& c:top) roots_out.push_back({c.action.move,c.quick,2,root.board.seat_at[c.action.move.to]>=0});
    }
    top.resize(count);
    forced.clear();
    if (actual_reply) for (int i=0;i<std::min(reply_k,int(top.size()));++i) {
      const Move r=actual_reply(top[i].action.move);
      if (!(r.from==0 && r.to==0)) { forced.push_back({top[i].action.move,r}); memory[top[i].path].clear(); }
    }
    int complete=2;
    limit=true;
    // Commit only full iterations over the same root shortlist, so the
    // cutoff never favors particular endpoints or an early lucky result.
    for (int depth=3;depth<=opt.depth;++depth) {
      final_iteration=depth==opt.depth;
      auto update=top;
      try {
        for (auto& c:update) {
          current_root=&c.action.move;
          const double score=root_score(root,c.action,depth,memory[c.path]);
          current_root=nullptr;
          c.score=opt.blend*score+(1.-opt.blend)*c.score;
        }
      } catch (const v5::detail::OutOfNodes&) { break; }
      top.swap(update); complete=depth;
      if (watch) for (const auto& c:top) if (c.action.move==*watch) { watched_score=c.score; watched_depth=depth; }
      if (record_roots) for (const auto& c:top) for (auto& r:roots_out) if (r.move==c.action.move) { r.score=c.score; r.depth=depth; }
      if (opt.reduce && depth<opt.depth && top.size()>2) {
        // Re-open more defensive alternatives at ply three, then spend
        // later iterations on the best moves from the previous horizon.
        std::stable_sort(top.begin(),top.end(),[](const auto& a,const auto& b){ return a.score>b.score; });
        top.resize(std::max(2,(int(top.size())*(100-opt.reduce)+50)/100));
      }
    }
    auto it=std::max_element(top.begin(),top.end(),[](const auto& a,const auto& b){
      return a.score<b.score;
    });
    // Bounded information seeking: among root moves within eps of the best,
    // prefer the largest expected one-step drop in top/bomb uncertainty.
    if (tie && tie_eps>0) {
      double best_info=1e-6;
      auto pick=it;
      for (auto c=top.begin();c!=top.end();++c) {
        if (c->score<it->score-tie_eps) continue;
        double gain=0;
        if (tie_random) {  // control: an arbitrary but deterministic pick among the same near-best moves
          const auto& m=c->action.move;
          unsigned long long z=static_cast<unsigned long long>((m.from*131LL+m.to)*1000003LL+root.board.ply)+0x9e3779b97f4a7c15ull;
          z=(z^(z>>30))*0xbf58476d1ce4e5b9ull; z=(z^(z>>27))*0x94d049bb133111ebull; z^=z>>31;
          gain=double(z>>11)*(1.0/9007199254740992.0)+1e-3;
        } else {
          for (const auto& b:do1::contacts(root,c->action,cfg.rules))
            do2::expand(root,c->action.move,b,cfg.rules,[&](const Position& child,double w) { gain+=w*tie->term(child); });
        }
        if (gain>best_info) { best_info=gain; pick=c; }
      }
      it=pick;
    }
    if (prefer && prefer_eps>0) {
      double best=prefer(it->action);
      auto pick=it;
      for (auto c=top.begin();c!=top.end();++c) {
        if (c==it || c->score<it->score-prefer_eps) continue;
        const double v=prefer(c->action);
        if (v>best+1e-9) { best=v; pick=c; }
      }
      it=pick;
    }
    do1::Choice x{};
    x.move=it->action.move; x.value=it->score; x.depth=complete; x.nodes=nodes;
    x.extensions=extensions; x.hits=laws;
    return x;
  }
};
} // namespace hv2
