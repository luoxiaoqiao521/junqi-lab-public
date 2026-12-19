// JB arena. HV5 (B7 a01vote root belief + HV2 term v1-1-gbdt k 3022, cap
// B7_SEARCH_CAP) with in-tree rank-count conservation behind env JB=1.
// Referee side: only aggregates leave this program (no layouts, no ranks).
#include "../b7/fie/arena_checks.h"
#include "../hv2/search.h"
#include "search.h"
#include <cstdlib>
#include <mutex>

#ifndef B7_SEARCH_CAP
#error "B7_SEARCH_CAP is a compile argument"
#endif

namespace b7 {
// Verbatim from tests/b7/fie/term.cpp: the HV5 champion player.
struct WithTerm : Candidate {
  hv::Options options;
  hv2::Value term{"v1-1-gbdt",.01*3022};
  WithTerm(const FrozenParts& p,const Belief3& c,const Native& n)
    : Candidate{p,c,n},options(p.policy.options) {
    expect_value(p.dark && options.cap==1930 && options.depth==8 && options.width==2 &&
                 options.roots==18 && p.policy.cfg.nodes==65536,"full search profile");
    static_assert(B7_SEARCH_CAP>=100 && B7_SEARCH_CAP<5000);
    options.cap=B7_SEARCH_CAP;
    expect_value(term.type==1 && term.fingerprint==4661974933284045632ull,"not the HV2 four-dark value");
  }
  do1::Choice choose(const View& v) const {
    Position p;
    root(v,p);
    int s=v.history.view.viewer;
    expect_value(s==v.history.view.turn,"personal decision required");
    hv2::Search search{fp.policy.cfg,options,s,team_of(s),true,&term};
    return search.choose(p);
  }
};

// HV5 with the JB search copy. `on` false must equal WithTerm exactly.
struct Jb : WithTerm {
  bool on;
  Jb(const FrozenParts& p,const Belief3& c,const Native& n,bool conserve) : WithTerm(p,c,n),on(conserve) {}
  struct Out { do1::Choice x; long long conserved=0,tilts=0; };
  Out run(const View& v,bool conserve) const {
    Position p;
    root(v,p);
    int s=v.history.view.viewer;
    expect_value(s==v.history.view.turn,"personal decision required");
    jb::Search search{fp.policy.cfg,options,s,team_of(s),true,&term,conserve};
    Out o;
    o.x=search.choose(p);
    o.conserved=search.conserved; o.tilts=search.tilts;
    return o;
  }
  do1::Choice choose(const View& v) const { return run(v,on).x; }
};

inline bool env_jb() {
#pragma warning(suppress: 4996)
  const char* e=std::getenv("JB");
  expect_value(!e || std::string(e)=="1" || std::string(e)=="0","JB must be unset, 0 or 1");
  return e && std::string(e)=="1";
}

// ---------------------------------------------------------------- unit tests
struct Unit {
  long long children=0,streams=0,rescaled=0,dead=0,quiet=0,tilted=0;
  double resid=0,resid_off=0,tilt_resid=0,tilt_off=0;
  long long over=0;  // feasible seat-streams with residual > 1e-6
  long long clipped=0,tilt_clipped=0;
  double resid_clip=0;
  long long n2=0,ok2=0,ok3=0;  // non-clipped seat-streams; those within 1e-2; tilt children within 1e-2
  double spurious=0,spurious_off=0;
  void add(const Unit& u) {
    n2+=u.n2; ok2+=u.ok2; ok3+=u.ok3;
    spurious=std::max(spurious,u.spurious); spurious_off=std::max(spurious_off,u.spurious_off);
    children+=u.children; streams+=u.streams; rescaled+=u.rescaled; dead+=u.dead; quiet+=u.quiet; tilted+=u.tilted;
    resid=std::max(resid,u.resid); resid_off=std::max(resid_off,u.resid_off);
    tilt_resid=std::max(tilt_resid,u.tilt_resid); tilt_off=std::max(tilt_off,u.tilt_off); over+=u.over;
    clipped+=u.clipped; tilt_clipped+=u.tilt_clipped; resid_clip=std::max(resid_clip,u.resid_clip);
  }
};

inline double gap(const Row& a,const Row& b) {
  double g=0;
  for (int r=0;r<RankCount;++r) g=std::max(g,std::abs(a[r]-b[r]));
  return g;
}

// U1: the brief's example. One marshal over A/B/C at .2/.4/.4.
inline void synthetic(const Panel& panel) {
  const auto d=panel.deal(1,2400);
  State s;
  init_state(s,d.ranks,d.first,panel.cfg.rules);
  const int seat=1;
  std::vector<int> ids;
  for (int n=0;n<kNodes;++n) if (s.seat_at[n]==seat) ids.push_back(s.id_at[n]);
  expect_value(ids.size()==kPiecesPerSeat,"seat size");
  for (int tilt=0;tilt<2;++tilt) {
    std::array<Row,kPieces> rows{};
    for (int id:ids) rows[id]=do1::certain(Engineer);
    rows[ids[0]]={}; rows[ids[0]][Marshal]=.2; rows[ids[0]][Corps]=.8;
    for (int k:{1,2}) { rows[ids[k]]={}; rows[ids[k]][Marshal]=.4; rows[ids[k]][Corps]=.6; }
    const auto total=jb::column(rows,s,seat);
    Row a{};
    if (tilt) { a[Marshal]=.9; a[Corps]=.1; } else a[Corps]=1;
    rows[ids[0]]=a;
    const double before=rows[ids[1]][Marshal]+rows[ids[2]][Marshal];
    Row target=total;
    for (int r=0;r<RankCount;++r) target[r]-=a[r];
    expect_value(jb::rebalance(rows,s,seat,ids[0],target),"U1 no rescale");
    const double m=rows[ids[1]][Marshal]+rows[ids[2]][Marshal];
    const double want=tilt ? .1 : 1.;
    expect_value(std::abs(before-.8)<1e-12 && std::abs(m-want)<1e-9,"U1 marshal mass not conserved");
    expect_value(gap(jb::column(rows,s,seat),total)<1e-9,"U1 seat total");
    for (int k=3;k<kPiecesPerSeat;++k) expect_value(rows[ids[k]]==do1::certain(Engineer),"U1 point mass moved");
  }
}

inline Row with(const Row& col,const Row* extra) {
  Row t=col;
  if (extra) for (int r=0;r<RankCount;++r) t[r]+=(*extra)[r];
  return t;
}

// Diagnostic (stage diag): print a few failing seat-streams in detail.
inline bool dump_on=false;
inline std::atomic<long long> hist[2][5]{};
inline std::atomic<int> dumps{0};
inline std::mutex dump_lock;
inline void dump_row(const char* name,const Row& r) {
  std::cout<<",\""<<name<<"\":[";
  for (int k=0;k<RankCount;++k) std::cout<<(k ? "," : "")<<std::round(r[k]*1e4)/1e4;
  std::cout<<"]";
}
inline void dump(const Position& pos,const Position& child,const Position& fixed,int stream,int seat,int id,
                 const Row* dead,double on,int viewer,int result) {
  if (!dump_on || dumps.fetch_add(1)>=2) return;
  std::lock_guard<std::mutex> g(dump_lock);
  const auto& before=stream ? pos.pub : pos.p;
  const auto& c=stream ? child.pub : child.p;
  const auto& f=stream ? fixed.pub : fixed.p;
  const Row T=jb::column(before,pos.board,seat);
  const Row now=dead ? *dead : f[id];
  Row oc=jb::column(c,child.board,seat),of=jb::column(f,fixed.board,seat),tg{};
  Row support{},point{};
  int n=0;
  for (int node=0;node<kNodes;++node) if (fixed.board.seat_at[node]==seat && fixed.board.id_at[node]!=id) {
    ++n;
    const auto& r=f[fixed.board.id_at[node]];
    int bits=0;
    for (int k=0;k<RankCount;++k) if (r[k]>0) { support[k]+=1; ++bits; }
    if (bits==1) for (int k=0;k<RankCount;++k) if (r[k]>0) point[k]+=1;
  }
  for (int k=0;k<RankCount;++k) {
    if (!dead) { oc[k]-=c[id][k]; of[k]-=f[id][k]; }
    tg[k]=T[k]-now[k];
  }
  std::cout<<"{\"diag\":1,\"stream\":"<<stream<<",\"seat_rel\":"<<((seat-viewer+4)%4)<<",\"dead\":"<<int(dead!=nullptr)
    <<",\"result\":"<<result<<",\"rows\":"<<n<<",\"on\":"<<on;
  dump_row("T",T); dump_row("now",now); dump_row("target",tg); dump_row("others_child",oc);
  dump_row("others_fixed",of); dump_row("support",support); dump_row("point",point);
  std::cout<<"}"<<std::endl;
}

// U2 and U4: every branch child of every action at `pos`.
inline void check_children(const Jb& a,const Position& pos,Unit& u) {
  const auto& cfg=a.fp.policy.cfg;
  const auto& rules=cfg.rules;
  for (auto act:do1::actions(pos,false,cfg)) {
    const Move m=act.move;
    const int sa=pos.board.seat_at[m.from],sd=pos.board.seat_at[m.to];
    const int ida=pos.board.id_at[m.from],idd=sd>=0 ? pos.board.id_at[m.to] : -1;
    for (const auto& b:do1::contacts(pos,act,rules)) {
      do2::expand(pos,m,b,rules,[&](const Position& child,double) {
        Position fixed=child;
        const auto clip0=jb::infeasible;
        u.rescaled+=jb::conserve(pos,pos,act,b,fixed,rules);
        const bool clip=jb::infeasible!=clip0;
        u.clipped+=clip;
        ++u.children;
        for (int id=0;id<kPieces;++id) {
          const bool live=fixed.board.alive[id];
          expect_value(live==child.board.alive[id],"U alive drift");
          if (!live) continue;
          const int seat=id/kPiecesPerSeat;
          if (seat!=sa && seat!=sd) expect_value(fixed.p[id]==child.p[id] && fixed.pub[id]==child.pub[id],"U other seat touched");
          for (const Row* r:{&fixed.p[id],&fixed.pub[id]}) {
            double z=0;
            for (double x:*r) { expect_value(std::isfinite(x) && x>=0,"U bad value"); z+=x; }
            expect_value(std::abs(z-1)<1e-9,"U row sum");
          }
          expect_value(do1::mask(fixed.p[id])==do1::mask(child.p[id]) &&
                       do1::mask(fixed.pub[id])==do1::mask(child.pub[id]),"U support changed");
          expect_value(!(do1::mask(fixed.p[id])&~do1::mask(fixed.pub[id])),"U private outside public");
        }
        for (int stream=0;stream<2;++stream) {
          const auto& before=stream ? pos.pub : pos.p;
          const auto ev=jb::branch_rows(before[ida],sd>=0 ? &before[idd] : nullptr,act.route,b.seen,rules);
          for (int k=0;k<2;++k) {
            const int seat=k ? sd : sa,id=k ? idd : ida;
            if (seat<0 || fixed.board.out[seat]) continue;
            const Row* dead=nullptr;
            if (!fixed.board.alive[id]) {
              expect_value(k ? ev.d_ok : ev.a_ok,"U dead row");
              dead=k ? &ev.d : &ev.a;
              expect_value((*dead)[Flag]==0,"U flag on a dead piece of a live seat");
              ++u.dead;
            }
            const auto total=jb::column(before,pos.board,seat);
            const double on=gap(with(jb::column(stream ? fixed.pub : fixed.p,fixed.board,seat),dead),total);
            const double off=gap(with(jb::column(stream ? child.pub : child.p,child.board,seat),dead),total);
            ++u.streams;
            u.resid_off=std::max(u.resid_off,off);
            if (clip) { u.resid_clip=std::max(u.resid_clip,on); continue; }
            u.over+=on>1e-6;
            u.resid=std::max(u.resid,on);
            ++u.n2; u.ok2+=on<=1e-2;
            if (dump_on) {
              const Row T=jb::column(before,pos.board,seat);
              const auto& f=stream ? fixed.pub : fixed.p;
              const Row now=dead ? *dead : f[id];
              bool bound=false;
              for (int r=0;r<RankCount;++r) {
                int support=0,point=0;
                for (int node=0;node<kNodes;++node) if (fixed.board.seat_at[node]==seat && fixed.board.id_at[node]!=id) {
                  const auto& row=f[fixed.board.id_at[node]];
                  support+=row[r]>0; point+=row[r]==1;
                }
                const double t=T[r]-now[r];
                bound|=t<point-1e-9 || t>support+1e-9;
              }
              const int bin=on<=1e-6 ? 0 : on<=1e-3 ? 1 : on<=1e-2 ? 2 : on<=.05 ? 3 : 4;
              ++hist[bound][bin];
            }
            if (on>.05) dump(pos,child,fixed,stream,seat,id,dead,on,pos.board.to_move,int(b.seen.result));
          }
        }
      });
    }
  }
}

// U3: follow() with an informative tilt on a quiet move.
inline void check_tilt(const Jb& a,const Position& pos,Unit& u) {
  const auto& cfg=a.fp.policy.cfg;
  const auto& rules=cfg.rules;
  for (auto act:do1::actions(pos,false,cfg)) {
    const Move m=act.move;
    if (pos.board.seat_at[m.to]>=0) continue;
    const int id=pos.board.id_at[m.from],seat=pos.board.seat_at[m.from];
    Row cond=do1::routed(pos.p[id],act.route);
    for (int r=Division;r<RankCount;++r) cond[r]*=3;
    do1::normalize(cond,"U3 tilt");
    if (cond==pos.p[id]) continue;
    const auto total=jb::column(pos.p,pos.board,seat);
    Position parent=pos;
    parent.p[id]=cond;
    const auto clip0=jb::infeasible;
    jb::conserve_tilt(parent,id,cond,total);
    if (jb::infeasible!=clip0) { ++u.tilt_clipped; continue; }
    const auto branches=do1::contacts(parent,act,rules);
    expect_value(branches.size()==1,"U3 quiet branch");
    do2::expand(pos,m,branches[0],rules,[&](const Position& child,double) {
      Position fixed=child;
      const auto clip1=jb::infeasible;
      jb::conserve(pos,parent,act,branches[0],fixed,rules);
      if (jb::infeasible!=clip1) { ++u.tilt_clipped; return; }
      expect_value(gap(fixed.p[id],cond)<1e-12,"U3 mover row is not the conditional");
      const auto cp=jb::column(parent.p,parent.board,seat),cc=jb::column(fixed.p,fixed.board,seat);
      const double worst=std::max({gap(cp,total),gap(cc,total),gap(cp,cc)});
      u.tilt_resid=std::max(u.tilt_resid,worst);
      const auto co=jb::column(child.p,child.board,seat);
      u.tilt_off=std::max(u.tilt_off,gap(co,total));
      // Immediate material change of the quiet move (seat material, parent vs child).
      double vp=0,vc=0,vo=0,vt=0;
      for (int r=0;r<RankCount;++r) {
        vp+=cp[r]*cfg.value.values[r]; vc+=cc[r]*cfg.value.values[r];
        vo+=co[r]*cfg.value.values[r]; vt+=total[r]*cfg.value.values[r];
      }
      u.spurious=std::max(u.spurious,std::abs(vp-vc));
      u.spurious_off=std::max(u.spurious_off,std::abs(vt-vo));
      u.ok3+=worst<=1e-2;
      ++u.tilted;
    });
    if (u.tilted>=3) return;
  }
}

inline int unit(const Panel& panel,const Jb& a) {
  synthetic(panel);
  const auto rows=parallel<Unit>(40,[&](int i) {
    Unit u;
    Replay g(panel,a.fp.policy,2650+i);
    const auto& v=g.seek(int((1+i%3)*g.tape.moves.size()/4));
    Position root;
    a.root(v,root);
    const auto saved=root;
    check_children(a,root,u);
    // Enemy or partner to move: children of the viewer's quiet moves.
    int taken=0;
    for (auto act:do1::actions(root,false,a.fp.policy.cfg)) {
      if (taken>=2 || root.board.seat_at[act.move.to]>=0) continue;
      const auto b=do1::contacts(root,act,a.fp.policy.cfg.rules);
      do2::expand(root,act.move,b[0],a.fp.policy.cfg.rules,[&](const Position& child,double) {
        if (child.board.result!=Result::Ongoing) return;
        check_children(a,child,u);
        check_tilt(a,child,u);
        ++taken;
      });
    }
    // U5: the root is never modified by the conserving search.
    int s=v.history.view.viewer;
    jb::Search search{a.fp.policy.cfg,a.options,s,team_of(s),true,&a.term,true};
    search.choose(root);
    expect_value(root.p==saved.p && root.pub==saved.pub,"U5 root modified");
    Position again;
    a.root(v,again);
    expect_value(again.p==saved.p && again.pub==saved.pub,"U5 root not reproducible");
    return u;
  });
  Unit t;
  for (const auto& u:rows) t.add(u);
  expect_value(t.tilted>0 && t.dead>0 && t.streams>0,"U coverage");
  // Criteria fixed before the jb4 run (LEDGER): 8 Sinkhorn rounds give approximate
  // conservation; >= 99% of non-clipped seat-streams and tilt children within 1e-2.
  const bool u2=t.ok2>=.99*t.n2,u3=t.ok3>=.99*t.tilted;
  std::cout<<std::setprecision(6)<<"{\"stage\":\"unit\",\"u1\":\"pass\",\"positions\":40,\"children\":"<<t.children
    <<",\"seat_streams\":"<<t.streams<<",\"rescaled\":"<<t.rescaled<<",\"dead_rows\":"<<t.dead
    <<",\"max_residual_on\":"<<t.resid<<",\"over_1e-6\":"<<t.over<<",\"max_residual_off\":"<<t.resid_off
    <<",\"clipped_children\":"<<t.clipped<<",\"max_residual_clipped\":"<<t.resid_clip
    <<",\"tilts\":"<<t.tilted<<",\"tilts_clipped\":"<<t.tilt_clipped<<",\"tilt_residual_on\":"<<t.tilt_resid
    <<",\"tilt_residual_off\":"<<t.tilt_off<<",\"nonclipped_streams\":"<<t.n2<<",\"within_1e-2\":"<<t.ok2
    <<",\"tilts_within_1e-2\":"<<t.ok3<<",\"spurious_material_on\":"<<t.spurious<<",\"spurious_material_off\":"<<t.spurious_off
    <<",\"u2\":"<<(u2 ? "\"pass\"" : "\"fail\"")<<",\"u3\":"<<(u3 ? "\"pass\"" : "\"fail\"")
    <<",\"support_subset\":\"pass\",\"root_unchanged\":\"pass\"}"<<std::endl;
  expect_value(u2,"U2 conservation at settlement");
  expect_value(u3,"U3 conservation through follow");
  return 0;
}

// ---------------------------------------------------------------- parity
struct Par { long long nodes=0; int changed=0,n=0; long long conserved=0; };
inline int parity(const Panel& panel,const Jb& a) {
  // (a) the champion's own activation decisions: HV5 total nodes and
  // changes against the recorded HV3 move must match the champion binary.
  const auto act=parallel<Par>(64,[&](int i) {
    Replay g(panel,a.fp.policy,2400+i);
    Par p;
    for (int k=0;k<4;++k) {
      const int ply=(2*k+1)*int(g.tape.moves.size())/8;
      const auto& v=g.seek(ply);
      const auto x=a.WithTerm::choose(v);
      const auto y=a.run(v,false);
      expect_value(identical(x,y.x) && y.conserved==0 && y.tilts==0,"JB off differs from HV5");
      p.nodes+=x.nodes; p.changed+=!(x.move==g.tape.moves[ply]); ++p.n;
    }
    return p;
  });
  // (b) other recorded positions, three plies per game.
  const auto more=parallel<Par>(150,[&](int i) {
    Replay g(panel,a.fp.policy,2650+i);
    Par p;
    for (int k=0;k<3;++k) {
      const auto& v=g.seek((2*k+1)*int(g.tape.moves.size())/6);
      const auto x=a.WithTerm::choose(v);
      const auto y=a.run(v,false);
      expect_value(identical(x,y.x),"JB off differs from HV5");
      p.nodes+=x.nodes; ++p.n;
    }
    return p;
  });
  Par s,t;
  for (const auto& p:act) { s.nodes+=p.nodes; s.changed+=p.changed; s.n+=p.n; }
  for (const auto& p:more) { t.nodes+=p.nodes; t.n+=p.n; }
  const bool champion=s.n==256 && s.nodes==401858 && s.changed==104;
  std::cout<<"{\"stage\":\"parity\",\"activation_decisions\":"<<s.n<<",\"hv5_nodes\":"<<s.nodes
    <<",\"expected_nodes\":401858,\"changed_vs_tape\":"<<s.changed<<",\"expected_changed\":104,\"champion_match\":"
    <<(champion ? "true" : "false")<<",\"extra_decisions\":"<<t.n<<",\"extra_identical\":"<<t.n
    <<",\"extra_nodes\":"<<t.nodes<<"}"<<std::endl;
  expect_value(champion,"champion fingerprint mismatch");
  return 0;
}

// ---------------------------------------------------------------- P32 gate
struct GateRow { Side on,off; int changed=0,id=0,n=0; long long conserved=0,tilts=0; int layout[2]{-1,-1}; double dv=0; };
inline int gate(const Panel& panel,const Jb& a) {
  const auto rows=parallel<GateRow>(250,[&](int i) {
    GateRow r;
    r.id=2400+i;
    Replay g(panel,a.fp.policy,r.id);
    const auto deal=panel.deal(1,r.id);
    for (int k=0;k<2;++k) {
      const auto& v=g.seek((2*k+1)*int(g.tape.moves.size())/4);
      Jb::Out x,y;
      const auto on=[&]{ x=a.run(v,true); return x.x; };
      const auto off=[&]{ y=a.run(v,false); return y.x; };
      if ((i+k)%2) { r.on.play(on); r.off.play(off); } else { r.off.play(off); r.on.play(on); }
      expect_value(is_legal(g.state,x.x.move) && y.conserved==0,"gate legality");
      r.conserved+=x.conserved; r.tilts+=x.tilts;
      r.dv+=std::abs(x.x.value-y.x.value);
      ++r.n;
      if (!(x.x.move==y.x.move)) { r.layout[r.changed]=deal.indices[v.history.view.viewer]; ++r.changed; }
    }
    return r;
  });
  Side on,off;
  int changed=0,games=0,n=0;
  long long conserved=0,tilts=0;
  double dv=0;
  std::set<int> layouts;
  for (const auto& r:rows) {
    on.add(r.on); off.add(r.off); changed+=r.changed; games+=r.changed>0; n+=r.n;
    conserved+=r.conserved; tilts+=r.tilts; dv+=r.dv;
    for (int j=0;j<r.changed;++j) layouts.insert(r.layout[j]);
  }
  const double rate=double(changed)/n;
  double ss=0;
  for (const auto& r:rows) ss+=std::pow(r.changed/2.-rate,2);
  std::cout<<std::setprecision(8)<<"{\"stage\":\"gate\",\"decisions\":"<<n<<",\"changed\":"<<changed<<",\"rate\":"<<rate
    <<",\"se\":"<<std::sqrt(ss/(rows.size()-1)/rows.size())<<",\"games\":"<<rows.size()<<",\"games_changed\":"<<games
    <<",\"distinct_viewer_layouts_changed\":"<<layouts.size()<<",\"mean_abs_value_change\":"<<dv/n
    <<",\"conserved_per_decision\":"<<double(conserved)/n<<",\"tilts_per_decision\":"<<double(tilts)/n
    <<",\"on\":"; on.emit(); std::cout<<",\"off\":"; off.emit();
  std::cout<<",\"ms_ratio\":"<<on.ms/off.ms<<",\"nodes_ratio\":"<<double(on.nodes)/off.nodes<<"}"<<std::endl;
  return 0;
}

// ---------------------------------------------------------------- isolation (P56)
inline int swap_case(const Panel& panel,const Jb& player,int i) {
  const int viewer=i%4,first=(viewer+1)%4;
  Rng rng(mix_seed(panel.params.at("isolation").integer(),i));
  int8_t ranks[kSeats][kPiecesPerSeat];
  for (auto& r:ranks) generate_layout(r,rng);
  State a,b;
  init_state(a,ranks,first,panel.cfg.rules);
  for (int s=0;s<4;++s) {
    const bool change=i%3==0 ? s==(viewer^2) : i%3==1 ? team_of(s)!=team_of(viewer) : s!=viewer;
    if (!change) continue;
    generate_layout(ranks[s],rng);
  }
  init_state(b,ranks,first,panel.cfg.rules);
  const auto vis=mode(true);
  View x(observe(a,viewer,vis)),y(observe(b,viewer,vis));
  expect_value(same_observation(x.history.view,y.history.view),"initial mismatch");
  const int hits=common_prefix(a,b,x,y,player.fp.policy,viewer,vis,rng,1+4*(i%3));
  expect_value(a.to_move==viewer && same_observation(x.history.view,y.history.view) &&
    x.path.events==y.path.events && x.own==y.own,"public prefix mismatch");
  const auto u=player.choose(x),w=player.choose(y),z=player.choose(x);
  expect_value(identical(u,w) && identical(u,z) && is_legal(a,u.move) && is_legal(b,w.move),"isolation or repeat");
  return int(hits>0);
}
inline int visible_case(const Panel& panel,const Jb& a,int i) {
  const int viewer=i%4;
  Rng rng(mix_seed(panel.params.at("isolation").integer()+1,i));
  int8_t ranks[kSeats][kPiecesPerSeat];
  for (auto& r:ranks) generate_layout(r,rng);
  State s,t;
  init_state(s,ranks,viewer,panel.cfg.rules);
  generate_layout(ranks[viewer],rng);
  init_state(t,ranks,viewer,panel.cfg.rules);
  const auto x=observe(s,viewer,mode(true)),y=observe(t,viewer,mode(true));
  expect_value(!same_observation(x,y),"visible intervention missing");
  const auto p=a.choose(View(x)),q=a.choose(View(y));
  return int(!(p.move==q.move));
}
inline int isolation(const Panel& panel,const Jb& a) {
  expect_value(a.on,"isolation is for the JB=1 player");
  const auto s=parallel<int>(48,[&](int i){return swap_case(panel,a,i);});
  const auto c=parallel<int>(32,[&](int i){return visible_case(panel,a,i);});
  const int hits=std::accumulate(s.begin(),s.end(),0),control=std::accumulate(c.begin(),c.end(),0);
  std::cout<<"{\"stage\":\"isolation\",\"jb\":1,\"swaps\":48,\"identical\":48,\"repeat\":48,\"contacts\":"<<hits
           <<",\"visible\":32,\"visible_changed\":"<<control<<",\"fallbacks\":"<<fallbacks<<"}"<<std::endl;
  expect_value(hits>0 && control>0 && !fallbacks,"isolation controls");
  return 0;
}

// ---------------------------------------------------------------- games
struct Game {
  int result=0,units=0,plies=0;
  Side a,b;
  void emit(int split,int id,int swap,const std::string& opp,bool on) const {
    std::cout<<std::setprecision(12)<<"{\"split\":"<<split<<",\"pair\":"<<id<<",\"swap\":"<<swap
      <<",\"opponent\":\""<<opp<<"\",\"jb\":"<<int(on)<<",\"result\":"<<result<<",\"units\":"<<units
      <<",\"plies\":"<<plies<<",\"fallbacks\":0,\"a\":";
    a.emit(); std::cout<<",\"b\":"; b.emit(); std::cout<<"}\n";
  }
};

template<class B> Game match(const Panel& panel,const Jb& a,const B& b,int split,int index,int swap) {
  const auto d=panel.deal(split,index);
  const auto& rules=panel.cfg.rules;
  State s;
  init_state(s,d.ranks,d.first,rules);
  std::vector<View> seats;
  seats.reserve(4);
  for (int v=0;v<kSeats;++v) seats.emplace_back(observe(s,v,mode(true)));
  const auto ours=[&](int actor) {return team_of(actor)==swap;};
  Game g;
  while (s.result==Result::Ongoing) {
    const int v=s.to_move;
    const auto m=ours(v) ? g.a.play([&]{return a.choose(seats[v]);}) : g.b.play([&]{return b.choose(seats[v]);});
    expect_value(is_legal(s,m),"illegal match move");
    const auto e=step(s,m,rules);
    for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(true)),m,e.outcome,a.fp.policy);
  }
  g.result=int(s.result); g.plies=s.ply;
  const bool won=s.result==Result::Team0Wins || s.result==Result::Team1Wins;
  g.units=won ? 2*int((s.result==Result::Team0Wins)==(swap==0)) : 1;
  expect_value(g.a.moves+g.b.moves==g.plies && g.result>0 && !fallbacks,"incomplete game");
  return g;
}

// Registered blocks (ops/deals.json JB allocation and anchor block 3).
inline bool registered(int split,int start,int pairs,const std::string& opp) {
  if (opp=="hv3") return split==1 && start==14800 && pairs==150;
  if (opp!="hv5") return false;
  if (split==2) return start==7000 && pairs==450;
  return split==1 && pairs==150 && (start==13000 || start==13150 || start==13300);
}

template<class B> void play(const Panel& panel,const Jb& a,const B& b,int split,int start,int pairs,const std::string& opp) {
  const auto rows=parallel<Game>(2*pairs,[&](int i){return match(panel,a,b,split,start+i/2,i%2);});
  for (int i=0;i<2*pairs;++i) rows[i].emit(split,start+i/2,i%2,opp,a.on);
}

int entry(int argc,char** argv) {
#ifndef B7_OBSERVE_CATCH
  throw std::runtime_error("require instrumented HV3 build");
#endif
  expect_value(argc>=4,"stage hv3-model net [split start pairs opponent]");
  const Panel panel;
  const FrozenParts fp(panel,true);
  const auto& opt=fp.policy.options;
  expect_value(fp.policy.variant=="long_dark" && opt.cap==1930 && opt.depth==8 && opt.width==2 &&
               opt.roots==18 && panel.cfg.nodes==65536 && fp.policy.shrink==1.1,"profile mismatch");
  const Belief3 champ(argv[2],0.);
  const Native net(argv[3]);
  const bool on=env_jb();
  const Jb a{fp,champ,net,on};
  expect_value(a.options.cap==1496,"HV5 cap");
  const std::string stage=argv[1];
  if (stage=="unit" && argc==4) return unit(panel,a);
  if (stage=="diag" && (argc==4 || argc==5)) {
    dump_on=true;
    if (argc==5) jb::kSinkhorn=std::stoi(argv[4]);
    try { unit(panel,a); } catch (const std::exception& e) { std::cout<<"{\"unit_error\":\""<<e.what()<<"\"}"<<std::endl; }
    std::cout<<"{\"sinkhorn\":"<<jb::kSinkhorn<<",\"hist_bins\":\"<=1e-6,<=1e-3,<=1e-2,<=.05,>.05\",\"feasible\":[";
    for (int k=0;k<5;++k) std::cout<<(k ? "," : "")<<hist[0][k];
    std::cout<<"],\"bound_infeasible\":[";
    for (int k=0;k<5;++k) std::cout<<(k ? "," : "")<<hist[1][k];
    std::cout<<"]}"<<std::endl;
    return 0;
  }
  if (stage=="parity" && argc==4) return parity(panel,a);
  if (stage=="gate" && argc==4) return gate(panel,a);
  if (stage=="isolation" && argc==4) return isolation(panel,a);
  if (stage=="play" && argc==8) {
    const int split=std::stoi(argv[4]),start=std::stoi(argv[5]),pairs=std::stoi(argv[6]);
    const std::string opp=argv[7];
    expect_value(registered(split,start,pairs,opp),"unregistered comparison");
    if (opp=="hv3") play(panel,a,hv3::Hv3{fp,champ},split,start,pairs,opp);
    else play(panel,a,WithTerm{fp,champ,net},split,start,pairs,opp);
    return 0;
  }
  throw std::runtime_error("unknown stage or arguments");
}
} // namespace b7

int main(int argc,char** argv) {
  try { return b7::entry(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
