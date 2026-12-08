#pragma once
#include "../belief/opening_prior.h"
#include "../core/json.h"
#include "../core/rng.h"
#include <fstream>
#include <optional>

namespace jq {
struct LoadedOpeningPrior {
  OpeningPrior weights;
  std::string fingerprint;
};

inline std::optional<LoadedOpeningPrior> load_opening_prior(const char* path) {
  if (!path) return std::nullopt;
  std::ifstream input(path,std::ios::binary|std::ios::ate);
  const auto size=input.tellg();
  expect_value(input && size>0 && size<=65536,"opening prior must be a readable bounded file");
  std::string text(static_cast<size_t>(size),'\0');
  input.seekg(0);
  expect_value(bool(input.read(text.data(),static_cast<std::streamsize>(text.size()))),"opening prior read failed");
  try {
    const auto doc=parse_json(text);
    const auto& rows=doc.at("counts");
    expect_value(doc.object.size()==3 && rows.type=='a' && rows.array.size()==kPiecesPerSeat,"invalid opening prior shape");
    OpeningPrior::Counts counts{};
    for (size_t slot=0;slot<counts.size();++slot) {
      const auto& row=rows.array[slot];
      expect_value(row.type=='a' && row.array.size()==RankCount,"invalid opening prior row");
      for (size_t rank=0;rank<counts[slot].size();++rank) counts[slot][rank]=row.array[rank].integer();
    }
    expect_value(doc.at("shrinkage").integer()>0,"invalid opening prior metadata");
    return LoadedOpeningPrior{OpeningPrior(counts,doc.at("alpha").integer()),
                             std::to_string(fnv1a(text.data(),text.size()))};
  } catch (const std::runtime_error&) {
    throw std::runtime_error("invalid opening prior");
  }
}

inline const OpeningPrior* replay_opening_prior(const Json& header,const LoadedOpeningPrior* prior) {
  if (!header.object.count("opening_prior_hash")) return nullptr;
  expect_value(prior && header.at("opening_prior_hash").str()==prior->fingerprint,
               "replay requires the matching opening prior");
  return &prior->weights;
}
}
