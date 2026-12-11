#pragma once
#include "../core/rng.h"
#include "review_endgame.h"
#include <bitset>

namespace jq::tactical {

struct Limits {
  int depth=8;                  // Number of referee moves, excluding skipped seats.
  uint64_t nodes=250000;        // Includes table hits, draw tie breaks and proof checks.
};

struct Speedups {
  bool reuse_table=false, binary_first=false, better_order=false, forcing_first=false;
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

inline Key position_key(const State& state,int ply,int quiet) {
  static const auto slots=[] {
    std::array<std::array<uint64_t,kSeats*RankCount>,kNodes> pieces{};
    Rng rng(0x5330);
    for (auto& node : pieces) for (auto& piece : node) piece=rng.next();
    return pieces;
  }();
  Key key;
  key.ply=ply;
  key.quiet=quiet;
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

inline Key position_key(const State& state) {
  return position_key(state,state.ply,state.no_progress);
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

inline int flag_metric(const Node& node,const Node& flag) {
  return std::abs(node.gr-flag.gr)+std::abs(node.gc-flag.gc);
}

class FlagRoutes {
  std::vector<Node> flags_;

public:
  FlagRoutes()=default;
  explicit FlagRoutes(const State& state) {
    for (int n=0;n<kNodes;++n)
      if (state.rank_at[n]==Flag && team_of(state.seat_at[n],state.match)!=side(state))
        flags_.push_back(Board::get().node(n));
  }

  int gain(Move move) const {
    const auto& board=Board::get();
    int best=0;
    for (const auto& flag:flags_)
      best=std::max(best,flag_metric(board.node(move.from),flag)-flag_metric(board.node(move.to),flag));
    return best;
  }

  bool forcing(const State& state,Move move) const {
    const auto& board=Board::get();
    return state.seat_at[move.to]!=kNone || gain(move)>0 ||
           (!board.rail_adj(move.from).empty() && board.rail_adj(move.to).empty());
  }
};

// Verify the claimed principal root move and quantify over all opponent replies.
// This traversal has its own move lists and reads no search bounds or ordering state.
template<class Visit>
bool replay(const State& state,const Rules& rules,int depth,int winner,
            const Move* forced,Visit& visit,bool reply=false) {
  visit(reply);
  if (state.result!=Result::Ongoing)
    return state.result==(winner==0 ? Result::Team0Wins : Result::Team1Wins);
  if (depth==0) return false;
  std::vector<Move> moves;
  legal_moves(state,moves);
  if (moves.empty() || (forced && std::find(moves.begin(),moves.end(),*forced)==moves.end()))
    return false;
  const bool defending=side(state)!=winner;
  // A direct flag capture often terminates the proof. Keep referee order otherwise.
  if (!defending && !forced)
    std::stable_partition(moves.begin(),moves.end(),[&](Move m){return state.rank_at[m.to]==Flag;});
  for (const auto move:moves) {
    if (forced && !(move==*forced)) continue;
    auto child=state;
    step(child,move,rules);
    if (replay(child,rules,depth-1,winner,nullptr,visit,defending)!=defending) return !defending;
  }
  return defending;
}

class Search {
  enum class Bound {Exact, Lower, Upper};
  struct Entry {Score score; int depth; Move move; Bound bound;};
  struct BudgetExhausted {};
  struct DrawPath {int distance; Move move;};

  const Rules& rules_;
  const Limits limits_;
  const Speedups speed_;
  Analysis result_;
  review_endgame::TableMemory memory_;
  std::pmr::unordered_map<Key,Entry,Hash> table_{&memory_};
  std::vector<std::optional<Move>> killers_;

  void visit() {
    if (result_.nodes==limits_.nodes) throw BudgetExhausted{};
    ++result_.nodes;
  }

  Key key_for(const State& state,int depth) const {
    if (!speed_.reuse_table) return position_key(state);
    const int ply=state.ply>=rules_.truncation_cap-depth ? state.ply : 0;
    const int quiet=rules_.no_progress_limit>0 &&
                    state.no_progress>=rules_.no_progress_limit-depth ? state.no_progress : 0;
    return position_key(state,ply,quiet);
  }

  Score shift(Score score,int ply) const {
    if (!speed_.reuse_table) return score;
    return score>0 ? score+ply : score<0 ? score-ply : 0;
  }

  bool covers(const Entry& entry,int depth) const {
    if (depth==entry.depth) return true;
    if (!speed_.reuse_table) return false;
    // An exact zero excludes both winners at every shorter horizon. A decisive
    // score carries only once its distance fits, and only as a sound bound.
    if (entry.score==0) return entry.bound==Bound::Exact && depth<entry.depth;
    const auto magnitude=entry.score>0 ? entry.score : -entry.score;
    return win-magnitude<=depth && (entry.bound==Bound::Exact ||
           (entry.score>0 && entry.bound==Bound::Lower) ||
           (entry.score<0 && entry.bound==Bound::Upper));
  }

  std::vector<Move> moves_for(const State& state,int depth,const Move* hint) const {
    if (!speed_.better_order) return ordered_moves(state);
    std::vector<Move> moves;
    legal_moves(state,moves);
    if (moves.empty()) throw std::invalid_argument("ongoing tactical position has no referee move");
    const FlagRoutes routes(state);
    const auto priority=[&](Move m) {
      if (hint && m==*hint) return 400;
      if (state.rank_at[m.to]==Flag) return 300;
      if (state.seat_at[m.to]!=kNone) {
        const auto outcome=resolve(state.rank_at[m.from],state.rank_at[m.to],rules_);
        return outcome==Outcome::AttackerWins ? 200+state.rank_at[m.to]
             : outcome==Outcome::BothRemoved ? 100+state.rank_at[m.to]-state.rank_at[m.from] : -100;
      }
      if (killers_[depth] && m==*killers_[depth]) return 50;
      return routes.gain(m);
    };
    std::vector<std::pair<int,Move>> ranked;
    ranked.reserve(moves.size());
    for (auto m:moves) ranked.emplace_back(priority(m),m);
    std::stable_sort(ranked.begin(),ranked.end(),[](const auto& a,const auto& b){return a.first>b.first;});
    for (size_t i=0;i<moves.size();++i) moves[i]=ranked[i].second;
    return moves;
  }

  Score minimax(const State& state,int depth,Score alpha,Score beta,Move* choice=nullptr) {
    visit();
    if (state.result!=Result::Ongoing || depth==0) return terminal_score(state);
    const auto key=key_for(state,depth);
    const auto found=table_.find(key);
    const std::optional<Move> hint=speed_.better_order && found!=table_.end()
        ? std::optional<Move>{found->second.move} : std::nullopt;
    if (found!=table_.end() && covers(found->second,depth)) {
      ++result_.table_hits;
      const auto& entry=found->second;
      const auto score=shift(entry.score,-state.ply);
      if (entry.bound==Bound::Exact || (entry.bound==Bound::Lower && score>=beta) ||
          (entry.bound==Bound::Upper && score<=alpha)) {
        if (choice) *choice=entry.move;
        return score;
      }
    }
    const auto low=alpha, high=beta;
    const bool maximize=side(state)==0;
    Score best=maximize ? -infinity : infinity;
    Move chosen;
    for (auto move : moves_for(state,depth,hint ? &*hint : nullptr)) {
      auto child=state;
      step(child,move,rules_);
      const auto score=minimax(child,depth-1,alpha,beta);
      if (maximize ? score>best : score<best) {
        best=score;
        chosen=move;
      }
      if (maximize) alpha=std::max(alpha,best);
      else beta=std::min(beta,best);
      if (alpha>=beta) {
        if (speed_.better_order && state.seat_at[move.to]==kNone) killers_[depth]=move;
        break;
      }
    }
    const auto bound=best<=low ? Bound::Upper : best>=high ? Bound::Lower : Bound::Exact;
    table_.insert_or_assign(key,Entry{shift(best,state.ply),depth,chosen,bound});
    if (choice) *choice=chosen;
    return best;
  }

  bool can_win(const State& state,int depth,int winner,bool forcing,Move* choice=nullptr) {
    visit();
    if (state.result!=Result::Ongoing)
      return state.result==(winner==0 ? Result::Team0Wins : Result::Team1Wins);
    if (depth==0) return false;
    const bool defending=side(state)!=winner;
    const auto moves=moves_for(state,depth,nullptr);
    const FlagRoutes routes=forcing && !defending ? FlagRoutes(state) : FlagRoutes{};
    for (const auto move:moves) {
      if (forcing && !defending && !routes.forcing(state,move)) continue;
      auto child=state;
      step(child,move,rules_);
      if (can_win(child,depth-1,winner,forcing)!=defending) {
        if (choice) *choice=move;
        return !defending;
      }
    }
    return defending;
  }

  Score at_depth(const State& root,int depth,Move& choice) {
    const int attacker=side(root);
    // The full pass has ruled out every smaller horizon before this restricted pass.
    if (speed_.forcing_first && can_win(root,depth,attacker,true,&choice))
      return (attacker==0 ? 1 : -1)*(win-root.ply-depth);
    if (speed_.binary_first && !can_win(root,depth,attacker,false,&choice) &&
        !can_win(root,depth,1-attacker,false)) {
      choice=moves_for(root,depth,nullptr).front();
      return 0;
    }
    return minimax(root,depth,-infinity,infinity,&choice);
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
  Search(const Rules& rules,Limits limits,Speedups speed={}) : rules_(rules),limits_(limits),speed_(speed),
      killers_(speed.better_order ? static_cast<size_t>(limits.depth)+1 : 0) {}

  Analysis run(const State& root) {
    try {
      if (root.result!=Result::Ongoing) {
        const auto score=minimax(root,0,-infinity,infinity);
        result_.value=(score>0)-(score<0);
        if (root.result!=Result::Truncated) result_.terminal_distance=0;
      } else {
        for (int depth=1;depth<=limits_.depth;++depth) {
          Move choice;
          const auto score=at_depth(root,depth,choice);
          if (score!=0) {
            const int winner=score>0 ? 0 : 1;
            const auto distance=static_cast<int>(win-(score>0 ? score : -score)-root.ply);
            const auto forced=side(root)==winner ? &choice : nullptr;
            auto count=[&](bool reply) {visit(); ++result_.proof_nodes; result_.replies_checked+=reply;};
            const bool optimized=speed_.reuse_table || speed_.binary_first || speed_.better_order ||
                                 speed_.forcing_first;
            if (!(optimized ? replay(root,rules_,distance,winner,forced,count)
                            : proves(root,distance,winner,forced)))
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
inline Analysis analyze(const State& root,const Rules& rules,Limits limits={},Speedups speed={}) {
  if (limits.depth<0 || root.ply<0 || root.ply>=std::numeric_limits<int>::max()-limits.depth)
    throw std::invalid_argument("invalid tactical search horizon");
  return detail::Search(rules,limits,speed).run(root);
}

inline bool recheck(const State& root,const Rules& rules,const Analysis& claim) {
  if ((claim.value!=1 && claim.value!=-1) || !claim.terminal_distance || *claim.terminal_distance<0 ||
      *claim.terminal_distance>claim.depth) return false;
  const int winner=claim.value>0 ? 0 : 1;
  const bool attacking=root.result==Result::Ongoing && detail::side(root)==winner;
  if (attacking && !claim.move) return false;
  auto visit=[](bool) {};
  return detail::replay(root,rules,*claim.terminal_distance,winner,
                        attacking ? &*claim.move : nullptr,visit);
}

}  // namespace jq::tactical
