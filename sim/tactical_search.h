#pragma once
#include "../core/rng.h"
#include "review_endgame.h"
#include <bitset>

namespace jq::tactical {

struct Limits {
  int depth=8;                  // Number of referee moves, excluding skipped seats.
  uint64_t nodes=250000;        // Includes table hits, draw tie breaks and proof checks.
};

struct Analysis {
  int value=0;                  // +1 team 0, -1 team 1, 0 unresolved or drawn.
  int depth=0;                  // Last completed and, for nonzero values, verified depth.
  std::optional<Move> move;
  std::optional<int> terminal_distance;  // Forced W/L distance, or a zero-valued path to an actual draw.
  uint64_t nodes=0, table_hits=0, proof_nodes=0, replies_checked=0;
  size_t table_peak_bytes=0;
  bool budget_exhausted=false;
};

namespace detail {

using Score=int64_t;
constexpr Score win=1ll<<32, infinity=2*win;

struct Key {
  std::array<uint8_t,kNodes> pieces{};
  int ply=0, quiet=0;
  unsigned turn_and_out=0;
  uint64_t zobrist=0;

  bool operator==(const Key& other) const {
    // Check the canonical position as well, so a hash collision cannot supply a proof.
    return turn_and_out==other.turn_and_out && quiet==other.quiet &&
           ply==other.ply && pieces==other.pieces;
  }
};

inline Key position_key(const State& state) {
  static const auto slots=[] {
    std::array<std::array<uint64_t,kSeats*RankCount>,kNodes> pieces{};
    Rng rng(0x5330);
    for (auto& node : pieces) for (auto& piece : node) piece=rng.next();
    return pieces;
  }();
  Key key;
  key.ply=state.ply;
  key.quiet=state.no_progress;
  key.turn_and_out=static_cast<unsigned>(state.to_move) | (static_cast<unsigned>(state.match)<<2);
  for (int seat=0;seat<kSeats;++seat)
    key.turn_and_out|=static_cast<unsigned>(state.out[seat])<<(3+seat);
  key.zobrist=mix_seed(key.turn_and_out,key.ply)^mix_seed(0x5330,key.quiet);
  for (int n=0;n<kNodes;++n) {
    if (state.seat_at[n]==kNone) continue;
    const int piece=state.seat_at[n]*RankCount+state.rank_at[n];
    key.pieces[n]=static_cast<uint8_t>(piece+1);
    key.zobrist^=slots[n][piece];
  }
  return key;
}

struct Hash {
  size_t operator()(const Key& key) const noexcept {return static_cast<size_t>(key.zobrist);}
};

inline Score terminal_score(const State& state) {
  if (state.result==Result::Team0Wins) return win-state.ply;
  if (state.result==Result::Team1Wins) return -win+state.ply;
  return 0;
}

inline int side(const State& state) {return team_of(state.to_move,state.match);}

inline std::vector<Move> ordered_moves(const State& state) {
  std::vector<Move> moves;
  legal_moves(state,moves);
  if (moves.empty()) throw std::invalid_argument("ongoing tactical position has no referee move");

  const auto& board=Board::get();
  const StateView view{state};
  std::bitset<kNodes> approaches;
  for (int n=0;n<kNodes;++n) {
    if (state.rank_at[n]!=Flag || view.team(state.seat_at[n])==side(state)) continue;
    for (auto adjacent : board.road(n)) approaches.set(adjacent);
  }
  const auto priority=[&](Move move) {
    if (state.rank_at[move.to]==Flag) return 3;
    if (state.seat_at[move.to]!=kNone) return 2;
    if (approaches[move.to] && can_leave_node(state.rank_at[move.from],move.to)) return 1;
    return 0;
  };
  std::stable_sort(moves.begin(),moves.end(),[&](Move a,Move b){return priority(a)>priority(b);});
  return moves;
}

class Search {
  enum class Bound {Exact, Lower, Upper};
  struct Entry {Score score; int depth; Move move; Bound bound;};
  struct BudgetExhausted {};
  struct DrawPath {int distance; Move move;};

  const Rules& rules_;
  const Limits limits_;
  Analysis result_;
  review_endgame::TableMemory memory_;
  std::pmr::unordered_map<Key,Entry,Hash> table_{&memory_};

  void visit() {
    if (result_.nodes==limits_.nodes) throw BudgetExhausted{};
    ++result_.nodes;
  }

  Score minimax(const State& state,int depth,Score alpha,Score beta,Move* choice=nullptr) {
    visit();
    if (state.result!=Result::Ongoing || depth==0) return terminal_score(state);
    const auto key=position_key(state);
    const auto found=table_.find(key);
    if (found!=table_.end() && found->second.depth==depth) {
      ++result_.table_hits;
      const auto& entry=found->second;
      if (entry.bound==Bound::Exact || (entry.bound==Bound::Lower && entry.score>=beta) ||
          (entry.bound==Bound::Upper && entry.score<=alpha)) {
        if (choice) *choice=entry.move;
        return entry.score;
      }
    }
    const auto low=alpha, high=beta;
    const bool maximize=side(state)==0;
    Score best=maximize ? -infinity : infinity;
    Move chosen;
    for (auto move : ordered_moves(state)) {
      auto child=state;
      step(child,move,rules_);
      const auto score=minimax(child,depth-1,alpha,beta);
      if (maximize ? score>best : score<best) {
        best=score;
        chosen=move;
      }
      if (maximize) alpha=std::max(alpha,best);
      else beta=std::min(beta,best);
      if (alpha>=beta) break;
    }
    const auto bound=best<=low ? Bound::Upper : best>=high ? Bound::Lower : Bound::Exact;
    table_.insert_or_assign(key,Entry{best,depth,chosen,bound});
    if (choice) *choice=chosen;
    return best;
  }

  // The claiming team needs one continuation. Every legal reply of the other
  // team must survive this separate check, which reads no alpha-beta bounds.
  bool proves(const State& state,int depth,int winner,const Move* forced=nullptr) {
    visit();
    ++result_.proof_nodes;
    if (state.result!=Result::Ongoing)
      return state.result==(winner==0 ? Result::Team0Wins : Result::Team1Wins);
    if (depth==0) return false;
    const bool defending=side(state)!=winner;
    for (auto move : ordered_moves(state)) {
      if (forced && !(move==*forced)) continue;
      auto child=state;
      step(child,move,rules_);
      if (defending) ++result_.replies_checked;
      if (proves(child,depth-1,winner)!=defending) return !defending;
    }
    return defending;
  }

  // Match the oracle's zero-score tie break when a real draw is reachable:
  // shortest path to a draw through zero-valued successors of the same horizon.
  std::optional<DrawPath> shortest_draw(const State& state,int depth,int within) {
    if (rules_.no_progress_limit<=0 || state.no_progress<rules_.no_progress_limit-within) return {};
    visit();
    if (state.result==Result::Draw) return DrawPath{0,{}};
    if (state.result!=Result::Ongoing || within==0) return {};
    std::optional<DrawPath> best;
    for (auto move : ordered_moves(state)) {
      auto child=state;
      step(child,move,rules_);
      if (minimax(child,depth-1,-infinity,infinity)!=0) continue;
      if (const auto path=shortest_draw(child,depth-1,within-1)) {
        best=DrawPath{1+path->distance,move};
        if (best->distance==1) break;
        within=best->distance-1;
      }
    }
    return best;
  }

public:
  Search(const Rules& rules,Limits limits) : rules_(rules),limits_(limits) {}

  Analysis run(const State& root) {
    try {
      if (root.result!=Result::Ongoing) {
        const auto score=minimax(root,0,-infinity,infinity);
        result_.value=(score>0)-(score<0);
        if (root.result!=Result::Truncated) result_.terminal_distance=0;
      } else {
        for (int depth=1;depth<=limits_.depth;++depth) {
          Move choice;
          const auto score=minimax(root,depth,-infinity,infinity,&choice);
          if (score!=0) {
            const int winner=score>0 ? 0 : 1;
            const auto distance=static_cast<int>(win-(score>0 ? score : -score)-root.ply);
            if (!proves(root,distance,winner,side(root)==winner ? &choice : nullptr))
              throw std::logic_error("tactical claim failed independent reply check");
            result_.value=score>0 ? 1 : -1;
            result_.terminal_distance=distance;
          }
          result_.move=choice;
          result_.depth=depth;
          if (score!=0) break;
        }
        if (result_.depth>0 && result_.value==0) {
          if (const auto draw=shortest_draw(root,result_.depth,result_.depth)) {
            result_.move=draw->move;
            result_.terminal_distance=draw->distance;
          }
        }
      }
    } catch (const BudgetExhausted&) {
      result_.budget_exhausted=true;
    }
    result_.table_peak_bytes=memory_.peak();
    return result_;
  }
};

}  // namespace detail

// Referee-side diagnostic. Input must be a valid full-information position or
// a fully specified hypothetical world. Rules and cache are local to one call.
inline Analysis analyze(const State& root,const Rules& rules,Limits limits={}) {
  if (limits.depth<0 || root.ply<0 || root.ply>=std::numeric_limits<int>::max()-limits.depth)
    throw std::invalid_argument("invalid tactical search horizon");
  return detail::Search(rules,limits).run(root);
}

}  // namespace jq::tactical
