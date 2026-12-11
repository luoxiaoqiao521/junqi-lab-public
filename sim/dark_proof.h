#pragma once
#include "../belief/inventory.h"
#include "log.h"
#include "public_reply_history.h"
#include "visible_terminal.h"
#include <chrono>
#include <map>
#include <tuple>
#include <utility>

namespace jq::dark_proof {

using Clock=std::chrono::steady_clock;
using Mask=uint16_t;
constexpr Mask flag=1u<<Flag, engineer=1u<<Engineer, immobile=flag|(1u<<Mine);
constexpr Mask movable=all_evidence_ranks&~immobile;

inline int first_bit(unsigned mask) {
  int bit=0;
  while (!(mask&(1u<<bit))) ++bit;  // All callers pass a nonzero domain.
  return bit;
}

struct Limits {
  int depth;
  unsigned nodes;
  std::chrono::milliseconds time;
};

inline Limits load_limits(const char* file) {
  expect_value(file && *file,"v3-native-proof requires a proof config");
  const auto config=parse_json(read_text(file));
  const int depth=config.at("depth").integer(), nodes=config.at("nodes").integer();
  const int time=config.at("timeout_ms").integer();
  expect_value(config.at("schema").str()=="dp-dark-proof-v1" && depth>0 && depth<=5 &&
               nodes>0 && nodes<=250000 && time>=0 && time<=50,"invalid dark proof limits");
  return {depth,static_cast<unsigned>(nodes),std::chrono::milliseconds(time)};
}

struct Position {
  std::array<int8_t,kNodes> owners{};
  std::array<Mask,kNodes> ranks{};
  int actor=0, ply=0, quiet=0;
  uint8_t revealed=0;
  auto key() const { return std::tie(owners,ranks,actor,ply,quiet,revealed); }
  bool operator<(const Position& other) const { return key()<other.key(); }
};

inline Position position(const Observation& view,const OpeningMarks& evidence) {
  Position root;
  std::copy_n(view.seats,kNodes,root.owners.begin());
  for (int node=0;node<kNodes;++node)
    root.ranks[node]=static_cast<Mask>(compatible_rank_mask(view,evidence,node));
  root.actor=view.turn;
  root.ply=view.ply;
  root.quiet=view.quiet_clock;
  root.revealed=view.revealed_flags;
  return root;
}

inline bool eligible(const Observation& view,const OpeningMarks& public_evidence) {
  std::array<int,kSeats> flags{}, movers{}, occupied{};
  for (int node=0;node<kNodes;++node) {
    const int seat=view.seat_at(node);
    if (seat<0 || view.team(seat)==view.team(view.viewer)) continue;
    const auto domain=compatible_rank_mask(view,public_evidence,node);
    ++occupied[seat];
    flags[seat]+=(domain&flag)!=0;
    movers[seat]+=(domain&movable)!=0 && can_leave_node(Engineer,node);
  }
  for (int seat=0;seat<kSeats;++seat)
    if (occupied[seat] && (flags[seat]==1 || movers[seat]<=2)) return true;
  return false;
}

inline bool supported(const Observation& view,const Rules& rules) {
  return view.match==MatchKind::FourSeats && view.turn==view.viewer && rules.flag_eliminates &&
         rules.eliminate_exhausted_movers;
}

// All rail edges are also road edges. With a fixed occupied board, the existence
// of any legal move depends on which pieces can move, never on their rail reach.
// The two representatives bound retirement and pass decisions for a fixed contact.
inline Observation representative(const Position& pos,bool upper) {
  Observation view{};
  view.viewer=view.turn=pos.actor;
  view.ply=pos.ply;
  view.quiet_clock=pos.quiet;
  view.revealed_flags=pos.revealed;
  std::copy(pos.owners.begin(),pos.owners.end(),view.seats);
  for (int node=0;node<kNodes;++node) {
    const auto domain=pos.ranks[node];
    const unsigned preferred=domain&(upper ? movable : immobile);
    view.ranks[node]=domain ? static_cast<int8_t>(first_bit(preferred ? preferred : domain)) : int8_t(Unknown);
  }
  return view;
}

struct Action { Move move; Mask attackers; };

inline std::vector<Action> actions(const Position& pos,Observation view,bool focal,int depth) {
  std::vector<Action> result;
  std::vector<Move> moves;
  std::array<Mask,kNodes> targets{};
  for (int from=0;from<kNodes;++from) {
    if (pos.owners[from]!=pos.actor) continue;
    const auto collect=[&](Mask ranks) {
      if (!ranks) return;
      view.ranks[from]=static_cast<int8_t>(first_bit(ranks));
      moves.clear();
      gen_piece_moves(view,pos.actor,from,moves);
      for (auto move:moves) targets[move.to]|=ranks;
    };
    const Mask domain=pos.ranks[from];
    collect(domain&engineer);
    collect(domain&movable&~engineer);
    for (int to=0;to<kNodes;++to) {
      const Mask attackers=std::exchange(targets[to],Mask{0});
      if (attackers && (!focal || attackers==domain) && (!focal || depth>1 || pos.owners[to]>=0))
        result.push_back({{static_cast<uint8_t>(from),static_cast<uint8_t>(to)},attackers});
    }
  }
  const auto priority=[&](Action action) {
    const auto target=pos.ranks[action.move.to];
    return focal ? (target==flag ? 0 : target&flag ? 1 : target ? 2 : 3) : (target ? 1 : 0);
  };
  std::stable_sort(result.begin(),result.end(),[&](Action a,Action b){return priority(a)<priority(b);});
  return result;
}

struct Branch {
  Position pos;
  Result result;
  Outcome outcome;
  uint8_t skipped;
  uint8_t retired;
  std::array<int8_t,kSeats> new_flags;
};

inline void assign(State& board,int node,int rank) {
  board.rank_at[node]=board.rank_of[board.id_at[node]]=static_cast<int8_t>(rank);
}

inline auto observable(const State& state,const StepInfo& event) {
  return std::tuple(state.result,state.to_move,state.no_progress,event.outcome,event.revealed_mask,
                    event.eliminated_mask,event.skipped_mask);
}

inline auto branch_key(const Branch& b) {
  return std::tie(b.result,b.outcome,b.skipped,b.retired,b.new_flags,b.pos.actor,b.pos.quiet,b.pos.revealed,b.pos.owners);
}

inline void merge(std::vector<Branch>& into,const Branch& child) {
  for (auto& branch:into) {
    if (branch_key(branch)!=branch_key(child)) continue;
    for (int node=0;node<kNodes;++node) branch.pos.ranks[node]|=child.pos.ranks[node];
    return;
  }
  into.push_back(child);
}

inline void reveal(Branch child,unsigned revealed,std::vector<Branch>& into) {
  if (!revealed || child.result!=Result::Ongoing) {
    merge(into,child);
    return;
  }
  const int seat=first_bit(revealed);
  bool live=false;
  for (int node=0;node<kNodes;++node) {
    if (child.pos.owners[node]!=seat) continue;
    live=true;
    if (!(child.pos.ranks[node]&flag)) continue;
    auto narrowed=child;
    narrowed.new_flags[seat]=static_cast<int8_t>(node);
    bool possible=true;
    for (int other=0;other<kNodes;++other) {
      if (narrowed.pos.owners[other]!=seat) continue;
      narrowed.pos.ranks[other]&=static_cast<Mask>(other==node ? flag : ~(flag|(1u<<Marshal)));
      possible&=narrowed.pos.ranks[other]!=0;
    }
    if (possible) reveal(narrowed,revealed&~(1u<<seat),into);
  }
  if (!live) reveal(child,revealed&~(1u<<seat),into);
}

inline Branch project(const Position& pos,const State& board,const StepInfo& event,int attacker,int defender) {
  Branch child{pos,board.result,event.outcome,event.skipped_mask,event.eliminated_mask,{}};
  child.new_flags.fill(kNone);
  child.pos.actor=board.to_move;
  child.pos.ply=board.ply;
  child.pos.quiet=board.no_progress;
  child.pos.revealed|=event.revealed_mask;
  for (int node=0;node<kNodes;++node) {
    child.pos.owners[node]=board.seat_at[node];
    if (board.seat_at[node]==kNone) child.pos.ranks[node]=0;
  }
  const int to=event.move.to;
  if (board.seat_at[to]!=kNone) {
    const int rank=event.outcome==Outcome::DefenderWins ? defender : attacker;
    child.pos.ranks[to]=static_cast<Mask>(1u<<rank);
  }
  return child;
}

struct Exhausted {};
struct Work {
  Limits limits;
  Clock::time_point deadline;
  unsigned nodes=0;
  bool ambiguity=false;
  void visit() {
    if (nodes>=limits.nodes || (limits.time.count() && Clock::now()>=deadline)) throw Exhausted{};
    ++nodes;
  }
};

inline bool branch_contact(const Position& pos,const Rules& rules,Move move,int attacker,int defender,
                           const State& low,const State& high,std::vector<Branch>& children,Work& work) {
  work.visit();
  auto left=low, right=high;
  for (State* board:{&left,&right}) {
    assign(*board,move.from,attacker);
    if (defender!=Unknown) assign(*board,move.to,defender);
  }
  const auto a=step(left,move,rules), b=step(right,move,rules);
  if (observable(left,a)!=observable(right,b)) {
    work.ambiguity=true;
    return false;
  }
  reveal(project(pos,left,a,attacker,defender),a.revealed_mask,children);
  return true;
}

inline std::vector<Branch> branches(const Position& pos,const Rules& rules,Action action,
                                    const State& low,const State& high,Work& work) {
  std::vector<Branch> children;
  const auto defenders=pos.ranks[action.move.to];
  for (unsigned sources=action.attackers;sources;sources&=sources-1) {
    const int attacker=first_bit(sources);
    if (!defenders && !branch_contact(pos,rules,action.move,attacker,Unknown,low,high,children,work)) return {};
    for (unsigned targets=defenders;targets;targets&=targets-1)
      if (!branch_contact(pos,rules,action.move,attacker,first_bit(targets),low,high,children,work)) return {};
  }
  return children;
}

using Key=std::pair<Position,int>;
struct Certificate {
  std::map<Key,Move> our_moves;
};

class Search {
 public:
  Search(const Rules& rules,int viewer,Work& work,Certificate& plan)
      : rules_(rules), viewer_(viewer), win_(team_of(viewer) ? Result::Team1Wins : Result::Team0Wins),
        work_(work), plan_(plan) {}

  bool solve(const Position& pos,int depth,bool verify) {
    if (!depth) return false;
    work_.visit();
    const bool focal=pos.actor==viewer_;
    const Key key{pos,depth};
    const auto chosen=plan_.our_moves.find(key);
    if (focal && verify && chosen==plan_.our_moves.end()) return false;
    if (!verify && focal && chosen!=plan_.our_moves.end()) return true;
    const auto view=representative(pos,false);
    const auto low=visible_terminal_board(view), high=visible_terminal_board(representative(pos,true));
    if (!low || !high) return false;
    const auto moves=actions(pos,view,focal,depth);
    for (const auto action:moves) {
      if (focal && verify && !(action.move==chosen->second)) continue;
      const auto children=branches(pos,rules_,action,*low,*high,work_);
      const bool won=!children.empty() && std::all_of(children.begin(),children.end(),[&](const Branch& child) {
        return child.result==win_ || (child.result==Result::Ongoing && solve(child.pos,depth-1,verify));
      });
      if (!focal && !won) return false;
      if (focal && won) {
        if (!verify) plan_.our_moves.emplace(key,action.move);
        return true;
      }
    }
    return !focal && !moves.empty();
  }

 private:
  const Rules& rules_;
  int viewer_;
  Result win_;
  Work& work_;
  Certificate& plan_;
};

struct Proof {
  std::optional<Move> move;
  Certificate certificate;
  unsigned nodes=0;
  int depth=0;
  bool attempted=false, budget=false, ambiguous=false;
};

inline Proof prove(const Observation& view,const OpeningMarks& evidence,const Rules& rules,Limits limits) {
  Proof answer;
  answer.attempted=true;
  const auto root=position(view,evidence);
  if (!supported(view,rules) || limits.depth<1 || limits.nodes<1) return answer;
  for (int node=0;node<kNodes;++node)
    if (root.owners[node]>=0 && !root.ranks[node]) return answer;
  Work work{limits,Clock::now()+limits.time};
  Search search(rules,view.viewer,work,answer.certificate);
  try {
    for (int depth=1;depth<=limits.depth;++depth) {
      if (!search.solve(root,depth,false)) continue;
      if (!search.solve(root,depth,true)) break;
      answer.move=answer.certificate.our_moves.at({root,depth});
      answer.depth=depth;
      break;
    }
  } catch (const Exhausted&) {
    answer.budget=true;
  }
  answer.nodes=work.nodes;
  answer.ambiguous=work.ambiguity;
  return answer;
}

inline Proof pick(const Observation& view,const PublicReplyHistory& history,const Rules& rules,Limits limits) {
  if (!supported(view,rules)) return {};
  const auto evidence=history.public_support(view);
  return eligible(view,evidence) ? prove(view,evidence,rules,limits) : Proof{};
}

}  // namespace jq::dark_proof
