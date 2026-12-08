#pragma once
#include "../strategy/public_policy_value.h"
#include <numeric>
#include <random>
#include <utility>

namespace m1 {
using namespace jq;
constexpr int first=48, hidden=24;
constexpr std::array<int,8> crosses{
  pv_target_flag,pv_target_hq,pv_target_flag_possible,pv_target_moved,
  pv_target_mine_possible,pv_target_bomb_possible,5,7
};
constexpr int actions=pv_target_context_width+RankCount*int(crosses.size())+1;
using Sparse=std::vector<std::pair<int,float>>;
using Action=std::array<float,pv_target_context_width>;

template<size_t N> Sparse nonzero(const std::array<float,N>& input) {
  Sparse out;
  for (int i=0;i<int(N);++i) if (input[i]!=0.f) out.emplace_back(i,input[i]);
  return out;
}

inline Sparse action_input(const Action& input,bool interactions=true) {
  auto out=nonzero(input);
  if (!interactions) return out;
  for (int rank=0;rank<RankCount;++rank) if (input[pv_source_rank+rank]) {
    for (int i=0;i<int(crosses.size());++i) if (input[crosses[i]])
      out.emplace_back(pv_target_context_width+rank*int(crosses.size())+i,input[crosses[i]]);
  }
  if (input[8] && input[pv_target_mine_possible]) out.emplace_back(actions-1,1.f);
  return out;
}

struct Layer {
  int width, outputs;
  std::vector<float> weights, gradient, mean, variance;
  Layer(int width_,int outputs_):width(width_),outputs(outputs_),weights((width+1)*outputs),
    gradient(weights.size()),mean(weights.size()),variance(weights.size()) {}

  void init(std::mt19937& rng) {
    const float limit=std::sqrt(6.f/float(width+outputs));
    std::uniform_real_distribution<float> value(-limit,limit);
    for (int j=0;j<outputs;++j)
      for (int i=0;i<width;++i) weights[j*(width+1)+i]=value(rng);
  }

  template<class Input> void forward(const Input& in,float* out,bool activate) const {
    for (int j=0;j<outputs;++j) {
      const auto* w=weights.data()+j*(width+1);
      float sum=w[width];
      if constexpr(std::is_same_v<Input,Sparse>) {
        for (auto [i,x]:in) sum+=w[i]*x;
      } else {
        for (int i=0;i<width;++i) sum+=w[i]*in[i];
      }
      out[j]=activate?std::tanh(sum):sum;
    }
  }

  template<class Input> void backward(const Input& in,const float* error,float* prev) {
    for (int j=0;j<outputs;++j) {
      auto* g=gradient.data()+j*(width+1);
      g[width]+=error[j];
      if constexpr(std::is_same_v<Input,Sparse>) {
        for (auto [i,x]:in) g[i]+=error[j]*x;
      } else {
        const auto* w=weights.data()+j*(width+1);
        for (int i=0;i<width;++i) {
          g[i]+=error[j]*in[i];
          prev[i]+=error[j]*w[i];
        }
      }
    }
  }

  void update(float scale,float correction,float denominator,float weight_decay=1e-3f*1e-4f) {
    for (size_t i=0;i<weights.size();++i) {
      const float g=gradient[i]*scale;
      mean[i]=.9f*mean[i]+.1f*g;
      variance[i]=.999f*variance[i]+.001f*g*g;
      const float decay=(i%size_t(width+1)==size_t(width))?1.f:(1.f-weight_decay);
      weights[i]=weights[i]*decay-correction*mean[i]/(std::sqrt(variance[i])*denominator+1e-8f);
      gradient[i]=0.f;
    }
  }
};

struct Forward {
  std::array<float,first> a{};
  std::array<float,hidden> b{};
  std::array<float,actions> out{};
};

struct Tower {
  Layer a, b, head;
  int updates=0;
  explicit Tower(int outputs,int first_width=first,int hidden_width=hidden):
    a(pv_width,first_width),b(first_width,hidden_width),head(hidden_width,outputs) {}

  void init(std::mt19937& random) { for (auto* l:{&a,&b,&head}) l->init(random); }

  Forward forward(const Sparse& board) const {
    Forward result;
    a.forward(board,result.a.data(),true);
    b.forward(result.a,result.b.data(),true);
    head.forward(result.b,result.out.data(),false);
    return result;
  }

  void backprop(const Sparse& board,const Forward& f,const float* error) {
    std::array<float,hidden> to_b{};
    std::array<float,first> to_a{};
    head.backward(f.b,error,to_b.data());
    for (int i=0;i<b.outputs;++i) to_b[i]*=1.f-f.b[i]*f.b[i];
    b.backward(f.a,to_b.data(),to_a.data());
    for (int i=0;i<a.outputs;++i) to_a[i]*=1.f-f.a[i]*f.a[i];
    a.backward(board,to_a.data(),nullptr);
  }

  void update(int batch,bool adam=true) {
    double squared=0.;
    for (const auto* l:{&a,&b,&head})
      for (float g:l->gradient) squared+=double(g)*g;
    const float scale=1.f/float(std::max(double(batch),std::sqrt(squared)));
    if (!adam) {
      for (auto* layer:{&a,&b,&head}) for (size_t i=0;i<layer->weights.size();++i) {
        layer->weights[i]-=.01f*scale*layer->gradient[i];
        layer->gradient[i]=0.f;
      }
      ++updates;
      return;
    }
    const float correction=1e-3f/(1.f-std::pow(.9f,float(++updates)));
    const float denominator=1.f/std::sqrt(1.f-std::pow(.999f,float(updates)));
    for (auto* l:{&a,&b,&head}) l->update(scale,correction,denominator);
  }
};

inline std::vector<float> probabilities(const Forward& f,const std::vector<Sparse>& candidates) {
  std::vector<float> out(candidates.size());
  for (size_t a=0;a<candidates.size();++a)
    for (auto [i,x]:candidates[a]) out[a]+=x*f.out[i];
  const float maximum=*std::max_element(out.begin(),out.end());
  float total=0.f;
  for (auto& p:out) { p=std::exp(p-maximum); total+=p; }
  for (auto& p:out) p/=total;
  return out;
}

inline std::vector<Sparse> candidates(const std::vector<Action>& input,bool interactions=true) {
  std::vector<Sparse> out;
  out.reserve(input.size());
  for (const auto& action:input) out.push_back(action_input(action,interactions));
  return out;
}

inline void policy_lesson(Tower& tower,const Sparse& board,const std::vector<Action>& input,size_t target) {
  const auto f=tower.forward(board);
  const auto moves=candidates(input,tower.head.outputs==actions);
  auto p=probabilities(f,moves);
  p[target]-=1.f;
  std::array<float,actions> error{};
  for (size_t a=0;a<moves.size();++a)
    for (auto [i,x]:moves[a]) error[i]+=x*p[a];
  tower.backprop(board,f,error.data());
}

inline std::vector<float> policy_prediction(const Tower& tower,const PublicDecision& input) {
  return probabilities(tower.forward(nonzero(input.board)),candidates(input.action,tower.head.outputs==actions));
}

inline float value_prediction(const Forward& f) {
  return 1.f/(1.f+std::exp(-f.out[0]));
}

struct Model { Tower policy{actions},value{1}; };

inline void model_io(Model& model,const std::string& path,uint64_t rules,bool save) {
  constexpr char magic[]="JQM10001";
  if (save) {
    std::ofstream out(path,std::ios::binary);
    out.write(magic,8);
    pv_write_u32(out,uint32_t(rules));
    pv_write_u32(out,uint32_t(rules>>32));
    for (const auto* tower:{&model.policy,&model.value})
      for (const auto* l:{&tower->a,&tower->b,&tower->head})
        out.write(reinterpret_cast<const char*>(l->weights.data()),l->weights.size()*sizeof(float));
    out.close();
    expect_value(bool(out),"M1 model write failed");
    return;
  }
  std::ifstream in(path,std::ios::binary);
  char header[8]{};
  in.read(header,8);
  expect_value(std::memcmp(header,magic,8)==0,"M1 model format mismatch");
  const uint64_t low=pv_read_u32(in), high=pv_read_u32(in);
  expect_value((low | (high<<32))==rules,"M1 model rule mismatch");
  for (auto* tower:{&model.policy,&model.value})
    for (auto* l:{&tower->a,&tower->b,&tower->head}) {
      in.read(reinterpret_cast<char*>(l->weights.data()),l->weights.size()*sizeof(float));
      expect_value(bool(in) && std::all_of(l->weights.begin(),l->weights.end(),[](float x) {
        return std::isfinite(x);
      }),"invalid M1 model weights");
    }
  expect_value(in.peek()==EOF,"unexpected M1 model tail");
}
}
