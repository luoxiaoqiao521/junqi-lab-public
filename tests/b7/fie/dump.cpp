// Adapted from c6h joint_dump. Only this referee translation unit sees the labels.
#include "raw.h"
#include "../../hv2/record.h"
#include <future>
#include <cstring>
#include <iomanip>

namespace b7 {
using Labels=std::array<int8_t,75>;
struct Sample { Root x; Labels y; int ply,viewer; };
struct Game { std::vector<Sample> rows; std::vector<Event> events; };
using Key=std::array<int,5>;
constexpr int Stride=8;

Game replay(const Panel& panel,const FrozenParts& fp,const Belief3& b,const v5::Deal& deal,const Record& r,bool truncated) {
  State s;
  init_state(s,deal.ranks,deal.first,panel.cfg.rules);
  Trace trace;
  std::vector<Seat> seats;
  std::array<Own,4> start{};
  seats.reserve(4);
  for (int v=0;v<4;++v) {
    const auto o=observe(s,v,mode(true));
    start[v]=own_start(o);
    seats.emplace_back(o,true);
  }
  Game g;
  const size_t offset=mix_seed(93480121,r.index)%Stride;
  // In prefix mode moves[t] is absent. The state at t must still be exportable.
  for (size_t t=0;t<r.moves.size()+size_t(truncated);++t) {
    if (t%Stride==offset) {
      const int v=s.to_move;
      auto x=observe_root(seats[v],start[v],trace,fp,b);
      Labels y{};
      for (int i=0;i<75;++i) {
        const int id=absolute(i,v),label=deal.ranks[id/K][id%K];
        const auto& z=x.info[i];
        if (z[5]) expect_value((z[2]&(1<<label))!=0,"incompatible live or casualty mask");
        if (z[0]>=0 && z[4]<0) {
          expect_value(s.rank_at[z[0]]==label && x.live[i][label]>0,"hidden label alignment");
        }
        y[i]=int8_t(label);
      }
      g.rows.push_back({std::move(x),y,int(t),v});
    }
    if (t==r.moves.size()) break;
    const Move m=r.moves[t];
    expect_value(s.result==Result::Ongoing && is_legal(s,m),"invalid replay");
    const auto e=step(s,m,panel.cfg.rules);
    for (int j=0;j<4;++j) seats[j].advance(observe(s,j,mode(true)),e.move,e.outcome,fp.policy);
    trace.advance(seats[0].history.view,e.move,e.outcome);
  }
  if (!truncated) expect_value(int(s.result)==r.result,"record result mismatch");
  g.events=std::move(trace.events);
  return g;
}

// B9 (tests/b9/DUMP_SPEC.md): v2 league records (tests/fw1/arena.cpp Rec, data/derived/fw1/<dir>). Layouts are
// rebuilt as arena.cpp extract does: the deal, with library rows panel.rows[ids[s]] where ids[s] >= 0.
bool league(const std::string& group) { return group=="lc1"; }
Record load_v2(const std::string& group,int id,v5::Deal& deal,const Panel& p,std::array<int,4>& player) {
  const auto path="data/derived/fw1/"+group+"/g-"+std::to_string(id)+".bin";
  std::ifstream in(path,std::ios::binary);
  int h[15]{};
  in.read(reinterpret_cast<char*>(h),sizeof(h));
  expect_value(bool(in) && h[0]==2 && h[1]==1 && h[3]==id && h[4]>0 && h[14]>=0,"v2 record header");
  std::vector<int> explored(static_cast<size_t>(h[14]));
  in.read(reinterpret_cast<char*>(explored.data()),std::streamsize(explored.size()*sizeof(int)));
  Record r{1,h[2],h[3],h[4],{}};
  for (Move m;in.read(reinterpret_cast<char*>(&m),sizeof(m));) r.moves.push_back(m);
  expect_value(in.eof() && !r.moves.empty() &&
               std::filesystem::file_size(path)==sizeof(h)+explored.size()*sizeof(int)+r.moves.size()*sizeof(Move),
               "v2 record body");
  deal=p.deal(r.split,r.index);
  for (int s=0;s<4;++s) {
    player[s]=h[10+s];
    if (h[6+s]>=0) {
      expect_value(h[6+s]<int(p.rows.size()),"v2 layout id");
      std::copy(p.rows[h[6+s]].begin(),p.rows[h[6+s]].end(),deal.ranks[s]);
    }
  }
  return r;
}

Game collect(const Panel& p,const FrozenParts& fp,const Belief3& b,const std::string& group,int id,bool check,
             std::array<int,4>& player) {
  Record r;
  v5::Deal deal;
  if (league(group)) r=load_v2(group,id,deal,p,player);
  else {
    const auto path=Record::path(group,1,id);
    r=Record::load(path);
    expect_value(r.dark==1 && r.split==(group=="j0" ? 0 : 1) && r.index==id &&
                 std::filesystem::file_size(path)==20+r.moves.size()*sizeof(Move),"record schema");
    deal=p.deal(r.split,r.index);
    player={-1,-1,-1,-1};
  }
  auto full=replay(p,fp,b,deal,r,false);
  expect_value(!full.rows.empty(),"empty game");
  if (check) {
    const auto& row=full.rows[full.rows.size()*2/3];
    r.moves.resize(size_t(row.ply)); r.result=0;
    auto prefix=replay(p,fp,b,deal,r,true);
    const auto& last=prefix.rows.back();
    expect_value(row.ply==last.ply && row.viewer==last.viewer && row.ply>0 &&
                 !std::memcmp(&row.x,&last.x,sizeof(Root)) && prefix.events.size()==size_t(row.ply) &&
                 !std::memcmp(full.events.data(),prefix.events.data(),sizeof(Event)*prefix.events.size()),
                 "non-causal features or event prefix");
  }
  return full;
}

template<class T> void write(std::ofstream& f,const T& v) {
  f.write(reinterpret_cast<const char*>(&v),sizeof(T));
}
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
    for (int m=0;m<kNodes;++m) {
      write(out,int16_t(dist.piece[n][m])); write(out,int16_t(dist.engineer[n][m]));
    }
  }
  for (int c:kRankCount) write(out,int16_t(c));
  out.close(); expect_value(bool(out),"geometry stream");
}

int run(int argc,char** argv) {
  expect_value(argc==7,"model prefix group begin end workers");
  const std::string prefix=argv[2],group=argv[3];
  const int first=std::stoi(argv[4]),end=std::stoi(argv[5]),workers=std::stoi(argv[6]);
  expect_value(end>first && workers>=1 && workers<=32 && ((group=="j0" && first>=9400 && end<=14400) ||
    (group=="h5" && first>=2400 && end<=2800) || (group=="h6" && first>=4400 && end<=4800) ||
    (group=="lc1" && first>=50000 && end<=60000)),"split range");
  const Panel panel;
  const FrozenParts fp(panel,true);
  const Belief3 champ(argv[1],0.);
  auto xf=create(prefix+".x"),yf=create(prefix+".y"),kf=create(prefix+".keys"),ef=create(prefix+".events");
  std::ofstream pf;
  if (league(group)) pf=create(prefix+".players");  // int8[4] player codes per game (B9 weighting/filtering)
  geometry(prefix);
  int total=0,labels=0,third[3]{},missing=0,offset=0,err=0;
  double loss=0,hand=0,byroot=0;
  int valid=0;
  // Ordered bounded batches prevent the first slow game from buffering the full panel.
  // League directories can have gaps (generator batches stopped mid-way): only existing records are dumped.
  std::vector<int> ids;
  for (int j=first;j<end;++j)
    if (!league(group) || std::filesystem::exists("data/derived/fw1/"+group+"/g-"+std::to_string(j)+".bin")) ids.push_back(j);
  expect_value(!ids.empty(),"no records in range");
  const int games=int(ids.size());
  for (int begin=0;begin<games;begin+=workers) {
    std::vector<std::future<Game>> jobs;
    std::vector<std::array<int,4>> players(size_t(std::min(begin+workers,games)-begin));
    for (int k=begin;k<std::min(begin+workers,games);++k)
      jobs.push_back(std::async(std::launch::async,[&,k]{return collect(panel,fp,champ,group,ids[size_t(k)],k==0,players[size_t(k-begin)]);}));
    for (int j=0;j<int(jobs.size());++j) {
      const auto game=jobs[j].get();
      if (pf.is_open()) for (int c:players[size_t(j)]) write(pf,int8_t(c));
      const int length=int(game.events.size());
      int seen=0;
      for (const auto& e:game.events) write(ef,e);
      for (const auto& row:game.rows) {
        write(xf,row.x); write(yf,row.y);
        write(kf,Key{ids[size_t(begin+j)],row.ply,row.viewer,length,offset});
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
      offset+=length;
    }
  }
  xf.close(); yf.close(); kf.close(); ef.close();
  if (pf.is_open()) { pf.close(); expect_value(bool(pf),"players stream"); }
  expect_value(xf && yf && kf && ef && labels && valid && third[0] && third[1] && third[2],"invalid dump");
  std::cout<<std::setprecision(12)<<"{\"games\":"<<games<<(league(group) ? ",\"skipped\":"+std::to_string(end-first-games) : std::string())<<",\"roots\":"<<total<<",\"pieces\":"<<labels
    <<",\"plies\":"<<offset<<",\"prefix\":true,\"move_bytes\":"<<sizeof(Move)<<",\"thirds\":["
    <<third[0]<<","<<third[1]<<","<<third[2]<<"],\"games_missing_third\":"<<missing
    <<",\"hv3\":"<<loss/labels<<",\"decision\":"<<byroot/valid<<",\"hv1\":"<<hand/labels
    <<",\"confident_errors\":"<<err<<"}\n";
  return 0;
}
} // namespace b7
int main(int argc,char** argv) {
  try { return b7::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<'\n'; return 1; }
}
