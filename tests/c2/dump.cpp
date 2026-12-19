// C2 double-open raw dump, adapted from tests/b7/fie/dump.cpp (same row
// layout, stride, causal-prefix check and summary). Only this referee
// translation unit sees labels. Usage: dump <b3-0.bin> <prefix> <group> <begin> <end> 32
#include "c2.h"
#include <future>
#include <cstring>
#include <iomanip>

namespace c2 {
using Labels=std::array<int8_t,75>;
struct Sample { Root x; Labels y; int ply,viewer; };
struct Game { std::vector<Sample> rows; std::vector<Event> events; int fallbacks=0; };
using Key=std::array<int,5>;
constexpr int Stride=8;
const auto Vis=mode(false);

Root observe_root(const View& v,const FrozenParts& fp,const Belief3& b) {
  Position p;
  const auto items=joint_root(fp,b,v,p);
  return features(v,v.own,v.path,p,items);
}

Game replay(const Panel& panel,const FrozenParts& fp,const Belief3& b,const Record& r,bool truncated) {
  const auto deal=panel.deal(r.split,r.index);
  State s;
  init_state(s,deal.ranks,deal.first,panel.cfg.rules);
  std::vector<View> seats;
  seats.reserve(4);
  for (int v=0;v<4;++v) seats.emplace_back(observe(s,v,Vis),false);
  Game g;
  const size_t offset=mix_seed(93480121,r.index)%Stride;
  for (size_t t=0;t<r.moves.size()+size_t(truncated);++t) {
    if (t%Stride==offset) {
      const int v=s.to_move;
      auto x=observe_root(seats[v],fp,b);
      Labels y{};
      for (int i=0;i<75;++i) {
        const int id=absolute(i,v),label=deal.ranks[id/K][id%K];
        const auto& z=x.info[i];
        if (z[5]) expect_value((z[2]&(1<<label))!=0,"incompatible live or casualty mask");
        if (z[0]>=0 && z[4]<0) {
          expect_value(i/K!=1,"double-open partner piece hidden");
          expect_value(s.rank_at[z[0]]==label && x.live[i][label]>0,"hidden label alignment");
        }
        if (z[0]>=0 && z[4]>=0) expect_value(z[4]==label,"visible label");
        y[i]=int8_t(label);
      }
      g.rows.push_back({std::move(x),y,int(t),v});
    }
    if (t==r.moves.size()) break;
    const Move m=r.moves[t];
    expect_value(s.result==Result::Ongoing && is_legal(s,m),"invalid replay");
    const auto e=step(s,m,panel.cfg.rules);
    for (int j=0;j<4;++j) seats[j].advance(observe(s,j,Vis),e.move,e.outcome,fp.policy);
  }
  if (!truncated) expect_value(int(s.result)==r.result,"record result mismatch");
  g.events=seats[0].path.events;
  for (int j=1;j<4;++j) expect_value(seats[j].path.events==g.events,"public tape differs by viewer");
  return g;
}

int split_of(const std::string& group) { return group=="g3" ? 0 : 1; }

Game collect(const Panel& p,const FrozenParts& fp,const Belief3& b,const std::string& group,int id,bool check) {
  const auto path=Record::path(group,0,id);
  auto r=Record::load(path);
  expect_value(r.dark==0 && r.split==split_of(group) && r.index==id &&
               std::filesystem::file_size(path)==20+r.moves.size()*sizeof(Move),"record schema");
  const int before=fallbacks;
  auto full=replay(p,fp,b,r,false);
  full.fallbacks=fallbacks-before;
  expect_value(!full.rows.empty(),"empty game");
  if (check) {
    const auto& row=full.rows[full.rows.size()*2/3];
    r.moves.resize(size_t(row.ply)); r.result=0;
    auto prefix=replay(p,fp,b,r,true);
    const auto& last=prefix.rows.back();
    expect_value(row.ply==last.ply && row.viewer==last.viewer && row.ply>0 &&
                 !std::memcmp(&row.x,&last.x,sizeof(Root)) && prefix.events.size()==size_t(row.ply) &&
                 !std::memcmp(full.events.data(),prefix.events.data(),sizeof(Event)*prefix.events.size()),
                 "non-causal features or event prefix");
  }
  return full;
}

template<class T> void write(std::ofstream& f,const T& v) { f.write(reinterpret_cast<const char*>(&v),sizeof(T)); }
std::ofstream create(const std::string& file) {
  expect_value(!std::filesystem::exists(file),"immutable dump exists");
  return std::ofstream(file,std::ios::binary);
}
void geometry(const std::string& prefix) {
  auto out=create(prefix+".geo");
  const auto& dist=v5::detail::move_dist();
  for (int n=0;n<kNodes;++n) {
    const auto& z=Board::get().node(n);
    std::array<int16_t,5> a{int16_t(z.seat),int16_t(z.r),int16_t(z.c),int16_t(z.kind),int16_t(z.rail)};
    write(out,a);
    for (int m=0;m<kNodes;++m) { write(out,int16_t(dist.piece[n][m])); write(out,int16_t(dist.engineer[n][m])); }
  }
  for (int c:kRankCount) write(out,int16_t(c));
  out.close(); expect_value(bool(out),"geometry stream");
}

int run(int argc,char** argv) {
  expect_value(argc==7,"model prefix group begin end workers");
  const std::string prefix=argv[2],group=argv[3];
  const int first=std::stoi(argv[4]),end=std::stoi(argv[5]),workers=std::stoi(argv[6]);
  // g3 = HV1 double-open self-play, split 0 (training + calibration); c2d = HV6 self-play dev, split 1.
  expect_value(end>first && workers==32 && ((group=="g3" && first>=3500 && end<=5500) ||
               (group=="c2d" && first>=13500 && end<=13900)),"split range");
  const Panel panel;
  const FrozenParts fp(panel,false);
  const Belief3 champ(argv[1],0.);
  auto xf=create(prefix+".x"),yf=create(prefix+".y"),kf=create(prefix+".keys"),ef=create(prefix+".events");
  geometry(prefix);
  int total=0,labels=0,third[3]{},missing=0,offset=0,err=0,b3_fallbacks=0;
  double loss=0,hand=0,byroot=0;
  int valid=0;
  for (int begin=first;begin<end;begin+=workers) {
    std::vector<std::future<Game>> jobs;
    for (int j=begin;j<std::min(begin+workers,end);++j)
      jobs.push_back(std::async(std::launch::async,[&,j]{return collect(panel,fp,champ,group,j,j==first);}));
    for (int j=0;j<int(jobs.size());++j) {
      const auto game=jobs[j].get();
      const int length=int(game.events.size());
      int seen=0;
      for (const auto& e:game.events) write(ef,e);
      for (const auto& row:game.rows) {
        write(xf,row.x); write(yf,row.y);
        write(kf,Key{begin+j,row.ply,row.viewer,length,offset});
        ++total;
        const int phase=row.ply*3/length;
        ++third[phase]; seen|=1<<phase;
        double a=0;
        int n=0;
        for (int i=0;i<75;++i) if (row.x.info[i][0]>=0 && row.x.info[i][4]<0) {
          const auto& z=row.x.live[i]; const int y=row.y[i];
          const auto best=std::max_element(z.begin(),z.begin()+12);
          err+=*best>.8f && int(best-z.begin())!=y;
          a-=std::log(double(z[y])); hand-=std::log(double(z[12+y]));
          ++n;
        }
        if (n) { loss+=a; labels+=n; byroot+=a/n; ++valid; }
      }
      missing+=seen!=7;
      b3_fallbacks+=game.fallbacks;
      offset+=length;
    }
  }
  xf.close(); yf.close(); kf.close(); ef.close();
  expect_value(xf && yf && kf && ef && labels && valid && third[0] && third[1] && third[2],"invalid dump");
  std::cout<<std::setprecision(12)<<"{\"games\":"<<end-first<<",\"roots\":"<<total<<",\"pieces\":"<<labels
    <<",\"plies\":"<<offset<<",\"prefix\":true,\"move_bytes\":"<<sizeof(Move)<<",\"thirds\":["
    <<third[0]<<","<<third[1]<<","<<third[2]<<"],\"games_missing_third\":"<<missing
    <<",\"hv3\":"<<loss/labels<<",\"decision\":"<<byroot/valid<<",\"hv1\":"<<hand/labels
    <<",\"confident_errors\":"<<err<<",\"b3_fallbacks\":"<<b3_fallbacks<<"}\n";
  return 0;
}
} // namespace c2
int main(int argc,char** argv) {
  try { return c2::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<'\n'; return 1; }
}
