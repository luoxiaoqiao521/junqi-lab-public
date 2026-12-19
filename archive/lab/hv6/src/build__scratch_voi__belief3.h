#pragma once
// HV3 root belief: a multiclass residual over HV1's root posterior, using the
// piece's public trace and seat-relative context, then a per-seat Sinkhorn
// projection to the counts HV1's posterior expects. Inputs are the viewer's
// own History and Activity only; it runs once per decision at the root.
#include "frozen_parts.h"

namespace hv2 {
constexpr int kCols=160;
using ProbeRow=std::array<float,kCols>;

inline float pct(const std::vector<double>& xs,double x) {
  if (xs.size()<2) return .5f;
  int below=0;
  for (double y:xs) below+=y<x;
  return float(below)/float(xs.size()-1);
}

// Column 0 (game) and 4 (label) are left for the referee-side dumper.
inline ProbeRow piece_features(const History& h,const Activity& trace,const Position& root,const Position& prior,
                               int n,int rel,bool dark,const std::vector<int>& peers) {
  const auto& v=h.view;
  const auto& t=trace.at[n];
  ProbeRow f{};
  int k=0;
  auto put=[&](double x) { f[k++]=float(x); };
  put(0); put(v.ply); put(v.viewer); put(rel); put(0); put(dark);
  for (int r=0;r<RankCount;++r) put(root.at(n)[r]);
  for (int r=0;r<RankCount;++r) put(prior.at(n)[r]);
  const double turns=std::max(t.moves,1);
  for (double x:{double(t.moves),double(t.hits),double(t.defences),double(t.first),
                 double(t.last<0 ? -1 : v.ply-t.last),double(t.waiting),t.attack_value,t.bomb,t.mine,t.threat,
                 t.delta,t.mobility/turns,double(t.quiet),t.surprise,t.attack_strength}) put(x);
  const int seat_of=v.seat_at(n),origin=h.shared.origin[n];
  const auto& now=Board::get().node(n);
  const auto& from=Board::get().node(origin>=0 ? origin : n);
  const auto& m=v5::detail::move_dist().piece;
  int distance=99;
  for (int e=team_of(seat_of)^1;e<kSeats;e+=2) for (int j=0;j<2;++j) distance=std::min(distance,int(m[n][bd1::hq(e,j)]));
  for (double x:{double(from.r),double(from.c),double(now.r),double(now.rail),double(now.kind),
                 double(now.seat==seat_of),double(distance),double(h.shared.moved[n])}) put(x);
  for (int r=Engineer;r<RankCount;++r) put(t.selection[r]+t.omission[r]);
  for (const Row* a:{&t.chosen,&t.regret,&t.gap,&t.missed,&t.high,&t.loss_law,&t.win_law,&t.support})
    for (int r=Engineer;r<RankCount;++r) put((*a)[r]);
  for (int r=0;r<RankCount;++r) put(t.defend[r]);
  std::vector<double> mv,av,hv,pm;
  double moved=0,oth[3]{},exp3[3]{};
  for (int q:peers) {
    const auto& u=trace.at[q];
    mv.push_back(u.moves); av.push_back(u.attack_value); hv.push_back(u.hits);
    pm.push_back(root.at(q)[Marshal]+root.at(q)[Corps]+root.at(q)[Division]);
    moved+=h.shared.moved[q];
    for (int j=0;j<3;++j) {
      exp3[j]+=root.at(q)[Division+j];
      if (q!=n) oth[j]=std::max(oth[j],root.at(q)[Division+j]);
    }
  }
  const double top=root.at(n)[Marshal]+root.at(n)[Corps]+root.at(n)[Division];
  for (double x:{double(peers.size()),moved,double(pct(mv,t.moves)),double(pct(av,t.attack_value)),
                 double(pct(hv,t.hits)),double(pct(pm,top)),exp3[0],exp3[1],exp3[2],oth[0],oth[1],oth[2]}) put(x);
  expect_value(k<=kCols-2,"probe width");
  f[kCols-2]=float(seat_of);
  return f;
}

// LightGBM multiclass trees, exported by probe_export.py; tree i scores class i % classes.
struct Multi {
  struct Node { int feature,left,right; double value; };
  int classes=0,features=0;
  std::vector<int> roots;
  std::vector<Node> nodes;
  explicit Multi(const std::string& file) {
    std::ifstream in(file,std::ios::binary);
    const auto read=[&](auto& item) {
      in.read(reinterpret_cast<char*>(&item),sizeof(item));
      expect_value(bool(in),"incomplete belief model");
    };
    int magic,trees,count;
    read(magic); read(classes); read(features); read(trees); read(count);
    expect_value(magic==0x33564842 && classes==RankCount && features>0 && trees%classes==0 && count>=trees,"belief model header");
    roots.resize(trees); nodes.resize(count);
    for (int& r:roots) { read(r); expect_value(r>=0 && r<count,"belief tree root"); }
    for (int i=0;i<count;++i) {
      auto& n=nodes[i];
      read(n.feature); read(n.left); read(n.right); read(n.value);
      expect_value(std::isfinite(n.value) && (n.feature==-1 ||
        (n.feature>=0 && n.feature<features && n.left>i && n.left<count && n.right>i && n.right<count)),"belief split");
    }
    expect_value(in.peek()==std::char_traits<char>::eof(),"trailing belief bytes");
  }
  Row raw(const std::vector<float>& x) const {
    Row out{};
    for (size_t i=0;i<roots.size();++i) {
      const auto* n=&nodes[roots[i]];
      while (n->feature>=0) n=&nodes[x[n->feature]<=n->value ? n->left : n->right];
      out[i%classes]+=n->value;
    }
    return out;
  }
};

inline std::vector<float> model_input(const ProbeRow& f) {
  std::vector<float> x{f[1],f[3]};
  x.insert(x.end(),f.begin()+6,f.begin()+158);
  return x;
}

struct Belief3 {
  Multi model;
  double keep;  // share of HV1's row kept, a floor against confident errors
  explicit Belief3(const std::string& file,double hv1_share) : model(file),keep(hv1_share) {}
  void apply(Position& root,const History& h,const Activity& trace,const Position& prior,bool dark) const {
    const auto& v=h.view;
    for (int s=0;s<kSeats;++s) {
      if (s==v.viewer || (!dark && s==(v.viewer^2))) continue;
#pragma warning(suppress:4996)
      static const char* only=std::getenv("HV3_SEATS");  // ablation: "enemy" or "partner"
      if (only && (std::string(only)=="enemy") != (team_of(s)!=team_of(v.viewer))) continue;
      std::vector<int> peers;
      for (int n=0;n<kNodes;++n) if (v.seat_at(n)==s && v.rank_at(n)==Unknown) peers.push_back(n);
      if (peers.empty()) continue;
      const auto saved=root.p;
      std::vector<Row> q;
      Row target{};
      for (int n:peers) {
        const auto& base=root.at(n);
        const auto f=piece_features(h,trace,root,prior,n,s==(v.viewer^2) ? 2 : 1,dark,peers);
        auto raw=model.raw(model_input(f));
        double hi=-1e300;
        for (int r=0;r<RankCount;++r) { raw[r]+=std::log(std::max(base[r],1e-4)); if (base[r]>0) hi=std::max(hi,raw[r]); }
        Row p{};
        double z=0;
        for (int r=0;r<RankCount;++r) if (base[r]>0) { p[r]=std::exp(raw[r]-hi); z+=p[r]; }
        for (double& x:p) x/=z;
        q.push_back(p);
        for (int r=0;r<RankCount;++r) target[r]+=base[r];
      }
      for (int it=0;it<12;++it) {
        Row col{};
        for (const auto& p:q) for (int r=0;r<RankCount;++r) col[r]+=p[r];
        for (auto& p:q) {
          double z=0;
          for (int r=0;r<RankCount;++r) if (col[r]>0) { p[r]*=target[r]/col[r]; z+=p[r]; }
          for (double& x:p) x/=z;
        }
      }
      for (size_t i=0;i<peers.size();++i) {
        auto& row=root.p[root.board.id_at[peers[i]]];
        for (int r=0;r<RankCount;++r) row[r]=row[r]>0 ? keep*row[r]+(1-keep)*q[i][r] : 0.;
        root.refresh(peers[i]);
      }
      try { root.constrain(s,false); }
      catch (const std::exception&) {
        for (int n:peers) { root.p[root.board.id_at[n]]=saved[root.board.id_at[n]]; root.refresh(n); }
      }
    }
  }
};
} // namespace hv2
