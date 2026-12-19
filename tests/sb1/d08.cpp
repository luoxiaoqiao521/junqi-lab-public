// SB1-D08: does QQ eliminate a seat whose movable pieces are all boxed in (D08)? Aggregates only, QQ archive (JGS).
// For every QQ retirement event (k3/k4) the retiring seat's state in our replay just before it: free (has a legal
// move), boxed (no legal move but a piece that could leave its node), exhausted (no such piece). And for every time
// a seat becomes boxed after a move: what QQ does before that seat moves again (retires it, by cause / skips it /
// it moves again because it was unboxed / game ends).
// Reads "G <seq> <tape>" lines on a pipe; prints one JSON object of counts; stderr lists up to 3 archive seq per
// category for the local view list. Never prints a position, a game index or any per-game value.
#define NOMINMAX
#include "../hg1/engine.h"
#include <windows.h>
#include <fcntl.h>
#include <io.h>
#include <map>

namespace sb1 {
using namespace jq;
std::map<std::string,long> counts;
std::map<std::string,std::vector<int>> examples;
int current=0;
void inc(const std::string& k,long by=1) { counts[k]+=by; }
void example(const std::string& k) { auto& v=examples[k]; if(v.size()<3) v.push_back(current); }

const char* status(const State& s,int seat) {
  if(s.out[seat]) return "out";
  if(has_legal_move(StateView{s},seat)) return "free";
  for(int id=seat*kPiecesPerSeat;id<(seat+1)*kPiecesPerSeat;++id)
    if(s.alive[id] && can_leave_node(s.rank_of[id],s.node_of[id])) return "boxed";
  return "exhausted";
}

void game(const ArchiveRows& raw,const hg1::Profile& profile) {
  const Rules& rules=profile.rules;
  ArchiveReview a;
  a.render_frames=false;
  a.state=profile.initial(raw.layouts,archive_first_seat(raw));
  bool watching[kSeats]{};  // seat boxed after some move, outcome pending
  bool involved[kSeats]{};  // the boxing move was by this seat or attacked it
  int since[kSeats]{};      // moves by other seats since it became boxed
  inc("games");
  auto close=[&](int seat,const std::string& what) {
    if(!watching[seat]) return;
    watching[seat]=false;
    const std::string tag=std::string(involved[seat] ? ".involved" : ".bystander")+(since[seat]==0 ? ".at_once" : ".later");
    inc("boxed_then."+what); example("boxed_then."+what);
    inc("boxed_then."+what+tag); example("boxed_then."+what+tag);
  };
  for(int i=0;i<raw.entries;++i) {
    const auto row=raw.row(i);
    State& s=a.state;
    if(raw.byte(row)==95) {
      const int from=raw.point(row+2);
      const int mover=from>=0?s.seat_at[from]:kNone;
      const int to=raw.point(row+4);
      const int defender=to>=0?s.seat_at[to]:kNone;
      if(mover>=0) close(mover,"moved_again");  // it was unboxed before its turn
      for(int x=0;x<kSeats;++x) if(watching[x]) ++since[x];
      a.play(raw,row,i+1,rules);
      for(int seat=0;seat<kSeats;++seat)
        if(!watching[seat] && std::string(status(a.state,seat))=="boxed") {
          watching[seat]=true; involved[seat]=seat==mover || seat==defender; since[seat]=0;
          inc(std::string("boxed_after_move")+(involved[seat] ? ".involved" : ".bystander"));
        }
      continue;
    }
    expect_value(raw.byte(row)==245,"unknown record");
    const int kind=raw.byte(row+1),code=raw.byte(row+2),cause=raw.byte(row+3);
    const int seat=code<kSeats ? raw.seat[code] : kNone;  // JGS code -> our seat (sim/archive_review.h)
    if((kind==3 || kind==4) && seat>=0 && seat<kSeats) {
      const std::string st=status(s,seat);
      const std::string k="retire.k"+std::to_string(kind)+"c"+std::to_string(cause)+"."+st;
      inc(k); example(k);
      close(seat,"retired.k"+std::to_string(kind)+"c"+std::to_string(cause));
    } else if(kind==2 && seat>=0 && seat<kSeats) {
      if(watching[seat]) { inc("boxed_skip_events"); example("boxed_skip"); }
      inc(std::string("skip.")+status(s,seat));
    } else if(kind==5) {
      for(int x=0;x<kSeats;++x) close(x,"game_ended");
    }
    a.control(raw,row,i+1,rules);
  }
  for(int x=0;x<kSeats;++x) close(x,"record_ended");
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
  for(const auto& [key,value]:counts) { std::cout<<(first?"":",")<<"\n\""<<key<<"\":"<<value; first=false; }
  std::cout<<"\n}\n";
  for(const auto& [code,v]:examples) for(int q:v) std::cerr<<"V "<<code<<" "<<q<<"\n";
  return 0;
}
}

int main() {
  try { return sb1::serve(); }
  catch(const std::exception&) { std::cerr<<"SB1 failed\n"; return 1; }
}
