#pragma once
#include "../core/rules.h"
#include "../observe/observation.h"
#include <array>
#include <vector>

namespace jq {

inline constexpr char private_policy_name[] = "v3-native";

struct PrivateSessionInit {
  int seat;
  Rules rules;
  std::array<int,kSeats> turn_order;
  int budget_ms;
};

struct PrivatePublicEvent {
  int ply, actor;
  Move move;
  Outcome collision;
  uint8_t revealed, retired, skipped;
};

enum class ScoreExclusion { None, SingleMove, SyncFallback, BudgetOrNoEnemy, ProvenWin };

struct PrivateMoveScore {
  Move move;
  // position, combat, quiet clock, concealment, terminal, defense, counter, repeat, reply
  std::array<double,9> terms{};
  double static_score=0.0;
  bool in_shortlist=false;
};

struct PrivateScoreAudit {
  ScoreExclusion exclusion=ScoreExclusion::None;
  std::vector<PrivateMoveScore> ranking;
};

class PrivateSession {
 public:
  virtual ~PrivateSession() = default;
  virtual Move choose(const Observation& view, const std::vector<PrivatePublicEvent>& events) = 0;
  virtual Move explain(const Observation& view, const std::vector<PrivatePublicEvent>& events,
                       PrivateScoreAudit& audit) = 0;
};

}  // namespace jq
