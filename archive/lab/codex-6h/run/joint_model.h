#pragma once
#include "joint_features.h"
#include <fstream>

namespace hv2 {
constexpr int JH=64,JU=48,JE=3,JIter=6;

template<size_t A,size_t B>
inline void add_layer(std::array<float,B>& out,const std::array<float,A>& x,const float* w) {
  for (size_t i=0;i<A;++i) {
    const auto f=x[i];
    if (f!=0.f) {
      for (size_t j=0;j<B;++j) out[j]+=f*w[j];
    }
    w+=B;
  }
}
template<size_t N> using JVec=std::array<float,N>;
template<size_t N> inline void read_weight(std::ifstream& f,JVec<N>& x) {
  f.read(reinterpret_cast<char*>(x.data()),sizeof(x));
  expect_value(bool(f),"short joint model");
  for (float y:x) expect_value(std::isfinite(y),"invalid joint coefficients");
}

struct JointNet {
  JVec<JCols*JH> input;
  JVec<JH> bias;
  JVec<JH*JU> local;
  JVec<3*JH*JU> pool;
  JVec<JU> mid;
  JVec<JU*RankCount> out;
  JVec<RankCount> last;
  void read(std::ifstream& f) {
    read_weight(f,input); read_weight(f,bias); read_weight(f,local); read_weight(f,pool);
    read_weight(f,mid); read_weight(f,out); read_weight(f,last);
  }
  std::vector<Row> forward(const JItems& items,const std::vector<JFeatures>& x,
                           const std::vector<Row>& base) const {
    std::vector<JVec<JH>> h(x.size());
    std::array<JVec<JH>,JSeats> means{};
    std::array<int,JSeats> count{};
    for (size_t i=0;i<x.size();++i) {
      const int k=items[i].slot/kPiecesPerSeat;
      h[i]=bias;
      add_layer(h[i],x[i],input.data());
      ++count[k];
      for (int j=0;j<JH;++j) { h[i][j]=std::max(0.f,h[i][j]); means[k][j]+=h[i][j]; }
    }
    for (int s=0;s<JSeats;++s) if (count[s]) for (float& y:means[s]) y/=float(count[s]);
    std::array<JVec<JU>,JSeats> context{};
    for (int s=0;s<JSeats;++s) {
      JVec<3*JH> v{};
      for (int j=0;j<JH;++j) {
        v[j]=means[s][j];
        v[JH+j]=s==1 ? 0.f : means[2-s][j];
        v[2*JH+j]=s==1 ? .5f*(means[0][j]+means[2][j]) : means[1][j];
      }
      add_layer(context[s],v,pool.data());
    }
    std::array<Row,JSeats> target{};
    std::vector<Row> q(base.size());
    for (size_t i=0;i<x.size();++i) {
      const int k=items[i].slot/kPiecesPerSeat;
      auto z=mid;
      add_layer(z,h[i],local.data());
      for (int j=0;j<JU;++j) z[j]=std::max(0.f,z[j]+context[k][j]);
      auto shift=last;
      add_layer(shift,z,out.data());
      for (int r=0;r<RankCount;++r) {
        target[k][r]+=base[i][r];
        q[i][r]=base[i][r]*std::exp(3.*std::tanh(double(shift[r])/3.));
      }
      do1::normalize(q[i],"empty shifted row");
    }
    for (int t=0;t<JIter;++t) {
      std::array<Row,JSeats> col{};
      for (size_t i=0;i<x.size();++i) {
        const int k=items[i].slot/kPiecesPerSeat;
        for (int r=0;r<RankCount;++r) col[k][r]+=q[i][r];
      }
      for (size_t i=0;i<x.size();++i) {
        const int k=items[i].slot/kPiecesPerSeat;
        for (int r=0;r<RankCount;++r) if (col[k][r]>0) q[i][r]*=target[k][r]/col[k][r];
        do1::normalize(q[i],"empty projected row");
      }
    }
    return q;
  }
};

struct JointModel {
  JFeatures mean{},inverse{};
  std::vector<JointNet> nets;
  explicit JointModel(const std::string& path) : nets(JE) {
    std::ifstream f(path,std::ios::binary);
    const std::array<int,8> expected{0x4a514a31,JE,JCols,JH,JU,RankCount,JIter,6};
    std::array<int,8> header{};
    f.read(reinterpret_cast<char*>(header.data()),sizeof(header));
    expect_value(header==expected,"joint architecture");
    read_weight(f,mean); read_weight(f,inverse);
    for (float x:inverse) expect_value(x>0,"joint input scale");
    for (auto& net:nets) net.read(f);
    expect_value(f.peek()==std::char_traits<char>::eof(),"trailing joint bytes");
  }
  std::vector<Row> predict(const JItems& items,const std::vector<Row>& base) const {
    expect_value(items.size()==base.size() && items.size()<=JSlots,"joint shape");
    std::vector<JFeatures> x(items.size());
    int previous=-1;
    for (size_t i=0;i<items.size();++i) {
      expect_value(items[i].slot>previous && items[i].slot<JSlots,"unordered hidden slot");
      previous=items[i].slot;
      for (int j=0;j<JCols;++j) x[i][j]=std::clamp((items[i].x[j]-mean[j])*inverse[j],-6.f,6.f);
    }
    std::vector<Row> out(items.size());
    for (const auto& net:nets) {
      const auto q=net.forward(items,x,base);
      for (size_t i=0;i<items.size();++i) for (int r=0;r<RankCount;++r) out[i][r]+=q[i][r]/JE;
    }
    for (size_t i=0;i<items.size();++i) {
      const auto& row=out[i];
      expect_value(do1::mask(row)==do1::mask(base[i]) &&
                   std::abs(std::accumulate(row.begin(),row.end(),0.)-1)<1e-8,"posterior mass or support drift");
      for (double z:row) expect_value(z>=0 && std::isfinite(z),"nonfinite posterior");
    }
    return out;
  }
  void apply(Position& root,const JItems& items) const {
    std::vector<Row> base;
    for (const auto& item:items) base.push_back(root.at(item.node));
    const auto rows=predict(items,base);
    for (size_t i=0;i<items.size();++i) {
      const int n=items[i].node;
      root.p[root.board.id_at[n]]=rows[i];
      root.refresh(n);
    }
  }
};

struct JointPlayer {
  const FrozenParts& fp;
  const Belief3& champion;
  const JointModel& model;
  do1::Choice choose(const Seat& seat) const {
    Position root;
    const auto items=joint_root(fp,champion,seat,root);
    model.apply(root,items);
    const int v=seat.history.view.viewer;
    Search search{fp.policy.cfg,fp.policy.options,v,team_of(v),true};
    return search.choose(root);
  }
};
} // namespace hv2
