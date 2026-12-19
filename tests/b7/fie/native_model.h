#pragma once
#include "native_features.h"

namespace b7 {
using Hidden=JVec<Width>;
using Qkv=JVec<3*Width>;
using Activations=std::array<Hidden,Tokens>;

template<size_t In,size_t Out> struct Dense {
  JVec<In*Out> weights;
  JVec<Out> bias;
  void read(std::ifstream& f) { read_weight(f,weights); read_weight(f,bias); }
  JVec<Out> operator()(const JVec<In>& x) const {
    auto y=bias;
    add_layer(y,x,weights.data());
    return y;
  }
};

struct Norm {
  Hidden gain,bias;
  void read(std::ifstream& f) { read_weight(f,gain); read_weight(f,bias); }
  Hidden operator()(const Hidden& x) const {
    const double mean=std::accumulate(x.begin(),x.end(),0.)/Width;
    double variance=0;
    for (float a:x) variance+=(a-mean)*(a-mean);
    const float inv=float(1./std::sqrt(variance/Width+1e-5));
    Hidden y{};
    for (int j=0;j<Width;++j) y[j]=(x[j]-float(mean))*inv*gain[j]+bias[j];
    return y;
  }
};

template<size_t N> inline JVec<N> silu(JVec<N> x) {
  for (float& v:x) v/=1.f+std::exp(-v);
  return x;
}

inline Hidden attend(const std::array<Qkv,Tokens>& qkv,const JVec<Tokens>& edge,int i) {
  const auto& query=qkv[i];
  JVec<Tokens> score{};
  for (int j=0;j<Tokens;++j) {
    const auto& key=qkv[j];
    float dot=0.f;
    for (int k=0;k<Width;++k) dot+=query[k]*key[Width+k];
    score[j]=edge[j]+dot*.125f;
  }
  const float largest=*std::max_element(score.begin(),score.end());
  float mass=0;
  for (float& v:score) { v=std::exp(v-largest); mass+=v; }
  Hidden context{};
  for (int j=0;j<Tokens;++j) {
    const float x=score[j]/mass;
    for (int k=0;k<Width;++k) context[k]+=x*qkv[j][2*Width+k];
  }
  return context;
}

inline void balance(Rows& q,const Prob& stock,int first) {
  for (int it=0;it<Steps;++it) {
    Prob col{};
    for (int i=first;i<first+K;++i) for (int r=0;r<RankCount;++r) col[r]+=q[i][r];
    for (int r=0;r<RankCount;++r) col[r]=stock[r]/std::max(1e-20f,col[r]);
    for (int i=first;i<first+K;++i) {
      for (int r=0;r<RankCount;++r) q[i][r]*=col[r];
      const float z=sum_row(q[i]);
      expect_value(z>0.f && std::isfinite(z),"empty projected inventory");
      for (float& v:q[i]) v/=z;
    }
  }
}

struct Network {
  Dense<Dim,Width> first;
  Norm norm;
  Dense<Width,3*Width> qkv;
  Dense<Width,Width> context;
  Norm mid;
  Dense<Width,2*Width> up;
  Dense<2*Width,Width> down;
  Dense<Width,RankCount> head;
  void read(std::ifstream& f) {
    first.read(f); norm.read(f); qkv.read(f); context.read(f);
    mid.read(f); up.read(f); down.read(f); head.read(f);
  }
  Rows forward(const Inputs& x,const LogEdges& graph,const Rows& base,const Prob& stock) const {
    Activations z{};
    std::array<Qkv,Tokens> terms{};
    for (int i=0;i<Tokens;++i) {
      z[i]=silu(first(x[i]));
      terms[i]=qkv(norm(z[i]));
    }
    Rows q{};
    for (int i=0;i<Tokens;++i) {
      auto& a=z[i];
      const auto msg=context(attend(terms,graph[i],i));
      for (int k=0;k<Width;++k) a[k]+=msg[k];
      const auto update=down(silu(up(mid(a))));
      for (int k=0;k<Width;++k) a[k]+=update[k];
      const auto logits=head(a);
      for (int r=0;r<RankCount;++r) if (base[i][r]>0)
        q[i][r]=std::max(base[i][r],1e-30f)*std::exp(4.f*std::tanh(logits[r]*.25f));
      const float mass=sum_row(q[i]);
      expect_value(mass>0 && std::isfinite(mass),"invalid residual");
      for (float& v:q[i]) v/=mass;
    }
    for (int i=0;i<Tokens;i+=K) balance(q,stock,i);
    return q;
  }
};

struct Native {
  std::vector<Network> nets;
  Prob stock{};
  Input mean{},scale{};
  float temperature=0,keep=0;
  bool incumbent=false;
  explicit Native(const std::string& file) {
    std::ifstream in(file,std::ios::binary);
    std::array<int,9> h{};
    in.read(reinterpret_cast<char*>(h.data()),sizeof(h));
    const std::array<int,9> expected{0x37494642,1,h[2],Dim,Width,RankCount,Window,Steps,h[8]};
    expect_value(in && h==expected && h[2]>=1 && h[2]<=3 && (h[8]==0 || (h[8]==1 && h[2]==2)),"network header");
    incumbent=h[8]!=0;
    JVec<2> calibration{};
    read_weight(in,calibration);
    temperature=calibration[0]; keep=calibration[1];
    expect_value(temperature>0 && keep>=0 && keep<1,"wrong calibration");
    read_weight(in,stock); read_weight(in,mean); read_weight(in,scale);
    for (int r=0;r<RankCount;++r) expect_value(stock[r]==kRankCount[r],"wrong stock");
    for (float v:scale) expect_value(v>0,"normalization scale");
    nets.resize(h[2]);
    for (auto& net:nets) net.read(in);
    expect_value(in.peek()==std::char_traits<char>::eof(),"trailing network data");
  }
  Row calibrated(Prob q,const JFeatures& raw,const Prob& ref) const {
    float h=0;
    for (int r=0;r<RankCount;++r) if (ref[r]>0) {
      expect_value(q[r]>0 && std::isfinite(q[r]),"supported probability lost");
      q[r]=std::pow(q[r],1.f/temperature);
      h+=raw[RankCount+r];
    }
    const float z=sum_row(q);
    expect_value(h>0 && z>0 && std::isfinite(z),"empty calibration");
    Row row{};
    for (int r=0;r<RankCount;++r) if (ref[r]>0) {
      const float v=q[r]/z*(1.f-keep)+keep*(raw[RankCount+r]/h);
      row[r]=incumbent ? (2.f*v+ref[r])/3.f : v;
    }
    const double total=std::accumulate(row.begin(),row.end(),0.);
    expect_value(std::abs(total-1.)<1e-5,"posterior drift");
    for (auto& v:row) v/=total;
    return row;
  }
  void apply(Position& pos,const Root& root,const View& view) const {
    Inputs x{};
    LogEdges graph{};
    public_inputs(x,graph,root,view);
    for (auto& a:x) for (int j=0;j<Dim;++j) a[j]=std::clamp((a[j]-mean[j])*scale[j],-6.f,6.f);
    const auto base=rank_bases(root,stock);
    Rows q{};
    for (const auto& net:nets) {
      auto one=net.forward(x,graph,base,stock);
      for (int i=0;i<Tokens;++i) for (int r=0;r<RankCount;++r) q[i][r]+=one[i][r];
    }
    bool touched[kSeats]{};
    for (int i=0;i<Tokens;++i) if (hidden(root.info[i])) {
      for (float& v:q[i]) v/=float(nets.size());
      const int n=root.info[i][0],s=view.history.view.seat_at(n);
      auto& row=pos.p[pos.board.id_at[n]];
      const auto prior=do1::mask(row);
      row=calibrated(q[i],root.live[i],base[i]);
      expect_value(do1::mask(row)==prior,"posterior support changed");
      pos.refresh(n);
      touched[s]=true;
    }
    // No fallback is available here. A failure stops the whole worker.
    for (int s=0;s<kSeats;++s) if (touched[s]) pos.constrain(s,false);
    for (int i=0;i<Tokens;++i) if (hidden(root.info[i]))
      expect_value(do1::mask(pos.at(root.info[i][0]))==unsigned(root.info[i][2]),"constrain changed support");
  }
};

struct Candidate {
  const FrozenParts& fp;
  const Belief3& champ;
  const Native& net;
  void root(const View& v,Position& pos) const {
    const auto items=joint_root(fp,champ,v,pos);
    const auto data=features(v,v.own,v.path,pos,items);
    net.apply(pos,data,v);
    expect_value(fallbacks==0,"HV3 fallback in candidate");
  }
  do1::Choice choose(const View& v) const {
    Position pos;
    root(v,pos);
    const int seat=v.history.view.viewer;
    Search search{fp.policy.cfg,fp.policy.options,seat,team_of(seat),true};
    return search.choose(pos);
  }
};
} // namespace b7
