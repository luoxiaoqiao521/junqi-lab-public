#pragma once
#include "metrics.h"
#include "../../sim/decision.h"
#include <map>
#include <tuple>

namespace d1 {
struct Game {
  std::vector<State> frames;
  std::vector<StepInfo> events;
};

struct Row {
  int seat=0, quiet=0, stage=0, tail=0, posture=0, repeated=0, referee_repeat=0, rocking=0;
  unsigned purpose=0;
  int margin=-1;
};

struct ProbeResult {
  int ply, value, depth, exhausted, route;
  uint64_t visited;
};

enum Reason { MissedWin, LeadingRock, Blocked, WeakHold, EvenHold, Other, Cutoff, ReasonCount };

struct Card {
  int collision=0, difference=0, result=0;
  Reason reason=Other;
  std::vector<Row> rows;
  std::vector<ProbeResult> probes;
};

inline int sign_for(int side,int d) { return side==0 ? d : -d; }

inline bool repeats_public(const Game& game,int ply,int seat,const State& next) {
  const auto key=observe(next,seat);
  for (int k=std::max(0,ply-24);k<ply;++k)
    if (public_equal(key,observe(game.frames[k],seat))) return true;
  return false;
}

inline bool repeats_referee(const Game& game,int ply,const State& next) {
  for (int k=std::max(0,ply-24);k<ply;++k)
    if (referee_equal(next,game.frames[k])) return true;
  return false;
}

inline unsigned move_history(const Game& game,int ply,int seat,int id,Move move) {
  unsigned out=0;
  int turns=0;
  for (int k=ply-1;k>=0 && turns<6;--k) {
    const auto& past=game.events[k];
    if (past.seat!=seat) continue;
    ++turns;
    if (past.move.from==move.to) {
      if (game.frames[k].id_at[move.to]==id) out|=1;
      else out|=2;
    }
  }
  return out;
}

inline unsigned purpose_of(const State& before,const State& after,const StepInfo& event,
                           const Rules& rules,const OpeningMarks& old_marks,const OpeningMarks& marks,
                           const Routes& old_routes,const Routes& routes) {
  const auto move=event.move;
  const int seat=event.seat, side=team_of(seat);
  unsigned purpose=event.outcome==Outcome::Move ? 0u : unsigned(Attack);
  purpose|=route_purpose(old_routes,routes,side);
  const auto old_threats=threats(before,side,rules), new_threats=threats(after,side,rules);
  for (int id=0;id<kPieces;++id)
    if ((new_threats[id] & ~old_threats[id]).any()) purpose|=Threat;
  const auto prior=observe(before,seat), next=observe(after,seat);
  const auto old_pressure=pressure(prior,old_marks,rules), new_pressure=pressure(next,marks,rules);
  if (event.revealed_mask) purpose|=Probe;
  for (int n=0;n<kNodes;++n) if (after.id_at[n]>=0) {
    const auto old=before.node_of[after.id_at[n]];
    if (team_of(after.seat_at[n])==side && old_pressure[old]>new_pressure[n])
      purpose|=old==move.from ? Escape : Relief;
    const auto was=old_marks.ranks[old], now=marks.ranks[n];
    if (was!=now && (was & now)==now) purpose|=Probe;
  }
  if (event.outcome!=Outcome::Move) {
    const auto defender=compatible_rank_mask(prior,old_marks,move.to);
    const auto attacker=1u<<prior.rank_at(move.from);
    const auto support=supported_collision_ranks(attacker,defender,event.outcome,rules);
    if (support.second && support.second!=defender) purpose|=Probe;
  }
  return purpose;
}

inline int replacement_gap(const Game& game,int i,const Rules& rules,const DecisionHistory& history,
                           const OpeningPrior* prior) {
  const auto& root=game.frames[i];
  const auto view=observe(root,root.to_move);
  const auto score=game_scorer(view,rules,simulation_policy("flag-route-belief"),&history,prior);
  std::vector<Move> candidates;
  score.candidates(candidates);
  const auto chosen=game.events[i].move;
  int best=std::numeric_limits<int>::min();
  for (const auto move:candidates) {
    if (root.seat_at[move.to]!=kNone || !is_legal(root,move)) continue;
    auto next=root;
    step(next,move,rules);
    if (next.result!=Result::Ongoing || repeats_public(game,i+1,root.to_move,next)) continue;
    best=std::max(best,score.score(move).total());
  }
  return best==std::numeric_limits<int>::min() ? -1 : std::max(0,score.score(chosen).total()-best);
}

inline std::vector<ProbeResult> scan(const Game& game,const Rules& rules,int start,int depth) {
  std::vector<ProbeResult> results;
  for (int i=start;i<static_cast<int>(game.events.size());i+=10) {
    const auto& root=game.frames[i];
    const auto proof=tactical::analyze(root,rules,{depth,nodes});
    results.push_back({i,proof.value,proof.depth,proof.budget_exhausted,
                       Routes(root,true).reachable(),proof.nodes});
  }
  return results;
}

inline Reason classify(const Card& card) {
  if (card.result==int(Result::Truncated)) return Cutoff;
  if (std::any_of(card.probes.begin(),card.probes.end(),[](auto p){return p.value!=0;})) return MissedWin;
  int moves[2]{}, rocks[2]{}, repetitions[2]{}, defensive[2]{};
  for (const auto& row:card.rows) if (row.tail) {
    const int team=team_of(row.seat);
    ++moves[team];
    rocks[team]+=row.rocking;
    repetitions[team]+=row.repeated;
    defensive[team]+=row.repeated && (row.purpose & (Guard|Escape));
  }
  const int strong=card.difference<0, weak=1-strong;
  const bool advantage=std::abs(card.difference)>=leading;
  if (advantage && moves[strong] && rocks[strong]*2>=moves[strong]) return LeadingRock;
  if (!card.probes.empty() &&
      std::none_of(card.probes.begin(),card.probes.end(),[](auto p){return p.route!=0;})) return Blocked;
  if (advantage && moves[strong] && rocks[strong]*2<moves[strong] &&
      repetitions[weak] && defensive[weak]*2>=repetitions[weak]) return WeakHold;
  if (!advantage && moves[0] && moves[1] && 10*rocks[0]>=3*moves[0] && 10*rocks[1]>=3*moves[1])
    return EvenHold;
  return Other;
}

struct Analyze {
  const Game& game;
  const Rules& rules;
  PublicReplyHistory history;
  std::optional<DecisionHistory> t1;
  const OpeningPrior* prior;

  Analyze(const Game& g,const Rules& r,bool margins,const OpeningPrior* p)
      : game(g),rules(r),history(g.frames.front(),true),prior(p) {
    if (margins) t1.emplace(g.frames.front(),simulation_policy("flag-route-belief"),rules);
  }

  Row row(int i,int collision,const Routes& old_routes,const Routes& routes,bool t1_actor) {
    const auto &before=game.frames[i], &after=game.frames[i+1];
    const auto event=game.events[i];
    const int seat=event.seat, id=before.id_at[event.move.from];
    const int d=sign_for(team_of(seat),material(before));
    Row out{seat,after.no_progress,(i>=80)+(i>=180),i>=collision,(d>=leading)-(d<=-leading)};
    const auto old_marks=history.marks();
    history.advance(before,after,event,rules);
    out.purpose=purpose_of(before,after,event,rules,old_marks,history.marks(),old_routes,routes);
    const auto places=move_history(game,i,seat,id,event.move);
    out.rocking=(places&1) && !out.purpose;
    if (places&2) out.purpose|=Shift;
    out.repeated=repeats_public(game,i+1,seat,after);
    out.referee_repeat=repeats_referee(game,i+1,after);
    if (t1) {
      if (t1_actor && out.repeated && out.posture>=0)
        out.margin=replacement_gap(game,i,rules,*t1,prior);
      t1->advance(before,after,event,rules);
    }
    return out;
  }

  Card run(int depth,int t1_seats) {
    Card card;
    const int plies=static_cast<int>(game.events.size());
    card.result=int(game.frames.back().result);
    for (int i=0;i<plies;++i) if (game.events[i].outcome!=Outcome::Move) card.collision=i+1;
    card.difference=material(game.frames[card.collision]);
    if (card.result==int(Result::Draw)) card.probes=scan(game,rules,card.collision,depth);
    Routes old(game.frames.front());
    for (int i=0;i<plies;++i) {
      Routes next(game.frames[i+1]);
      card.rows.push_back(row(i,card.collision,old,next,(t1_seats&(1<<game.events[i].seat))!=0));
      old=std::move(next);
    }
    card.reason=classify(card);
    return card;
  }
};
}
