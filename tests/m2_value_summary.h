#pragma once
#include "m1_network.h"

namespace m2 {
using namespace m1;
constexpr int per_seat=13, own=per_seat*kSeats, globals=own+RankCount, compact_width=globals+8;
using Summary=std::array<float,compact_width>;
using Plane=std::array<std::array<float,pv_node_width>,kNodes>;
using Near=std::array<std::vector<int>,kNodes>;

inline const Near& near_headquarters() {
  static const Near scope=[] {
    Near result;
    const auto& board=Board::get();
    for (int target=0;target<kNodes;++target) {
      if (board.node(target).kind!=NodeKind::HQ) continue;
      auto& area=result[target];
      area.push_back(target);
      size_t scan_index=0;
      for (int step=0;step<3;++step) {
        const size_t end=area.size();
        for (;scan_index<end;++scan_index) for (int next:board.road(area[scan_index]))
          if (std::find(area.begin(),area.end(),next)==area.end()) area.push_back(next);
      }
    }
    return result;
  }();
  return scope;
}

inline int owner(const Plane& board,int node) {
  for (int seat=0;seat<kSeats;++seat) if (board[node][seat]) return seat;
  return kNone;
}

inline void accumulate_seat(Summary& summary,const Plane& planes,int node,int seat) {
  const auto& square=Board::get().node(node);
  const auto& x=planes[node];
  auto* y=summary.data()+seat*per_seat;
  y[0]+=1.f/25;
  y[1]+=x[17]/25;
  y[2]+=float(square.seat==seat && square.r==5 && !x[17])/5;
  y[3]+=x[18]/25;
  y[4]+=x[19]/25;
  y[5]+=x[4]*x[20+Flag]/25;
  y[6]+=x[4]*x[20+Mine]/25;
  y[7]+=x[4]*x[20+Bomb]/25;
  y[8]+=float(square.kind==NodeKind::Camp)/5;
  y[9]+=float(square.kind==NodeKind::Center)/9;
  y[12]+=x[5+Flag];
  if (seat==0) for (int r=0;r<RankCount;++r) summary[own+r]+=x[5+r]/float(kRankCount[r]);
}

inline void accumulate_pressure(Summary& summary,const Plane& planes) {
  const auto& board=Board::get();
  const auto& near=near_headquarters();
  for (int seat=0;seat<kSeats;++seat) {
    std::array<bool,kNodes> checked{};
    auto* y=summary.data()+seat*per_seat;
    for (int target=0;target<kNodes;++target) {
      if (board.node(target).seat!=seat || near[target].empty() ||
          (y[12]>0.f && !(planes[target][seat] && planes[target][5+Flag]))) continue;
      for (int node:near[target]) if (!checked[node]) {
        const int occupying=owner(planes,node);
        if (occupying!=kNone) {
          const int channel=team_of(occupying)==team_of(seat)?11:10;
          y[channel]+=1.f/20;
        }
        checked[node]=true;
      }
    }
  }
}

inline Summary summarize(const Sparse& encoded) {
  Summary summary{};
  Plane planes{};
  for (auto [index,value]:encoded) {
    if (index<kNodes*pv_node_width) planes[index/pv_node_width][index%pv_node_width]=value;
    else {
      const int global=index-kNodes*pv_node_width;
      if (global>=10 && global<14) summary[globals+global-10]=value;
      if (global==5) summary[globals+4]=value;
      if (global==21) summary[globals+7]=value;
    }
  }
  for (int node=0;node<kNodes;++node) if (const int seat=owner(planes,node); seat!=kNone)
    accumulate_seat(summary,planes,node,seat);
  accumulate_pressure(summary,planes);
  summary[globals+6]=1.f;
  for (int seat=0;seat<kSeats;++seat) {
    summary[globals+5]+=.25f*summary[seat*per_seat+1];
    summary[globals+6]-=.25f*summary[seat*per_seat];
  }
  return summary;
}

inline float sigmoid(float logit) {
  if (logit>=0.f) return 1.f/(1.f+std::exp(-logit));
  const float e=std::exp(logit);
  return e/(1.f+e);
}

struct Compact {
  static constexpr int wide=32, narrow=16;
  struct Forward {
    std::array<float,wide> a{};
    std::array<float,narrow> b{};
    float logit=0.f;
  };

  Layer a{compact_width,wide}, b{wide,narrow}, head{narrow,1};
  int updates=0;
  float temperature=1.f; // zero denotes the constant forecast

  void init(std::mt19937& rng) {
    for (auto* layer:{&a,&b,&head}) layer->init(rng);
  }

  Forward forward(const Summary& input) const {
    Forward f;
    a.forward(input,f.a.data(),true);
    b.forward(f.a,f.b.data(),true);
    head.forward(f.b,&f.logit,false);
    return f;
  }

  float predict(const Summary& input) const {
    return temperature==0.f?.5f:sigmoid(forward(input).logit/temperature);
  }

  void lesson(const Summary& input,float target) {
    const auto f=forward(input);
    const float error=sigmoid(f.logit)-(.05f+.9f*target);
    std::array<float,narrow> to_b{};
    std::array<float,wide> to_a{};
    std::array<float,compact_width> unused{};
    head.backward(f.b,&error,to_b.data());
    for (int i=0;i<narrow;++i) to_b[i]*=1.f-f.b[i]*f.b[i];
    b.backward(f.a,to_b.data(),to_a.data());
    for (int i=0;i<wide;++i) to_a[i]*=1.f-f.a[i]*f.a[i];
    a.backward(input,to_a.data(),unused.data());
  }

  void update(int batch) {
    double squared=0.;
    for (const auto* l:{&a,&b,&head}) for (float g:l->gradient) squared+=double(g)*g;
    const float scale=1.f/float(std::max(double(batch),std::sqrt(squared)));
    const float correction=1e-3f/(1.f-std::pow(.9f,float(++updates)));
    const float denominator=1.f/std::sqrt(1.f-std::pow(.999f,float(updates)));
    for (auto* l:{&a,&b,&head}) l->update(scale,correction,denominator,1e-3f*2e-2f);
  }
};

inline Compact load_compact(const std::string& path,uint64_t rules) {
  Compact model;
  std::ifstream in(path,std::ios::binary);
  char magic[8]{};
  in.read(magic,8);
  const uint64_t low=pv_read_u32(in),high=pv_read_u32(in);
  expect_value(std::memcmp(magic,"JQCV0001",8)==0 && (low | (high<<32))==rules,"compact header mismatch");
  in.read(reinterpret_cast<char*>(&model.temperature),sizeof(float));
  expect_value(std::isfinite(model.temperature) && model.temperature>=0.f,"invalid compact temperature");
  for (auto* layer:{&model.a,&model.b,&model.head}) {
    in.read(reinterpret_cast<char*>(layer->weights.data()),layer->weights.size()*sizeof(float));
    expect_value(bool(in) && std::all_of(layer->weights.begin(),layer->weights.end(),
      [](float w) { return std::isfinite(w); }),"invalid compact weights");
  }
  expect_value(in.peek()==EOF,"compact weights trailing bytes");
  return model;
}
}
