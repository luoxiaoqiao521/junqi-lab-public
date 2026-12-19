# Hardware findings

## Current best values
| Item | Value | Evidence |
|---|---|---|
| GPU stack | venv-rocm (torch 2.15.0+rocm10.2.0, gfx1101) runs DJ code unchanged as torch.cuda | 2026-12-19 |
| BLAS | TORCH_BLAS_PREFER_HIPBLASLT=0 (rocBLAS): fp32 7.5-8.8 TFLOPS, bf16 18-50 vs hipBLASLt 1.2-2.0 | ROCm issues 14141 / 14139 |
| Memory | PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True; minibatch 2048 runs out of memory, 512 fits | pilot2 |

## Tried and failed, and why
- DJ search on CPU: 114-204 s per position with the CPU shared; unusable.
- DirectML for DJ code: needs patches (inference_mode, one_hot, dtypes, linear); superseded by ROCm.
