"""Small relational residuals. This module knows only visible arrays and stock."""
import math
import torch
from torch import nn
from torch.nn import functional as F


def project(base,shift,stock,steps):
    # Full-seat cross-entropy has gradient q-y at the balanced optimum:
    # the row/column multipliers cancel because the labels satisfy both margins.
    # Holding the fitted column duals constant avoids storing a long Newton tape.
    logits=base.clamp_min(1e-30).log()+shift
    logits=logits.masked_fill(base==0,-torch.inf)
    with torch.no_grad():
        a=(logits-logits.amax(-1,keepdim=True)).exp().view(-1,25,12)
        c=torch.ones_like(a[:,:1])
        for _ in range(steps):
            b=a*c
            b=b/b.sum(2,keepdim=True)
            c=c*(stock/b.sum(1,keepdim=True).clamp_min(1e-20))
        bias=c.clamp_min(1e-30).log()
    return torch.softmax(logits.view(-1,25,12)+bias,dim=2).view_as(base)


def random_inputs(x,edge,generator):
    # Permute the graph features (including token addresses) while leaving
    # the reference row, its zeros and the labels in their original positions.
    n,w,_=x.shape
    assert n>1
    a=torch.randperm(n,generator=generator)
    order=torch.empty_like(a)
    order[a]=a.roll(1)
    idx=torch.rand((n,w),generator=generator).argsort(1)
    return (x[order[:,None],idx],edge[order[:,None,None],idx[:,:,None],idx[:,None,:]])


class Relation(nn.Module):
    def __init__(self,dim,d):
        super().__init__()
        assert 8<=d<=128
        self.first=nn.Linear(dim,d)
        self.norm=nn.LayerNorm(d)
        self.qkv=nn.Linear(d,d*3)
        self.context=nn.Linear(d,d)
        self.ff=nn.Sequential(nn.LayerNorm(d),nn.Linear(d,d*2),nn.SiLU(),nn.Dropout(.07),nn.Linear(d*2,d))
        self.head=nn.Linear(d,12)
        nn.init.normal_(self.head.weight,std=.002)
        nn.init.zeros_(self.head.bias)
        self.scale=1/math.sqrt(d)

    def messages(self,tokens,edges):
        q,k,v=self.qkv(tokens).chunk(3,dim=-1)
        scores=torch.baddbmm(edges,q,k.transpose(1,2),alpha=self.scale)
        return self.context(torch.bmm(scores.softmax(-1),v))

    def forward(self,x,edges):
        z=F.silu(self.first(x))
        z=z+self.messages(self.norm(z),edges)
        z=z+self.ff(z)
        return 4.*torch.tanh(self.head(z)/4.)


class Contact(Relation):
    """Separate direct combat messages from the general board context."""
    def __init__(self,dim,d):
        super().__init__(dim,d)
        self.encounter=nn.Linear(d,d,bias=False)

    def messages(self,tokens,edges):
        general=super().messages(tokens,edges)
        # The public tape encodes contact with log(50/75/150), all other
        # edges are <= log(9). Keep zero evidence for an untouched piece.
        contacts=torch.where(edges>math.log(20.),edges.exp(),0.)
        normalized=contacts/contacts.sum(-1,keepdim=True).clamp_min(1.)
        return general+self.encounter(torch.bmm(normalized,tokens))


class MaskedInputs(Relation):
    """Block co-adaptation to individual public columns. Inference is unchanged."""
    def forward(self,x,edges):
        x=F.dropout(x,p=.15,training=self.training)
        return super().forward(x,edges)


class Events(nn.Module):
    """Width-2 stride-2 temporal convolution, followed by bilinear pair messages."""
    def __init__(self,dim,d):
        super().__init__()
        assert 8<=d<=128 and dim>200
        # Shared linear map on four non-overlapping two-event windows. This
        # layout implements Conv1d(25,32,2,stride=2) without transposing 75 tapes.
        self.kernel=nn.Linear(50,32)
        self.encode=nn.Linear(dim-200+128,d)
        self.norm=nn.LayerNorm(d)
        self.bilinear=nn.Linear(d,d,bias=False)
        self.peer=nn.Linear(d,d)
        self.gate=nn.Linear(d,d)
        self.mix=nn.Linear(d,d)
        self.ff=nn.Sequential(nn.LayerNorm(d),nn.Linear(d,2*d),nn.SiLU(),nn.Dropout(.07),nn.Linear(2*d,d))
        self.head=nn.Linear(d,12)
        nn.init.normal_(self.head.weight,std=.002)
        nn.init.zeros_(self.head.bias)
        self.scale=1/math.sqrt(d)

    def forward(self,x,edges):
        history=x[..., -200:].unflatten(-1,(4,50))
        summary=F.silu(self.kernel(history)).flatten(-2)
        z=F.silu(self.encode(torch.cat([x[..., :-200],summary],dim=-1)))
        a=self.norm(z)
        scores=torch.baddbmm(edges,self.bilinear(a),a.transpose(1,2),alpha=self.scale)
        msg=torch.bmm(scores.softmax(-1),self.peer(a))
        z=z+self.mix(msg*torch.sigmoid(self.gate(a)))
        z=z+self.ff(z)
        return 4.*torch.tanh(self.head(z)/4.)


def model(cfg,n):
    net={'A':Relation,'B':Events,'A2':Contact,'A3':MaskedInputs}[cfg['route']](n,cfg['d'])
    assert sum(p.numel() for p in net.parameters())<=600000
    return net
