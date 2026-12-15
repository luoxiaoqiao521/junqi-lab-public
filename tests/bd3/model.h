#pragma once
#include "../bd2/projection.h"

namespace bd3 {
using namespace bd2;
struct Node { int feature,left,right; double value; };
struct Knot { double x,y; };
struct Curve {
  int dark,head,band;
  double scale;
  int count;
  const Knot* knots;

  double map(double p) const {
    double q=0;
    if (!count) q=1/(1+std::exp(-scale*std::log(p/(1-p))));
    else {
      const auto* hi=std::lower_bound(knots,knots+count,p,[](Knot a,double x){return a.x<x;});
      if (hi==knots) q=hi->y;
      else if (hi==knots+count) q=hi[-1].y;
      else {
        const auto& a=hi[-1];
        q=a.y+(hi->y-a.y)*(p-a.x)/(hi->x-a.x);
      }
    }
    return std::clamp(q,1e-6,1-1e-6);
  }
};

struct Forest {
  const Node* nodes;
  const int* roots;
  int count,width;
  double temperature;

  void score(const float* x,int k,double* p) const {
    std::fill_n(p,k,0.);
    for (int i=0;i<count;++i) {
      auto node=nodes[roots[i]];
      while (node.feature>=0) node=nodes[x[node.feature]<=node.value ? node.left : node.right];
      p[i%k]+=node.value;
    }
    for (int i=0;i<k;++i) p[i]=x[i]>0 ? p[i]+std::log(double(x[i])) : -INFINITY;
    const double best=*std::max_element(p,p+k);
    double sum=0;
    for (int i=0;i<k;++i) sum+=(p[i]=std::exp((p[i]-best)/temperature));
    expect_value(sum>0,"empty support");
    for (int i=0;i<k;++i) p[i]/=sum;
  }
};

using Output=std::array<std::vector<double>,Heads>;
constexpr int sizes[Heads]={Classes,RankCount,2};

struct Model {
  const Forest* forests;
  const Curve* curves;
  int count;
  double alpha;

  void calibrate(bool dark,int head,int k,double* p) const {
    const int top=int(std::max_element(p,p+k)-p);
    if (p[top]>=1) return;
    int band=p[top]>.7;
    if (band && head!=Headquarters) {
      if (top==(head==Attack ? int(BombHit) : int(Bomb))) band=2;
      if (top==(head==Attack ? int(FlagHit) : int(Flag))) band=3;
    }
    for (int i=0;i<count;++i) {
      const auto& c=curves[i];
      if (c.dark!=int(dark) || c.head!=head || c.band!=band) continue;
      const double q=c.map(p[top]);
      p[top]=0;
      double rest=0;
      for (int j=0;j<k;++j) rest+=p[j];
      expect_value(rest>0,"no residual probability");
      for (int j=0;j<k;++j) p[j]*=(1-q)/rest;
      p[top]=q;
      return;
    }
  }

  Output infer(Inputs& input,bool dark) const {
    Output result;
    for (int h=0;h<Heads;++h) {
      auto& rows=input.heads[h];
      const int k=sizes[h];
      expect_value(!rows.count() || rows.width==forests[h].width+metadata,"feature width");
      result[h].resize(size_t(k)*rows.count());
      for (int i=0;i<rows.count();++i)
        forests[h].score(rows.row(i)+metadata,k,result[h].data()+k*i);
    }
    for (const auto& group:input.stocks) ipf(group,result[Piece].data()+RankCount*group.offset);
    for (int h=0;h<Heads;++h) for (int i=0;i<input.heads[h].count();++i)
      calibrate(dark,h,sizes[h],result[h].data()+sizes[h]*i);
    for (const auto& group:input.stocks) ipf(group,result[Piece].data()+RankCount*group.offset);
    for (int h=0;h<Heads;++h) for (int i=0;i<input.heads[h].count();++i) {
      const float* base=input.heads[h].row(i)+metadata;
      double* p=result[h].data()+sizes[h]*i;
      double sum=0;
      for (int j=0;j<sizes[h];++j) sum+=base[j];
      for (int j=0;j<sizes[h];++j) p[j]=(1-alpha)*p[j]+alpha*base[j]/sum;
    }
    return result;
  }
};
}
