// P6/P4 helper: re-derive deals from (split, index) through the panel and print
// layout indices, first seat and result for finished records. Referee-side only;
// the output is an offline analysis table, never a player input.
#include "../hv2/record.h"
#include <iostream>

using namespace hv2;

int main(int argc,char** argv) {
  try {
    expect_value(argc==4,"group begin end");
    const std::string group=argv[1];
    const int begin=std::stoi(argv[2]),end=std::stoi(argv[3]);
    const Panel panel;
    const auto& board=Board::get();
    std::cout<<"{\"slots\":[";
    for (int k=0;k<kPiecesPerSeat;++k) {
      const auto& n=board.node(layout_slot_node(0,k));
      std::cout<<(k?",":"")<<"["<<int(n.r)<<","<<int(n.c)<<","<<int(n.kind)<<"]";
    }
    std::cout<<"],\"rows\":"<<panel.rows.size()<<",\"pools\":[";
    for (int s=0;s<3;++s) {
      std::cout<<(s?",":"")<<"[";
      for (size_t i=0;i<panel.pools[s].size();++i) std::cout<<(i?",":"")<<panel.pools[s][i];
      std::cout<<"]";
    }
    std::cout<<"]}\n";
    for (int id=begin;id<end;++id) {
      const auto path=Record::path(group,1,id);
      if (!std::filesystem::exists(path)) continue;
      const auto r=Record::load(path);
      expect_value(r.dark==1 && r.index==id,"record schema");
      const auto d=panel.deal(r.split,r.index);
      for (int s=0;s<kSeats;++s)
        for (int k=0;k<kPiecesPerSeat;++k)
          expect_value(d.ranks[s][k]==panel.rows[d.indices[s]][k],"row mismatch");
      std::cout<<"{\"g\":"<<id<<",\"split\":"<<r.split<<",\"first\":"<<d.first<<",\"idx\":["
        <<d.indices[0]<<","<<d.indices[1]<<","<<d.indices[2]<<","<<d.indices[3]<<"],\"result\":"
        <<r.result<<",\"plies\":"<<r.moves.size()<<"}\n";
    }
    return 0;
  } catch (const std::exception& e) { std::cerr<<e.what()<<'\n'; return 1; }
}
