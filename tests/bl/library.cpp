#define main d1_autopsy_entry
#include "../d1/autopsy.cpp"
#undef main
#define main j1_judgment_entry
#include "../j1_judgment.cpp"
#undef main

#include "predicates.h"
#include "public_risk.h"
#include "../full_information_fixtures.h"
#include "../hb/j2_diagnostic.h"

namespace jq::bl {

Finding dark_contact_large(const Observation& view,const Rules& rules,const r2::Masks& support,
                           const PublicReplyHistory& terminal,Move actual) {
  if (view.rank_at(actual.from)<Division || !unknown_enemy_contact(view,actual)) return {};
  if (!(support[actual.to]&((1u<<Bomb)|(1u<<Mine)))) return {Status::Clear};
  const int certified=certify_terminal_flag(view,terminal,rules);
  if (public_terminal_flag(view,actual,rules,occupied_enemies(view),actual.to==certified))
    return {Status::Clear};
  return {Status::Trigger};
}

Finding scarce_engineer(const Observation& view,const r2::Masks& support,Move actual) {
  if (view.rank_at(actual.from)!=Engineer || !unknown_enemy_contact(view,actual)) return {};
  int known=0, possible=0;
  for (int node=0;node<kNodes;++node) {
    const int owner=view.seat_at(node);
    if (owner<0 || view.team(owner)!=view.team(view.viewer)) continue;
    known+=view.rank_at(node)==Engineer;
    possible+=(support[node]&(1u<<Engineer))!=0;
  }
  if (known>1) return {Status::Clear};
  if (possible>1) return {Status::Unknown};
  return {Status::Trigger};
}

Finding enter_loss(const State& state,const Rules& rules,Move actual,const std::vector<Move>& legal) {
  const int team=team_of(state.to_move,state.match);
  const auto root=search(state,rules,6,500000);
  if (!proof(root,team)) return {root.budget_exhausted?Status::Unknown:Status::Outside};
  const auto mark=[&](Move action) {
    auto successor=state;
    step(successor,action,rules);
    const auto value=search(successor,rules,5,200000);
    return successor.result==Result::Draw ? 2 : proof(value,team);
  };
  const int played=mark(actual);
  if (played>0) return {Status::Clear};
  for (const auto action:legal) {
    if (!(action==actual) && mark(action)>0)
      return {played==0?Status::Unknown:Status::Trigger,action};
  }
  return {};
}

std::vector<int> arena_tactical_roots(const d1::Game& replay,const Rules& rules,int id) {
  std::vector<int> tactical;
  for (int ply=20;ply<static_cast<int>(replay.events.size());ply+=5)
    if (search(replay.frames[ply],rules,4,50000).value) tactical.push_back(ply);
  Rng rng(mix_seed(20261207,static_cast<uint64_t>(id)));
  for (size_t i=0;i<std::min<size_t>(4,tactical.size());++i)
    std::swap(tactical[i],tactical[i+rng.below(static_cast<uint32_t>(tactical.size()-i))]);
  if (tactical.size()>4) tactical.resize(4);
  std::sort(tactical.begin(),tactical.end());
  return tactical;
}

struct TacticalWitness {
  int ply, actual, mark, alternative;
};

Finding replay_label(const TacticalWitness& witness,Move actual,const std::vector<Move>& legal) {
  expect_value(witness.actual==action_key(actual),"sealed J1 action differs from replay");
  if (witness.mark>0) return {Status::Clear};
  if (witness.alternative<0) return {};
  const auto alternative=std::find_if(legal.begin(),legal.end(),[&](Move action) {
    return action_key(action)==witness.alternative;
  });
  expect_value(alternative!=legal.end(),"sealed J1 alternative is illegal");
  return {witness.mark==0?Status::Unknown:Status::Trigger,*alternative};
}

struct Analysis {
  using Counters=std::array<int,4>;
  using Categories=std::array<Counters,7>;
  std::array<Categories,kSeats> counts{};
  std::array<Counters,kSeats> dark_c1{};
  const bool human;
  const bool full;
  const int game;
  using Transition=std::array<int,9>;
  std::array<Transition,kSeats> c2_transitions{},w1b_transitions{};

  static Status hindsight_w1b(const State& root,const Rules& rules,Move actual,const std::vector<Move>& legal) {
    std::vector<Move> replies;
    const auto played=loss_risk(root,actual,rules,replies);
    if (played==LossRisk::Safe) return Status::Clear;
    const auto view=observe(root,root.to_move,IdentityVisibility::AllIdentities);
    if (provable_team_win(view,rules,nullptr)) return Status::Clear;
    for (const auto move:legal) {
      if (loss_risk(root,move,rules,replies)>played) return Status::Trigger;
    }
    return Status::Clear;
  }

  static void transition(Transition& table,Status hindsight,Status observed) {
    const auto index=[](Status status) {
      return status==Status::Trigger ? 0 : status==Status::Clear ? 1 : 2;
    };
    // Outside is unresolved on the requested common denominator of all recorded decisions.
    ++table[index(hindsight)*3+index(observed)];
  }

  void add(const State& root,Move actual,size_t category,const Finding& finding,bool dark_proof=false) {
    ++counts[root.to_move][category][static_cast<size_t>(finding.status)];
    if (dark_proof) ++dark_c1[root.to_move][static_cast<size_t>(finding.status)];
    if (finding.status!=Status::Trigger) return;
    std::cout<<"{\"game\":"<<game<<",\"ply\":"<<root.ply+1<<",\"category\":"<<category+1;
    if (!human) {
      std::cout<<",\"seat\":"<<int(root.to_move)<<",\"played\":["<<int(actual.from)<<','<<int(actual.to)<<']';
      if (finding.alternative)
        std::cout<<",\"alternative\":["<<int(finding.alternative->from)<<','<<int(finding.alternative->to)<<']';
      if (finding.reply)
        std::cout<<",\"reply\":["<<int(finding.reply->from)<<','<<int(finding.reply->to)<<']';
      if (finding.node>=0) std::cout<<",\"threat_origin\":"<<finding.node;
      if (category==0) std::cout<<",\"proof_scope\":\""<<(dark_proof?"dark":"visible")<<'\"';
    }
    std::cout<<"}\n";
  }

  void other_findings(const State& root,const Observation& own,const Rules& rules,Move actual,
                      const std::vector<Move>& legal,const PublicReplyHistory& evidence,
                      const PublicReplyHistory& terminal,const Finding& immediate) {
    const auto support=r2::masks(own,evidence.marks());
    auto known=own;
    for (int node=0;node<kNodes;++node) {
      const unsigned ranks=support[node];
      if (ranks && !(ranks&(ranks-1)))
        known.ranks[node]=static_cast<int8_t>(first_supported_rank(ranks));
    }
    add(root,actual,2,exposed_large(known,rules,support,actual,legal));
    const auto heavy=dark_contact_large(known,rules,support,terminal,actual);
    add(root,actual,3,heavy.status==Status::Trigger && immediate.status==Status::Clear?
                     Finding{Status::Clear}:heavy);
    add(root,actual,4,scarce_engineer(known,support,actual));
    add(root,actual,6,neglect_hq(known,rules,support,actual,legal));
  }

  void analyze(const d1::Game& replay,const Rules& rules,const std::vector<TacticalWitness>& witnesses,
               const std::vector<int>& new_roots={},bool w1b_only=false,bool hb_only=false) {
    r2::Diagnostics repetition(replay.frames.front());
    PublicReplyHistory evidence(replay.frames.front(),true);
    PublicReplyHistory terminal(replay.frames.front(),true,true);
    for (size_t i=0;i<replay.events.size();++i) {
      const auto &root=replay.frames[i], &after=replay.frames[i+1];
      const auto event=replay.events[i];
      const Move actual=event.move;
      const auto own=observe(root,root.to_move,full?IdentityVisibility::AllIdentities:IdentityVisibility::OwnAndPublic);
      std::vector<Move> legal;
      gen_moves(own,root.to_move,legal);
      const auto losses=full ? PublicLoss{} : public_loss(own,terminal.marks(),rules,actual,legal,128);
      if (!full) {
        transition(w1b_transitions[own.viewer],hindsight_w1b(root,rules,actual,legal),losses.w1b.status);
      }
      if (w1b_only) {
        terminal.advance_settlement(root,after,event,rules);
        continue;
      }
      Finding immediate;
      if (!hb_only) {
        const bool visible=visible_terminal_board(own).has_value();
        immediate=visible?missed_immediate(own,rules,actual,legal):
                          missed_dark_immediate(own,rules,actual,evidence.marks());
        add(root,actual,0,immediate,!visible);
      }
      if (full) continue;

      const auto witness=std::lower_bound(witnesses.begin(),witnesses.end(),root.ply,
          [](const TacticalWitness& entry,int ply){return entry.ply<ply;});
      Finding loss{Status::Unknown};
      if (witness!=witnesses.end() && witness->ply==root.ply) loss=replay_label(*witness,actual,legal);
      else if (std::binary_search(new_roots.begin(),new_roots.end(),root.ply))
        loss=enter_loss(root,rules,actual,legal);
      transition(c2_transitions[own.viewer],loss.status,losses.c2.status);
      if (hb_only) {
        terminal.advance_settlement(root,after,event,rules);
        continue;
      }
      add(root,actual,1,losses.c2);
      other_findings(root,own,rules,actual,legal,evidence,terminal,immediate);
      const auto facts=repetition.advance(root,after,event,rules);
      add(root,actual,5,Finding{facts.swing?Status::Trigger:Status::Clear});
      evidence.advance_settlement(root,after,event,rules);
      terminal.advance_settlement(root,after,event,rules);
    }
    print_summary(replay.events.size(),rules);
  }

  void print_summary(size_t plies,const Rules& rules) const {
    std::cout<<"{\"summary\":"<<game<<",\"plies\":"<<plies
             <<",\"rules_hash\":\""<<rules_hash(rules)<<"\",\"counts\":[";
    const char* separator="";
    for (const auto& seat:counts) {
      std::cout<<separator<<'[';
      for (size_t c=0;c<seat.size();++c) {
        if (c) std::cout<<',';
        d1::numbers(seat[c]);
      }
      std::cout<<']';
      separator=",";
    }
    std::cout<<"],\"dark_c1\":[";
    for (size_t seat=0;seat<dark_c1.size();++seat) {
      if (seat) std::cout<<',';
      d1::numbers(dark_c1[seat]);
    }
    const auto transitions=[](const auto& table) {
      for (size_t seat=0;seat<table.size();++seat) {
        if (seat) std::cout<<',';
        d1::numbers(table[seat]);
      }
    };
    std::cout<<"],\"c2_hindsight_to_public\":[";
    transitions(c2_transitions);
    std::cout<<"],\"w1b_hindsight_to_public\":[";
    transitions(w1b_transitions);
    std::cout<<"],\"flag_reveal\":"<<(rules.marshal_reveals_flag?"true":"false")<<"}\n";
  }
};

d1::Game archive_with_settlement(Rules& rules,int plies,int result,State* opening=nullptr) {
  int first,ccw,reveal;
  std::string tape;
  d1::read(first); d1::read(ccw); d1::read(reveal); d1::read(tape);
  rules.ccw=ccw!=0;
  rules.marshal_reveals_flag=reveal==1;
  const ArchiveRows rows(decode_archive_tape(tape));
  expect_value(archive_first_seat(rows)==first,"BL archive first differs");
  ArchiveReview review;
  review.render_frames=false;
  init_state(review.state,rows.layouts,first,rules);
  if (opening) *opening=review.state;
  d1::Game game;
  for (int i=0;i<rows.entries;++i) {
    const auto row=rows.row(i);
    if (rows.byte(row)==95) {
      if (!game.frames.empty()) game.events.push_back(review.last);
      game.frames.push_back(review.state);
      review.play(rows,row,i+1,rules);
    } else {
      expect_value(rows.byte(row)==245,"BL archive control differs");
      review.control(rows,row,i+1,rules);
    }
  }
  expect_value(review.ended && review.captured_flag==kNone && static_cast<int>(review.state.result)==result &&
               review.state.ply==plies && game.frames.size()==static_cast<size_t>(plies),"BL archive finish differs");
  game.events.push_back(review.last);
  game.frames.push_back(review.state);
  return game;
}

int diagnose_j2(char** argv) {
  const auto human=d1::load_rules(argv[1],true),dark=d1::load_rules(argv[2]),reveal=d1::load_rules(argv[3]);
  const auto prior=load_opening_prior(argv[5]);
  expect_value(prior.has_value(),"HB diagnostic prior not loaded");
  char source;
  while (std::cin>>source) {
    int game,result,plies,fold,count;
    d1::read(game); d1::read(result); d1::read(plies); d1::read(fold); d1::read(count);
    expect_value((source=='G' || source=='D' || source=='R') && fold>=0 && fold<6 &&
                 count>0 && count<=plies,"HB diagnostic replay header invalid");
    std::vector<int> roots(static_cast<size_t>(count));
    for (auto& ply:roots) d1::read(ply);
    expect_value(roots.front()>=0 && roots.back()<plies && std::is_sorted(roots.begin(),roots.end()),
                 "HB diagnostic roots malformed");
    auto rules=source=='G'?human:source=='R'?reveal:dark;
    State opening{};
    const auto replay=source=='G'?archive_with_settlement(rules,plies,result,&opening):
                                   d1::generated(source,rules,plies,result);
    const auto counts=hb::diagnose(replay,rules,prior->weights,game,static_cast<size_t>(fold),roots,20261207,
                                   source=='G'?&opening:nullptr);
    d1::numbers(counts);
    std::cout<<'\n';
  }
  return std::cin.eof()?0:3;
}

d1::Game full_replay(const SelfplayArena& cfg,size_t index) {
  expect_value(cfg.visibility==IdentityVisibility::AllIdentities && !cfg.prior &&
               !cfg.candidate && cfg.samples.empty(),"invalid BL full arena contract");
  const uint64_t seed=cfg.first_seed+index;
  auto state=arena_start(cfg,seed,index);
  Rng rng(mix_seed(seed,1));
  ArenaHistories history;
  for (const auto mode:cfg.policies) history.add(state,mode,cfg.rules);
  d1::Game game;
  while (state.result==Result::Ongoing) {
    const auto before=state;
    game.frames.push_back(before);
    const auto view=observe(state,state.to_move,cfg.visibility);
    const auto actual=arena_action(view,cfg,cfg.policies[view.turn],history,rng,nullptr);
    expect_value(is_legal(state,actual),"illegal full arena move");
    const auto event=step(state,actual,cfg.rules);
    history.advance(before,state,event,cfg.rules);
    game.events.push_back(event);
  }
  game.frames.push_back(state);
  const auto played=arena_result(cfg,index,seed,game.frames.front().to_move,kNone,state);
  expect_value(played==arena_game(cfg,index),"arena replay settlement differs");
  return game;
}

void contact_fixtures(const Rules& rules) {
  auto state=c5::two_flags();
  const int from=c5::point(0,4,2), threat=c5::point(0,4,1);
  c5::put(state,0,1,from,Division);
  c5::put(state,1,1,threat,Marshal);
  PublicReplyHistory terminal(state,false,true);
  const Move attack{static_cast<uint8_t>(from),static_cast<uint8_t>(threat)};
  auto own=observe(state,0);
  auto support=r2::masks(own,terminal.marks());
  expect_value(dark_contact_large(own,rules,support,terminal,attack).status==Status::Trigger &&
               dark_contact_large(observe(state,0,IdentityVisibility::AllIdentities),
                                  rules,support,terminal,attack).status==Status::Outside,
               "BL dark heavy contact fixture");
  own.ranks[from]=Engineer;
  support=r2::masks(own,terminal.marks());
  expect_value(scarce_engineer(own,support,attack).status==Status::Trigger,"BL scarce engineer fixture");

  state=c5::two_flags();
  const int other=c5::point(0,3,0);
  c5::put(state,0,1,from,Bomb);
  c5::put(state,0,2,other,Platoon);
  c5::put(state,1,1,threat,Marshal);
  const auto full=observe(state,0,IdentityVisibility::AllIdentities);
  support=r2::masks(full,OpeningMarks(full,false));
  const Move quiet{static_cast<uint8_t>(other),static_cast<uint8_t>(c5::point(0,2,0))};
  std::vector<Move> legal;
  legal_moves(state,legal);
  expect_value(is_legal(state,quiet) && neglect_hq(full,rules,support,quiet,legal).status==Status::Trigger &&
               neglect_hq(full,rules,support,attack,legal).status==Status::Clear,
               "BL headquarters defense fixture");
}

OpeningMarks singleton_marks(const State& state) {
  auto marks=OpeningMarks(observe(state,0),false);
  for (int n=0;n<kNodes;++n)
    if (state.seat_at[n]>=0) marks.ranks[n]=1u<<state.rank_at[n];
  return marks;
}

void reply_fixtures(Rules rules) {
  for (const int enemy:{1,3}) {
    rules.ccw=true;
    auto state=c5::empty_position();
    const auto node=[](int seat,int row,int col) {
      return static_cast<uint8_t>(c5::point(seat,row,col));
    };
    c5::put(state,0,0,node(0,5,1),Flag);
    c5::put(state,0,1,node(0,4,2),Division);
    c5::put(state,0,2,node(0,0,0),Engineer);
    c5::put(state,enemy,0,node(enemy,5,1),Flag);
    c5::put(state,enemy,1,node(0,4,1),Company);
    c5::put(state,enemy,2,node(enemy,4,4),Platoon);
    const auto own=observe(state,0);
    auto marks=singleton_marks(state);
    const Move actual{node(0,0,0),node(0,0,1)}, repair{node(0,4,2),node(0,4,1)};
    std::vector<Move> legal,replies;
    legal_moves(state,legal);
    const auto positive=public_loss(own,marks,rules,actual,legal,128);
    expect_value(is_legal(state,actual) && is_legal(state,repair) && state.out[2] &&
                 positive.c2.status==Status::Trigger && positive.w1b.status==Status::Trigger,
                 "HB public C2 and W1b immediate reply fixture");
    marks.ranks[repair.to]|=1u<<Mine;
    const auto negative=public_loss(own,marks,rules,actual,legal,128);
    expect_value(loss_risk(state,actual,rules,replies)==LossRisk::Reply &&
                 loss_risk(state,repair,rules,replies)==LossRisk::Safe &&
                 negative.c2.status==Status::Unknown && negative.w1b.status==Status::Unknown,
                 "HB concealed identity counterexample");
    if (enemy==3) {
      auto both=state;
      c5::put(both,1,0,node(1,5,1),Flag);
      c5::put(both,1,1,node(1,4,3),Company);
      auto after=both;
      step(after,actual,rules);
      const auto delayed=public_loss(observe(both,0),singleton_marks(both),rules,actual,legal,128);
      expect_value(after.to_move==1,"HB consecutive enemy fixture did not reach the lower seat");
      expect_value(delayed.w1b.status==Status::Clear,"HB W1b must inspect only the actual next seat");
      const auto window=reply_risk(both,actual,rules,true);
      expect_value(window.tier==LossRisk::Reply,"HB second enemy reply is not stable across first replies");
      expect_value(delayed.c2.status==Status::Trigger,"HB second enemy fixture has no safe alternative");
    }
    c5::put(state,2,0,node(2,5,1),Flag);
    c5::put(state,2,1,node(2,1,0),Company);
    const auto partner=observe(state,0);
    expect_value(public_loss(partner,marks,rules,actual,legal,128).w1b.status==Status::Clear,
                 "HB partner turn or two surviving defenders skips the W1b threat");
  }
}

void contact_loss_fixtures(const Rules& rules) {
  auto state=c5::two_flags();
  const Move attack{static_cast<uint8_t>(c5::point(1,4,2)),static_cast<uint8_t>(c5::point(1,4,1))};
  c5::put(state,0,1,attack.from,Company);
  c5::put(state,1,1,attack.to,Platoon);
  c5::put(state,1,2,c5::point(1,0,0),Company);
  const auto own=observe(state,0);
  auto marks=singleton_marks(state);
  marks.ranks[attack.to]|=1u<<Mine;
  std::vector<Move> legal;
  legal_moves(state,legal);
  expect_value(is_legal(state,attack) &&
               public_loss(own,marks,rules,attack,legal,128).w1b.status==Status::Unknown,
               "HB mixed hidden contact cannot establish an actual risk tier");

  auto sealed=c5::known_win();
  const auto threat=c5::point(0,4,1);
  const Move quiet{static_cast<uint8_t>(c5::point(1,4,1)),static_cast<uint8_t>(c5::point(1,4,2))};
  c5::put(sealed,1,2,threat,Company);
  legal_moves(sealed,legal);
  auto sealed_marks=singleton_marks(sealed);
  sealed_marks.ranks[threat]|=1u<<Mine;
  const auto public_view=observe(sealed,0);
  expect_value(is_legal(sealed,quiet) && enter_loss(sealed,rules,quiet,legal).status==Status::Trigger &&
               public_loss(public_view,sealed_marks,rules,quiet,legal,128).c2.status==Status::Unknown,
               "HB old C2 triggers only in the true exposed world");
  std::cout<<"PASS HB C2/W1b positive, concealment, collision and eliminated seats\n";
}

void fixtures(const Rules& rules) {
  auto win=c5::known_win();
  c5::put(win,0,2,c5::point(0,3,2),Platoon);
  const auto view=observe(win,0,IdentityVisibility::AllIdentities);
  std::vector<Move> legal;
  legal_moves(win,legal);
  const auto goal=c5::point(1,5,1);
  const auto other=std::find_if(legal.begin(),legal.end(),[&](Move action){return action.to!=goal;});
  expect_value(other!=legal.end(),"BL fixture missing quiet alternative");
  const auto quiet=*other;
  const auto miss=missed_immediate(view,rules,quiet,legal);
  expect_value(miss.status==Status::Trigger && miss.alternative && miss.alternative->to==goal &&
               missed_immediate(view,rules,*miss.alternative,legal).status==Status::Clear &&
               missed_immediate(observe(win,0),rules,quiet,legal).status==Status::Outside,
               "BL full-visibility immediate win fixture");
  auto partial=view;
  partial.ranks[goal]=Unknown;
  OpeningMarks proof_marks(partial,false);
  proof_marks.ranks[goal]=1u<<Flag;
  expect_value(missed_dark_immediate(partial,rules,quiet,proof_marks).status==Status::Trigger &&
               missed_dark_immediate(partial,rules,*miss.alternative,proof_marks).status==Status::Clear,
               "BL W1 dark immediate win fixture");

  auto board=c5::two_flags();
  const int from=c5::point(0,3,2), attacked=c5::point(0,4,2), threat=c5::point(0,4,1);
  c5::put(board,0,1,from,Division);
  c5::put(board,1,1,threat,Marshal);
  const Move action{static_cast<uint8_t>(from),static_cast<uint8_t>(attacked)};
  const auto full=observe(board,0,IdentityVisibility::AllIdentities);
  const auto support=r2::masks(full,OpeningMarks(full,false));
  legal_moves(board,legal);
  expect_value(is_legal(board,action) && exposed_large(full,rules,support,action,legal).status==Status::Trigger,
               "BL known large-piece threat fixture");
  const auto hidden=observe(board,0);
  expect_value(exposed_large(hidden,rules,r2::masks(hidden,OpeningMarks(hidden,false)),action,legal)
               .status==Status::Clear,"BL hidden enemy rank leaked into C3");
  const TacticalWitness lose{view.ply,action_key(quiet),-1,action_key(*miss.alternative)};
  legal_moves(win,legal);
  expect_value(replay_label(lose,quiet,legal).status==Status::Trigger &&
               replay_label({lose.ply,lose.actual,0,lose.alternative},quiet,legal).status==Status::Unknown &&
               replay_label({lose.ply,lose.actual,-1,-1},quiet,legal).status==Status::Outside,
               "BL J1 denominator fixture");
  contact_fixtures(rules);
  reply_fixtures(rules);
  contact_loss_fixtures(rules);
  std::cout<<"PASS BL C1/C2/C3/C4/C5/C7 fixtures\n";
}

}  // namespace jq::bl

int main(int argc,char** argv) {
  using namespace jq;
  using namespace jq::bl;
  std::ios::sync_with_stdio(false);
  std::cin.tie(nullptr);
  const char* stage="configuration";
  try {
    if (argc==6 && std::string(argv[4])=="--hb-j2") return diagnose_j2(argv);
    if (argc>=10 && std::string(argv[1])=="selfplay-arena") {
      const auto cfg=arena_arguments(argc,argv);
      for (size_t i=0;i<cfg.games;++i)
        Analysis{{},{},false,true,static_cast<int>(cfg.first_seed+i)}.analyze(full_replay(cfg,i),cfg.rules,{});
      return 0;
    }
    if (argc==3 && std::string(argv[1])=="--fixtures") {
      fixtures(d1::load_rules(argv[2]));
      return 0;
    }
    const bool w1b_only=argc==5 && std::string(argv[4])=="--w1b-only";
    const bool hb_only=argc==5 && std::string(argv[4])=="--hb-summary";
    if (argc!=4 && !w1b_only && !hb_only) return 2;
    const auto human=d1::load_rules(argv[1],true), dark=d1::load_rules(argv[2]), reveal=d1::load_rules(argv[3]);
    char source;
    while (std::cin>>source) {
      stage="replay header";
      int game,result,plies,roots;
      d1::read(game); d1::read(result); d1::read(plies); d1::read(roots);
      expect_value(plies>0 && (roots>=0 || (source=='A' && roots==-1)) && roots<=plies &&
                   std::string("GADR").find(source)!=std::string::npos,
                   "invalid BL replay header");
      std::vector<TacticalWitness> sealed;
      for (int i=0;i<roots;++i) {
        TacticalWitness witness{};
        d1::read(witness.ply); d1::read(witness.actual); d1::read(witness.mark); d1::read(witness.alternative);
        expect_value(witness.ply>=0 && witness.ply<plies && (sealed.empty() || witness.ply>sealed.back().ply),
                     "invalid BL witness order");
        sealed.push_back(witness);
      }
      auto rules=source=='G'?human:source=='R'?reveal:dark;
      stage="replay";
      const auto replay=source=='G'?archive_with_settlement(rules,plies,result):
                                      d1::generated(source,rules,plies,result);
      stage="diagnosis";
      const auto selected=roots==-1 && !w1b_only?arena_tactical_roots(replay,rules,game):std::vector<int>{};
      Analysis{{},{},source=='G',false,game}.analyze(replay,rules,sealed,selected,w1b_only,hb_only);
    }
    return std::cin.eof()?0:3;
  } catch (const std::exception& error) {
    std::cerr<<"BL rejected at "<<stage;
    if (argc==3 && std::string(argv[1])=="--fixtures") std::cerr<<" ("<<error.what()<<')';
    std::cerr<<'\n';
    return 1;
  }
}
