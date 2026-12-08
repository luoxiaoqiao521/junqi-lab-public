#pragma once
#include "m1_network.h"

namespace m1 {
constexpr int phases=3, frames=16;

struct Sample {
  Sparse board;
  std::vector<Action> action;
  unsigned choice=0;
};
using Window=std::vector<Sample>;
using Windows=std::array<Window,kSeats*phases>;

inline void save_samples(const std::string& path,const Windows& samples) {
  std::ofstream out(path,std::ios::binary);
  for (const auto& window:samples) {
    pv_write_u32(out,uint32_t(window.size()));
    for (const auto& row:window) {
      pv_write_u32(out,uint32_t(row.board.size()));
      for (auto [index,value]:row.board) {
        pv_write_u32(out,uint32_t(index));
        out.write(reinterpret_cast<const char*>(&value),sizeof(float));
      }
      pv_write_u32(out,uint32_t(row.action.size()));
      pv_write_u32(out,row.choice);
      for (const auto& action:row.action)
        out.write(reinterpret_cast<const char*>(action.data()),action.size()*sizeof(float));
    }
  }
  out.close();
  expect_value(bool(out),"M1 local sample write failed");
}

inline Windows load_samples(const std::string& path) {
  Windows all;
  std::ifstream in(path,std::ios::binary);
  for (auto& window:all) {
    const auto size=pv_read_u32(in);
    expect_value(size<=frames,"invalid M1 window size");
    for (uint32_t n=0;n<size;++n) {
      Sample row;
      const auto width=pv_read_u32(in);
      expect_value(width<=pv_width,"invalid M1 sparse width");
      for (uint32_t i=0;i<width;++i) {
        const auto index=pv_read_u32(in);
        float value=0.f;
        in.read(reinterpret_cast<char*>(&value),sizeof(float));
        expect_value(index<pv_width && std::isfinite(value),"invalid M1 board feature");
        row.board.emplace_back(int(index),value);
      }
      const auto actions_read=pv_read_u32(in);
      row.choice=pv_read_u32(in);
      expect_value(row.choice<actions_read && actions_read<=kNodes*kNodes,"invalid M1 policy target");
      row.action.resize(actions_read);
      for (auto& action:row.action)
        in.read(reinterpret_cast<char*>(action.data()),action.size()*sizeof(float));
      expect_value(bool(in),"incomplete M1 sample");
      window.push_back(std::move(row));
    }
  }
  expect_value(in.peek()==EOF,"unexpected M1 sample tail");
  return all;
}
}
