#pragma once
#include "decision.h"
#include <filesystem>

namespace jq {
inline void arena_uint(std::vector<char>& bytes,uint64_t value,int width) {
  for (int i=0;i<width;++i) {
    bytes.push_back(static_cast<char>(value&255));
    value>>=8;
  }
}

// Each row is one actor's Observation. Its index is the observation reference (ply).
// Empty cells use 0; occupied cells use 1 + owner * 13 + (visible rank + 1).
inline void arena_sample(std::vector<char>& bytes,const DecisionScorer& baseline,Move selected) {
  const auto& view=baseline.view;
  std::vector<Move> legal;
  gen_moves(view,view.viewer,legal);
  const auto chosen=std::find(legal.begin(),legal.end(),selected);
  expect_value(chosen!=legal.end(),"sample action absent from legal list");
  arena_uint(bytes,view.viewer,1);
  arena_uint(bytes,view.revealed_flags,1);
  arena_uint(bytes,view.quiet_clock,4);
  for (int node=0;node<kNodes;++node)
    arena_uint(bytes,view.seat_at(node)<0 ? 0 :
               1+view.seat_at(node)*(RankCount+1)+view.rank_at(node)+1,1);
  arena_uint(bytes,legal.size(),2);
  arena_uint(bytes,chosen-legal.begin(),2);
  for (const auto move:legal) {
    const auto score=baseline.score(move);
    arena_uint(bytes,move.from,1);
    arena_uint(bytes,move.to,1);
    arena_uint(bytes,static_cast<uint32_t>(score.objective),4);
    arena_uint(bytes,static_cast<uint32_t>(score.position),4);
    arena_uint(bytes,static_cast<uint32_t>(score.exposure),4);
  }
}

inline void write_arena_samples(const std::filesystem::path& path,const std::vector<char>& rows,
                                uint64_t rules,uint64_t observation,uint64_t prior,
                                int plies,Result result) {
  constexpr char magic[]="JQARENA1";
  std::vector<char> header(magic,magic+8);
  for (uint64_t value:{rules,observation,prior}) arena_uint(header,value,8);
  arena_uint(header,plies,4);
  arena_uint(header,static_cast<unsigned>(result),1);
  auto pending=path;
  pending += ".partial";
  std::ofstream out(pending,std::ios::binary);
  out.write(header.data(),static_cast<std::streamsize>(header.size()));
  out.write(rows.data(),static_cast<std::streamsize>(rows.size()));
  out.close();
  expect_value(bool(out),"arena sample write failed");
  std::filesystem::rename(pending,path);
}
}
