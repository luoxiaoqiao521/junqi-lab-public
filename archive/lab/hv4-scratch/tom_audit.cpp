// Diagnosis: "theory of mind" reply prediction. After a quiet move by seat o, predict the next mover's reply
// by running HV1's search from the next mover's seat on a position built from o's knowledge only: the
// opponent's pieces keep o's belief rows, o's team's pieces get public rows (what the opponent can know).
// Compares top-k hit rates with HV1's reply law on the same positions. Aggregates only.
// Usage: tom_audit <dir> <dark> <begin> <end> <workers>
#pragma warning(disable:4996)
#include "player.h"
#include "record.h"
#include <deque>
#include <filesystem>
#include <future>
#include <cstdlib>

namespace hv2 {
struct Hits { long long n=0,law1=0,law2=0,tom1=0,tom2=0,tom4=0,skipped=0; };

inline int rank_of(const std::vector<std::pair<Move,double>>& scored,Move target) {
  double t=-1e300; bool found=false;
  for (const auto& [m,s]:scored) if (m==target) { t=std::max(t,s); found=true; }
  if (!found) return 999;
  int better=0;
  for (const auto& [m,s]:scored) better+=s>t;
  return better;
}

// Most likely consistent ranks for one seat's pieces under our belief (greedy over (piece, rank) pairs by
// probability, within the expected count of each rank); falls back to the beliefs if infeasible.
inline void determinise(Position& view,int seat) {
  std::vector<int> nodes;
  Row expected{};
  for (int n=0;n<kNodes;++n) if (view.board.seat_at[n]==seat) {
    nodes.push_back(n);
    const auto& r=view.at(n);
    for (int q=0;q<RankCount;++q) expected[q]+=r[q];
  }
  std::array<int,RankCount> stock{};
  for (int q=0;q<RankCount;++q) stock[q]=int(std::lround(expected[q]));
  std::vector<std::tuple<double,int,int>> pairs;
  for (size_t i=0;i<nodes.size();++i) for (int q=0;q<RankCount;++q) if (view.at(nodes[i])[q]>0) pairs.push_back({view.at(nodes[i])[q],int(i),q});
  std::sort(pairs.begin(),pairs.end(),[](const auto& a,const auto& b){ return std::get<0>(a)>std::get<0>(b); });
  std::vector<int> rank(nodes.size(),-1);
  for (const auto& [pr,i,q]:pairs) if (rank[i]<0 && stock[q]>0) { rank[i]=q; --stock[q]; }
  for (size_t i=0;i<nodes.size();++i) if (rank[i]<0) {
    const auto& r=view.at(nodes[i]);
    rank[i]=int(std::max_element(r.begin(),r.end())-r.begin());
  }
  const auto saved=view.p;
  for (size_t i=0;i<nodes.size();++i) { Row one{}; one[rank[i]]=1; view.p[view.board.id_at[nodes[i]]]=one; view.refresh(nodes[i]); }
  try { view.constrain(seat,false); }
  catch (const std::exception&) { view.p=saved; for (int n:nodes) view.refresh(n); }
}

inline void one(Hits& h,const FrozenParts& fp,const Position& child,Move next,int o) {
  const ReplyLaw law(child,fp.policy.cfg,false,fp.policy.options.temp);
  std::vector<std::pair<Move,double>> lw;
  for (const auto& x:law.list) lw.push_back({x.action.move,x.action.weight});
  Position view=child;  // the opponent's view as o can model it
  const int mover=view.board.to_move;
  for (int n=0;n<kNodes;++n) {  // our team's pieces: what the opponent can know
    const int s=view.board.seat_at[n];
    if (s>=0 && team_of(s)==team_of(o)) { view.p[view.board.id_at[n]]=view.pub[view.board.id_at[n]]; view.refresh(n); }
  }
  if (std::getenv("TOM_ARGMAX")) determinise(view,mover);
  Search search{fp.policy.cfg,fp.policy.options,mover,team_of(mover),fp.dark};
  search.record_roots=true;
  do1::Choice best{};
  try { best=search.choose(view); } catch (const std::exception&) { ++h.skipped; return; }
  std::vector<std::pair<Move,double>> tw;  // the chosen move first, then deeper-searched before shallower
  for (const auto& r:search.roots_out) tw.push_back({r.move,(r.move==best.move ? 1e9 : 0.)+1e6*r.depth+r.score});
  const int lr=rank_of(lw,next),tr=rank_of(tw,next);
  ++h.n; h.law1+=lr<1; h.law2+=lr<2; h.tom1+=tr<1; h.tom2+=tr<2; h.tom4+=tr<4;
}

inline Hits game(const Panel& panel,const FrozenParts& fp,const Record& r) {
  const auto d=panel.deal(r.split,r.index);
  State s;
  init_state(s,d.ranks,d.first,panel.cfg.rules);
  std::vector<Seat> seats;
  for (int j=0;j<kSeats;++j) seats.emplace_back(observe(s,j,mode(fp.dark)),fp.dark);
  Hits h;
  for (size_t t=0;t+1<r.moves.size() && s.result==Result::Ongoing;++t) {
    const int o=s.to_move;
    const Move m=r.moves[t];
    if (t%3==0 && s.seat_at[m.to]<0) {
      auto root=fp.root(seats[o].history,seats[o].trace);
      const auto br=do1::contacts(root,do1::Action{m,all_evidence_ranks,1.},panel.cfg.rules);
      if (br.size()==1) do2::expand(root,m,br.front(),panel.cfg.rules,[&](const Position& child,double) {
        if (child.board.result==Result::Ongoing && child.board.seat_at[r.moves[t+1].from]==child.board.to_move)
          one(h,fp,child,r.moves[t+1],o);
      });
    }
    const auto e=step(s,m,panel.cfg.rules);
    for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(fp.dark)),e.move,e.outcome,fp.policy);
  }
  return h;
}

int run(int argc,char** argv) {
  expect_value(argc==6,"dir dark begin end workers");
  const Panel panel;
  const bool dark=std::stoi(argv[2])!=0;
  const FrozenParts fp(panel,dark);
  std::deque<std::future<Hits>> active;
  int next=std::stoi(argv[3]);
  const int end=std::stoi(argv[4]),workers=std::stoi(argv[5]);
  Hits t;
  while (true) {
    while (int(active.size())<workers && next<end) {
      const auto file=Record::path(argv[1],dark,next++);
      if (std::filesystem::exists(file)) active.push_back(std::async(std::launch::async,[&,file] { return game(panel,fp,Record::load(file)); }));
    }
    if (active.empty()) break;
    const auto h=active.front().get();
    active.pop_front();
    t.n+=h.n; t.skipped+=h.skipped; t.law1+=h.law1; t.law2+=h.law2; t.tom1+=h.tom1; t.tom2+=h.tom2; t.tom4+=h.tom4;
  }
  const double n=double(std::max(1LL,t.n));
  std::cout<<"{\"positions\":"<<t.n<<",\"law_top1\":"<<t.law1/n<<",\"law_top2\":"<<t.law2/n<<",\"tom_top1\":"<<t.tom1/n
           <<",\"tom_top2\":"<<t.tom2/n<<",\"tom_top4\":"<<t.tom4/n<<",\"skipped\":"<<t.skipped<<"}"<<std::endl;
  return 0;
}
} // namespace hv2

int main(int argc,char** argv) {
  try { return hv2::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
