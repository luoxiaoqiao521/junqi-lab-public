#pragma once
// Only the root bookkeeping is instrumented for the judge. Forecast, settlement,
// and the entire unextended traversal remain the frozen HV1 implementation.
#include "../hv2/frozen_parts.h"

namespace diag {
using namespace hv;

inline bool flag_threat(const Position& p) {
  for (int seat=0;seat<kSeats;++seat) if (!p.board.out[seat]) {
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

struct Verdict {
  Move best{};
  int depth=0,played_depth=0;
  double score=0,played_score=0;
};

struct Probe : Search {
  // The optional candidate extension spends at most one extra ply per
  // threat along a line. The ordinary HV1 traversal resumes at zero.
  double reply(const Position& p,const Reply& m,int depth,double start,Cursor& cursor,int extra) {
    auto parent=p;
    const auto id=p.board.id_at[m.action.move.from];
    if (parent.p[id]!=m.conditional) {
      parent.p[id]=m.conditional;
      start=eval(parent);
    }
    return outcomes(p,m.action,[&](const Position& child,double w) {
      const auto gain=eval(child)-start;
      if (child.board.result!=Result::Ongoing || w<.008) return gain;
      const int extend=flag_threat(child);
      return gain+opt.discount*continuation(child,depth-1+extend,cursor.next(),extra-extend);
    },&parent);
  }

  double continuation(const Position& p,int depth,Forecast& record,int extra) {
    if (!extra) return future(p,depth,record);
    if (limit && laws>=opt.cap) throw v5::detail::OutOfNodes{};
    ++laws;
    const int seat=p.board.to_move,sign=team_of(seat)==team ? 1 : -1;
    const bool known=sign==1 && !(dark && seat==(viewer^2));
    if (!record.ready) forecast(p,depth,record);
    if (depth==1 || record.leaders.empty()) return sign*record.estimate;
    const double start=eval(p);
    double sum=0,mass=0,best=-1e9;
    Cursor cursor{record.below};
    for (const auto& m:record.leaders) {
      if (!m.action.route || (!known && m.action.weight<.001)) continue;
      const double value=reply(p,m,depth,start,cursor,extra);
      if (known) best=std::max(best,value);
      else {
        sum+=m.action.weight*(value-sign*m.gain);
        mass+=m.action.weight;
      }
    }
    if (known) return best>-1e8 ? best : record.estimate;
    return sign*record.estimate+sum/std::max(.35,mass);
  }

  double score(const Position& root,do1::Action action,int depth,std::vector<Forecast>& memory,int extra) {
    if (!extra) return root_score(root,action,depth,memory);
    Cursor cursor{memory};
    return outcomes(root,action,[&](const Position& child,double w) {
      const double now=eval(child);
      if (child.board.result!=Result::Ongoing) return now;
      return now+opt.discount*continuation(child,w<.02 ? 1 : depth-1,cursor.next(),extra);
    });
  }

  struct Candidate { do1::Action action; double value; size_t path; };
  Verdict measure(const Position& root,Move played,int extra=0) {
    first_ply=root.board.ply;
    std::vector<Candidate> top;
    std::vector<std::vector<Forecast>> memory;
    Verdict v;
    const auto higher=[](const Candidate& a,const Candidate& b){ return a.value>b.value; };
    for (int depth=2;depth<=opt.depth;++depth) {
      final_iteration=depth==opt.depth;
      auto update=top;
      try {
        if (depth==2) {
          for (auto a:do1::actions(root,false,cfg)) {
            const double value=score(root,a,2,memory.emplace_back(),extra);
            update.push_back({a,value,memory.size()-1});
          }
        } else for (auto& c:update) {
          const double next=score(root,c.action,depth,memory[c.path],extra);
          c.value=opt.blend*next+(1.-opt.blend)*c.value;
        }
      } catch (const v5::detail::OutOfNodes&) { break; }
      top.swap(update);
      v.depth=depth;
      // Watch only committed iterations, before shortening the next shortlist.
      for (const auto& c:top) if (c.action.move==played) {
        v.played_depth=depth;
        v.played_score=c.value;
      }
      if (depth==2) {
        std::stable_sort(top.begin(),top.end(),higher);
        top.resize(std::min(int(top.size()),opt.roots));
        limit=true;
      } else if (opt.reduce && depth<opt.depth && top.size()>2) {
        std::stable_sort(top.begin(),top.end(),higher);
        top.resize(std::max(2,(int(top.size())*(100-opt.reduce)+50)/100));
      }
    }
    expect_value(!top.empty() && v.played_depth>=2,"played move missing from root");
    const auto best=std::min_element(top.begin(),top.end(),higher);
    v.best=best->action.move;
    v.score=best->value;
    return v;
  }
};
} // namespace diag
