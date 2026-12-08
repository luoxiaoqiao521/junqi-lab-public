#include "../full_information_fixtures.h"
#include "../../sim/f1_features.h"
#include "../../sim/f1_symmetry.h"
#include "../../sim/f1_value.h"
#include <chrono>
#include <iomanip>
#include <iostream>

namespace {

void evaluate(const jq::f1::ValueModel& model, std::istream& in, int width) {
  std::array<float,256> features{};
  for (auto byte : model.manifest_digest())
    std::cout << std::hex << std::setw(2) << std::setfill('0') << static_cast<unsigned>(byte);
  std::cout << '\n' << std::dec << std::setprecision(9);
  std::vector<float> predictions;
  std::vector<double> times;
  const auto bytes = static_cast<std::streamsize>(width * sizeof(float));
  while (in.read(reinterpret_cast<char*>(features.data()), bytes)) {
    const auto start = std::chrono::steady_clock::now();
    const auto value = model.evaluate(features.data(), width);
    const auto elapsed = std::chrono::steady_clock::now() - start;
    if (!std::isfinite(value) || value != model.evaluate(features.data(), width))
      throw std::runtime_error("F1 inference is not finite and deterministic");
    predictions.push_back(value);
    times.push_back(std::chrono::duration<double,std::micro>(elapsed).count());
  }
  if (!in.eof() || in.gcount() != 0 || predictions.empty())
    throw std::runtime_error("invalid F1 test feature input");
  std::sort(times.begin(), times.end());
  std::cout << times[(times.size() * 50 + 99) / 100 - 1] << ' '
            << times[(times.size() * 99 + 99) / 100 - 1] << '\n';
  for (auto value : predictions) std::cout << value << '\n';
}

void endgame(const char* model_path, const char* rules_path) {
  using namespace jq;
  constexpr int width = static_cast<int>(f1::feature_count);
  const auto model = f1::ValueModel::load(model_path, f1::feature_schema_hash, width);
  Rules profile;
  std::string error;
  c5::expect_value(parse_rules(read_text(rules_path), profile, error), "invalid F1 endgame rules");
  struct Fixture { State root; int quiet_limit; int answer; };
  const Fixture fixtures[]{
    {c5::known_win(), 1, 1}, {c5::known_loss(), 2, -1}, {c5::known_draw(), 1, 0},
  };
  int decisive = 0, agree = 0, draws = 0;
  double draw_error = 0;
  for (const auto& fixture : fixtures) {
    const auto rules = c5::oracle_rules(profile, fixture.quiet_limit);
    for (int turns = 0; turns < kSeats; ++turns) {
      const auto root = f1::rotated_state(fixture.root, turns);
      const int answer = review_endgame::EndgameSolver(rules).value(root);
      c5::expect_value(answer == fixture.answer * (turns % 2 ? -1 : 1), "F1 exact fixture answer changed");
      const auto x = f1::features(root, rules);
      const auto prediction = model.evaluate(x.data(), width);
      if (answer == 0) {
        ++draws;
        draw_error += std::abs(prediction - 0.5f);
        continue;
      }
      ++decisive;
      const int direction = (prediction > 0.5f) - (prediction < 0.5f);
      agree += direction == answer;
    }
  }
  std::cout << "{\"exact_agree\":" << agree << ",\"exact_decisive\":" << decisive
            << ",\"exact_draws\":" << draws << ",\"draw_mean_abs_error\":" << draw_error / draws << "}\n";
}

}  // namespace

int main(int argc, char** argv) {
  try {
    if (argc == 4 && std::string_view(argv[1]) == "--endgame") {
      endgame(argv[2], argv[3]);
      return 0;
    }
    if (argc != 5) throw std::runtime_error("expected model, feature hash, width and features");
    const auto width = std::stoi(argv[3]);
    const auto model = jq::f1::ValueModel::load(argv[1], std::stoull(argv[2], nullptr, 16), width);
    std::ifstream features(argv[4], std::ios::binary);
    evaluate(model, features, width);
    return 0;
  } catch (const std::exception& error) {
    std::cerr << error.what() << '\n';
    return 1;
  }
}
