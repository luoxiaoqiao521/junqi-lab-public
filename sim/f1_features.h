#pragma once
#include "review_geometry.h"
#include "../observe/filter.h"
#include <string_view>

namespace jq::f1 {
enum Field {
  Material, FlagDistance, FlagGuard, Mobility, NextThreat, BombContact,
  Turn, Active, Quiet, Ply, Reveal, FieldCount
};

struct FeatureGroup {
  std::string_view name;
  size_t width;
};

// Within a group, the last dimension varies fastest. Flag distances group
// attackers into engineer, platoon–regiment, brigade–marshal and bomb.
inline constexpr std::array<FeatureGroup,FieldCount> feature_groups{{
  {"team_rank_count", 2*RankCount}, {"flag_seat_attacker_band_distance_cap8", kSeats*4},
  {"flag_seat_adjacent_guard_or_mine_count", kSeats*2}, {"seat_legal_moves", kSeats},
  {"team_rank_targets_removable_next_move", 2*RankCount}, {"team_bomb_adjacent_enemy_senior", 2},
  {"seat_to_move", kSeats}, {"seat_active", kSeats}, {"quiet_over_100", 1},
  {"ply_over_1000", 1}, {"marshal_reveals_flag", 1}
}};

constexpr size_t offset(int field) {
  size_t result=0;
  for (int i=0;i<field;++i) result+=feature_groups[i].width;
  return result;
}

inline constexpr size_t feature_count=offset(FieldCount);
using Features=std::array<float,feature_count>;
static_assert(feature_count<=256);

// FNV-1a over one ASCII name per feature, with a zero-based flat group index.
constexpr uint64_t schema_hash() {
  uint64_t hash=0xcbf29ce484222325ULL;
  const auto add=[&](char byte) { hash=(hash^static_cast<unsigned char>(byte))*0x100000001b3ULL; };
  for (auto group:feature_groups) {
    for (size_t i=0;i<group.width;++i) {
      for (char c:group.name) add(c);
      add('[');
      if (i>=10) add(static_cast<char>('0'+i/10));
      add(static_cast<char>('0'+i%10));
      add(']');
      add('\n');
    }
  }
  return hash;
}
inline constexpr uint64_t feature_schema_hash=schema_hash();

inline int attacker_band(int rank) {
  if (rank==Engineer) return 0;
  if (rank==Bomb) return 3;
  return rank>=Brigade ? 2 : 1;
}

using Attackers=std::array<std::array<std::vector<int>,4>,2>;

inline void flag_features(Features& result,const State& state,const Attackers& attackers,
                          const std::array<int,kSeats>& flags) {
  constexpr int distance_cap=8;
  const auto full=observe(state,state.to_move,IdentityVisibility::AllIdentities);
  const auto& board=Board::get();
  for (int seat=0;seat<kSeats;++seat) {
    const int flag=flags[seat];
    auto distance=result.begin()+offset(FlagDistance)+seat*4;
    std::fill_n(distance,4,static_cast<float>(distance_cap));
    if (flag==kNone) continue;
    const int enemy=1-team_of(seat,state.match);
    for (int band=0;band<4;++band) {
      const auto& sources=attackers[enemy][band];
      if (!sources.empty()) {
        const int steps=review_geometry::route_to_flag(full,flag,band==0 ? Engineer : Platoon,sources);
        distance[band]=static_cast<float>(std::min(distance_cap,steps));
      }
    }
    for (int adjacent:board.road(flag)) {
      const int owner=state.seat_at[adjacent];
      if (owner!=kNone && team_of(owner,state.match)!=enemy)
        ++result[offset(FlagGuard)+seat*2+(state.rank_at[adjacent]==Mine)];
    }
  }
}

inline Features features(const State& state,const Rules& rules) {
  Features result{};
  const auto& board=Board::get();
  Attackers attackers;
  std::array<int,kSeats> flags;
  flags.fill(kNone);
  for (int node=0;node<kNodes;++node) {
    const int seat=state.seat_at[node], rank=state.rank_at[node];
    if (seat==kNone) continue;
    const int team=team_of(seat,state.match);
    ++result[offset(Material)+team*RankCount+rank];
    if (rank==Flag) flags[seat]=node;
    if (can_leave_node(rank,node)) attackers[team][attacker_band(rank)].push_back(node);
    if (rank==Bomb) {
      for (int adjacent:board.road(node))
        if (state.rank_at[adjacent]>=Brigade && team_of(state.seat_at[adjacent],state.match)!=team)
          ++result[offset(BombContact)+team];
    }
  }

  flag_features(result,state,attackers,flags);
  std::vector<Move> moves;
  for (int seat=0;seat<kSeats;++seat) {
    if (state.out[seat]) continue;
    gen_moves(StateView{state},seat,moves);
    result[offset(Mobility)+seat]=static_cast<float>(moves.size());
    result[offset(Active)+seat]=1;
    if (seat!=state.to_move || state.result!=Result::Ongoing) continue;
    std::bitset<kNodes> seen;
    for (auto move:moves) {
      if (state.seat_at[move.to]==kNone || seen[move.to]) continue;
      const int rank=state.rank_at[move.to];
      const auto collision=resolve(state.rank_at[move.from],rank,rules);
      if (collision!=Outcome::AttackerWins && collision!=Outcome::BothRemoved) continue;
      seen.set(move.to);
      const int team=team_of(state.seat_at[move.to],state.match);
      ++result[offset(NextThreat)+team*RankCount+rank];
    }
  }
  if (state.to_move!=kNone) result[offset(Turn)+state.to_move]=1;
  result[offset(Quiet)]=static_cast<float>(state.no_progress)/100.0f;
  result[offset(Ply)]=static_cast<float>(state.ply)/1000.0f;
  result[offset(Reveal)]=rules.marshal_reveals_flag ? 1.0f : 0.0f;
  return result;
}
}  // namespace jq::f1
