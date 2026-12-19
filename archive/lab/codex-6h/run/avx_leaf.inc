// Included inside LeafModel. Repack once without changing the on-disk format.
// Accumulate in feature order with separate mul/add, as in scalar inference.
struct alignas(64) Stripe { float w[48]; };
std::vector<Stripe> stripes;
void pack() {
  expect_value(seeds==3 && h1==16 && h2==16,"expected 3x16x16 leaf model");
  stripes.resize(kLeafIn);
  for (int i=0;i<kLeafIn;++i) for (int s=0;s<3;++s)
    std::copy_n(w1.data()+(size_t(s)*kLeafIn+i)*16,16,stripes[i].w+16*s);
}

double logit(const float* x) const {
  __m256 a0=_mm256_loadu_ps(b1.data()), a1=_mm256_loadu_ps(b1.data()+8);
  __m256 a2=_mm256_loadu_ps(b1.data()+16), a3=_mm256_loadu_ps(b1.data()+24);
  __m256 a4=_mm256_loadu_ps(b1.data()+32), a5=_mm256_loadu_ps(b1.data()+40);
  const auto zero=_mm256_setzero_ps();
  for (int i=0;i<kLeafIn;i+=8) {
    unsigned long mask;
    if (i+8<=kLeafIn)
      mask=unsigned(_mm256_movemask_ps(_mm256_cmp_ps(_mm256_loadu_ps(x+i),zero,_CMP_NEQ_UQ)));
    else {
      mask=0;
      for (int j=i;j<kLeafIn;++j) if (x[j]!=0.f) mask|=1ul<<(j-i);
    }
    while (mask) {
      unsigned long bit=0;
      _BitScanForward(&bit,mask);
      mask&=mask-1;
      const int col=i+int(bit);
      const auto t=_mm256_set1_ps(x[col]);
      const float* r=stripes[col].w;
      a0=_mm256_add_ps(a0,_mm256_mul_ps(t,_mm256_load_ps(r)));
      a1=_mm256_add_ps(a1,_mm256_mul_ps(t,_mm256_load_ps(r+8)));
      a2=_mm256_add_ps(a2,_mm256_mul_ps(t,_mm256_load_ps(r+16)));
      a3=_mm256_add_ps(a3,_mm256_mul_ps(t,_mm256_load_ps(r+24)));
      a4=_mm256_add_ps(a4,_mm256_mul_ps(t,_mm256_load_ps(r+32)));
      a5=_mm256_add_ps(a5,_mm256_mul_ps(t,_mm256_load_ps(r+40)));
    }
  }
  alignas(32) float u[48];
  _mm256_store_ps(u,_mm256_max_ps(zero,a0)); _mm256_store_ps(u+8,_mm256_max_ps(zero,a1));
  _mm256_store_ps(u+16,_mm256_max_ps(zero,a2)); _mm256_store_ps(u+24,_mm256_max_ps(zero,a3));
  _mm256_store_ps(u+32,_mm256_max_ps(zero,a4)); _mm256_store_ps(u+40,_mm256_max_ps(zero,a5));
  double p=0;
  for (int s=0;s<3;++s) {
    auto lo=_mm256_loadu_ps(b2.data()+16*s),hi=_mm256_loadu_ps(b2.data()+16*s+8);
    for (int j=0;j<16;++j) {
      const auto t=_mm256_set1_ps(u[s*16+j]);
      const float* r=w2.data()+(s*16+j)*16;
      lo=_mm256_add_ps(lo,_mm256_mul_ps(t,_mm256_loadu_ps(r)));
      hi=_mm256_add_ps(hi,_mm256_mul_ps(t,_mm256_loadu_ps(r+8)));
    }
    alignas(32) float v[16];
    _mm256_store_ps(v,_mm256_max_ps(zero,lo)); _mm256_store_ps(v+8,_mm256_max_ps(zero,hi));
    double o=b3[s];
    for (int k=0;k<16;++k) o+=double(v[k])*w3[s*16+k];
    p+=1/(1+std::exp(-o));
  }
  p=std::clamp(p/3.,1e-6,1-1e-6);
  return std::log(p/(1-p));
}
