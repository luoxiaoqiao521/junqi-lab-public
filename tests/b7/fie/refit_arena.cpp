// Only the late refit may use its own reserved start indices. Source for
// earlier locked matches is immutable. term.py verifies the range-only diff.
#ifdef B7_REFIT_PANELS
#include <b7_refit_term.h>
#else
#include "term.cpp"
#endif
