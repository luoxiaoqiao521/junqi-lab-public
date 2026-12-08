constexpr int calibration_train=24, calibration_test=32;
constexpr uint64_t calibration_seed=887600;

struct ValueTrace {
  std::array<std::vector<PublicDecision>,3> phases;
  std::vector<PublicDecision> sparse;
  int outcome=-1, plies=0;
};

size_t value_phase(int ply) { return ply<80?0:ply<180?1:2; }

ValueTrace value_trace(int family,int desk,const Rules& rules,const PublicModel& parent,bool training) {
  ValueTrace trace;
  auto game=opening(calibration_seed+family,rules);
  const int focal=family%kSeats;
  const auto rival=desk?DecisionKind::FlagRoute:DecisionKind::TerminalHeuristic;
  int last=0;
  while (game.state.result==Result::Ongoing) {
    if (game.state.to_move!=focal) {
      game.apply(move_for(game,rules,parent,focal,rival),rules);
      continue;
    }
    const int ply=game.state.ply;
    const auto input=game.decision(parent.encoding);
    const auto actual=input.legal[choose(parent,input)];
    PublicDecision value;
    value.board=input.board;
    value.encoding=input.encoding;
    if (training && trace.sparse.size()<3 && ply<90 && ply>last+14) {
      auto copy=game;
      if (!(actual==peer(copy,rules,DecisionKind::TerminalHeuristic))) {
        last=ply;
        trace.sparse.push_back(value);
      }
    }
    trace.phases[value_phase(ply)].push_back(std::move(value));
    game.apply(actual,rules);
  }
  trace.outcome=team_points(game.state,focal);
  trace.plies=game.state.ply;
  return trace;
}

struct CalibrationRows {
  std::vector<PublicExample> sparse, phased;
  std::array<size_t,3> counts{};
};

CalibrationRows sample_value_trace(const ValueTrace& trace) {
  CalibrationRows rows;
  if (trace.outcome<0 || trace.sparse.empty()) return rows;
  for (const auto& input:trace.sparse) rows.sparse.push_back(observed_lesson(input,trace.outcome));
  for (size_t left=rows.sparse.size();left;) {
    for (size_t i=0;i<rows.counts.size() && left;++i) {
      if (rows.counts[i]>=trace.phases[i].size()) continue;
      ++rows.counts[i];
      --left;
    }
  }
  for (size_t i=0;i<rows.counts.size();++i) for (size_t j=0;j<rows.counts[i];++j) {
    const auto& phase=trace.phases[i];
    const size_t position=(2*j+1)*phase.size()/(2*rows.counts[i]);
    rows.phased.push_back(observed_lesson(phase[position],trace.outcome));
  }
  return rows;
}

float squared_error(float predicted,float target) {
  const float delta=predicted-target;
  return delta*delta;
}

void score_value_trace(const ValueTrace& trace,int family,int desk,const PublicModel& parent,
                       const PublicModel& sparse,const PublicModel& phased,float prior) {
  std::cout<<"EVAL "<<family<<' '<<desk<<' '<<trace.outcome<<' '<<trace.plies<<'\n';
  if (trace.outcome<0) return;
  const float target=trace.outcome*.5f;
  for (size_t phase=0;phase<trace.phases.size();++phase) {
    const auto& frames=trace.phases[phase];
    if (frames.empty()) continue;
    double errors[3]{};
    const PublicModel* models[]={&parent,&sparse,&phased};
    for (const auto& frame:frames) {
      const auto activation=public_encode(parent,frame);
      for (size_t i=0;i<3;++i) errors[i]+=squared_error(public_value_prediction(*models[i],activation),target);
    }
    std::cout<<"PHASE "<<family<<' '<<desk<<' '<<phase<<' '<<frames.size()<<' '
             <<squared_error(.5f,target)<<' '<<squared_error(prior,target);
    for (auto error:errors) std::cout<<' '<<error/static_cast<double>(frames.size());
    std::cout<<'\n';
  }
}

void audit_value_calibration(const Rules& rules,const PublicModel& parent) {
  std::vector<CalibrationRows> training;
  int priors[2]{}, natural[2]{},updates=0;
  for (int family=0;family<calibration_train;++family) for (int desk=0;desk<2;++desk) {
    const auto trace=value_trace(family,desk,rules,parent,true);
    auto batch=sample_value_trace(trace);
    if (trace.outcome>=0) { priors[desk]+=trace.outcome; ++natural[desk]; }
    std::cout<<"TRAIN "<<family<<' '<<desk<<' '<<trace.outcome<<' '<<trace.plies<<' '<<batch.sparse.size();
    for (auto count:batch.counts) std::cout<<' '<<count;
    std::cout<<'\n';
    training.push_back(std::move(batch));
  }
  auto sparse=parent, phased=parent;
  for (int epoch=0;epoch<2;++epoch) for (const auto& batch:training) {
    const auto n=batch.sparse.size();
    if (!n) continue;
    const float rate=.012f/static_cast<float>(n);
    for (size_t i=0;i<n;++i) {
      expect_value(update_public_model(sparse,batch.sparse[i],rate,PublicFit::ValueHead) &&
                   update_public_model(phased,batch.phased[i],rate,PublicFit::ValueHead),"missing value update");
      ++updates;
    }
  }
  const auto cut=parent.weights.begin()+public_head_shape(parent.encoding).value;
  for (const auto* fit:{&sparse,&phased})
    expect_value(std::equal(parent.weights.begin(),cut,fit->weights.cbegin()) && fit->weights!=parent.weights,
                 "value fit failed to isolate or change its parameters");
  std::cout<<"VALUE_UPDATES "<<updates<<'\n'<<std::setprecision(10);
  for (int family=calibration_train;family<calibration_train+calibration_test;++family) for (int desk=0;desk<2;++desk) {
    expect_value(natural[desk]>0,"missing fitted-desk natural results");
    const auto trace=value_trace(family,desk,rules,parent,false);
    score_value_trace(trace,family,desk,parent,sparse,phased,float(priors[desk])/float(2*natural[desk]));
  }
}
