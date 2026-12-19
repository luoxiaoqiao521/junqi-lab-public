#pragma once
#include "activity.h"
#include <fstream>

namespace hv {
struct Forest {
  struct Node { int feature,left,right; double value; };
  std::vector<int> roots;
  std::vector<Node> nodes;
  uint64_t fingerprint=0;
  int features_count=0;
  bool enhanced() const { return features_count==width; }
  explicit Forest(const std::string& name,int expected=0) {
    if (name=="none") return;
    std::ifstream in("data/derived/hv1/"+name+".model",std::ios::binary);
    fingerprint=0xCBF29CE484222325ull;
    const auto read=[&](auto& item) {
      in.read(reinterpret_cast<char*>(&item),sizeof(item));
      expect_value(bool(in),"missing or incomplete residuals");
      fingerprint=fnv1a(&item,sizeof(item),fingerprint);
    };
    int magic,trees,count;
    read(magic); read(features_count); read(trees); read(count);
    expect_value(magic==0x48563131 && (expected ? features_count==expected : features_count==basic || features_count==width) && trees>0 && trees<=512 &&
                 count>=trees && count<=100000,"model header");
    roots.resize(trees); nodes.resize(count);
    for (int& r:roots) { read(r); expect_value(r>=0 && r<count,"invalid tree root"); }
    for (int i=0;i<count;++i) {
      auto& n=nodes[i];
      read(n.feature); read(n.left); read(n.right); read(n.value);
      expect_value(std::isfinite(n.value) && (n.feature==-1 ||
        (n.feature>=0 && n.feature<features_count && n.left>i && n.left<count && n.right>i && n.right<count)),
        "invalid split");
    }
    expect_value(in.peek()==std::char_traits<char>::eof(),"trailing model bytes");
  }
  template<size_t N> double score(const std::array<float,N>& x) const {
    expect_value(features_count<=int(N),"model width");
    double total=0;
    for (int r:roots) {
      const auto* n=&nodes[r];
      while (n->feature>=0) n=&nodes[x[n->feature]<=n->value ? n->left : n->right];
      total+=n->value;
    }
    return std::clamp(total,-5.,5.);
  }
};
} // namespace hv
