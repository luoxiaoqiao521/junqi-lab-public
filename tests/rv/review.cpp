// Game review extractor (copy session, local only). Replays finished records through the rules core and writes,
// per game, every collision (true ranks), elimination, flag reveal and the team material curve to a PRIVATE JSONL
// file (local build/, never committed or shown in reports). Stdout carries public-level summaries only (no ranks).
// Usage: review <private_out.jsonl> <kind:dir:begin:end>...   kind = fw1 (v2 records, four-dark) | hv2 (v1 records)
#include "../hv1/panel.h"
#include "../hv2/record.h"
#include "../../sim/header.h"
#include <filesystem>

namespace rv {
using namespace hv;

struct Game { int dark=1,split=0,index=0,result=0,mode=0; std::array<int,4> ids{-1,-1,-1,-1},player{}; std::vector<Move> moves; };

inline Game load_v2(const std::string& file) {
  std::ifstream in(file,std::ios::binary);
  int h[15]{};
  in.read(reinterpret_cast<char*>(h),sizeof(h));
  expect_value(bool(in) && h[0]==2 && h[4]>0,"v2 header");
  Game g;
  g.dark=h[1]; g.split=h[2]; g.index=h[3]; g.result=h[4]; g.mode=h[5];
  for (int k=0;k<4;++k) { g.ids[k]=h[6+k]; g.player[k]=h[10+k]; }
  std::vector<int> explored(h[14]);
  in.read(reinterpret_cast<char*>(explored.data()),std::streamsize(explored.size()*sizeof(int)));
  for (Move m;in.read(reinterpret_cast<char*>(&m),sizeof(m));) g.moves.push_back(m);
  return g;
}

inline const char* end_name(EndReason e) {
  switch (e) {
    case EndReason::TeamEliminated: return "team_eliminated";
    case EndReason::NoProgressDraw: return "no_progress_draw";
    case EndReason::SimultaneousExhaustion: return "simultaneous_exhaustion";
    case EndReason::NoLegalActions: return "no_legal_actions";
    case EndReason::PlyCap: return "ply_cap";
    default: return "none";
  }
}

void review(const Panel& panel,const Game& g,std::ofstream& priv) {
  const auto d=panel.deal(g.split,g.index);
  int8_t ranks[kSeats][kPiecesPerSeat];
  for (int s=0;s<kSeats;++s) {
    if (g.ids[s]<0) std::copy(d.ranks[s],d.ranks[s]+kPiecesPerSeat,ranks[s]);
    else std::copy(panel.rows[g.ids[s]].begin(),panel.rows[g.ids[s]].end(),ranks[s]);
  }
  const auto& cfg=panel.cfg;
  const auto& val=cfg.value.values;
  State s;
  init_state(s,ranks,d.first,cfg.rules);
  auto material=[&](int team) {
    double m=0;
    for (int id=0;id<kPieces;++id) if (s.alive[id] && team_of(id/kPiecesPerSeat)==team) m+=val[s.rank_of[id]];
    return m;
  };
  std::ostringstream ev,curve,pub;
  int collisions=0;
  std::vector<int> elim_ply,flag_ply,marshal_ply;
  EndReason end=EndReason::None;
  double diff_at[4]={0,0,0,0};
  const int marks[3]={40,100,180};
  curve<<"[["<<0<<','<<material(0)<<','<<material(1)<<"]";
  for (size_t t=0;t<g.moves.size();++t) {
    const auto m=g.moves[t];
    expect_value(s.result==Result::Ongoing && is_legal(s,m),"record replay");
    const int mover=s.to_move;
    const int def_seat=s.seat_at[m.to];
    const int ar=s.rank_at[m.from],dr=def_seat>=0 ? s.rank_at[m.to] : -1;
    const auto e=step(s,m,cfg.rules);
    if (def_seat>=0) {
      ++collisions;
      ev<<(collisions>1 ? "," : "")<<"{\"ply\":"<<t<<",\"seat\":"<<mover<<",\"def_seat\":"<<def_seat<<",\"a\":"<<ar
        <<",\"d\":"<<dr<<",\"out\":"<<int(e.outcome)<<"}";
      if (ar==Marshal && (e.outcome==Outcome::DefenderWins || e.outcome==Outcome::BothRemoved)) marshal_ply.push_back(int(t));
      if (dr==Marshal && (e.outcome==Outcome::AttackerWins || e.outcome==Outcome::BothRemoved)) marshal_ply.push_back(int(t));
    }
    for (int j=0;j<kSeats;++j) {
      if (e.eliminated_mask&(1u<<j)) elim_ply.push_back(int(t));
      if (e.revealed_mask&(1u<<j)) flag_ply.push_back(int(t));
    }
    if (e.end_reason!=EndReason::None) end=e.end_reason;
    for (int k=0;k<3;++k) if (int(t)+1==marks[k]) diff_at[k]=material(0)-material(1);
    if ((t+1)%10==0 || s.result!=Result::Ongoing) curve<<",["<<t+1<<','<<material(0)<<','<<material(1)<<"]";
  }
  expect_value(int(s.result)==g.result,"record result");
  diff_at[3]=material(0)-material(1);
  curve<<"]";
  auto list=[](const std::vector<int>& v) { std::ostringstream o; o<<'['; for (size_t i=0;i<v.size();++i) o<<(i?",":"")<<v[i]; o<<']'; return o.str(); };
  // private: full events (true ranks), layouts not written (ranks of collided pieces only)
  priv<<"{\"index\":"<<g.index<<",\"dark\":"<<g.dark<<",\"mode\":"<<g.mode<<",\"players\":["<<g.player[0]<<','
      <<g.player[1]<<','<<g.player[2]<<','<<g.player[3]<<"],\"first\":"<<d.first<<",\"result\":"<<g.result
      <<",\"end\":\""<<end_name(end)<<"\",\"plies\":"<<g.moves.size()<<",\"events\":["<<ev.str()<<"],\"curve\":"
      <<curve.str()<<",\"elim\":"<<list(elim_ply)<<",\"flag_reveal\":"<<list(flag_ply)<<",\"marshal_out\":"
      <<list(marshal_ply)<<"}\n";
  // public-level summary (no ranks)
  std::cout<<"{\"index\":"<<g.index<<",\"dark\":"<<g.dark<<",\"mode\":"<<g.mode<<",\"mixed\":"
    <<int(g.player[0]||g.player[1]||g.player[2]||g.player[3])<<",\"result\":"<<g.result<<",\"end\":\""<<end_name(end)
    <<"\",\"plies\":"<<g.moves.size()<<",\"collisions\":"<<collisions<<",\"elim\":"<<list(elim_ply)
    <<",\"flag_reveal\":"<<list(flag_ply)<<",\"diff\":["<<diff_at[0]<<','<<diff_at[1]<<','<<diff_at[2]<<','
    <<diff_at[3]<<"]}\n";
}

// Export one game as an MVP replay log (sim/header.h + sim/log.h frame_json, same as junqi.exe simulate writes),
// to open in web/index.html ("打开本机棋谱"). Rules/observation = the HV panel's files (tests/do1/plan.json).
void export_log(const Panel& panel,const Game& g,const std::string& file) {
  expect_value(!std::filesystem::exists(file),"log exists; choose a new path");
  const auto plan=parse_json(read_text("tests/do1/plan.json"));
  const auto rt=dump_json(parse_json(read_text(plan.at("rule_file").str().c_str())));
  const auto& rules=panel.cfg.rules;
  const auto ot=dump_json(parse_json(match_observation_config(read_text(plan.at("observation_file").str().c_str()),rules,mode(g.dark==1))));
  const auto d=panel.deal(g.split,g.index);
  int8_t ranks[kSeats][kPiecesPerSeat];
  for (int s=0;s<kSeats;++s) {
    if (g.ids[s]<0) std::copy(d.ranks[s],d.ranks[s]+kPiecesPerSeat,ranks[s]);
    else std::copy(panel.rows[g.ids[s]].begin(),panel.rows[g.ids[s]].end(),ranks[s]);
  }
  State s;
  init_state(s,ranks,d.first,rules);
  std::ofstream log(file,std::ios::binary);
  write_header(log,uint64_t(g.index),rules,rt,ot,d.first,ranks);  // policy field left default: moves come from the record
  const auto vis=mode(g.dark==1);
  log<<frame_json(s,nullptr,vis)<<'\n';
  for (const auto m:g.moves) {
    expect_value(s.result==Result::Ongoing && is_legal(s,m),"record replay");
    const auto e=step(s,m,rules);
    log<<frame_json(s,&e,vis,rules.eliminate_exhausted_movers)<<'\n';
  }
  expect_value(int(s.result)==g.result && bool(log),"export");
}
} // namespace rv
#include "behavior.h"
#include "marshal.h"

int main(int argc,char** argv) {
  try {
    using namespace rv;
    expect_value(argc>=3,"review <private_out> <kind:dir:begin:end>... | export <out_dir> <kind:dir:index>...");
    const Panel panel;
    if (std::string(argv[1])=="marshal") {  // marshal <name=kind:dir:begin:end[:mode]>...  mode 0/1 filters fw1 records
      for (int k=2;k<argc;++k) {
        const std::string arg=argv[k];
        const auto eq=arg.find('='); const auto name=arg.substr(0,eq),spec=arg.substr(eq+1);
        std::vector<std::string> f; { std::stringstream ss(spec); std::string x; while (std::getline(ss,x,':')) f.push_back(x); }
        const int b=std::stoi(f[2]),e=std::stoi(f[3]),want=f.size()>4 ? std::stoi(f[4]) : -1;
        MarshalStats tot;
        for (int i=b;i<e;++i) {
          Game g;
          if (f[0]=="fw1") { const auto file="data/derived/fw1/"+f[1]+"/g-"+std::to_string(i)+".bin";
            if (!std::filesystem::exists(file)) continue; g=load_v2(file); if (want>=0 && g.mode!=want) continue; }
          else { const auto file=hv2::Record::path(f[1],0,i); if (!std::filesystem::exists(file)) continue;
            const auto r=hv2::Record::load(file); g.dark=r.dark; g.split=r.split; g.index=r.index; g.result=r.result; g.moves=r.moves; }
          marshal_game(panel,g,tot);
        }
        emit_marshal(name,tot);
      }
      return 0;
    }
    if (std::string(argv[1])=="behavior") {  // behavior <name=kind:dir:begin:end>...
      for (int k=2;k<argc;++k) {
        const std::string arg=argv[k];
        const auto eq=arg.find('='); const auto name=arg.substr(0,eq),spec=arg.substr(eq+1);
        const auto p1=spec.find(':'),p2=spec.find(':',p1+1),p3=spec.find(':',p2+1);
        const auto kind=spec.substr(0,p1),dir=spec.substr(p1+1,p2-p1-1);
        const int b=std::stoi(spec.substr(p2+1,p3-p2-1)),e=std::stoi(spec.substr(p3+1));
        Beh tot;
        for (int i=b;i<e;++i) {
          Game g;
          if (kind=="fw1") { const auto f="data/derived/fw1/"+dir+"/g-"+std::to_string(i)+".bin";
            if (!std::filesystem::exists(f)) continue; g=load_v2(f); }
          else { const auto f=hv2::Record::path(dir,0,i); if (!std::filesystem::exists(f)) continue;
            const auto r=hv2::Record::load(f); g.dark=r.dark; g.split=r.split; g.index=r.index; g.result=r.result; g.moves=r.moves; }
          behavior(panel,g,tot);
        }
        emit(name,tot);
      }
      return 0;
    }
    if (std::string(argv[1])=="export") {
      for (int k=3;k<argc;++k) {
        const std::string spec=argv[k];
        const auto p1=spec.find(':'),p2=spec.find(':',p1+1);
        const auto kind=spec.substr(0,p1),dir=spec.substr(p1+1,p2-p1-1);
        const int i=std::stoi(spec.substr(p2+1));
        Game g;
        if (kind=="fw1") g=load_v2("data/derived/fw1/"+dir+"/g-"+std::to_string(i)+".bin");
        else { const auto r=hv2::Record::load(hv2::Record::path(dir,0,i));
               g.dark=r.dark; g.split=r.split; g.index=r.index; g.result=r.result; g.moves=r.moves; }
        const auto out=std::string(argv[2])+"/"+(g.dark ? "four-dark-" : "dual-")+std::to_string(i)+".jsonl";
        export_log(panel,g,out);
        std::cout<<out<<std::endl;
      }
      return 0;
    }
    std::ofstream priv(argv[1]);
    for (int k=2;k<argc;++k) {
      const std::string spec=argv[k];
      const auto p1=spec.find(':'),p2=spec.find(':',p1+1),p3=spec.find(':',p2+1);
      const auto kind=spec.substr(0,p1),dir=spec.substr(p1+1,p2-p1-1);
      const int b=std::stoi(spec.substr(p2+1,p3-p2-1)),e=std::stoi(spec.substr(p3+1));
      for (int i=b;i<e;++i) {
        Game g;
        if (kind=="fw1") {
          const auto f="data/derived/fw1/"+dir+"/g-"+std::to_string(i)+".bin";
          if (!std::filesystem::exists(f)) continue;
          g=load_v2(f);
        } else {
          const auto f=hv2::Record::path(dir,0,i);
          if (!std::filesystem::exists(f)) continue;
          const auto r=hv2::Record::load(f);
          g.dark=r.dark; g.split=r.split; g.index=r.index; g.result=r.result; g.moves=r.moves;
        }
        review(panel,g,priv);
      }
    }
    return 0;
  } catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
