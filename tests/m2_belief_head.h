#pragma once
#include "../core/board.h"
#include "../observe/observation.h"
#include "m1_network.h"

namespace m2belief {
using namespace m1;
constexpr int inputs=40, hidden_units=24;
using Features=std::array<float,inputs>;
using RankProb=std::array<float,RankCount>;
struct Datum {
  Features features{};
  RankProb stock{};
  unsigned allowed=0;
  int truth=Unknown;
};

inline int population(const Observation& view,int seat) {
  return int(std::count(view.seats,view.seats+kNodes,seat));
}

inline Datum encode(const Observation& view,const PublicHistory& history,int node) {
  const auto& pos=Board::get().node(node);
  const int owner=view.seat_at(node);
  expect_value(owner>=0 && owner!=view.viewer && view.rank_at(node)==Unknown,"belief requires a dark occupied node");
  Datum row;
  row.allowed=((1u<<RankCount)-1u)&~history.excluded[node];
  expect_value(row.allowed!=0,"belief has no allowed identity");
  auto& x=row.features;
  if (pos.r>=0) x[pos.r]=1.f;
  if (pos.c>=0) x[6+pos.c]=1.f;
  x[11+int(pos.kind)]=1.f;
  x[15]=float(pos.seat==owner);
  x[16]=float(history.moved[node]);
  x[17]=float(history.collision[node]==1);
  x[18]=float(history.collision[node]==2);
  for (int rank=Flag;rank<RankCount;++rank) x[19+rank]=float(bool(row.allowed&(1u<<rank)));
  for (int seat=0;seat<kSeats;++seat)
    x[31+relative_seat(seat,owner)]=float(population(view,seat))/25.f;
  x[35]=float(relative_seat(owner,view.viewer)==2);
  x[36]=float(pos.rail);
  x[37]=float(view.quiet_clock)/(32.f+float(view.quiet_clock));
  x[38]=float(view.ply)/(120.f+float(view.ply));
  x[39]=float(bool(view.revealed_flags&(1u<<owner)));
  for (int rank=Flag;rank<RankCount;++rank) row.stock[rank]=float(kRankCount[rank]);
  constexpr unsigned all=(1u<<RankCount)-1u;
  for (int n=0;n<kNodes;++n) if (n!=node && view.seat_at(n)==owner) {
    const int visible=view.rank_at(n);
    const unsigned domain=visible>=0?(1u<<visible):all&~history.excluded[n];
    for (int rank=Flag;rank<RankCount;++rank) if (domain==(1u<<rank)) row.stock[rank]-=1.f;
  }
  return row;
}

inline float weight_loss(const RankProb& p,int rank) {
  return -std::log(std::max(p[rank],1e-8f));
}

inline RankProb masked_softmax(RankProb logits,unsigned mask) {
  float maximum=-std::numeric_limits<float>::infinity(),sum=0.f;
  for (int r=Flag;r<RankCount;++r) if (mask&(1u<<r)) maximum=std::max(maximum,logits[r]);
  for (int r=Flag;r<RankCount;++r) {
    logits[r]=(mask&(1u<<r))?std::exp(logits[r]-maximum):0.f;
    sum+=logits[r];
  }
  for (auto& p:logits) p/=sum;
  return logits;
}

struct Head {
  Layer input{inputs,hidden_units}, output{hidden_units,RankCount};
  int updates=0;
  struct Forward {
    std::array<float,hidden_units> h{};
    RankProb probabilities{};
  };

  void init(std::mt19937& rng) { input.init(rng); output.init(rng); }

  Forward forward(const Datum& data) const {
    Forward f;
    input.forward(data.features,f.h.data(),true);
    output.forward(f.h,f.probabilities.data(),false);
    f.probabilities=masked_softmax(f.probabilities,data.allowed);
    return f;
  }

  void accumulate(const Datum& row) {
    auto f=forward(row);
    expect_value(row.truth>=Flag && row.truth<RankCount && (row.allowed&(1u<<row.truth)),
                 "trusted truth contradicts the observed domain");
    f.probabilities[row.truth]-=1.f;
    std::array<float,hidden_units> grad{};
    output.backward(f.h,f.probabilities.data(),grad.data());
    for (int i=0;i<hidden_units;++i) grad[i]*=1.f-f.h[i]*f.h[i];
    std::array<float,inputs> unused{};
    input.backward(row.features,grad.data(),unused.data());
  }

  void update(int batch) {
    double squared=0.;
    for (const auto* layer:{&input,&output})
      for (float g:layer->gradient) squared+=double(g)*g;
    const float scale=1.f/float(std::max(double(batch),std::sqrt(squared)));
    const float rate=1e-3f/(1.f-std::pow(.9f,float(++updates)));
    const float denominator=1.f/std::sqrt(1.f-std::pow(.999f,float(updates)));
    for (auto* layer:{&input,&output}) layer->update(scale,rate,denominator,1e-3f*2e-3f);
  }
};

inline void write_head(const Head& model,const std::string& path,uint64_t rules) {
  std::ofstream out(path,std::ios::binary);
  out.write("JQBH0001",8);
  pv_write_u32(out,uint32_t(rules));
  pv_write_u32(out,uint32_t(rules>>32));
  for (const auto* layer:{&model.input,&model.output})
    out.write(reinterpret_cast<const char*>(layer->weights.data()),layer->weights.size()*sizeof(float));
  out.close();
  expect_value(bool(out),"failed writing belief weights");
}

inline Head load_head(const std::string& path,uint64_t rules) {
  std::ifstream in(path,std::ios::binary);
  char header[8]{};
  in.read(header,8);
  const uint64_t low=pv_read_u32(in),high=pv_read_u32(in);
  expect_value(std::memcmp(header,"JQBH0001",8)==0 && (low|(high<<32))==rules,"belief model profile mismatch");
  Head model;
  for (auto* layer:{&model.input,&model.output}) {
    in.read(reinterpret_cast<char*>(layer->weights.data()),layer->weights.size()*sizeof(float));
    expect_value(bool(in) && std::all_of(layer->weights.begin(),layer->weights.end(),[](float x) {
      return std::isfinite(x);
    }),"invalid belief weights");
  }
  expect_value(in.peek()==EOF,"belief trailing bytes");
  return model;
}
}
