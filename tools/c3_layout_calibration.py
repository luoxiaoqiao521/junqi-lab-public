"""Private book queries and aggregate calibration metrics for opening snapshots."""

from collections import defaultdict
from dataclasses import dataclass, field
from math import isclose, isfinite, log
import random
from statistics import mean
from time import perf_counter_ns

from c3_layout_data import RANKS, SLOTS


EXPOSURES = (0, 1, 3, 5, 8, 12, 16, 20)
ALPHAS = (1, 8, 64, 512)
SHRINKAGE = (1, 8, 32, 128)


def reveal_orders():
    rng = random.Random(12063207)
    return tuple(tuple(rng.sample(range(SLOTS),SLOTS)) for _ in range(2))


def rank_support(mask):
    while mask:
        bit=mask & -mask
        yield bit.bit_length()-1
        mask-=bit


def assert_distribution(mask, values):
    if (len(values)!=RANKS or not isclose(sum(values),1.0,abs_tol=1e-12) or
            any(not isfinite(p) or (p<=0 if mask&(1<<r) else p!=0) for r,p in enumerate(values))):
        raise ValueError("distribution contradicts the native mask")


def prior(mask, stock):
    support=tuple(rank_support(mask))
    if not support or any(stock[r]<=0 for r in support):
        raise ValueError("native opening mask and stock disagree")
    total=sum(stock[r] for r in support)
    return tuple(stock[r]/total if mask&(1<<r) else 0.0 for r in range(RANKS))


def smooth(mask, counts, base, strength):
    kept=tuple(counts[r] if mask&(1<<r) else 0 for r in range(RANKS))
    scale=sum(kept)+strength
    return tuple((n+strength*b)/scale for n,b in zip(kept,base,strict=True))


class Book:
    def __init__(self, rows):
        self.size=len(rows)
        if not rows:
            raise ValueError("the development book is empty")
        self.index=[[0]*RANKS for _ in range(SLOTS)]
        for i,row in enumerate(rows):
            if len(row)!=SLOTS or max(row)>=RANKS:
                raise ValueError("invalid book schema")
            for slot,rank in enumerate(row):
                self.index[slot][rank]|=1<<i
        self.all=(1<<self.size)-1
        self.marginals=[tuple(bits.bit_count() for bits in ranks) for ranks in self.index]

    def matches(self, masks):
        subset=self.all
        for mask,columns in zip(masks,self.index,strict=True):
            members=0
            for rank in rank_support(mask):
                members|=columns[rank]
            subset &= members
            if not subset:
                break
        return subset

    def count(self, slot, subset):
        return tuple((mask&subset).bit_count() for mask in self.index[slot])


@dataclass
class Metrics:
    count: int = 0
    loss: float = 0.0
    brier: float = 0.0
    hits: int = 0
    bins: list = field(default_factory=lambda: [[0,0.0,0] for _ in range(10)])

    def add(self, values, truth, mask):
        assert_distribution(mask,values)
        if not mask&(1<<truth):
            raise ValueError("private fixture label disagrees with the visible constraints")
        self.count+=1
        self.loss-=log(values[truth])
        self.brier+=sum((p-(r==truth))**2 for r,p in enumerate(values))
        self.hits+=max(range(RANKS),key=values.__getitem__)==truth
        for rank in rank_support(mask):
            p=values[rank]
            bucket=self.bins[min(int(10*p),9)]
            bucket[0]+=1
            bucket[1]+=p
            bucket[2]+=rank==truth

    def summary(self):
        n=self.count
        return dict(n=n,nll=self.loss/n,brier=self.brier/n,top1=self.hits/n, bins=[
            dict(bin=i,n=count,mean_p=prob/count if count else None,frequency=hits/count if count else None)
            for i,(count,prob,hits) in enumerate(self.bins)])


def public_query(native, labels, order, count):
    shown=set(order[:count])
    masks, stock=native.query([rank if slot in shown else -1 for slot,rank in enumerate(labels)])
    for slot,rank in enumerate(labels):
        if not masks[slot]&(1<<rank):
            raise ValueError("public opening mask excludes a held-out label")
    return shown,masks,stock


def alpha_losses(native, book, rows):
    masks,stock=native.query([-1]*SLOTS)
    distributions=[tuple(smooth(mask,book.marginals[i],prior(mask,stock),alpha)
                   for i,mask in enumerate(masks)) for alpha in ALPHAS]
    means=[mean(-log(p[slot][rank]) for row in rows for slot,rank in enumerate(row)) for p in distributions]
    return dict(zip(ALPHAS,means,strict=True))


def query_levels(native, rows):
    for owner, labels in rows:
        for order in reveal_orders():
            for k in EXPOSURES[1:]:
                shown,masks,stock=public_query(native,labels,order,k)
                yield owner,labels,k,shown,masks,stock


def shrinkage_losses(native, book, rows, alpha):
    errors=[[0.0]*len(EXPOSURES) for _ in SHRINKAGE]
    tests=[0]*len(EXPOSURES)
    for _,labels,k,shown,masks,stock in query_levels(native,enumerate(rows)):
        i=EXPOSURES.index(k)
        subset=book.matches(masks)
        for slot,truth in enumerate(labels):
            if slot in shown:
                continue
            mask=masks[slot]
            marginal=smooth(mask,book.marginals[slot],prior(mask,stock),alpha)
            count=book.count(slot,subset)
            tests[i]+=1
            for t,tau in enumerate(SHRINKAGE):
                errors[t][i]-=log(smooth(mask,count,marginal,tau)[truth])
    losses=[mean(total/n for total,n in zip(row[1:],tests[1:],strict=True)) for row in errors]
    return dict(zip(SHRINKAGE,losses,strict=True))


def opening_metrics(native, book, rows, alpha):
    masks,stock=native.query([-1]*SLOTS)
    forecasts={}
    for slot,mask in enumerate(masks):
        base=prior(mask,stock)
        uniform=prior(mask,(1,)*RANKS)
        forecasts[slot]=(uniform,base,smooth(mask,book.marginals[slot],base,alpha))
    result={model:Metrics() for model in ("uniform","stock","marginal")}
    deltas=defaultdict(lambda:[0.0,0])
    for block,labels in rows:
        for slot,rank in enumerate(labels):
            uniform,stock,model=forecasts[slot]
            for key,values in zip(result,(uniform,stock,model),strict=True):
                result[key].add(values,rank,masks[slot])
            deltas[block][0]+=log(stock[rank])-log(model[rank])
            deltas[block][1]+=1
    return {key:value.summary() for key,value in result.items()},deltas


def retrieval_metrics(native,book,rows,alpha,tau):
    sums=defaultdict(lambda:[0.0,0.0,0,0,0,0])
    by_block=defaultdict(lambda:[0.0,0])
    times=[]
    for block,labels,k,shown,masks,stock in query_levels(native,rows):
        start=perf_counter_ns()
        subset=book.matches(masks)
        forecasts=[]
        for slot in range(SLOTS):
            if slot not in shown:
                mask=masks[slot]
                marginal=smooth(mask,book.marginals[slot],prior(mask,stock),alpha)
                posterior=smooth(mask,book.count(slot,subset),marginal,tau) if subset else marginal
                forecasts.append((slot,marginal,posterior))
        times.append((perf_counter_ns()-start)/1000)
        score=retrieval_row(forecasts,labels,masks)
        totals=sums[k]
        for i,value in enumerate((*score,1,not subset,0 < subset.bit_count() < tau)):
            totals[i]+=value
        by_block[block,k][0]+=score[1]-score[0]
        by_block[block,k][1]+=score[2]
    return sums,by_block,sorted(times)


def retrieval_row(forecasts, labels, masks):
    old=new=0.0
    for slot,marginal,posterior in forecasts:
        assert_distribution(masks[slot],posterior)
        old-=log(marginal[labels[slot]])
        new-=log(posterior[labels[slot]])
    return old,new,len(forecasts)


def interval(blocks, seed=12063529):
    if len(blocks)<2:
        return None
    rng=random.Random(seed)
    samples=sorted(mean(rng.choices(blocks,k=len(blocks))) for _ in range(6000))
    return [samples[150],samples[5849]]
