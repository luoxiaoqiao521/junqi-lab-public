#pragma once
#include "judge.h"

namespace forge {
inline const Json& fourth() { return cfg.j.at("round4"); }
using History=std::vector<State>;

struct Prevention {
  int first=-1,unknown=0,examined=0,spent=0,safe_later=0,forced=0,earlier_unknown=0;
  Move save{};
};
inline Prevention prevent(const History& states,const std::vector<Move>& moves,int start,int end,bool opportunity,bool plan=false) {
  const int goal=moves[end].to,owner=states[end].seat_at[goal];
  const int limit=pos(fourth(),"defence_nodes")*(opportunity ? cfg.multiplier : 1);
  Prevention result;
  for (int i=start;i<end;++i) {
    if (team_of(states[i].to_move)!=team_of(owner)) continue;
    const auto root=visible(full_view(states[i]));
    Defence tree{owner,goal,end+1,limit};
    tree.shortcuts=opportunity;
    if (plan) tree.plan=&moves;
    ++result.examined;
    try {
      if (!opportunity && tree.saves(root,moves[i])) ++result.safe_later;
      else {
        for (Move m:tree.ordered(root)) if (!(m==moves[i]) && tree.saves(root,m)) {
          result.first=i; result.save=m; result.earlier_unknown=result.unknown;
          break;
        }
        if (result.first<0) ++result.forced;
      }
    } catch (const OutOfNodes&) { ++result.unknown; }
    result.spent+=limit-tree.left;
    if (result.first>=0) break;
  }
  return result;
}

inline bool legal_hit(const State& s,int seat,int target) {
  if (s.out[seat]) return false;
  std::vector<Move> legal; gen_moves(StateView{s},seat,legal);
  return std::any_of(legal.begin(),legal.end(),[&](Move m){return m.to==target;});
}
struct Threat {
  bool direct=false,team=false,mine=false,bomb=false,rail=false;
  const char* label() const {
    if (mine) return "engineer";
    if (bomb) return "bomb";
    if (team) return "team";
    if (rail) return "rail";
    return direct ? "direct" : "other";
  }
};
inline Threat classify_flag(const History& states,const std::vector<Move>& moves,int start,int end) {
  const Move last=moves[end];
  const auto& finish=states[end];
  const int target=last.to,attacker=finish.to_move,id=finish.id_at[last.from];
  const auto& distance=dist().d;
  Threat found;
  bool defence=false,enemy=false;
  for (int i=end-1;i>=start;--i) {
    const auto& s=states[i];
    if (team_of(s.to_move)!=team_of(attacker)) {
      if (!defence) found.direct=legal_hit(visible(full_view(s)),attacker,target);
      defence=true;
      continue;
    }
    const auto m=moves[i];
    const bool victim=s.seat_at[m.to]>=0 && team_of(s.seat_at[m.to])!=team_of(attacker);
    const bool shell=distance[m.to][target]<=1;
    const bool same=s.id_at[m.from]==id;
    if (same && s.rank_at[m.from]==Engineer && s.rank_at[m.to]==Mine && shell) found.mine=true;
    if (victim && shell && s.rank_at[m.from]==Bomb) found.bomb=true;
    if (same && Board::get().node(m.from).rail && Board::get().node(m.to).rail &&
        distance[m.from][m.to]>=pos(fourth(),"far_road") && distance[m.to][target]<=2) found.rail=true;
    if (!enemy && s.to_move!=attacker && victim && states[i+1].id_at[m.to]!=s.id_at[m.to]) {
      std::vector<Move> cover;
      gen_piece_moves(StateView{s},s.seat_at[m.to],m.to,cover);
      for (auto reply:cover) if (reply.to==last.from && s.id_at[last.from]==id &&
          resolve(s.rank_at[m.to],s.rank_at[last.from],cfg.rules)!=Outcome::DefenderWins) found.team=true;
    }
    enemy=true;
  }
  return found;
}
inline void flag_report(const History& states,const std::vector<Move>& moves,int end,bool opportunity) {
  const int begin=std::max(0,end-pos(fourth(),"defence_plies"));
  const auto f=classify_flag(states,moves,begin,end);
  const auto p=prevent(states,moves,begin,end,opportunity);
  std::cout<<"{\"capture\":"<<end<<",\"class\":\""<<f.label()<<"\",\"direct\":"<<f.direct
           <<",\"team\":"<<f.team<<",\"engineer\":"<<f.mine<<",\"bomb\":"<<f.bomb<<",\"rail\":"<<f.rail
           <<",\"first\":"<<p.first<<",\"unknown\":"<<p.unknown<<",\"earlier_unknown\":"<<p.earlier_unknown
           <<",\"examined\":"<<p.examined<<",\"nodes\":"<<p.spent<<",\"safe_later\":"<<p.safe_later
           <<",\"forced\":"<<p.forced;
  if (p.first>=0) {
    std::cout<<",\"save\":"; print_move(p.save);
    std::cout<<",\"position\":\""<<state_hash(visible(full_view(states[p.first])))<<'"';
  }
  std::cout<<'}';
}
inline void flag_losses(std::istream& in,bool opportunity) {
  int seed,n,loser;
  while (in>>seed>>n>>loser) {
    auto s=Deal(seed).start;
    History states; std::vector<Move> moves;
    int count=0;
    std::cout<<"{\"seed\":"<<seed<<",\"flags\":[";
    for (int i=0;i<n;++i) {
      const auto m=read_move(in);
      states.push_back(s); moves.push_back(m);
      if (s.rank_at[m.to]==Flag && team_of(s.seat_at[m.to])==loser) {
        if (count++) std::cout<<',';
        flag_report(states,moves,i,opportunity);
      }
      advance(s,Decision{m});
    }
    require(team_score(s.result,loser)==0,"not a lost game");
    std::cout<<"],\"result\":"<<int(s.result)<<"}\n";
  }
  require(in.eof(),"invalid replay input");
}
inline void window(const History& states,const std::vector<Move>& moves,int i) {
  const int begin=std::max(0,i-pos(fourth(),"defence_plies"));
  const int target=moves[i].to,owner=states[i].seat_at[target];
  int roots=0,direct=0,rail=0;
  for (int j=begin;j<i;++j) if (team_of(states[j].to_move)==team_of(owner)) {
    const auto s=visible(full_view(states[j]));
    ++roots;
    direct+=danger(s,owner,target,D1,dist().d)>0;
    rail+=danger(s,owner,target,D2,dist().d)>0;
  }
  const auto p=prevent(states,moves,begin,i,true,true);
  std::cout<<"{\"capture\":"<<i<<",\"roots\":"<<roots<<",\"D1\":"<<direct<<",\"D2\":"<<rail<<",\"G7\":"<<roots
           <<",\"first\":"<<p.first<<",\"unknown\":"<<p.unknown<<",\"earlier_unknown\":"<<p.earlier_unknown
           <<",\"nodes\":"<<p.spent;
  if (p.first>=0) { std::cout<<",\"save\":"; print_move(p.save); }
  std::cout<<'}';
}
inline void exposure(std::istream& input) {
  int seed,n,loser;
  while (input>>seed>>n>>loser) {
    auto s=Deal(seed).start;
    History states;
    std::vector<Move> moves;
    int count=0;
    std::cout<<"{\"seed\":"<<seed<<",\"flags\":[";
    for (int i=0;i<n;++i) {
      const auto m=read_move(input);
      states.push_back(s); moves.push_back(m);
      if (s.rank_at[m.to]==Flag && team_of(s.seat_at[m.to])==loser) {
        if (count++) std::cout<<',';
        window(states,moves,i);
      }
      advance(s,Decision{m});
    }
    require(team_score(s.result,loser)==0,"not a champion loss");
    std::cout<<"],\"result\":"<<int(s.result)<<"}\n";
  }
}
} // namespace forge
