// Offline ctypes bridge. Replay bytes and layout labels stay within the calling process.
#include "../sim/archive_review.h"
#include "../belief/inventory.h"
#include <array>

using namespace jq;

namespace {
std::array<Rules,2> profiles;
bool configured=false;

int replay_grade(const ArchiveRows& archive, const Rules& rules) {
  try {
    ArchiveReview replay;
    init_state(replay.state,archive.layouts,archive_first_seat(archive),rules);
    for (int i=0;i<archive.entries;++i) {
      const auto row=archive.row(i);
      if (archive.byte(row)==95) replay.play(archive,row,i+1,rules);
      else if (archive.byte(row)==245) replay.control(archive,row,i+1,rules);
      else return 0;
      replay.frames.str("");
    }
    if (replay.state.ply==0) return 0;
    if (!replay.ended || replay.state.result==Result::Truncated || replay.captured_flag!=kNone) return 1;
    replay.emit();
    return 2;
  } catch (const std::runtime_error&) {
    return 0;
  }
}

constexpr int source_seat=1;
}

extern "C" __declspec(dllexport) int c3_configure(const char* text) noexcept {
  try {
    std::string error;
    for (size_t i=0;i<profiles.size();++i)
      if (!parse_rules(archive_review_rules(text,i!=0),profiles[i],error)) return 0;
    configured=true;
    return 1;
  } catch (...) {
    return 0;
  }
}

extern "C" __declspec(dllexport) int c3_inspect(const char* bytes,int length,int8_t* layouts) noexcept {
  if (!configured || length<=0) return -1;
  try {
    const ArchiveRows archive(std::string(bytes,static_cast<size_t>(length)));
    const int cw=replay_grade(archive,profiles[0]), ccw=replay_grade(archive,profiles[1]);
    if (!cw && !ccw) return 3;
    for (int seat=0;seat<kSeats;++seat)
      std::copy_n(archive.layouts[seat],kPiecesPerSeat,layouts+seat*kPiecesPerSeat);
    return (cw==2 && ccw==0) || (ccw==2 && cw==0) ? 1 : 2;
  } catch (const std::runtime_error&) {
    return 4;
  } catch (...) {
    return -1;
  }
}

extern "C" __declspec(dllexport) int c3_mirror(uint8_t* slots) noexcept {
  const auto& board=Board::get();
  for (int a=0;a<kPiecesPerSeat;++a) {
    const auto& node=board.node(layout_slot_node(source_seat,a));
    const int opposite=board.seat_node(source_seat,node.r,4-node.c);
    for (int b=0;b<kPiecesPerSeat;++b)
      if (layout_slot_node(source_seat,b)==opposite) slots[a]=static_cast<uint8_t>(b);
  }
  return kPiecesPerSeat;
}

extern "C" __declspec(dllexport) int c3_query(const int8_t* known,unsigned* masks,int* stock) noexcept {
  try {
    Observation view;
    std::fill(std::begin(view.seats),std::end(view.seats),int8_t(kNone));
    std::fill(std::begin(view.ranks),std::end(view.ranks),int8_t(Unknown));
    std::array<int,RankCount> visible{};
    for (int slot=0;slot<kPiecesPerSeat;++slot) {
      const int rank=known[slot], node=layout_slot_node(source_seat,slot);
      if (rank<Unknown || rank>=RankCount) return 0;
      view.seats[node]=source_seat;
      view.ranks[node]=static_cast<int8_t>(rank);
      if (rank!=Unknown) ++visible[rank];
    }
    OpeningMarks marks(view,true);
    constrain_rank_inventory(view,marks,source_seat);
    for (int slot=0;slot<kPiecesPerSeat;++slot)
      masks[slot]=compatible_rank_mask(view,marks,layout_slot_node(source_seat,slot));
    for (int rank=Flag;rank<RankCount;++rank)
      stock[rank]=rank_stock(view,marks,source_seat,rank).on_board.maximum-visible[rank];
    return 1;
  } catch (...) {
    return 0;
  }
}
