#pragma once
#include "../belief/world_sampler.h"
#include "../strategy/heuristic.h"
#include "tactical_search.h"
#include "visible_terminal.h"
#include <cstdlib>
#include <filesystem>
#include <fstream>

namespace jq {

struct SearchPlayerConfig {
  WorldSampling sampling{};
  tactical::Limits screening, followup;
  std::array<std::array<BehaviourLikelihood,4>,6> models{};
};

inline const std::string& search_config_path() {
  static const std::string path=[]() -> std::string {
#ifdef _MSC_VER
    char* value=nullptr;
    size_t size=0;
    const auto status=_dupenv_s(&value,&size,"JUNQI_SEARCH_CONFIG");
    const std::string result=status==0 && size ? value : "";
    std::free(value);
    return result;
#else
    const auto* value=std::getenv("JUNQI_SEARCH_CONFIG");
    return value ? value : "";
#endif
  }();
  return path;
}

inline const SearchPlayerConfig& search_configuration() {
  static const auto loaded=[] {
    std::ifstream config(std::filesystem::u8path(search_config_path()));
    int version=0;
    SearchPlayerConfig c;
    auto& s=c.sampling;
    expect_value(bool(config>>version>>s.worlds>>s.attempts>>s.proof_nodes
                             >>c.screening.depth>>c.screening.nodes>>c.followup.depth>>c.followup.nodes) &&
                 version==1 && s.worlds>0 && s.worlds<=16 && s.attempts>=s.worlds && s.attempts<=1024 &&
                 s.proof_nodes>0 && s.proof_nodes<=1000000 && c.screening.depth>0 && c.screening.depth<=16 &&
                 c.followup.depth>0 && c.followup.depth<=16 && c.followup.nodes<=100000000 &&
                 c.screening.nodes>0 && c.screening.nodes<=c.followup.nodes/s.worlds,
                 "flag-route-search requires a valid JUNQI_SEARCH_CONFIG");
    for (auto& model:c.models) for (auto& checkpoint:model)
      for (auto& rank:checkpoint) for (auto& weight:rank)
        expect_value(bool(config>>weight) && weight>0 && weight<=1,"invalid search BB weight");
    std::string extra;
    expect_value(!(config>>extra) && config.eof(),"extra search configuration data");
    return c;
  }();
  return loaded;
}

inline bool search_flag_contact(const State& board) {
  const StateView world{board};
  std::vector<Move> moves;
  for (int seat=0;seat<kSeats;++seat) {
    if (board.out[seat]) continue;
    gen_moves(world,seat,moves);
    for (const auto action:moves)
      if (world.rank_at(action.to)==Flag &&
          (seat==board.to_move || world.seat_at(action.to)==board.to_move)) return true;
  }
  return false;
}

struct SearchPlayerHook {
  const SearchPlayerConfig* config=nullptr;
  const PublicEvidenceHistory* history=nullptr;
  const BehaviourHistory* behaviour=nullptr;
  size_t fold=5;

  template<class Score>
  bool select(const Observation& view,const Rules& rules,const OpeningPrior* prior,const std::vector<Move>& moves,
              Rng& rng,Move& selected,Score&& score) const {
    if (!config || moves.empty()) return false;
    expect_value(history && behaviour && fold<config->models.size(),"search requires public histories");
    static const OpeningPrior inventory_prior(OpeningPrior::Counts{},9);
    const size_t checkpoint=static_cast<size_t>(std::clamp(view.ply/40-1,0,3));
    const BehaviourEvidence bb{*behaviour,config->models[fold][checkpoint]};
    const auto hypotheses=sample_public_worlds(view,history->marks(),*history,prior ? *prior : inventory_prior,
                                                bb,Rng(mix_seed(rng.s,20261208)),config->sampling);
    if (hypotheses.empty()) return false;
    std::vector<State> worlds;
    uint64_t remaining=config->followup.nodes;
    bool tactical_node=false;
    for (const auto& hypothesis:hypotheses) {
      const auto board=visible_terminal_board(hypothesis);
      expect_value(board.has_value(),"sampled observation did not reconstruct");
      worlds.push_back(*board);
      const auto screened=tactical::analyze(*board,rules,config->screening);
      remaining-=screened.nodes;
      tactical_node=tactical_node || screened.value!=0 || search_flag_contact(*board);
    }
    auto limits=config->followup;
    limits.nodes=remaining/(worlds.size()*moves.size());
    if (!tactical_node || !limits.nodes) return false;

    const int sign=view.team(view.viewer)==0 ? 1 : -1;
    std::vector<Move> best_moves;
    int best=-static_cast<int>(worlds.size())-1;
    for (const auto move:moves) {
      int total=0;
      for (auto successor:worlds) {
        step(successor,move,rules);
        total+=sign*tactical::analyze(successor,rules,limits).value;
      }
      if (total>best) { best=total; best_moves.clear(); }
      if (total==best) best_moves.push_back(move);
    }
    return preferred_move(best_moves,rng,selected,score);
  }
};
}
