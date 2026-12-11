#pragma once
#include "predicates.h"
#include <iterator>
#include <map>

namespace jq::bl {

inline int first_supported_rank(unsigned ranks) {
  int rank=Flag;
  while (!(ranks&(1u<<rank))) ++rank;
  return rank;
}

// A finite exhaustive superset of the ranks allowed by the public evidence.
// Correlations omitted here can make a result unknown, never prove an error.
inline std::vector<State> complete_support(Observation view,const OpeningMarks& marks,size_t limit) {
  std::vector<std::pair<int,unsigned>> ambiguous;
  size_t size=1;
  for (int n=0;n<kNodes;++n) {
    if (view.seat_at(n)<0) continue;
    const auto ranks=compatible_rank_mask(view,marks,n)&all_evidence_ranks;
    size_t count=0;
    for (auto remaining=ranks;remaining;remaining&=remaining-1) ++count;
    if (!count || size>limit/count) return {};
    size*=count;
    view.ranks[n]=static_cast<int8_t>(first_supported_rank(ranks));
    if (count>1) ambiguous.emplace_back(n,ranks);
  }
  auto base=visible_terminal_board(view);
  if (!base) return {};
  std::vector<State> worlds{*base};
  worlds.reserve(size);
  for (const auto& [node,ranks]:ambiguous) {
    const auto previous=worlds.size();
    for (auto other=ranks&(ranks-1);other;other&=other-1) {
      for (size_t i=0;i<previous;++i) {
        auto state=worlds[i];
        state.rank_at[node]=state.rank_of[state.id_at[node]]=static_cast<int8_t>(first_supported_rank(other));
        worlds.push_back(state);
      }
    }
  }
  return worlds;
}

struct ReplyRisk {
  LossRisk tier=LossRisk::Safe;
  bool later_enemy=false;
  bool truncated=false;
  unsigned contact_result=0;
  std::vector<int> wins;
};

inline std::vector<int> winning_replies(const State& board,const Rules& rules,Result loss) {
  std::vector<int> wins;
  std::vector<Move> legal;
  legal_moves(board,legal);
  for (const auto reply:legal) {
    if (rules.eliminate_exhausted_movers && board.seat_at[reply.to]<0) continue;
    auto after=board;
    step(after,reply,rules);
    if (after.result==loss) wins.push_back(reply.from*kNodes+reply.to);
  }
  std::sort(wins.begin(),wins.end());
  return wins;
}

inline std::vector<int> intersect_wins(const std::vector<int>& left,const std::vector<int>& right) {
  std::vector<int> common;
  std::set_intersection(left.begin(),left.end(),right.begin(),right.end(),std::back_inserter(common));
  return common;
}

struct LaterReply {
  std::vector<int> stable;
  bool possible=false;
};

inline LaterReply later_replies(const State& board,const Rules& rules,Result loss,int later) {
  auto unaltered=board;
  unaltered.to_move=static_cast<int8_t>(later);
  LaterReply result{winning_replies(unaltered,rules,loss)};
  std::vector<Move> legal;
  legal_moves(board,legal);
  for (const auto action:legal) {
    auto after=board;
    step(after,action,rules);
    const auto wins=after.result==Result::Ongoing && after.to_move==later ?
      winning_replies(after,rules,loss) : std::vector<int>{};
    result.possible|=!wins.empty();
    result.stable=intersect_wins(result.stable,wins);
    if (result.stable.empty() && result.possible) break;
  }
  return result;
}

inline ReplyRisk reply_risk(State board,Move action,const Rules& rules,bool window) {
  const int team=team_of(board.to_move,board.match);
  const auto loss=victory(1-team);
  const auto event=step(board,action,rules);
  ReplyRisk risk;
  if (window) risk.contact_result=static_cast<unsigned>(event.outcome);
  risk.truncated=board.result==Result::Truncated;
  if (board.result==loss) {
    risk.tier=LossRisk::Immediate;
    return risk;
  }
  if (board.result!=Result::Ongoing || team_of(board.to_move,board.match)==team) return risk;
  if (rules.eliminate_exhausted_movers) {
    int defenders=0;
    for (int seat=0;seat<kSeats;++seat)
      defenders+=!board.out[seat] && team_of(seat,board.match)==team;
    if (defenders>1) return risk;
  }
  risk.wins=winning_replies(board,rules,loss);
  if (window) {
    for (int seat=next_seat(board.to_move,rules); seat!=board.to_move;
         seat=next_seat(seat,rules)) {
      if (board.out[seat]) continue;
      if (seat==event.seat) break;
      if (team_of(seat,board.match)==team) continue;
      // A later seat's one-move threat must already exist and survive
      // every preceding move. Newly created combinations stay unresolved.
      auto later=later_replies(board,rules,loss,seat);
      risk.later_enemy|=later.possible;
      risk.wins.insert(risk.wins.end(),later.stable.begin(),later.stable.end());
      std::sort(risk.wins.begin(),risk.wins.end());
    }
  }
  if (!risk.wins.empty()) risk.tier=LossRisk::Reply;
  return risk;
}

struct RiskRange {
  LossRisk worst=LossRisk::Safe, best=LossRisk::Immediate;
  std::optional<LossRisk> fixed;
};

inline RiskRange public_tiers(const std::vector<State>& worlds,Move action,const Rules& rules,bool window) {
  RiskRange range;
  std::map<unsigned,std::vector<int>> common;
  for (const auto& state:worlds) {
    const auto risk=reply_risk(state,action,rules,window);
    const auto [branch,inserted]=common.try_emplace(risk.contact_result,risk.wins);
    if (!inserted) branch->second=intersect_wins(branch->second,risk.wins);
    const auto lower=risk.truncated ? LossRisk::Immediate :
      risk.later_enemy && risk.tier==LossRisk::Safe ? LossRisk::Reply : risk.tier;
    range.worst=std::min(range.worst,lower);
    range.best=std::max(range.best,risk.tier);
  }
  if (range.worst==range.best && (range.best!=LossRisk::Reply ||
      std::all_of(common.begin(),common.end(),[](const auto& branch){return !branch.second.empty();})))
    range.fixed=range.best;
  return range;
}

inline Finding safer_action(const std::vector<State>& worlds,const Rules& rules,Move actual,
                            const std::vector<Move>& legal,bool window) {
  if (worlds.empty()) return {Status::Unknown};
  const auto played=public_tiers(worlds,actual,rules,window);
  if (!played.fixed) return {Status::Unknown};
  if (*played.fixed==LossRisk::Safe || (window && *played.fixed==LossRisk::Immediate))
    return {Status::Clear};
  bool possible=false;
  for (const auto alternative:legal) {
    if (alternative==actual) continue;
    const auto range=public_tiers(worlds,alternative,rules,window);
    if (range.worst>*played.fixed) return {Status::Trigger,alternative};
    possible|=range.best>*played.fixed;
  }
  return {possible?Status::Unknown:Status::Clear};
}

struct PublicLoss {
  Finding c2,w1b;
};

inline PublicLoss public_loss(const Observation& view,const OpeningMarks& marks,const Rules& rules,
                              Move actual,const std::vector<Move>& legal,size_t world_limit) {
  unsigned team=0;
  for (const int seat:view.seats)
    if (seat>=0 && view.team(seat)==view.team(view.viewer)) team|=1u<<seat;
  if (rules.eliminate_exhausted_movers && (team&(team-1)))
    return {{Status::Clear},{Status::Clear}};
  const auto worlds=complete_support(view,marks,world_limit);
  return {safer_action(worlds,rules,actual,legal,true),
          provable_team_win(view,rules,&marks) ? Finding{Status::Clear} :
                                                safer_action(worlds,rules,actual,legal,false)};
}

}
