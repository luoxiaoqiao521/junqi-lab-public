#pragma once
#include "../bd1/predict.h"
#include "../../sim/dark_proof.h"
#include "../../sim/v5_search.h"
#include <numeric>

namespace do1 {
using namespace jq;
using Row=RankProbabilities;
constexpr auto dual=IdentityVisibility::AllyAndPublic;

struct Settings {
  Rules rules;
  v5::Config value;
  dark_proof::Limits proof;
  int nodes,depth,isolation_seed,alpha;
  double temperature,exposure;
  uint64_t obs_hash;
  explicit Settings(const Json& j) {
    auto number=[&](const char* name) {
      int x=j.at(name).integer();
      expect_value(x>0,"nonpositive search parameter");
      return x;
    };
    // JUNQI_RULE_FILE (optional) replaces the plan's rule_file, e.g. config/ruleset-selfplay-cw-v3.json (D08 trial);
    // the rule hash is printed in every record, so runs under different rules never mix silently.
    const auto rule_file=[](const Json& p) {
      std::string v;
#ifdef _MSC_VER
      char* e=nullptr; size_t n=0;
      if (_dupenv_s(&e,&n,"JUNQI_RULE_FILE")==0 && e) { v=e; free(e); }
#else
      if (const char* e=std::getenv("JUNQI_RULE_FILE")) v=e;
#endif
      return v.empty() ? p.at("rule_file").str() : v;
    };
    std::string error;
    expect_value(j.at("schema").str()=="DO1-B-1" &&
      parse_rules(read_text(rule_file(j).c_str()),rules,error) &&
      (rules.eliminate_exhausted_movers || rules.eliminate_stuck_immediately) && rules.flag_eliminates && rules.marshal_reveals_flag &&
      !rules.ccw && rules.no_progress_limit==71,"expected v2 profile");
    const auto obs=match_observation_config(read_text(j.at("observation_file").str().c_str()),rules,dual);
    expect_value(validate_observation(obs,rules)==dual,"invalid double-open observation");
    obs_hash=fnv1a(obs.data(),obs.size());
    proof=dark_proof::load_limits(j.at("proof_file").str().c_str());
    value=v5::load(j.at("value_file").str().c_str());
    nodes=number("nodes"); depth=number("depth"); alpha=number("smoothing");
    isolation_seed=number("isolation_seed");
    exposure=number("exposure_centi")/100.;
    temperature=number("temperature_centi")/100.;
    expect_value(!proof.time.count() && depth==2 && number("recapture_plies")==1,"unsupported horizon");
  }
};

inline Observation public_view(Observation v) {
  v.viewer=kNone;
  for (int n=0;n<kNodes;++n) if (v.rank_at(n)!=Flag || !(v.revealed_flags&(1u<<v.seat_at(n))))
    v.ranks[n]=Unknown;
  return v;
}

struct History {
  Observation view;
  OpeningMarks personal,shared;
  explicit History(const Observation& start) : view(start),personal(start,true),shared(public_view(start),true) {}
  void advance(const Observation& next,Move m,Outcome result,const Rules& rules) {
    // A still occupied seat cannot have lost its flag under the v2 profile.
    const int victim=view.seat_at(m.to);
    std::optional<bool> flag;
    if (victim>=0 && std::find(next.seats,next.seats+kNodes,victim)!=next.seats+kNodes) flag=false;
    advance_contact_ranks(personal,view,next,m,result,rules,flag);
    advance_contact_ranks(shared,public_view(view),public_view(next),m,result,rules,flag);
    view=next;
  }
};

inline Row certain(int rank) { Row p{}; p[rank]=1; return p; }
inline double normalize(Row& p,const char* failure) {
  const double z=std::accumulate(p.begin(),p.end(),0.);
  expect_value(z>0,failure);
  for (auto& x:p) x/=z;
  return z;
}
inline unsigned mask(const Row& p) {
  unsigned bits=0;
  for (int r=Flag;r<RankCount;++r) if (p[r]>0) bits|=1u<<r;
  return bits;
}

// IDs are local, assigned by occupied node. Board ranks encode only the
// upper mobility bound for core step (as in dark_proof); the contact itself
// always gets explicit ranks. Never evaluate or choose on the proxy ranks.
struct Position {
  State board;
  std::array<Row,kPieces> p{},pub{};
  const Row& at(int n) const { return p[board.id_at[n]]; }
  const Row& shared(int n) const { return pub[board.id_at[n]]; }
  void refresh(int n) {
    const unsigned bits=mask(at(n)), movers=bits&dark_proof::movable;
    dark_proof::assign(board,n,dark_proof::first_bit(movers ? movers : bits));
  }
  // Matching computes transitive support, including pins created by a
  // route, not just the identities proved directly by a collision.
  void constrain(int seat,bool shared_view) {
    auto& rows=shared_view ? pub : p;
    RankAssignment stock;
    int live=0;
    std::array<int,kPiecesPerSeat> nodes{};
    for (int n=0;n<kNodes;++n) if (board.seat_at[n]==seat) {
      nodes[live]=n;
      stock.allowed[live++]=mask(rows[board.id_at[n]]);
    }
    // The root already incorporates the loss ledger. Between roots,
    // off-board pieces can occupy any remaining slots except the flag.
    std::fill(stock.allowed.begin()+live,stock.allowed.end(),all_evidence_ranks&~(1u<<Flag));
    expect_value(stock.match(kPiecesPerSeat),"inconsistent simulated inventory");
    const auto supported=stock.supported_ranks();
    for (int i=0;i<live;++i) if (supported[i]!=stock.allowed[i]) {
      auto& row=rows[board.id_at[nodes[i]]];
      for (int r=Flag;r<RankCount;++r) if (!(supported[i]&(1u<<r))) row[r]=0;
      normalize(row,"no supported survivor");
      if (!shared_view) refresh(nodes[i]);
    }
  }
  void constrain_reveal(int seat,int node=kNone) {
    for (int n=0;n<kNodes;++n) if (board.seat_at[n]==seat) {
      const int id=board.id_at[n];
      for (Row* row:{&p[id],&pub[id]}) {
        if (n==node) { expect_value((*row)[Flag]>0,"unsupported reveal"); *row=certain(Flag); }
        (*row)[Marshal]=0;
        normalize(*row,"second marshal on reveal");
      }
      refresh(n);
    }
    constrain(seat,false);
    constrain(seat,true);
  }
};

struct BeliefPackage {
  OpeningPrior prior;
  Position predict(const History& h) const {
    const auto& v=h.view;
    expect_value(v.match==MatchKind::FourSeats && v.viewer==v.turn,"not a player turn");
    const auto shared=public_view(v);
    auto own_marks=h.personal,public_marks=h.shared;
    Observation upper=v;
    std::array<Row,kNodes> p{},pub{};
    for (int s=0;s<kSeats;++s) {
      if (std::find(v.seats,v.seats+kNodes,s)==v.seats+kNodes) continue;
      const bool ours=team_of(s)==team_of(v.viewer);
      constrain_rank_inventory(shared,public_marks,s);
      const auto common=seat_posterior(shared,public_marks,s,prior);
      SeatPosterior enemy;
      if (!ours) {
        constrain_rank_inventory(v,own_marks,s);
        enemy=seat_posterior(v,own_marks,s,prior);
      }
      for (int n=0;n<kNodes;++n) if (v.seat_at(n)==s) {
        expect_value(ours ? v.rank_at(n)!=Unknown :
          v.rank_at(n)==Unknown || (v.rank_at(n)==Flag && (v.revealed_flags&(1u<<s))),"visibility violation");
        p[n]=bd1::distribution(v,own_marks,&enemy,n);
        pub[n]=bd1::distribution(shared,public_marks,&common,n);
        const unsigned bits=mask(p[n]), movers=bits&dark_proof::movable;
        upper.ranks[n]=static_cast<int8_t>(dark_proof::first_bit(movers ? movers : bits));
      }
    }
    const auto board=visible_terminal_board(upper);
    expect_value(board.has_value(),"invalid occupancy");
    Position root{*board};
    for (int n=0;n<kNodes;++n) if (v.seat_at(n)>=0) {
      const int id=root.board.id_at[n];
      root.p[id]=p[n]; root.pub[id]=pub[n];
    }
    return root;
  }
};

inline uint64_t signature(const Position& pos) {
  auto h=state_hash(pos.board);
  for (int id=0;id<kPieces;++id) if (pos.board.alive[id]) {
    h=fnv1a(pos.p[id].data(),sizeof(Row),h);
    h=fnv1a(pos.pub[id].data(),sizeof(Row),h);
  }
  return h;
}
}
