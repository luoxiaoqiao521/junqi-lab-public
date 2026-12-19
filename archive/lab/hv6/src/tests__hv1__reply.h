#pragma once
#include "routes.h"

namespace hv {
// A unilateral gain for the moving side. Form the nearest-target feature
// by summing over possible HQs, just like DO1. Use public rows for the
// incentives of all hidden seats. The separate private map prices actual
// risk to the viewer without telling the actor what the target is.
struct Prices {
  const Position& pos;
  const Config& cfg;
  bool shared;
  int left[2][2]{};
  double prob[2][2]{};
  double cache[2][kNodes][3];
  bool set[2][kNodes]{};
  explicit Prices(const Position& p,const Config& c,bool public_only)
    :pos(p),cfg(c),shared(public_only) {
    for (int s=0;s<kSeats;++s) {
      const int side=team_of(s)^1,i=s/2;
      if (p.board.out[s]) { left[side][i]=kNone; prob[side][i]=1; continue; }
      const int l=bd1::hq(s,0),r=bd1::hq(s,1);
      const double a=p.board.seat_at[l]==s ? at(l)[Flag] : 0.;
      const double b=p.board.seat_at[r]==s ? at(r)[Flag] : 0.;
      expect_value(a+b>0,"no target HQ");
      left[side][i]=l;
      prob[side][i]=a/(a+b);
    }
  }
  const Row& at(int n) const { return shared ? pos.shared(n) : pos.at(n); }
  void prepare(int side,int n) {
    const auto& c=cfg.value;
    const auto& dist=v5::detail::move_dist();
    auto* q=cache[side][n];
    q[0]=q[1]=q[2]=0;
    const auto target=[&](int i,int j) {
      return left[side][i]==kNone ? kNone : (j ? bd1::hq((side^1)+2*i,1) : left[side][i]);
    };
    const double a=prob[side][0],b=prob[side][1];
    for (int i=0;i<2;++i) for (int j=0;j<2;++j) {
      const double w=(i ? 1-a : a)*(j ? 1-b : b);
      if (!w) continue;
      const int x=target(0,i),y=target(1,j);
      for (int e=0;e<2;++e) {
        const auto& m=e ? dist.engineer : dist.piece;
        const int d=std::min(x<0 ? 99 : int(m[n][x]),y<0 ? 99 : int(m[n][y]));
        const double near=d<=3 ? c.proximity[std::max(0,d-1)] : 0.;
        const double base=c.advance*std::max(0,c.distance_decay-d)+(d==1 && can_leave_node(Engineer,n) ? c.threat : 0.);
        q[e]+=w*(base+near);
        if (!e) q[2]+=w*(base+c.strong*near);
      }
    }
    set[side][n]=true;
  }
  double place(int side,int n,int rank) {
    if (rank<Bomb) return 0;
    if (!set[side][n]) prepare(side,n);
    return cache[side][n][rank==Engineer ? 1 : (rank>=Regiment ? 2 : 0)];
  }
  double value(int side,int n,int rank) {
    return cfg.value.values[rank]+place(side,n,rank)+(rank==Marshal ? cfg.exposure : 0.);
  }
  // Immediate endpoint expectation; only core::resolve determines combat.
  // A flag price ranks tactical replies. Actual branches use core::step.
  Row gain(int side,int from,int to,unsigned domain) {
    const bool hit=pos.board.seat_at[to]>=0;
    Row out{},captured{};
    if (hit) for (int d=Flag;d<RankCount;++d) if (at(to)[d])
      captured[d]=d==Flag ? 8*cfg.value.threat : value(1-side,to,d);
    for (int r=Bomb;r<RankCount;++r) if (domain&(1u<<r)) {
      const double after=value(side,to,r);
      double change=after-value(side,from,r);
      if (hit) for (int d=Flag;d<RankCount;++d) if (const double p=at(to)[d]) {
        const auto y=resolve(r,d,cfg.rules);
        if (y!=Outcome::AttackerWins) change-=p*after;
        if (y!=Outcome::DefenderWins) change+=p*captured[d];
      }
      out[r]=change;
    }
    return out;
  }
};

struct Reply {
  do1::Action action;
  Row conditional{};   // P(mover rank | this choice) before settlement.
  double gain=0;
};

// Only the real, already observed choice supplies this optional object.
// When another piece won the turn, learn how surprising that omission
// would be for each possible rank of the piece that stayed put.
struct Omission {
  Move observed;
  double normalizer=0;
  std::array<Row,kNodes> likelihood{};
};

// Integrate competition for a turn. For each hypothetical rank of one
// piece first normalize over that piece's routes. Its soft maximum then
// competes with the random maxima of all other pieces. Independent
// marginal CDFs avoid constructing any joint hidden deployment.
struct ReplyLaw {
  struct Piece {
    int node=0,begin=0,end=0;
    Row alpha{},z{},top{},win{};
    double idle=0;
  };
  std::vector<Reply> list;
  std::array<Piece,kPiecesPerSeat> pieces{};
  int size=0;
  double total=0;
  ReplyLaw(const Position& pos,const Config& cfg,bool partner,double temperature,
           Omission* omission=nullptr) {
    const auto& s=pos.board;
    const int seat=s.to_move,side=team_of(seat);
    Prices price(pos,cfg,true);
    list.reserve(96);
    for (int n=0;n<kNodes;++n) if (s.seat_at[n]==seat) {
      Piece& h=pieces[size];
      h.alpha=partner ? pos.shared(n) : pos.at(n);
      h.node=n; h.begin=int(list.size());
      h.top.fill(-1e9);
      const unsigned domain=do1::mask(h.alpha);
      routes(StateView{s},seat,n,all_evidence_ranks,[&](int to,unsigned bits) {
        if (!(bits&domain)) return;
        auto gains=price.gain(side,n,to,bits&domain);
        for (int r=Bomb;r<RankCount;++r) if (bits&domain&(1u<<r)) h.top[r]=std::max(h.top[r],gains[r]);
        list.push_back({{{uint8_t(n),uint8_t(to)},bits,0},gains,0});
      });
      h.end=int(list.size());
      if (h.begin==h.end) continue;
      ++size;
      for (int i=h.begin;i<h.end;++i) {
        auto& m=list[i];
        for (int r=Bomb;r<RankCount;++r) if (domain&m.action.route&(1u<<r))
          h.z[r]+=m.conditional[r]=std::exp(std::max(-55.,(m.conditional[r]-h.top[r])/temperature));
      }
      for (int r=Flag;r<RankCount;++r) {
        if (h.z[r]) h.top[r]+=temperature*std::log(h.z[r]);
        else h.idle+=h.alpha[r];
      }
    }
    if (!size) return;
    compete(temperature,omission);
    for (int i=0;i<size;++i) {
      auto& h=pieces[i];
      for (int j=h.begin;j<h.end;++j) {
        auto& m=list[j];
        for (int r=Bomb;r<RankCount;++r) if (h.z[r] && (m.action.route&(1u<<r)))
          m.conditional[r]*=h.alpha[r]*h.win[r]/h.z[r];
        m.action.weight=do1::normalize(m.conditional,"reply has no mass");
        total+=m.action.weight;
      }
    }
    expect_value(total>0 && std::isfinite(total),"invalid reply normalizer");
    for (auto& m:list) m.action.weight/=total;
  }
  int observed_piece(const Omission& evidence,Row& within) const {
    int chosen=-1;
    for (int i=0;i<size;++i) {
      const auto& h=pieces[i];
      for (int j=h.begin;j<h.end;++j) if (list[j].action.move==evidence.observed) {
        chosen=i;
        for (int r=Bomb;r<RankCount;++r) if (h.z[r])
          within[r]=h.alpha[r]*list[j].conditional[r]/h.z[r];
      }
    }
    expect_value(chosen>=0,"observed route absent");
    return chosen;
  }
  // Integrate the joint event "chosen route wins, all other
  // pieces lose". Divide out one marginal CDF and substitute its
  // rank-conditional CDF, keeping the same public observation.
  void accumulate(Omission& evidence,const Row& within,int chosen,const Row* prev,const Row* next,
                  const double* cdf,double product) const {
    double delta=0;
    for (int r=Bomb;r<RankCount;++r) if (within[r])
      delta+=within[r]*(next[chosen][r]-prev[chosen][r]);
    const double w=delta*product/cdf[chosen];
    evidence.normalizer+=w;
    for (int i=0;i<size;++i) if (i!=chosen) {
      const auto& h=pieces[i];
      auto& row=evidence.likelihood[h.node];
      for (int r=Flag;r<RankCount;++r) if (h.alpha[r]) {
        const double v=h.z[r] ? .5*(prev[i][r]+next[i][r]) : 1.;
        row[r]+=w*v/cdf[i];
      }
    }
  }
  void compete(double t,Omission* evidence) {
    // Discretize the Gumbel maximum of a piece's policies. The product
    // of marginal CDFs is the probability that all *other* pieces score
    // below the threshold. Work is linear in pieces and rank slots.
    double high=-1e9;
    for (int i=0;i<size;++i) for (int r=Bomb;r<RankCount;++r)
      if (pieces[i].z[r]) high=std::max(high,pieces[i].top[r]);
    const double lo=std::min(-1.,high)-4*t;
    const double step=std::max(t*.8,(high+6*t-lo)/32.);
    Row prev[kPiecesPerSeat]{};
    double cdf[kPiecesPerSeat]{};
    Row within{};
    const int chosen=evidence ? observed_piece(*evidence,within) : -1;
    for (int k=0;k<=33;++k) {
      const double x=lo+k*step;
      if (x>high+7*t+step) break;
      Row next[kPiecesPerSeat];
      double product=1.;
      for (int i=0;i<size;++i) {
        auto& h=pieces[i];
        double p=h.idle;
        for (int r=Bomb;r<RankCount;++r) if (h.z[r]) {
          const double z=(h.top[r]-x)/t;
          const double v=z>4 ? 0. : z< -13 ? 1. : std::exp(-std::exp(z));
          next[i][r]=v;
          p+=h.alpha[r]*(prev[i][r]+v)*.5;
        }
        product*=cdf[i]=std::max(1e-12,p);
      }
      if (evidence) accumulate(*evidence,within,chosen,prev,next,cdf,product);
      for (int i=0;i<size;++i) {
        auto& h=pieces[i];
        const double w=product/cdf[i];
        for (int r=Bomb;r<RankCount;++r) if (h.z[r]) {
          h.win[r]+=w*(next[i][r]-prev[i][r]);
          prev[i][r]=next[i][r];
        }
      }
    }
    // Small exploration tail also makes extremely unlikely routes safe
    // under underflow when a flag can be captured immediately.
    for (int i=0;i<size;++i) for (double& v:pieces[i].win) v+=.00001;
  }
};

// A response can be well predicted while its precise rank is overconfident.
// Temper only the conditional rank odds, never the route probability.
inline void temper(Row& conditional,const Row& base,double fraction) {
  if (fraction==1.) return;
  for (int r=Bomb;r<RankCount;++r) if (conditional[r]) {
    const double odds=conditional[r]/base[r];
    const double power=fraction==.5 ? std::sqrt(odds) : std::pow(odds,fraction);
    conditional[r]=base[r]*power;
  }
  do1::normalize(conditional,"conditional support");
}

inline double benefit(Prices& price,const Reply& m,int side) {
  const auto& a=m.action;
  const auto scores=price.gain(side,a.move.from,a.move.to,a.route);
  return std::inner_product(scores.begin(),scores.end(),m.conditional.begin(),0.);
}
} // namespace hv
