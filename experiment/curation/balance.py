"""P90 v3 curator. No layout, ratings, thumbnails or routing outcomes in optimization."""
from pathlib import Path
from collections import Counter
import math,os,json,random,hashlib
from n2s_rsi import gt_index as gi
from n2s_judge.evidence import digest,packed
from n2s_rsi.paper import panel
BASE = Path(__file__).resolve().parents[1]
old = Path(os.environ['U20_OLD'])/'panel'
OLD='86074c8a0e85f7377931a1236248c29018ecc379a23f70643a0062151b577871'
lock=(old/'lock.json').read_bytes()
assert digest(lock)==OLD
filemap=json.loads(lock)
raw=(old/'owner/panel.json').read_bytes()
assert digest(raw)==filemap['owner/panel.json']
meta=json.loads(raw)
rows=meta['entries']
keys=sorted(rows)
labels='XRT'
sizes=[40,30,20]

def features(r):
    dev,stars,*_=r['topology']
    nets=[s.replace('.+','.P').count('+')+1 for s,n in stars.items() if '@' not in s for _ in range(n)]
    n, p = r['devices'], r['passives']
    assert sum(dev.values())==n
    return [n<=10,10<n<=15,n>15,p>0,p>=3,'current-source' in dev or 'voltage-source' in dev,
        r['has_bjt'],'pmos' in dev or 'nmos' in dev,'resistor' in dev,'capacitor' in dev,
        'voltage-source' in dev,'current-source' in dev,'inductor' in dev,
        n,p,sum(d-1 for d in nets),sum(d>=3 for d in nets),max(nets),sum(d>1 for d in nets),
        sum(d>=5 for d in nets),n<=7,n>=18,p>=6]
names='small middle large passive multi source bjt mos R C V I L devices passives links forks degree nets high tiny upper heavy'.split()
weights=[18,18,18,15,15,10,6,8,4,3,3,4,6,0.6,0.6,0.12,0.22,0.26,0.2,0.46,1,1,1]
feat=[features(rows[k]) for k in keys]
orig=[labels.index(k[0]) for k in keys]
axes=[[i for i,k in enumerate(keys) if rows[k]['primary']==t] for t in range(10)]
assert all(len(g)==9 for g in axes)
def total(g):
    return [list(map(sum,zip(*(v for v,j in zip(feat,g) if j==h)))) for h in range(3)]
def summaries(g):
    return {labels[h]:dict(zip(names,line)) for h,line in enumerate(total(g))}
def signal(a,b):
    return a[0].keys()&b[0].keys() and gi._same_signal(a,b)
adj=[sum(1<<j for j,y in enumerate(keys) if i!=j and signal(rows[k]['topology'],rows[y]['topology'])) for i,k in enumerate(keys)]
rare=[(1<<i,v) for i,v in enumerate(adj) if v.bit_count()<55]
def covered(mask):
    return all((v&mask).bit_count()+(1 if m&mask else 0)>=4 for m,v in rare)
def search():
    costs = [[w*30/s for w in weights] for s in sizes]
    goals = [[v*s/90 for v in map(sum,zip(*feat))] for s in sizes]
    def edits(i,g):
        return 0 if g==orig[i] else (44 if g==2 or orig[i]==2 else 6)
    def value(g):
        matrix=total(g)
        return (sum(w*(x-y)**2 for h,vs in enumerate(matrix) for x,y,w in zip(vs,goals[h],costs[h]))
                +sum(edits(i,t) for i,t in enumerate(g)))
    moves=[(i,j,[(k,x-y) for k,(x,y) in enumerate(zip(feat[i],feat[j])) if x!=y])
            for axis in axes for i in axis for j in axis if i<j]
    best=None
    for run in range(20):
        rng=random.Random(20261229+run)
        g=orig.copy()
        mask=sum(1<<i for i,h in enumerate(g) if h==0)
        sums=total(g)
        val=value(g)
        for step in range(25000):
            i,j,changes=rng.choice(moves)
            a,b=g[i],g[j]
            if a==b or (b==2 and orig[i]==1) or (a==2 and orig[j]==1): continue
            m=mask if a and b else mask^(1<<i)^(1<<j)
            if covered(mask) and not covered(m): continue
            d=edits(i,b)+edits(j,a)-edits(i,a)-edits(j,b)
            l,r=sums[a],sums[b];u,v=goals[a],goals[b];c,e=costs[a],costs[b]
            d+=sum(x*(c[k]*(x-2*(l[k]-u[k]))+e[k]*(x+2*(r[k]-v[k]))) for k,x in changes)
            if d>0 and rng.random()>math.exp(-d/(60*(.001**(step/25000)))): continue
            g[i],g[j]=b,a
            for k,x in changes:l[k]-=x;r[k]+=x
            mask=m
            val+=d
            if (not best or val<best[0]-1e-7) and covered(m):
                best=value(g),g.copy()
        assert abs(value(g)-val)<1e-5
    return best[1]

def assign(g):
    dest={k:k for k,t in zip(keys,g) if labels[t]==k[0]}
    for indices in axes:
        for h,t in enumerate(labels):
            slots=[keys[i] for i in indices if orig[i]==h and g[i]!=h]
            moving=[keys[i] for i in indices if g[i]==h and orig[i]!=h]
            assert len(moving)==len(slots)
            dest.update(zip(moving,slots))
    assert sorted(dest)==keys==sorted(dest.values())
    assert all(not(k[0]=='R' and v[0]=='T') for k,v in dest.items())
    return dest
if __name__=='__main__':
    g=search()
    dest=assign(g)
    print('from/to',Counter(k[0]+v[0] for k,v in dest.items()))
    print(names)
    for h,line in enumerate(total(g)):print(labels[h],line)
    print('R changes',[(v,rows[k]['devices']) for k,v in dest.items() if k!=v and v[0]=='R'])
    (BASE/'prep/assignment.json').write_bytes(packed(dest))
