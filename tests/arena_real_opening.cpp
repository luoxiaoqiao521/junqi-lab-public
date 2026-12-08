#include "../sim/arena_protocol.h"
#include <fstream>

namespace {
using namespace jq;
bool read_layouts(std::istream& in,int8_t (&layouts)[kSeats][kPiecesPerSeat]) {
  for (auto& row:layouts) {
    for (auto& rank:row) {
      int value;
      if (!(in>>value) || value<Flag || value>=RankCount) return false;
      rank=static_cast<int8_t>(value);
    }
    if (!valid_layout(row)) return false;
  }
  return true;
}

void map_slots() {
  const auto& board=Board::get();
  for (int seat=0;seat<kSeats;++seat) for (int slot=0;slot<kPiecesPerSeat;++slot) {
    const int node=layout_slot_node(seat,slot);
    const auto& p=board.node(node);
    unsigned allowed=0;
    for (int rank=0;rank<RankCount;++rank) if (deployment_rank_allowed(node,rank)) allowed|=1u<<rank;
    std::cout<<node<<' '<<int(p.gc)<<' '<<int(p.gr)<<' '<<allowed<<'\n';
  }
}

void play_real(char** args) {
  const auto text=read_text(args[1]);
  Rules rules;
  std::string error;
  if (!parse_rules(text,rules,error) || rules.truncation_cap>3000 ||
      validate_observation(read_text(args[2]),rules)!=IdentityVisibility::OwnAndPublic)
    throw std::runtime_error("invalid four-dark real-opening profile");
  const int episode=parse_json(args[3]).integer();
  const int first=parse_json(args[4]).integer();
  std::ifstream opening(args[5]);
  int8_t layouts[kSeats][kPiecesPerSeat]{};
  if (episode<1 || first<0 || first>=kSeats || !read_layouts(opening,layouts) ||
      !(opening>>std::ws).eof()) throw std::runtime_error("invalid private opening");
  State state;
  init_state(state,layouts,first,rules);
  arena_referee_init(state,rules,episode,text,"1111");
  arena_play(state,rules,episode);
}
}

int main(int argc,char** argv) {
  try {
    if (argc==2 && std::string(argv[1])=="slots") map_slots();
    else if (argc==2 && std::string(argv[1])=="validate") {
      int count=0;
      int8_t layouts[kSeats][kPiecesPerSeat]{};
      while (!(std::cin>>std::ws).eof()) {
        if (!read_layouts(std::cin,layouts)) throw std::runtime_error("invalid native layout table");
        ++count;
      }
      std::cout<<count<<'\n';
    } else if (argc==6) play_real(argv);
    else throw std::runtime_error("expected real-opening mode");
    return 0;
  } catch (const std::exception& e) {
    std::cerr<<e.what()<<'\n';
    return 1;
  }
}
