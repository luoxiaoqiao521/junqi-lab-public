#include "../sim/archive_review.h"
#include "replay_qh_wire.h"

using namespace jq;

namespace {
struct Audit {
  int grade=0, plies=0, outcome=0, draw_tail=-1, quiet_after_70=0, contact_after_70=0;
  int revealed=0, start=0, ccw=0;
};

Audit qq_run(const ArchiveRows& rows, const Rules& rules) {
  ArchiveReview review;
  review.render_frames=false;
  Audit audit;
  audit.start=archive_first_seat(rows);
  audit.ccw=rules.ccw;
  init_state(review.state,rows.layouts,audit.start,rules);
  try {
    for (int i=0;i<rows.entries;++i) {
      const auto row=rows.row(i);
      if (rows.byte(row)==95) {
        const bool boundary=review.state.no_progress==70;
        review.play(rows,row,i+1,rules);
        if (boundary) {
          audit.quiet_after_70+=review.last.outcome==Outcome::Move;
          audit.contact_after_70+=review.last.outcome!=Outcome::Move;
        }
        audit.revealed+=review.last.revealed_mask!=0;
      } else if (rows.byte(row)==245) {
        review.control(rows,row,i+1,rules);
        if (rows.byte(row+1)==5 && rows.byte(row+3)==2)
          audit.draw_tail=review.state.no_progress;
      } else {
        return {};
      }
    }
  } catch (const std::runtime_error&) {
    return {};
  }
  audit.plies=review.state.ply;
  if (!audit.plies) return {};
  audit.outcome=int(review.state.result);
  audit.grade=review.ended && review.captured_flag==kNone &&
      review.state.result!=Result::Truncated ? 2 : 1;
  return audit;
}

void print(int id,const Audit& a,int c3,int profile) {
  std::cout<<id<<' '<<a.grade<<' '<<a.plies<<' '<<a.outcome<<' '<<a.draw_tail<<' '
           <<a.quiet_after_70<<' '<<a.contact_after_70<<' '<<a.revealed<<' '
           <<a.start<<' '<<a.ccw<<' '<<c3<<' '<<profile<<'\n';
}

void qq(int id,const std::string& hex,Rules rules) {
  try {
    const ArchiveRows rows(decode_archive_tape(hex));
    Audit chosen;
    unsigned directions=0, reveals=0;
    int c3=0;
    for (bool reveal:{false,true}) for (bool ccw:{false,true}) {
      rules.marshal_reveals_flag=reveal;
      rules.ccw=ccw;
      const auto a=qq_run(rows,rules);
      if (reveal) c3=std::max(c3,a.grade);
      if (!a.grade) continue;
      directions|=ccw?2u:1u;
      reveals|=reveal?2u:1u;
      if (a.grade>chosen.grade) chosen=a;
    }
    if (directions==3) chosen.grade=1;
    print(id,chosen,c3,reveals==1?0:reveals==2?1:-1);
  } catch (const std::runtime_error&) {
    print(id,{},0,-1);
  }
}

Audit qh_run(const int8_t (&layouts)[kSeats][kPiecesPerSeat],
             const std::vector<std::array<int,4>>& rows, const Rules& rules) {
  if (rows.empty() || rows.front()[0]>16) return {};
  const int origin=point(rows.front()[0],rows.front()[1]);
  if (origin<0) return {};
  const int first=Board::get().node(origin).seat;
  if (first<0) return {};
  State state;
  init_state(state,layouts,first,rules);
  for (const auto& row: rows) {
    if (row[0]>16) break;
    const int from=point(row[0],row[1]), to=point(row[2],row[3]);
    if (from<0 || to<0 || state.result!=Result::Ongoing) break;
    const Move move{static_cast<uint8_t>(from),static_cast<uint8_t>(to)};
    if (!is_legal(state,move)) break;
    step(state,move,rules);
  }
  Audit a;
  a.plies=state.ply;
  a.grade=a.plies>0?1:0;
  a.start=first;
  a.ccw=rules.ccw;
  return a;
}

void qh(int id,Rules rules) {
  int8_t layouts[kSeats][kPiecesPerSeat]{};
  std::vector<std::array<int,4>> rows;
  std::string line;
  std::getline(std::cin,line);
  std::istringstream wire(line);
  if (!read_qh(layouts,rows,wire)) {print(id,{},0,-1);return;}
  for (const auto& layout:layouts) if (!valid_layout(layout)) {print(id,{},0,-1);return;}
  Audit best;
  rules.no_progress_limit=0;
  for (bool ccw:{false,true}) {
    rules.ccw=ccw;
    const auto a=qh_run(layouts,rows,rules);
    if (a.plies>best.plies) best=a;
  }
  print(id,best,0,-1);
}

void single_layout(int id) {
  int8_t layout[kPiecesPerSeat]{};
  for (auto& slot:layout) {
    int rank;
    if (!(std::cin>>rank) || rank<Flag || rank>=RankCount) throw std::runtime_error("invalid native rank");
    slot=static_cast<int8_t>(rank);
  }
  Audit a;
  a.grade=valid_layout(layout)?1:0;
  print(id,a,0,-1);
}
}

int main(int argc,char** argv) {
  if (argc!=2) return 2;
  std::ios::sync_with_stdio(false);
  std::cin.tie(nullptr);
  Rules archive;
  std::string err;
  if (!parse_rules(archive_review_rules(read_text(argv[1]),false),archive,err)) return 3;
  try {
    char tag;
    int id;
    while (std::cin>>tag>>id) {
      if (tag=='G') {
        std::string hex;
        if (!(std::cin>>hex)) return 4;
        qq(id,hex,archive);
      } else if (tag=='H') qh(id,Rules{});
      else if (tag=='L') single_layout(id);
      else return 5;
    }
    return std::cin.eof()?0:6;
  } catch (const std::runtime_error&) {
    return 7;
  }
}
