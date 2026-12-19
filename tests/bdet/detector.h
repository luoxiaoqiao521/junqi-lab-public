#pragma once
// BD1 deployment sketch: the bomb detector replaces L3's Bomb column of every hidden enemy piece in the root belief,
// rescales the other ranks, and re-runs constrain() per enemy seat (restoring that seat's rows if it fails).
// Model file: HV2 .model layout (magic 0x56325648, type 1 = trees, columns = bdet::kFeat), written by
// tests/bdet/fit.py export. Player side only: inputs are the View, its belief layers and the public Tracker.
#include "features.h"
#include <cmath>
#include <fstream>
#include <string>

namespace bdet {
struct Detector {
  struct Node { int feature,left,right; double value; };
  std::vector<int> roots;
  std::vector<Node> nodes;
  double bias=0;
  explicit Detector(const std::string& path) {
    std::ifstream in(path,std::ios::binary);
    const auto read=[&](auto& x){ in.read(reinterpret_cast<char*>(&x),sizeof(x)); expect_value(bool(in),"bomb model"); };
    int magic,type,cols,trees,count;
    read(magic); read(type); read(cols);
    expect_value(magic==0x56325648 && type==1 && cols==kFeat,"bomb model header");
    read(trees); read(count);
    expect_value(trees>0 && trees<=4096 && count>=trees && count<=2000000,"bomb tree header");
    roots.resize(trees); nodes.resize(count);
    for (int& r:roots) { read(r); expect_value(r>=0 && r<count,"bomb tree root"); }
    for (int i=0;i<count;++i) {
      auto& n=nodes[i];
      read(n.feature); read(n.left); read(n.right); read(n.value);
      expect_value(std::isfinite(n.value) && (n.feature==-1 || (n.feature>=0 && n.feature<kFeat && n.left>i &&
                   n.left<count && n.right>i && n.right<count)),"bomb tree split");
    }
    read(bias);
    expect_value(in.peek()==std::char_traits<char>::eof(),"trailing bomb model bytes");
  }
  double p(const float* x) const {
    double t=bias;
    for (int r:roots) {
      const Node* n=&nodes[r];
      while (n->feature>=0) n=&nodes[x[n->feature]<=n->value ? n->left : n->right];
      t+=n->value;
    }
    return 1./(1.+std::exp(-std::clamp(t,-12.,12.)));
  }
};

struct InjectStats { long long pieces=0,skipped=0,seats=0,constrain_fail=0; double shift=0; };

// root = L3 (a.root of the viewer); L2, L0 = the other two layers of the same decision. Only hidden enemy rows
// whose Bomb mass is strictly inside (0,1) are replaced: public exclusions and certainties are kept.
template<class Pos>
inline void inject(const Detector& det,const Observation& o,const Tracker& tr,Pos& root,const Pos& L2,const Pos& L0,
                   int ply,InjectStats& st) {
  const int v=o.viewer;
  const Pos L3=root;
  float f[kFeat];
  for (int e:{(v+1)%kSeats,(v+3)%kSeats}) {
    const auto saved=root.p;
    bool changed=false;
    for (int n=0;n<kNodes;++n) {
      if (o.seat_at(n)!=e || o.rank_at(n)!=Unknown) continue;
      auto& row=root.p[root.board.id_at[n]];
      const double b=row[Bomb];
      if (!(b>0 && b<1)) { ++st.skipped; continue; }
      features(o,tr,L3,L2,L0,n,ply,f);
      const double q=std::clamp(det.p(f),1e-4,1.-1e-4);
      for (int k=0;k<RankCount;++k) if (k!=Bomb) row[k]*=(1.-q)/(1.-b);
      row[Bomb]=q;
      root.refresh(n);
      st.shift+=std::abs(q-b); ++st.pieces; changed=true;
    }
    if (!changed) continue;
    ++st.seats;
    try { root.constrain(e,false); }
    catch (const std::exception&) {
      ++st.constrain_fail;
      root.p=saved;
      for (int n=0;n<kNodes;++n) if (root.board.seat_at[n]==e) root.refresh(n);
    }
  }
}
} // namespace bdet
