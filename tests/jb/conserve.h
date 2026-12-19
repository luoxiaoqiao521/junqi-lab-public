#pragma once
// JB: in-tree first-moment (rank-count) conservation for hidden-piece beliefs.
//
// Inside HV1/HV2's selective search a collision (do1::settle) or a conditional
// reply choice (Search::follow) rewrites only the row of the piece involved.
// The other hidden pieces of that seat keep their rows apart from support
// pruning (do1::Position::constrain), so the seat's expected rank counts drift
// (e.g. "A is not the marshal" leaves the seat with 0.8 marshals). Here the
// other rows of the seat are rescaled by a short multiplicative Sinkhorn so
// their column sums equal the pre-event totals minus the event piece's new row.
// Multiplicative scaling never creates or revives a zero: supports, and so
// mask(p) <= mask(pub), are unchanged. Only search-internal Positions are
// touched; the root belief is never modified.
#include "../hv2/value.h"

namespace jb {
using do1::Position;
using do1::Row;
using namespace jq;

inline int kSinkhorn=8;  // fixed at 8 for play; the diag stage may raise it
// Diagnostics only: rescales whose target had to be floored or redistributed
// (the event row exceeds the seat's total, or a target rank has no support).
inline thread_local long long infeasible=0;

inline Row column(const std::array<Row,kPieces>& rows,const State& s,int seat) {
  Row t{};
  for (int n=0;n<kNodes;++n) if (s.seat_at[n]==seat) {
    const auto& r=rows[s.id_at[n]];
    for (int k=0;k<RankCount;++k) t[k]+=r[k];
  }
  return t;
}

// Rescale every live row of `seat` except `skip` so the column sums approach
// `target`. Returns true when rows changed.
inline bool rebalance(std::array<Row,kPieces>& rows,const State& s,int seat,int skip,Row target) {
  int ids[kPiecesPerSeat];
  int n=0;
  for (int node=0;node<kNodes;++node) if (s.seat_at[node]==seat && s.id_at[node]!=skip) ids[n++]=s.id_at[node];
  if (!n) return false;
  Row col{},lo{},hi{};
  for (int i=0;i<n;++i) {
    const auto& row=rows[ids[i]];
    int bits=0,last=0;
    for (int r=0;r<RankCount;++r) if (row[r]>0) { col[r]+=row[r]; hi[r]+=1; ++bits; last=r; }
    if (bits==1) lo[last]+=1;
  }
  // Unreachable columns get no target. A negative target (the event row
  // exceeds the seat's total) is floored. Targets are also clamped to the
  // hard bounds of the remaining rows: no fewer than the rows certain of a
  // rank, no more than the rows supporting it (the root totals are only a
  // first moment and can conflict with in-tree pins, e.g. a route proving an
  // engineer next to a known engineer). The overflow is then returned to the
  // free ranks so the targets sum to the number of rows.
  double total=0;
  bool clipped=false;
  std::array<bool,RankCount> free{};
  for (int r=0;r<RankCount;++r) {
    if (col[r]<=0) { clipped|=target[r]>1e-9; target[r]=0; }
    else {
      if (target[r]<=0) { clipped|=target[r]<-1e-9; target[r]=std::min(1e-6,col[r]); }
      if (target[r]<lo[r]) { clipped|=target[r]<lo[r]-1e-9; target[r]=lo[r]; }
      else if (target[r]>hi[r]) { clipped|=target[r]>hi[r]+1e-9; target[r]=hi[r]; }
      free[r]=target[r]>lo[r] && target[r]<hi[r];
    }
    total+=target[r];
  }
  clipped|=std::abs(total-n)>1e-6;
  for (int pass=0;pass<4 && std::abs(total-n)>1e-12;++pass) {
    double fixed=0,loose=0;
    for (int r=0;r<RankCount;++r) (free[r] ? loose : fixed)+=target[r];
    if (!(loose>0)) break;
    const double scale=(n-fixed)/loose;
    total=0;
    for (int r=0;r<RankCount;++r) {
      if (free[r]) {
        target[r]*=scale;
        if (target[r]<=lo[r]) { target[r]=std::max(lo[r],std::min(1e-6,col[r])); free[r]=false; }
        else if (target[r]>=hi[r]) { target[r]=hi[r]; free[r]=false; }
      }
      total+=target[r];
    }
  }
  if (!(total>0)) return false;
  double gap=0;
  for (int r=0;r<RankCount;++r) {
    target[r]*=n/total;
    gap=std::max(gap,std::abs(target[r]-col[r]));
  }
  if (gap<1e-9) return false;
  infeasible+=clipped;
  for (int it=0;it<kSinkhorn;++it) {
    Row f{};
    for (int r=0;r<RankCount;++r) f[r]=col[r]>0 ? std::max(target[r]/col[r],1e-12) : 1.;
    col={};
    for (int i=0;i<n;++i) {
      auto& row=rows[ids[i]];
      double z=0;
      for (int r=0;r<RankCount;++r) if (row[r]>0) { row[r]*=f[r]; z+=row[r]; }
      expect_value(z>0 && std::isfinite(z),"jb empty row");
      for (int r=0;r<RankCount;++r) if (row[r]>0) {
        row[r]=std::max(row[r]/z,std::numeric_limits<double>::min());
        col[r]+=row[r];
      }
    }
    double left=0;
    for (int r=0;r<RankCount;++r) if (col[r]>0) left=std::max(left,std::abs(target[r]-col[r]));
    if (left<1e-12) break;
  }
  return true;
}

// Branch-conditional rows of the attacker and defender, mirroring do1::contacts.
struct EventRows { Row a{},d{}; bool a_ok=false,d_ok=false; };
inline EventRows branch_rows(Row attacker,const Row* defender,unsigned route,const do1::Contact& seen,const Rules& rules) {
  EventRows out;
  attacker=do1::routed(attacker,route);
  double z=0;
  for (double x:attacker) z+=x;
  if (!(z>0)) return out;
  for (int i=Bomb;i<RankCount;++i) if (attacker[i]) {
    for (int j=defender ? Flag : Unknown;j<(defender ? RankCount : Flag);++j) {
      const double w=attacker[i]/z*(defender ? (*defender)[j] : 1);
      if (!w || !(do1::classify(i,j,rules)==seen)) continue;
      out.a[i]+=w;
      if (defender) out.d[j]+=w;
    }
  }
  const auto norm=[](Row& r) {
    double s=0;
    for (double x:r) s+=x;
    if (!(s>0)) return false;
    for (auto& x:r) x/=s;
    return true;
  };
  out.a_ok=norm(out.a);
  out.d_ok=defender && norm(out.d);
  return out;
}

// Apply conservation to `child`, the settled result of `action` from `parent`
// on branch `b`. `law` is the Position whose rows produced the branch
// (parent itself, or follow()'s tilted copy). Returns the number of
// seat-streams rescaled.
inline int conserve(const Position& parent,const Position& law,do1::Action action,const do1::Branch& b,
                    Position& child,const Rules& rules) {
  const Move m=action.move;
  const auto& s=parent.board;
  const int sa=s.seat_at[m.from],sd=s.seat_at[m.to];
  const int ida=s.id_at[m.from],idd=sd>=0 ? s.id_at[m.to] : -1;
  int changed=0;
  for (int stream=0;stream<2;++stream) {
    const auto& before=stream ? parent.pub : parent.p;
    const auto& source=stream ? law.pub : law.p;
    auto& after=stream ? child.pub : child.p;
    const auto ev=branch_rows(source[ida],sd>=0 ? &source[idd] : nullptr,action.route,b.seen,rules);
    for (int k=0;k<2;++k) {
      const int seat=k ? sd : sa,id=k ? idd : ida;
      if (seat<0 || child.board.out[seat]) continue;
      Row target=column(before,s,seat);
      const Row* now=nullptr;
      if (child.board.alive[id]) now=&after[id];
      else if (k ? ev.d_ok : ev.a_ok) now=k ? &ev.d : &ev.a;
      else continue;
      for (int r=0;r<RankCount;++r) target[r]-=(*now)[r];
      changed+=rebalance(after,child.board,seat,id,target);
    }
  }
  return changed;
}

// follow(): the mover's private row was replaced by its choice-conditional
// row. Restore the seat's private totals on the other rows (public untouched).
inline bool conserve_tilt(Position& parent,int id,const Row& conditional,const Row& total) {
  Row target=total;
  for (int r=0;r<RankCount;++r) target[r]-=conditional[r];
  return rebalance(parent.p,parent.board,id/kPiecesPerSeat,id,target);
}
} // namespace jb
