#include "../../tests/hv1/panel.h"
int main() { try { hv::Panel p; p.print(); } catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; } }
