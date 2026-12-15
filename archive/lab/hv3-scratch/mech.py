import numpy as np, sys
for tag in sys.argv[1:]:
    try: a=np.loadtxt(f'D:/junqi-lab/build/consult/hv3/mech-{tag}.txt')
    except Exception as e: print(tag,'missing'); continue
    if a.ndim<2 or a.shape[1]<20: print(tag,'bad'); continue
    ply,caph,capj,nh,nj,same,depth,fdep,loss=a[:,:9].T; cj,cp=a[:,18],a[:,19]
    ok=(same==1)|(depth==fdep); L=np.where(same==1,0,loss); big=ok&(L>3)&(same==0)
    print(f'{tag:10s} decisions {len(a)}: candidate = HV1 played {cp.mean():.3f}; = judge {cj.mean():.3f}; on {int(big.sum())} big-error positions: fixed (= judge) {cj[big].mean():.3f}, still = HV1 {cp[big].mean():.3f}')
