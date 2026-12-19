#pragma once
// Learned flag-risk term. g(f) estimates the discounted risk that the team of
// perspective f loses a seat to a flag capture soon. The leaf term is
// k * (g(them) - g(us)) in HV1 evaluation units.
#include "features.h"
#include "frozen_parts.h"

namespace hv2 {
struct Value {
  struct Node { int feature,left,right; double value; };
  int type=0,hidden=0;
  std::vector<int> roots;
  std::vector<Node> nodes;
  std::vector<double> mean,scale,w1,b1,w2;
  double bias=0,k=0;
  uint64_t fingerprint=0xCBF29CE484222325ull;

  Value(const std::string& name,double weight) : k(weight) {
    std::ifstream in("data/derived/hv2/"+name+".model",std::ios::binary);
    const auto read=[&](auto& item) {
      in.read(reinterpret_cast<char*>(&item),sizeof(item));
      expect_value(bool(in),"incomplete value model");
      fingerprint=fnv1a(&item,sizeof(item),fingerprint);
    };
    const auto vec=[&](std::vector<double>& v,size_t n) { v.resize(n); for (auto& x:v) read(x); };
    int magic,columns;
    read(magic); read(type); read(columns);
    expect_value(magic==0x56325648 && columns==kFeatures && (type==1 || type==2),"value model header");
    if (type==1) load_trees(read);
    else {
      read(hidden);
      expect_value(hidden>0 && hidden<=256,"hidden width");
      vec(mean,kFeatures); vec(scale,kFeatures); vec(w1,size_t(hidden)*kFeatures); vec(b1,hidden); vec(w2,hidden);
    }
    read(bias);
    expect_value(in.peek()==std::char_traits<char>::eof() && std::isfinite(bias),"trailing value bytes");
  }
  template<class Read> void load_trees(Read& read) {
    int trees,count;
    read(trees); read(count);
    expect_value(trees>0 && trees<=1024 && count>=trees && count<=200000,"tree header");
    roots.resize(trees); nodes.resize(count);
    for (int& r:roots) { read(r); expect_value(r>=0 && r<count,"tree root"); }
    for (int i=0;i<count;++i) {
      auto& n=nodes[i];
      read(n.feature); read(n.left); read(n.right); read(n.value);
      expect_value(std::isfinite(n.value) && (n.feature==-1 || (n.feature>=0 && n.feature<kFeatures &&
                   n.left>i && n.left<count && n.right>i && n.right<count)),"tree split");
    }
  }
  double logit(const std::array<float,kFeatures>& x) const {
    double total=bias;
    if (type==1) {
      for (int r:roots) {
        const auto* n=&nodes[r];
        while (n->feature>=0) n=&nodes[x[n->feature]<=n->value ? n->left : n->right];
        total+=n->value;
      }
    } else {
      for (int h=0;h<hidden;++h) {
        double a=b1[h];
        const double* w=&w1[size_t(h)*kFeatures];
        for (int i=0;i<kFeatures;++i) a+=w[i]*((x[i]-mean[i])/scale[i]);
        total+=w2[h]*std::tanh(a);
      }
    }
    return std::clamp(total,-12.,12.);
  }
  double risk(const std::array<float,kFeatures>& x) const { return 1/(1+std::exp(-logit(x))); }
  double term(const Position& p,int team,int viewer,double hand,const Values& values) const {
    if (k==0) return 0;
    std::array<float,kFeatures> us,them;
    both_features(p,team,viewer,hand,values,us,them);
    return k*(risk(them)-risk(us));
  }
};
} // namespace hv2
