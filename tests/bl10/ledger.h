#pragma once
#include "diagnostic.h"
#include <map>
#include <iomanip>

namespace bl10 {
// Each cell is a within-game sum. No coordinates, per-position labels,
// record keys or hands are written. The two scores share the denominator.
enum Head { Endpoint, OutcomeHead, HiddenHQ, KnownHQ, Chosen, Declined, AllRanks,
            CandidateOutcome, CandidateHQ, Weighted, Root, Difference, CandidateKnown };
struct Sums {
  int count=0;
  double b=0,l=0,weight=0;
  void add(double pb,double pl,double w=1) {
    expect_value(pb>0 && pl>0 && pb<=1+1e-7 && pl<=1+1e-7 && w>=0,"ledger probability");
    ++count; weight+=w;
    b-=w*std::log(std::min(1.,pb)); l-=w*std::log(std::min(1.,pl));
  }
};
using Key=std::array<int,5>;

inline int tag(const Row& initial,int rank,unsigned allowed,const Row& b,const Row& l,int prior_pct) {
  int bits=initial[rank]*100<prior_pct;
  const auto removed=mask(initial)&~allowed;
  if (removed) {
    bits|=2;
    if (mask(b)&removed) bits|=4;
    if (mask(l)&removed) bits|=8;
  }
  return bits;
}

struct Ledger {
  std::map<Key,Sums> cells;
  std::array<Row,kNodes> opening{};
  int phase=0,prior_pct,roots=0,queries=0,contacts_seen=0,sampled=0;
  int stride;
  uint64_t seed;
  Ledger(const State& s,const BeliefPackage& base,const Json& plan,int step,int game)
      :prior_pct(plan.at("prior_pct").integer()),stride(step),
       seed(mix_seed(plan.at("sample_seed").integer(),game)) {
    for (int viewer=0;viewer<2;++viewer) {
      const auto v=observe(s,viewer,dual);
      auto marks=OpeningMarks(v,true);
      for (int seat=1-viewer;seat<kSeats;seat+=2) {
        constrain_rank_inventory(v,marks,seat);
        const auto joint=seat_posterior(v,marks,seat,base.prior);
        for (size_t i=0;i<joint.unknown;++i) opening[joint.nodes[i]]=joint.posterior[i];
      }
    }
  }
  void piece(Head type,const State& s,const History& h,int n,const Row& b,const Row& l,
             double w=1,unsigned filter=all_evidence_ranks) {
    const auto& init=opening.at(h.personal.origin[n]);
    const int rank=s.rank_at[n],rel=(s.seat_at[n]-h.view.viewer+4)%4;
    const unsigned allowed=compatible_rank_mask(h.view,h.personal,n)&filter;
    expect_value((rel&1) && init[rank]>0 && (allowed&(1u<<rank)),"enemy identity alignment");
    const int bits=tag(init,rank,allowed,b,l,prior_pct);
    cells[{type,phase,rank,rel,bits}].add(b[rank],l[rank],w);
  }
  void forecast(const State& s,const History& h,const bd3::History& prefix,const BeliefPackage& base,
                const Settings& cfg,Move m,bool candidate,bool selected) {
    const auto& v=h.view;
    const bd3::BeliefPackage b{base.prior,cfg.rules,false,nullptr},l{base.prior,cfg.rules,false,&bd3::weights::learned};
    const auto p=b.predict(v,prefix,m),q=l.predict(v,prefix,m);
    const int a=s.rank_at[m.from],d=s.rank_at[m.to];
    const int label=bd1::category(a,d,resolve(a,d,cfg.rules));
    const int enemy=team_of(s.seat_at[m.from])==team_of(v.viewer) ? m.to : m.from;
    const int relative=(s.seat_at[enemy]-v.viewer+4)%4;
    const auto route=enemy==m.from ? public_route_ranks(v,m) : all_evidence_ranks;
    cells[{candidate?CandidateOutcome:OutcomeHead,phase,label,relative,0}].add(p.outcome[label],q.outcome[label]);
    piece(candidate ? (selected ? Chosen : Declined) : Endpoint,s,h,enemy,p.ranks[enemy],q.ranks[enemy],1,route);
    for (int seat=0;seat<4;++seat) if (team_of(seat)!=team_of(v.viewer) && !s.out[seat]) {
      const int left=bd1::hq(seat,0),rel=(seat-v.viewer+4)%4;
      const bool yes=s.seat_at[left]==seat && s.rank_at[left]==Flag;
      const bool known=(v.revealed_flags&(1u<<seat))!=0;
      const int kind=candidate ? (known?CandidateKnown:CandidateHQ) : (known?KnownHQ:HiddenHQ);
      const double pb=yes?p.left[seat]:1-p.left[seat],pl=yes?q.left[seat]:1-q.left[seat];
      expect_value(!known || (pb==1 && pl==1),"flag not resolved on reveal");
      cells[{kind,phase,Flag,rel,0}].add(pb,pl);
    }
    if (candidate) {
      ++queries;
      for (int n=0;n<kNodes;++n) if (s.seat_at[n]>=0 && team_of(s.seat_at[n])!=team_of(v.viewer))
        piece(AllRanks,s,h,n,p.ranks[n],q.ranks[n]);
    }
  }
  void decision(const State& s,const History& h,const bd3::History& prefix,const BeliefPackage& base,
                const Settings& cfg,const Position& root,int& stage) {
    // The two calls that select moves have no access to the referee.
    stage=0;
    const auto b=choose(h,base,cfg);
    stage=1;
    const auto l=screen::select(h,prefix,base,cfg,true).choice;
    expect_value(l.depth==2 && is_legal(s,b.move) && is_legal(s,l.move),"paired search");
    const bool hit=s.seat_at[b.move.to]>=0;
    const bd3::BeliefPackage pkg{base.prior,cfg.rules,false,&bd3::weights::learned};
    const auto other=hit ? screen::predict(root,h.view,prefix,pkg,b.move) : root;
    stage=2;
    // Commit a sampled root atomically. A failed branch cannot leave
    // the first few flips in the estimate while dropping its paired Q.
    std::vector<std::pair<int,double>> weights;
    sensitivity(root,b,cfg,[&](int n,double w){weights.emplace_back(n,w);});
    stage=3;
    const auto truth=hindsight(root,s);
    const auto value=[&](Move m){return fixed(truth,find_action(truth,m,cfg),cfg);};
    const bool change=!(b.move==l.move);
    const double delta=change ? value(l.move)-value(b.move) : 0;
    for (auto [n,w]:weights) piece(Weighted,s,h,n,root.at(n),other.at(n),w);
    auto& c=cells[{Difference,phase,int(change),int(hit),int(s.seat_at[l.move.to]>=0)}];
    ++c.count; c.b+=delta; c.l+=std::abs(delta); c.weight+=1;
    ++sampled;
  }
  void score(const State& s,const std::vector<History>& streams,const std::vector<bd3::History>& prefixes,
             const BeliefPackage& base,const Settings& cfg,Move m,bool study_root,
             const History* d1=nullptr,std::array<int,8>* archive_missing=nullptr) {
    phase=s.ply<=30 ? 0 : s.ply<=80 ? 1 : 2;
    if (s.seat_at[m.to]>=0) {
      ++contacts_seen;
      for (const auto& h:streams) forecast(s,h,prefixes[h.view.viewer],base,cfg,m,false,true);
    }
    if (!study_root) return;
    const auto& h=streams[s.to_move];
    const auto& prefix=prefixes[s.to_move];
    const auto root=base.predict(h);
    ++roots;
    for (int n=0;n<kNodes;++n) if (s.seat_at[n]>=0 && team_of(s.seat_at[n])!=team_of(s.to_move))
      piece(Root,s,h,n,root.at(n),root.at(n));
    for (const auto& a:actions(root,false,cfg)) if (s.seat_at[a.move.to]>=0)
      forecast(s,h,prefix,base,cfg,a.move,true,a.move==m);
    if (mix_seed(seed,s.ply)%stride!=0) return;
    int stage=0;
    try {
      if (!d1) decision(s,h,prefix,base,cfg,root,stage);
      else {
        expect_value(same_observation(d1->view,h.view),"archive observation drift");
        auto current=prefix;
        current.marks=d1->personal;
        decision(s,*d1,current,base,cfg,base.predict(*d1),stage);
      }
    }
    catch (const std::runtime_error& e) {
      const std::string reason=e.what();
      if (!archive_missing || (reason!="inconsistent simulated inventory" && reason!="bad flag head")) throw;
      ++archive_missing->at(stage+(reason=="bad flag head" ? 4 : 0));
    }
  }
  void print(std::ostream& out) const {
    out<<",\"roots\":"<<roots<<",\"queries\":"<<queries<<",\"contacts\":"<<contacts_seen
       <<",\"sampled\":"<<sampled<<",\"cells\":[";
    bool first=true;
    for (const auto& [k,c]:cells) {
      if (!first) out<<',';
      first=false;
      out<<'[';
      for (auto i:k) out<<i<<',';
      out<<c.count<<','<<c.b<<','<<c.l<<','<<c.weight<<']';
    }
    out<<"]}";
  }
};
}
