// RU1: rule evidence from the QQ archive (JGS), aggregates only (copy of tests/b8/census.cpp's reader).
// R6  no-progress count: per game the longest run of move events without a collision; runs that pass 71
//     without an end; at draw-coded ends (c1, c2) the run length counted three ways (moves only; moves + skips;
//     reset also by retirements) and the skips / retirements inside the final window.
// R2  marshal death reveals the flag: enemy moves onto an occupied HQ of seat X, split by whether X's marshal is
//     dead and whether both HQs of X are occupied; a hit = the HQ holding X's true flag.
// Reads "G <seq> <tape>" lines on a pipe; prints one JSON object of counts; stderr lists up to 3 archive seq per
// control code, which the driver turns into a local view list (record digests, no paths or names). Never prints a position, a game index
// or any per-game value.
#define NOMINMAX
#include "../hg1/engine.h"
#include <windows.h>
#include <fcntl.h>
#include <io.h>
#include <map>

namespace ru1 {
using namespace jq;
std::map<std::string,long> counts;
std::map<std::string,std::vector<int>> examples;  // up to 3 archive seq per control code (local view list only)
int current=0;
void example(const std::string& code) { auto& v=examples[code]; if(v.size()<3) v.push_back(current); }
void inc(const std::string& key,long by=1) { counts[key]+=by; }
std::string exact(int v) { return v<=120 ? std::to_string(v) : ">120"; }

bool marshal_alive(const State& s,int seat) {
  for(int id=seat*kPiecesPerSeat;id<(seat+1)*kPiecesPerSeat;++id)
    if(s.alive[id] && s.rank_of[id]==Marshal) return true;
  return false;
}
int flag_node(const State& s,int seat) {
  for(int id=seat*kPiecesPerSeat;id<(seat+1)*kPiecesPerSeat;++id)
    if(s.alive[id] && s.rank_of[id]==Flag) return s.node_of[id];
  return kNone;
}

void game(const ArchiveRows& raw,const hg1::Profile& profile) {
  const Rules& rules=profile.rules;
  const Board& board=Board::get();
  ArchiveReview a;
  a.render_frames=false;
  a.state=profile.initial(raw.layouts,archive_first_seat(raw));
  int quiet=0,quiet_skips=0,quiet_retire=0,skips_in=0,retire_in=0,longest=0;
  bool over=false;
  inc("games");
  for(int i=0;i<raw.entries;++i) {
    const auto row=raw.row(i);
    State& s=a.state;
    if(raw.byte(row)==95) {
      const int from=raw.point(row+2),to=raw.point(row+4);
      const int mover=from>=0?s.seat_at[from]:kNone;
      // R2: an enemy move onto an occupied HQ of seat X.
      if(mover>=0 && to>=0 && board.node(to).kind==NodeKind::HQ && s.seat_at[to]!=kNone) {
        const int x=s.seat_at[to];
        if(x%2!=mover%2 && board.node(to).seat==x) {
          int occupied=0;
          for(int n=0;n<kNodes;++n) if(board.node(n).kind==NodeKind::HQ && board.node(n).seat==x && s.seat_at[n]==x) ++occupied;
          const std::string k=std::string("r2.hq_attack.marshal_")+(marshal_alive(s,x)?"alive":"dead")+
                              (occupied==2?".both_hq_occupied":".one_hq_occupied");
          inc(k+".n");
          inc(k+".hits_flag",to==flag_node(s,x));
          const std::string ph=s.ply<150 ? "ply<150" : s.ply<250 ? "ply150-249" : "ply>=250";  // phase control
          inc(k+"."+ph+".n");
          inc(k+"."+ph+".hits_flag",to==flag_node(s,x));
        }
      }
      a.play(raw,row,i+1,rules);
      const bool collision=a.last.outcome!=Outcome::Move;
      if(collision) { quiet=quiet_skips=quiet_retire=skips_in=retire_in=0; }
      else { ++quiet; ++quiet_skips; ++quiet_retire; }
      longest=std::max(longest,quiet);
      if(quiet>71 && !over) { over=true; inc("r6.games_quiet_over_71"); }
      continue;
    }
    expect_value(raw.byte(row)==245,"unknown record");
    const int kind=raw.byte(row+1),cause=raw.byte(row+3);
    if(kind>=2 && kind<=5) example("k"+std::to_string(kind)+"c"+std::to_string(cause)+(kind==5 && quiet==71 ? ".at71" : ""));
    if(kind==2) { ++quiet_skips; ++skips_in; }
    if(kind==3 || kind==4) { quiet_retire=0; ++retire_in; }
    if(kind==5) {
      const std::string k="r6.end.c"+std::to_string(cause);
      inc(k+".n");
      if(cause==1 || cause==2) {
        inc(k+".moves="+exact(quiet));
        inc(k+".moves_plus_skips="+exact(quiet_skips));
        inc(k+".reset_by_retire="+exact(quiet_retire));
        if(quiet==71) {
          inc(k+".at71.skips_in_window="+std::to_string(std::min(skips_in,9)));
          inc(k+".at71.retirements_in_window="+std::to_string(std::min(retire_in,9)));
        }
      }
    }
    a.control(raw,row,i+1,rules);
  }
  inc("r6.longest_quiet="+exact(longest));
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
      current=seq;
      const ArchiveRows raw(decode_archive_tape(hex));
      game(raw,profile);
    } catch(const std::exception& e) {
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
  for(const auto& [code,v]:examples) for(int q:v) std::cerr<<"V "<<code<<" "<<q<<"\n";  // seq only; mapped locally
  return 0;
}
}

int main() {
  try { return ru1::serve(); }
  catch(const std::exception&) { std::cerr<<"RU1 failed\n"; return 1; }
}
