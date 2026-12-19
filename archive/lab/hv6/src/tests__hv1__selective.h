#pragma once
#include "forest.h"
#include "choice_features.h"

namespace hv {
struct Options {
  int depth,roots,width,cap,reduce,finish;
  double temp,discount,blend,conditional;
  int calibrated_plies=0;
  double slope=0,threshold=0;
  std::optional<Forest> calibration;
  explicit Options(const std::string& version) {
    auto profiles=parse_json(read_text("tests/hv1/profiles.json"));
    const auto& j=profiles.at(version=="champ" || version=="belief" ? "quick" : version);
    depth=j.at("depth").integer(); roots=j.at("roots").integer(); width=j.at("width").integer();
    temp=.01*j.at("temperature").integer(); discount=.01*j.at("discount").integer();
    blend=.01*j.at("blend").integer(); cap=j.at("cap").integer();
    reduce=j.at("reduce").integer(); finish=j.at("finish").integer();
    conditional=j.at("conditional").integer()*.01;
    calibrated_plies=j.at("calibrated_plies").integer();
    if (calibrated_plies) {
      const auto& c=profiles.at("choice_model");
      calibration.emplace(c.at("model").str(),choice_width);
      slope=c.at("scale").integer()*.01;
      threshold=c.at("threshold_ppm").integer()*1e-6;
      expect_value(!calibration->roots.empty() && conditional==.5 && std::abs(temp-.35)<1e-9 &&
                   slope>0 && slope<=2 && threshold>=0 && threshold<.1 && calibrated_plies>0 && calibrated_plies<=8,
                   "response calibration");
    }
    expect_value(reduce>=0 && reduce<=90 && conditional>0 && conditional<=1 &&
                 (finish==0 || finish==1),"invalid continuation parameters");
    expect_value(depth>=2 && depth<=8 && roots>0 && width>0 && cap>=100 && cap<5000 &&
                 temp>.01 && discount>0 && discount<=1 && blend>0 && blend<=1,"invalid tactical profile");
  }
};

// Each list belongs to one specific parent on one root action. Its
// children are appended in the stable order of selected replies and
// their public outcomes. No key aliases two paths or two information
// sets. Positions and solved values are never cached.
struct Forecast {
  std::vector<Forecast> below;
  std::vector<Reply> leaders;
  double estimate=0;
  bool ready=false;
};
struct Cursor {
  std::vector<Forecast>& list;
  size_t index=0;
  Forecast& next() {
    if (list.size()==index) list.emplace_back();
    return list[index++];
  }
};

struct Search {
  const Config& cfg;
  const Options& opt;
  int viewer,team;
  bool dark;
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
    for (const auto& b:do1::contacts(conditional ? *conditional : p,a,cfg.rules)) {
      do2::expand(p,a.move,b,cfg.rules,[&](const Position& child,double w) {
        if (nodes>=cfg.nodes) throw v5::detail::OutOfNodes{};
        ++nodes;
        z+=w; sum+=w*visit(child,w);
      });
    }
    expect_value(std::abs(z-1)<1e-7 && std::isfinite(sum),"outcome mass or finite value");
    return sum;
  }

  double eval(const Position& p) const {
    const auto u=do1::evaluate(p,team,cfg,false);
    return p.board.result==Result::Ongoing ? u : std::clamp(u,-250.,250.);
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
    const int count=std::min(opt.width,int(moves.size()));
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
    struct Candidate { do1::Action action; double quick,score; size_t path; };
    std::vector<Candidate> top;
    std::vector<std::vector<Forecast>> memory;
    final_iteration=opt.depth==2;
    for (auto a:do1::actions(root,false,cfg)) {
      const auto score=root_score(root,a,2,memory.emplace_back());
      top.push_back({a,score,score,memory.size()-1});
    }
    expect_value(!top.empty(),"empty known root");
    const int count=std::min(opt.roots,int(top.size()));
    std::stable_sort(top.begin(),top.end(),[](const auto& a,const auto& b){ return a.quick>b.quick; });
    top.resize(count);
    int complete=2;
    limit=true;
    // Commit only full iterations over the same root shortlist, so the
    // cutoff never favors particular endpoints or an early lucky result.
    for (int depth=3;depth<=opt.depth;++depth) {
      final_iteration=depth==opt.depth;
      auto update=top;
      try {
        for (auto& c:update) {
          const double score=root_score(root,c.action,depth,memory[c.path]);
          c.score=opt.blend*score+(1.-opt.blend)*c.score;
        }
      } catch (const v5::detail::OutOfNodes&) { break; }
      top.swap(update); complete=depth;
      if (opt.reduce && depth<opt.depth && top.size()>2) {
        // Re-open more defensive alternatives at ply three, then spend
        // later iterations on the best moves from the previous horizon.
        std::stable_sort(top.begin(),top.end(),[](const auto& a,const auto& b){ return a.score>b.score; });
        top.resize(std::max(2,(int(top.size())*(100-opt.reduce)+50)/100));
      }
    }
    const auto it=std::max_element(top.begin(),top.end(),[](const auto& a,const auto& b){
      return a.score<b.score;
    });
    do1::Choice x{};
    x.move=it->action.move; x.value=it->score; x.depth=complete; x.nodes=nodes;
    x.extensions=extensions; x.hits=laws;
    return x;
  }
};
} // namespace hv
