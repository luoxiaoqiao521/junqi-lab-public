#pragma once
#include "../core/state.h"
#include <algorithm>
#include <array>
#include <limits>
#include <memory_resource>
#include <optional>
#include <stdexcept>
#include <unordered_map>

namespace jq::review_endgame {

struct SearchLimits {
  bool table=true, reverse=false;
  uint64_t nodes=2000000;
};

class Inconclusive : public std::runtime_error {
public:
  using std::runtime_error::runtime_error;
};

class TableMemory : public std::pmr::memory_resource {
  size_t bytes_=0, peak_=0;
public:
  size_t peak() const {return peak_;}
private:
  void* do_allocate(size_t bytes,size_t alignment) override {
    auto* p=std::pmr::new_delete_resource()->allocate(bytes,alignment);
    bytes_+=bytes;
    peak_=std::max(peak_,bytes_);
    return p;
  }
  void do_deallocate(void* p,size_t bytes,size_t alignment) override {
    bytes_-=bytes;
    std::pmr::new_delete_resource()->deallocate(p,bytes,alignment);
  }
  bool do_is_equal(const std::pmr::memory_resource& other) const noexcept override {return this==&other;}
};

constexpr int oracle_pieces=6;

struct SearchKey {
  std::array<uint16_t,oracle_pieces> occupancy{};
  int ply=0, quiet=0;
  unsigned flags=0;

  bool operator==(const SearchKey& other) const {
    return occupancy==other.occupancy && ply==other.ply && quiet==other.quiet && flags==other.flags;
  }
};

inline SearchKey search_key(const State& state) {
  SearchKey key;
  key.ply=state.ply;
  key.quiet=state.no_progress;
  key.flags=static_cast<unsigned>(state.to_move) | (static_cast<unsigned>(state.match)<<2);
  for (int seat=0;seat<kSeats;++seat) {
    key.flags|=static_cast<unsigned>(state.out[seat])<<(3+seat);
    key.flags|=static_cast<unsigned>(state.flag_revealed[seat])<<(7+seat);
  }
  size_t i=0;
  for (int n=0;n<kNodes;++n) if (state.seat_at[n]>=0)
    key.occupancy.at(i++)=static_cast<uint16_t>(1+n+256*state.seat_at[n]+1024*state.rank_at[n]);
  return key;
}

struct SearchKeyHash {
  size_t operator()(const SearchKey& key) const noexcept {
    size_t result=static_cast<unsigned>(key.ply);
    for (auto field : key.occupancy) result=(result^field)*1099511628211ull;
    return (((result^static_cast<unsigned>(key.quiet))*1099511628211ull)^key.flags)*1099511628211ull;
  }
};

struct MoveValue {
  Move move;
  int value;
  int distance;
};

struct Solved {
  int value=0, distance=0;
  std::vector<Move> optimal;
  std::vector<MoveValue> moves;
};

class EndgameSolver {
  using Score=int64_t;
  static constexpr Score win=1ll<<32, infinity=2*win;
  enum class Bound {Exact, Lower, Upper};
  struct Entry {Score score; Bound bound; int draw_distance=-1;};
  const Rules rules_;
  const SearchLimits limits_;
  const int quarry_;
  uint64_t nodes_=0, hits_=0;
  TableMemory memory_;
  std::optional<std::pmr::unordered_map<SearchKey,Entry,SearchKeyHash>> table_;

  static int side(const State& state) {return team_of(state.to_move,state.match);}
  static int sign(Score score) {return (score>0)-(score<0);}

  void validate(const State& state) const {
    const auto count=std::count(std::begin(state.alive),std::end(state.alive),true);
    if (count>oracle_pieces || rules_.no_progress_limit<=0 || state.ply<0 ||
        state.no_progress<0 || (state.result==Result::Ongoing && state.no_progress>=rules_.no_progress_limit))
      throw std::invalid_argument("oracle requires <=6 live pieces and an active finite quiet clock");
    // A contact spends at least one piece. Each interval between contacts is bounded by the quiet clock.
    if (state.result==Result::Ongoing && state.ply+(count+1ll)*rules_.no_progress_limit>=rules_.truncation_cap)
      throw std::invalid_argument("external ply cap overlaps the oracle's finite rule horizon");
  }

  std::optional<Score> terminal(const State& state) const {
    if (state.result==Result::Truncated) throw Inconclusive("oracle reached a referee truncation");
    if (quarry_!=kNone && !state.alive[quarry_]) return win-state.ply;
    if (state.result==Result::Ongoing) return {};
    if (quarry_!=kNone || state.result==Result::Draw) return Score{0};
    return state.result==Result::Team0Wins ? win-state.ply : -win+state.ply;
  }

  std::vector<Move> ordered(const State& state) const {
    std::vector<Move> moves;
    legal_moves(state,moves);
    if (moves.empty()) throw std::invalid_argument("ongoing oracle root has no referee move");
    std::stable_partition(moves.begin(),moves.end(),[&](Move m){return state.seat_at[m.to]>=0;});
    if (limits_.reverse) std::reverse(moves.begin(),moves.end());
    return moves;
  }

  Score search(const State& state,Score alpha,Score beta) {
    if (++nodes_>limits_.nodes) throw Inconclusive("oracle node budget exhausted");
    if (const auto result=terminal(state)) return *result;
    const SearchKey key=table_ ? search_key(state) : SearchKey{};
    if (table_) {
      const auto found=table_->find(key);
      if (found!=table_->end()) {
        ++hits_;
        const auto& entry=found->second;
        if (entry.bound==Bound::Exact) return entry.score;
        if (entry.bound==Bound::Lower) alpha=std::max(alpha,entry.score);
        else beta=std::min(beta,entry.score);
        if (alpha>=beta) return entry.score;
      }
    }
    const Score low=alpha, high=beta;
    const bool maximize=side(state)==0;
    Score score=maximize ? -infinity : infinity;
    for (auto move : ordered(state)) {
      State child=state;
      step(child,move,rules_);
      const Score value=search(child,alpha,beta);
      if (maximize) {
        score=std::max(score,value);
        alpha=std::max(alpha,score);
      } else {
        score=std::min(score,value);
        beta=std::min(beta,score);
      }
      if (alpha>=beta) break;
    }
    if (table_)
      table_->insert_or_assign(key,Entry{score,score<=low ? Bound::Upper : score>=high ? Bound::Lower : Bound::Exact});
    return score;
  }

  int draw_distance(const State& state) {
    if (terminal(state)) return 0;
    const auto key=table_ ? search_key(state) : SearchKey{};
    if (table_) {
      const auto found=table_->find(key);
      if (found!=table_->end() && found->second.draw_distance>=0) return found->second.draw_distance;
    }
    int best=std::numeric_limits<int>::max();
    for (auto move : ordered(state)) {
      State child=state;
      step(child,move,rules_);
      if (search(child,-infinity,infinity)==0) best=std::min(best,1+draw_distance(child));
      if (best==1) break;
    }
    if (best==std::numeric_limits<int>::max()) throw std::logic_error("no value-preserving draw successor");
    if (table_) table_->insert_or_assign(key,Entry{0,Bound::Exact,best});
    return best;
  }

public:
  explicit EndgameSolver(Rules rules,SearchLimits limits={},int quarry=kNone)
      : rules_(rules),limits_(limits),quarry_(quarry) {
    if (quarry_<kNone || quarry_>=kPieces) throw std::invalid_argument("invalid quarry id");
    if (limits_.table) table_.emplace(&memory_);
  }

  int value(const State& root) {
    validate(root);
    return sign(search(root,-infinity,infinity));
  }

  Solved solve(const State& root) {
    validate(root);
    Solved result;
    if (const auto end=terminal(root)) {
      result.value=sign(*end);
      return result;
    }
    const bool maximize=side(root)==0;
    Score best=maximize ? -infinity : infinity;
    for (auto move : ordered(root)) {
      State after=root;
      step(after,move,rules_);
      const Score score=search(after,-infinity,infinity);
      const int distance=score==0 ? 1+draw_distance(after) :
          static_cast<int>(win-(score>0 ? score : -score)-root.ply);
      result.moves.push_back({move,sign(score),distance});
      if (score==best) result.optimal.push_back(move);
      else if (maximize ? score>best : score<best) {
        best=score;
        result.optimal={move};
      }
    }
    result.value=sign(best);
    result.distance=std::numeric_limits<int>::max();
    for (const auto& item : result.moves) {
      if (std::find(result.optimal.begin(),result.optimal.end(),item.move)!=result.optimal.end())
        result.distance=std::min(result.distance,item.distance);
    }
    if (best==0) {
      const auto chosen=[&](Move move) {
        return std::find_if(result.moves.begin(),result.moves.end(),[&](const MoveValue& item) {
          return item.move==move && item.distance==result.distance;
        })!=result.moves.end();
      };
      result.optimal.erase(std::remove_if(result.optimal.begin(),result.optimal.end(),
                                         [&](Move move){return !chosen(move);}),result.optimal.end());
    }
    return result;
  }

  size_t table_peak() const {return memory_.peak();}
  uint64_t nodes() const {return nodes_;}
  uint64_t hits() const {return hits_;}
};
}
