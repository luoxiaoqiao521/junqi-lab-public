#pragma once
// P0b: our referee + HV11 (EXT1a pool E1) as a line server for the DeepJunqi bridge (tests/p0b/bridge.py).
// The Python driver holds DeepJunqi's referee with the same layouts; every move is applied to both and compared.
// Protocol (one request per stdin line, one reply line on stdout):
//   game <split> <index>   library deal (split, index): reply "game <first> <120 ranks of seat nodes 0..119, -1 empty>"
//   legal                  reply "legal <to_move> <n> f t f t ..." (our legal moves for the side to move)
//   ask [code]             pool player's move (1 HV11 default, 4 E4, 5 E5) from its own View: reply "ask <f> <t> <ms>"
//   move <f> <t>           apply (must be legal): reply "ev <outcome> <result> <ply> <to_move> <flag bits> <out bits>"
//   quit
// HV11 decides only from seats[v] (its own View); the referee state never reaches the player.

namespace b7::ext {

inline int serve(const Panel& panel,const C1w& a,const Config& cfg) {
  const Pool pool(a,cfg);
  State st{};
  std::vector<View> seats;
  Move last[kSeats]{};
  bool has_last[kSeats]{};
  long long act[2]{};
  bool live=false;
  std::string line;
  std::cout.setf(std::ios::unitbuf);
  while (std::getline(std::cin,line)) {
    std::istringstream in(line);
    std::string cmd;
    in>>cmd;
    if (cmd=="quit") break;
    if (cmd=="game") {
      int split=0,index=0;
      in>>split>>index;
      int8_t ranks[kSeats][kPiecesPerSeat];
      std::array<int,4> ids;
      int first=0;
      layout(panel,nullptr,split,index,ranks,ids,first);
      st=State{};
      init_state(st,ranks,first,panel.cfg.rules);
      seats.clear();
      seats.reserve(kSeats);
      for (int v=0;v<kSeats;++v) seats.emplace_back(observe(st,v,mode(true)));
      for (int s=0;s<kSeats;++s) has_last[s]=false;
      live=true;
      std::cout<<"game "<<int(st.to_move);
      for (int n=0;n<120;++n) std::cout<<' '<<(st.seat_at[n]<0 ? -1 : int(st.rank_at[n]));
      std::cout<<'\n';
      continue;
    }
    expect_value(live,"no game");
    if (cmd=="legal") {
      std::vector<Move> ms;
      legal_moves(st,ms);
      std::cout<<"legal "<<int(st.to_move)<<' '<<ms.size();
      for (const auto& m:ms) std::cout<<' '<<int(m.from)<<' '<<int(m.to);
      std::cout<<'\n';
    } else if (cmd=="ask") {
      expect_value(st.result==Result::Ongoing,"game over");
      const int v=st.to_move;
      const Move* lp=has_last[v] ? &last[v] : nullptr;
      const auto start=Clock::now();
      int code=1;  // EXT1a pool code: 1 HV11 (default), 4 marshal-holder E4, 5 bomb-bait E5 (moves only; no forward-bomb layout)
      in>>code;
      expect_value(code==1 || code==4 || code==5,"serve ask code");
      const auto x=pool.choose(code,seats[v],lp,act);
      expect_value(std::isfinite(x.value) && x.nodes>0 && !fallbacks,"invalid HV11 choice");
      std::cout<<"ask "<<int(x.move.from)<<' '<<int(x.move.to)<<' '<<hv::ms(start)<<'\n';
    } else if (cmd=="move") {
      int f=0,t=0;
      in>>f>>t;
      const Move m{uint8_t(f),uint8_t(t)};
      expect_value(st.result==Result::Ongoing && is_legal(st,m),"illegal bridged move");
      const int v=st.to_move;
      const bool quiet=st.seat_at[m.to]<0;
      const auto e=step(st,m,panel.cfg.rules);
      if (quiet) { last[v]=m; has_last[v]=true; } else has_last[v]=false;
      for (int j=0;j<kSeats;++j) seats[j].advance(observe(st,j,mode(true)),m,e.outcome,pool.a.fp.policy);
      int flags=0,outs=0;
      for (int s=0;s<kSeats;++s) { flags|=int(st.flag_revealed[s])<<s; outs|=int(st.out[s])<<s; }
      std::cout<<"ev "<<int(e.outcome)<<' '<<int(st.result)<<' '<<st.ply<<' '<<int(st.to_move)<<' '<<flags<<' '<<outs<<'\n';
    } else {
      throw std::runtime_error("unknown serve command: "+cmd);
    }
  }
  return 0;
}

} // namespace b7::ext
