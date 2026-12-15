// Linked only for the differential run. The timed search uses the normal allocator.
#include <cstdint>
#include <cstdlib>
#include <new>

extern uint64_t allocations;

void* operator new(std::size_t size) {
  ++allocations;
  if (auto p=std::malloc(size ? size : 1)) return p;
  throw std::bad_alloc();
}
void* operator new[](std::size_t size) { return ::operator new(size); }
void operator delete(void* p) noexcept { std::free(p); }
void operator delete[](void* p) noexcept { std::free(p); }
void operator delete(void* p,std::size_t) noexcept { std::free(p); }
void operator delete[](void* p,std::size_t) noexcept { std::free(p); }
