#include "fixtures.h"

namespace bd1 {
using namespace jq;
Rules rules;
std::array<IdentityVisibility,2> modes;
#define BD_API extern "C" __declspec(dllexport)

BD_API uint64_t bd_hash(const char* observation,int mode) noexcept {
  try {
    if (mode<0) return rules_hash(rules);
    const auto text=match_observation_config(observation,rules,modes.at(mode));
    return fnv1a(text.data(),text.size());
  } catch (...) { return 0; }
}

BD_API int bd_configure(const char* rule_text,const char* observation) noexcept {
  try {
    std::string error;
    Rules source;
    if (!parse_rules(rule_text,source,error) || source.ccw || !source.marshal_reveals_flag ||
        source.no_progress_limit!=71 || !parse_rules(archive_review_rules(rule_text,false),rules,error)) return 0;
    modes={IdentityVisibility::OwnAndPublic,IdentityVisibility::AllyAndPublic};
    for (auto mode:modes)
      if (validate_observation(match_observation_config(observation,rules,mode),rules)!=mode) return 0;
    return 1;
  } catch (...) { return 0; }
}

BD_API int bd_valid(const int8_t* row) noexcept {
  int8_t layout[kPiecesPerSeat];
  std::copy_n(row,kPiecesPerSeat,layout);
  return valid_layout(layout);
}

void begin_review(ArchiveReview& review,const ArchiveRows& raw) {
  review.render_frames=false;
  init_state(review.state,raw.layouts,archive_first_seat(raw),rules);
}

BD_API int bd_inspect(const char* tape,int size,int8_t* labels,int* result) noexcept {
  try {
    ArchiveRows raw(std::string(tape,static_cast<size_t>(size)));
    ArchiveReview review;
    begin_review(review,raw);
    for (int seat=0;seat<kSeats;++seat)
      std::copy_n(raw.layouts[seat],kPiecesPerSeat,labels+seat*kPiecesPerSeat);
    for (int i=0;i<raw.entries;++i) {
      const auto row=raw.row(i);
      if (raw.byte(row)==245) review.control(raw,row,i+1,rules);
      else {
        expect_value(raw.byte(row)==95,"bad event");
        review.play(raw,row,i+1,rules);
        result[1]+=review.last.outcome!=Outcome::Move;
      }
    }
    result[0]=review.state.ply;
    if (!result[0]) return 0;
    return review.ended && review.captured_flag==kNone ? 2 : 1;
  } catch (...) { return 0; }
}

BD_API int bd_score(const char* tape,int size,int mode,int plies,int contacts,const int* human,
                    const int* library,const double* model,double* output,int length) noexcept {
  try {
    const auto h=read_prior(human),l=read_prior(library);
    const auto weights=read_models(model);
    const Parameters params{h,l,weights};
    const auto visibility=modes.at(mode);
    if (!size) {
      fixtures(rules,params,visibility);
      return 1;
    }
    if (length!=phases*Arms*Tasks*width) return 0;
    Scores scores{};
    measure(ArchiveRows(std::string(tape,static_cast<size_t>(size))),params,visibility,rules,scores,plies,contacts);
    for (const auto& phase:scores) for (const auto& arm:phase) for (const auto& cell:arm)
      output=std::copy(cell.begin(),cell.end(),output);
    return 1;
  } catch (...) { return 0; }
}
}
