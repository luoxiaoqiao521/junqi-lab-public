#pragma once
// N7' prototype: copy of tests/c1w/search.h (HV8's search) with a root plan.
// plan.on=false is c1w::Search verbatim (unit U0 checks bit-identical choices).
// plan.on=true changes only the budget allocation:
//   stage 1  every root action at depth 2 (as HV8), shortlist = best keep_value by
//            depth-2 value + best keep_voi of the rest by myopic information value
//            (expected drop of enemy-row entropy over the action's public outcomes);
//   stage 2  HV8's iterative deepening on that shortlist, except that once our next
//            own decision (relative ply <= own_ply) is inside the horizon an iteration
//            whose growth says it cannot finish is not started; the rest of the budget
//            goes to repeat passes at the last complete depth that widen that own
//            decision by widen_step (HV8 instead discards a partial iteration).
//   N7b      before ply phase_ply, opponent and partner nodes keep opp_width replies
//            (depth first in the opening, N71); later roots as above.
// Only complete passes are committed (HV8's rule). Inputs are the player's Position
// only (beliefs from the observation); no truth enters.
#include "../c1w/search.h"
#include <functional>

namespace n7 {
using namespace hv2;
using c1w::Direct;

struct Plan {
  bool on=false;
  int keep_value=0,keep_voi=0;  // stage-1 shortlist sizes
  int own_ply=4;                // relative ply of our next own decision
  int widen_step=1,widen_max=0; // own-node width per widening pass, up to widen_max
  int opp_width=0,phase_ply=0;  // N7b: roots before ply phase_ply use width opp_width at
                                // opponent and partner nodes (0 = HV8 width)
};

struct Search {
  const Config& cfg;
  const Options& opt;
  int viewer,team;
  bool dark;
  const Value* value=nullptr;
  bool conserve=false;
  const Direct* direct=nullptr;
  long long conserved=0,tilts=0;
  int nodes=0,laws=0,extensions=0;
  bool limit=false;
  int first_ply=0;
  bool reuse=true,final_iteration=false;
  int reused=0;
  Plan plan;
  std::function<bool(const Position&,const Move&)> veto;  // null: no root filter (HV8)
  int width_extra=0;            // extra width at own nodes on relative ply plan.own_ply
  int passes=0,refreshed=0,shortlist=0,widest=0,committed=0;  // diagnostics (not used for decisions)
  int aborted_done=-1,aborted_size=0,aborted_depth=0;  // N71 diagnostics: aborted iteration
  Move partial_move{};

  // Width of the leader list at this node. Unchanged from HV8 unless the plan
  // widens our next own decision.
  // Our first own decision below the root sits at relative ply own_ply in the
  // full rotation, earlier once a seat is out; both count.
  bool own_turn(const Position& p,bool known) const {
    const int rel=p.board.ply-first_ply;
    return plan.on && known && rel>0 && rel<=plan.own_ply;
  }
  int width_at(const Position& p,bool known) const {
    if (!plan.on) return opt.width;
    if (known) return own_turn(p,known) ? opt.width+width_extra : opt.width;
    return plan.opp_width>0 && first_ply<plan.phase_ply ? plan.opp_width : opt.width;
  }

  // Sum of Shannon entropies (nats) of the viewer's rows for enemy pieces. The
  // rows are the player's own beliefs; nothing here reads the true board.
  double enemy_entropy(const Position& p) const {
    double h=0;
    for (int n=0;n<kNodes;++n) {
      const int s=p.board.seat_at[n];
      if (s<0 || team_of(s)==team) continue;
      for (double x:p.at(n)) if (x>0) h-=x*std::log(x);
    }
    return h;
  }

  // Myopic information value of a root action: expected entropy drop over its
  // public outcomes (same branching and settlement as the search itself).
  double voi(const Position& root,do1::Action a) {
    const double before=enemy_entropy(root);
    return before-outcomes(root,a,[&](const Position& child,double){ return enemy_entropy(child); });
  }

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
    const Position& law=conditional ? *conditional : p;
    for (const auto& b:do1::contacts(law,a,cfg.rules)) {
      do2::expand(p,a.move,b,cfg.rules,[&](const Position& child,double w) {
        if (nodes>=cfg.nodes) throw v5::detail::OutOfNodes{};
        ++nodes;
        z+=w;
        if (!conserve) { sum+=w*visit(child,w); return; }
        Position fixed=child;
        conserved+=jb::conserve(p,law,a,b,fixed,cfg.rules);
        sum+=w*visit(fixed,w);
      });
    }
    expect_value(std::abs(z-1)<1e-7 && std::isfinite(sum),"outcome mass or finite value");
    return sum;
  }

  // HV2: HV1's leaf evaluation plus the learned flag-risk term (ongoing positions only).
  double eval(const Position& p) const {
    const auto u=do1::evaluate(p,team,cfg,false);
    if (p.board.result!=Result::Ongoing) return std::clamp(u,-250.,250.);
    if (direct) return u+direct->term(p,team,viewer,u,cfg.value.values);
    return value ? u+value->term(p,team,viewer,u,cfg.value.values) : u;
  }

  // Return an expected change relative to this position. Conditional
  // selection of a strong attacker must not itself earn material.
  double follow(const Position& p,const Reply& m,int depth,double start,Cursor* next=nullptr) {
    const auto a=m.action;
    auto parent=p;
    const int id=parent.board.id_at[a.move.from];
    if (parent.p[id]!=m.conditional) {
      if (conserve) {
        const auto total=jb::column(parent.p,parent.board,parent.board.seat_at[a.move.from]);
        parent.p[id]=m.conditional;
        tilts+=jb::conserve_tilt(parent,id,m.conditional,total);
      } else parent.p[id]=m.conditional;
      start=eval(parent);
    }
    return outcomes(p,a,[&](const Position& child,double w) {
      const auto immediate=eval(child)-start;
      if (child.board.result!=Result::Ongoing || depth<=1 || w<.008) return immediate;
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
      ReplyLaw law(p,cfg,partner,opt.temp);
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
    Prices mine(p,cfg,false);
    std::vector<Reply> moves=candidates(p,known,partner);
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
    const int count=std::min(width_at(p,known),int(moves.size()));
    const auto priority=[&](const Reply& m) {
      if (partner) return m.action.weight;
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
    // A widened own node whose cached leader list may be truncated is
    // re-forecast; its subtree memory is dropped because child order changes.
    const bool own=own_turn(p,known);
    if (own && record.ready && int(record.leaders.size())>=opt.width &&
        int(record.leaders.size())<width_at(p,known)) {
      record.below.clear(); record.ready=false; ++refreshed;
    }
    if (reuse && record.ready) ++reused;
    else forecast(p,depth,record);
    if (own) widest=std::max(widest,int(record.leaders.size()));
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

  double root_score(const Position& root,do1::Action a,int depth,std::vector<Forecast>& memory) {
    Cursor cursor{memory};
    return outcomes(root,a,[&](const Position& child,double w) {
      const double now=eval(child);
      if (child.board.result!=Result::Ongoing) return now;
      return now+opt.discount*future(child,w<.02 ? 1 : depth-1,cursor.next());
    });
  }

  do1::Choice choose(const Position& root) {
    first_ply=root.board.ply;
    struct Candidate { do1::Action action; double quick,score; size_t path; double base=0; };
    std::vector<Candidate> top;
    std::vector<std::vector<Forecast>> memory;
    final_iteration=opt.depth==2;
    auto legal=do1::actions(root,false,cfg);
    if (veto) {
      // Root filter (HV11's PAC-MP mask); every action stays if all are vetoed.
      std::vector<do1::Action> keep;
      for (const auto& a:legal) if (!veto(root,a.move)) keep.push_back(a);
      if (!keep.empty()) legal.swap(keep);
    }
    for (auto a:legal) {
      const auto score=root_score(root,a,2,memory.emplace_back());
      top.push_back({a,score,score,memory.size()-1});
    }
    expect_value(!top.empty(),"empty known root");
    std::stable_sort(top.begin(),top.end(),[](const auto& a,const auto& b){ return a.quick>b.quick; });
    if (!plan.on) top.resize(std::min(opt.roots,int(top.size())));
    else {
      // Stage 1: best keep_value by depth-2 value, then the best keep_voi of
      // the rest by myopic information value (ties keep value order).
      const int keep=std::min(plan.keep_value,int(top.size()));
      std::vector<std::pair<double,int>> rest;
      for (int i=keep;i<int(top.size());++i) rest.push_back({voi(root,top[i].action),i});
      std::stable_sort(rest.begin(),rest.end(),[](const auto& a,const auto& b){ return a.first>b.first; });
      std::vector<Candidate> pick(top.begin(),top.begin()+keep);
      for (int j=0;j<int(rest.size()) && j<plan.keep_voi;++j) if (rest[j].first>1e-9) pick.push_back(top[rest[j].second]);
      top.swap(pick);
    }
    shortlist=int(top.size());
    int complete=2;
    committed=laws;
    limit=true;
    // Commit only full iterations over the same root shortlist, so the
    // cutoff never favors particular endpoints or an early lucky result.
    int last=0,before_last=0;  // work units of the last two complete iterations
    for (int depth=3;depth<=opt.depth;++depth) {
      // Plan: do not start an iteration its growth says cannot finish once our
      // next decision is inside the horizon; widen there instead (stage 2).
      if (plan.on && before_last>0 && complete>=plan.own_ply+2 &&
          laws+double(last)*last/before_last>opt.cap) break;
      final_iteration=depth==opt.depth;
      const int start_laws=laws;
      auto update=top;
      size_t done=0;
      try {
        for (auto& c:update) {
          const double score=root_score(root,c.action,depth,memory[c.path]);
          c.base=c.score;
          c.score=opt.blend*score+(1.-opt.blend)*c.score;
          ++done;
        }
      } catch (const v5::detail::OutOfNodes&) {
        // Diagnostic only (N71): the pick if the aborted iteration's finished
        // root candidates kept their new scores. Never changes the choice.
        aborted_done=int(done); aborted_size=int(update.size()); aborted_depth=depth;
        auto mixed=top;
        for (size_t i=0;i<done;++i) mixed[i].score=update[i].score;
        partial_move=std::max_element(mixed.begin(),mixed.end(),[](const auto& a,const auto& b){
          return a.score<b.score; })->action.move;
        break;
      }
      top.swap(update); complete=depth; committed=laws;
      before_last=last; last=laws-start_laws;
      if (opt.reduce && depth<opt.depth && top.size()>2) {
        // Re-open more defensive alternatives at ply three, then spend
        // later iterations on the best moves from the previous horizon.
        std::stable_sort(top.begin(),top.end(),[](const auto& a,const auto& b){ return a.score>b.score; });
        top.resize(std::max(2,(int(top.size())*(100-opt.reduce)+50)/100));
      }
    }
    // Stage 2: spend what is left on wider own decisions at our next turn. Each
    // pass repeats the last complete iteration (depth `complete`) and replaces
    // its blend term; a pass predicted not to fit is not started, one that runs
    // out of budget is discarded whole.
    if (plan.on && complete>=plan.own_ply+2 && plan.widen_step>0) {
      final_iteration=complete==opt.depth;
      for (int extra=plan.widen_step;opt.width+extra<=plan.widen_max;extra+=plan.widen_step) {
        const double grow=double(opt.width+extra)/(opt.width+extra-plan.widen_step);
        if (laws+last*grow>opt.cap) break;
        const int saved=width_extra,start_laws=laws;
        width_extra=extra;
        auto update=top;
        try {
          for (auto& c:update) {
            const double score=root_score(root,c.action,complete,memory[c.path]);
            c.score=opt.blend*score+(1.-opt.blend)*c.base;
          }
        } catch (const v5::detail::OutOfNodes&) { width_extra=saved; break; }
        top.swap(update); ++passes; committed=laws; last=laws-start_laws;
      }
    }
    const auto it=std::max_element(top.begin(),top.end(),[](const auto& a,const auto& b){
      return a.score<b.score;
    });
    do1::Choice x{};
    x.move=it->action.move; x.value=it->score; x.depth=complete; x.nodes=nodes;
    x.extensions=extensions; x.hits=laws;
    if (aborted_done<0) partial_move=x.move;
    return x;
  }
};
} // namespace n7
