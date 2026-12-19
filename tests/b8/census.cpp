// B8: aggregate rule evidence from QQ archive (JGS) control events.
// Reads "G <seq> <tape>" lines on a pipe; prints one JSON object of counts.
// Never prints a position, a game index or any per-game value.
#define NOMINMAX
#include "../hg1/engine.h"
#include <windows.h>
#include <fcntl.h>
#include <io.h>
#include <map>

namespace b8 {
using namespace jq;
std::map<std::string,long> counts;
void inc(const std::string& key) { ++counts[key]; }

std::string bucket(int v) {
  if(v<=12) return std::to_string(v);
  for(int edge:{20,30,40,50,60,70,80,100,150,200,300,500})
    if(v<edge) return "<"+std::to_string(edge);
  return ">=500";
}

std::string exact(int v) { return v<=120 ? std::to_string(v) : ">120"; }

bool movable(const State& s,int seat) {
  for(int id=seat*kPiecesPerSeat;id<(seat+1)*kPiecesPerSeat;++id)
    if(s.alive[id] && can_leave_node(s.rank_of[id],s.node_of[id])) return true;
  return false;
}

int natural_next(const State& s,int seat,const Rules& rules) {
  for(int i=0;i<kSeats;++i) {
    seat=next_seat(seat,rules);
    if(!s.out[seat]) return seat;
  }
  return kNone;
}

std::string teams(const State& s) {
  int live[2]{};
  for(int seat=0;seat<kSeats;++seat) if(!s.out[seat]) ++live[seat%2];
  return std::to_string(std::max(live[0],live[1]))+"v"+std::to_string(std::min(live[0],live[1]));
}

void game(const ArchiveRows& raw,const hg1::Profile& profile) {
  const Rules& rules=profile.rules;
  ArchiveReview a;
  a.render_frames=false;
  a.state=profile.initial(raw.layouts,archive_first_seat(raw));
  int skips[kSeats]{}, consec[kSeats]{};
  int since_collision=0, since_capture=0, ply_moves=0;
  bool former[kNodes]{};
  std::string previous="start";
  inc("games");
  for(int i=0;i<raw.entries;++i) {
    const auto row=raw.row(i);
    State& s=a.state;
    if(raw.byte(row)==95) {
      const int from=raw.point(row+2), to=raw.point(row+4);
      if(from>=0 && to>=0 && former[to])
        inc("r7.enter_former_node.outcome="+std::to_string(raw.byte(row+1)&3)+
            (s.seat_at[to]==kNone?".now_empty":".now_occupied"));
      const int mover=from>=0?s.seat_at[from]:kNone;
      a.play(raw,row,i+1,rules);
      if(to>=0) former[to]=false;
      const auto out=a.last.outcome;
      ++ply_moves;
      since_collision=out==Outcome::Move?since_collision+1:0;
      since_capture=(out==Outcome::AttackerWins||out==Outcome::BothRemoved)?0:since_capture+1;
      if(mover>=0) consec[mover]=0;
      previous="move";
      continue;
    }
    expect_value(raw.byte(row)==245,"unknown record");
    const int kind=raw.byte(row+1), code=raw.byte(row+2), cause=raw.byte(row+3), next=raw.byte(row+4);
    const std::string base="k"+std::to_string(kind)+"c"+std::to_string(cause);
    inc("ctl."+base);
    if(kind>=2 && kind<=4 && code<kSeats) {
      const int seat=raw.seat[code];
      const std::string k="seat."+base;
      inc(k+".legal="+std::to_string(has_legal_move(StateView{s},seat)));
      inc(k+".movable="+std::to_string(movable(s,seat)));
      inc(k+".is_turn="+std::to_string(s.to_move==seat));
      inc(k+".already_out="+std::to_string(bool(s.out[seat])));
      inc(k+".prior_skips="+bucket(skips[seat]));
      inc(k+".consecutive_skips="+bucket(consec[seat]));
      inc(k+".ply="+bucket(s.ply));
      inc(k+".teams_before="+teams(s));
      inc(k+".partner_out="+std::to_string(bool(s.out[(seat+2)%kSeats])));
      inc(k+".after="+previous);
      if(next<kSeats) {
        const int n=raw.seat[next];
        int expected=natural_next(s,seat,rules);
        if(kind!=2) {  // after this retirement the seat itself is gone
          State t=s; t.out[seat]=true; expected=natural_next(t,seat,rules);
        }
        inc(k+".next="+std::string(n==expected?"natural":"other"));
        if(n!=expected) inc(k+".next_other.skipped_has_legal="+
            std::to_string(expected>=0 && has_legal_move(StateView{s},expected)));
      } else inc(k+".next=none");
      if(kind==2) { ++skips[seat]; ++consec[seat]; previous="skip"; }
      else {
        for(int n=0;n<kNodes;++n) if(s.seat_at[n]==seat) former[n]=true;
        previous="retire";
      }
    } else if(kind==5) {
      const std::string k="end.c"+std::to_string(cause);
      inc(k+".since_collision="+exact(since_collision));
      inc(k+".since_capture="+exact(since_capture));
      inc(k+".teams="+teams(s));
      inc(k+".after="+previous);
      inc(k+".ply="+bucket(s.ply));
      int blocked=0, live=0;
      for(int seat=0;seat<kSeats;++seat) if(!s.out[seat]) {
        ++live;
        blocked+=!has_legal_move(StateView{s},seat);
      }
      inc(k+".live_without_legal="+std::to_string(blocked)+"/"+std::to_string(live));
      previous="end";
    }
    a.control(raw,row,i+1,rules);
  }
  inc(std::string("ended=")+(a.ended?"1":"0"));
}

int serve() {
  for(auto file:{stdin,stdout})
    if(GetFileType(reinterpret_cast<HANDLE>(_get_osfhandle(_fileno(file))))!=FILE_TYPE_PIPE) return 3;
  const hg1::Profile profile;
  std::string line;
  while(std::getline(std::cin,line)) {
    std::istringstream input(line);
    char tag; int seq; std::string hex;
    if(!(input>>tag>>seq>>hex) || tag!='G') return 5;
    try {
      const ArchiveRows raw(decode_archive_tape(hex));
      game(raw,profile);
    } catch(const std::exception& e) {
      // Categories only: messages are fixed strings from the reviewer, never payloads.
      std::string m=e.what();
      if(m.rfind("unsupported JGS control",0)==0) inc("error."+m);
      else inc("error."+std::string(hg1::archive_issue(m)));
    }
  }
  std::cout<<"{";
  bool first=true;
  for(const auto& [key,value]:counts) {
    std::cout<<(first?"":",")<<"\n\""<<key<<"\":"<<value;
    first=false;
  }
  std::cout<<"\n}\n";
  return 0;
}
}

int main() {
  try { return b8::serve(); }
  catch(const std::exception&) { std::cerr<<"B8 census failed\n"; return 1; }
}
