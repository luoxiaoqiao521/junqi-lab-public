# Hardware findings

## Current best values
| Item | Value | Evidence |
|---|---|---|
| GPU stack | venv-rocm (torch 2.15.0+rocm10.2.0, gfx1101) runs DJ code unchanged as torch.cuda | 2026-12-19 |
| BLAS | TORCH_BLAS_PREFER_HIPBLASLT=0 (rocBLAS): fp32 7.5-8.8 TFLOPS, bf16 18-50 vs hipBLASLt 1.2-2.0 | ROCm issues 14141 / 14139 |
| Memory | PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True; minibatch 2048 runs out of memory, 512 fits | pilot2 |

## Tried and failed, and why
- GPU limit (2026-12-22, overhaul): one evaluation of the full network costs about 3.9 GFLOP; 4,800 positions/s are about 19 TFLOPS. Its large linear layers already run at 31-45 TFLOPS, so code can give at most about 2x. Copying to and from the GPU takes 0.5-5 ms per batch and is not a bottleneck. The trainer's gpu_busy (72% of the learning phase) under-reports: timed stage by stage with synchronisation, forward and backward are 88-91% of it.
- A crash in one GPU process resets the driver and ends all others (2026-12-22 22:51: an out-of-range action index in a speed test killed generation 3's evaluation and curve-known). New GPU code runs on the CPU first, and not next to a long job.
- DJ search on CPU: 114-204 s per position with the CPU shared; unusable.
- DirectML for DJ code: needs patches (inference_mode, one_hot, dtypes, linear); superseded by ROCm.

- 2026-12-22 RX 7800 XT, torch 2.15.0+rocm10.2.0: set TORCH_ROCM_AOTRITON_ENABLE_EXPERIMENTAL=1 (off by default on gfx1101). Real network, bf16: play 2,680 -> 4,800 positions/s, training step 985 -> 1,333 samples/s, peak memory 9.3 -> 6.1 GB; difference from fp32 is the same as before (same top move 99.2% vs 99.0%, gradient cosine 0.9997). Whole updates: about 87k -> 129k plies/min (update 2 of g1-selfplay; update 1 was 106k with an unexplained slow learning phase). fp32 play is only about 1,400 positions/s: use eval_dj.py --precision bf16. The GPU compute engine is the limit (95-100% busy; Task Manager's 3D graph does not show it); CPU work is about 10% of play time.
