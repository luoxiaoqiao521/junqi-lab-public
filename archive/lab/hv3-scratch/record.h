#pragma once
// Finished-game records for HV2 training. A record holds the deal reference
// (split, index) and the public move list; the referee re-derives the deal.
#include "../../tests/hv1/panel.h"
#include <filesystem>

namespace hv2 {
using namespace hv;

struct Record {
  int dark=0,split=0,index=0,result=0;
  std::vector<Move> moves;
  static std::string path(const std::string& dir,int dark,int index) {
    return "data/derived/hv2/"+dir+"/g-"+std::to_string(dark)+"-"+std::to_string(index)+".bin";
  }
  void save(const std::string& dir) const {
    const auto file=path(dir,dark,index);
    std::filesystem::create_directories(std::filesystem::path(file).parent_path());
    expect_value(!std::filesystem::exists(file) && result>0,"completed games only, no overwrite");
    std::ofstream out(file,std::ios::binary);
    const int header[5]={1,dark,split,index,result};
    out.write(reinterpret_cast<const char*>(header),sizeof(header));
    out.write(reinterpret_cast<const char*>(moves.data()),std::streamsize(moves.size()*sizeof(Move)));
    out.close();
    expect_value(bool(out),"record stream");
  }
  static Record load(const std::string& file) {
    std::ifstream in(file,std::ios::binary);
    int header[5]{};
    in.read(reinterpret_cast<char*>(header),sizeof(header));
    expect_value(bool(in) && header[0]==1 && header[4]>0,"record header");
    Record r{header[1],header[2],header[3],header[4],{}};
    for (Move m;in.read(reinterpret_cast<char*>(&m),sizeof(m));) r.moves.push_back(m);
    expect_value(in.eof() && !r.moves.empty(),"record body");
    return r;
  }
};
} // namespace hv2
