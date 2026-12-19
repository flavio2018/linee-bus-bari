"""Estrae percorsi e fermate di tutte le pagine-linea dei PDF e li georeferenzia.

Per ogni pagina (o riquadro di pagina):
  1. legge le polilinee vettoriali del colore della linea, i simboli di fermata e i numeri;
  2. trova scala e posizione confrontando il percorso con quello dello stesso gruppo
     nella pagina panoramica "La Rete" (già georeferenziata);
  3. affina la posizione sulle strade OSM (ICP, similitudine);
  4. corregge l'errore costante del simbolo di fermata e aggancia le fermate al percorso.
Scrive linee_bari.geojson, build/report.json e verifica/qualita.csv.
"""
import csv, json, re, numpy as np, pymupdf as fitz
from scipy import ndimage, signal
from scipy.spatial import cKDTree
from pyproj import Transformer
from config import PDF1 as F1, PDF2 as F2, OSM_UTM, M_PANORAMICA, GEOJSON, REPORT, QUALITA
from comune import app, dens
O=np.load(OSM_UTM); kdO=cKDTree(O)
Mov=np.load(M_PANORAMICA)
toLL=Transformer.from_crs(32633,4326,always_xy=True)
def r2(c): return tuple(round(v,2) for v in c)
def hexc(c): return '#%02x%02x%02x'%tuple(int(round(v*255)) for v in c)
BASE={(0.86,0.86,0.85),(0.8,0.8,0.8),(0.0,0.0,0.0)}
BRTC={(0.45,0.15,0.0),(0.66,0.22,0.0)}
# overview pages per group
OVP={'BRT':(F1,9),'1':(F1,9),'2':(F1,14),'3':(F1,21),'4':(F1,24),'5':(F2,7),'6':(F2,13),'7':(F2,17),'8':(F2,20),'9':(F2,23)}
ovcache={}
def overview_ref(g):
    if g in ovcache: return ovcache[g]
    f,pn=OVP[g]; p=fitz.open(f)[pn-1]; R=[]
    for d in p.get_drawings():
        c=d['color']
        if not c: continue
        c=r2(c)
        if c in BASE: continue
        if (g=='BRT') != (c in BRTC): continue
        for it in d['items']:
            if it[0]=='l': R.append(dens([(it[1].x,it[1].y),(it[2].x,it[2].y)],0.2))
    R=app(Mov,np.vstack(R)); ovcache[g]=R; return R
def page_lines():
    out=[]
    for f in (F1,F2):
        d=fitz.open(f)
        for p in d:
            cap=' '.join(w[4] for w in p.get_text('words') if w[1]>392 and w[0]<400 and w[4]!='!')
            if cap.startswith('Linea'): out.append((f,p.number+1,cap))
    return out
res=5.0
GRAY=(0.51,0.51,0.51)
def polylines(drs,pred):
    segs=[]
    for d in drs:
        if not (d['color'] and pred(d['color'])): continue
        cur=[]
        for it in d['items']:
            if it[0]=='l':
                a,b=(it[1].x,it[1].y),(it[2].x,it[2].y)
                if cur and np.hypot(cur[-1][0]-a[0],cur[-1][1]-a[1])<1e-3: cur.append(b)
                else:
                    if len(cur)>1: segs.append(np.array(cur))
                    cur=[a,b]
        if len(cur)>1: segs.append(np.array(cur))
    return segs
def inside(pt,r): return r[0]<=pt[0]<=r[2] and r[1]<=pt[1]<=r[3]
def register(P,R,s0,span):
    Qmax=np.c_[P[:,0],-P[:,1]]*s0*(1+span); ext=Qmax.max(0)-Qmax.min(0)
    x0,y0=R.min(0)-(ext+500); x1,y1=R.max(0)+500
    nx=int((x1-x0)/res)+1; ny=int((y1-y0)/res)+1
    A=np.zeros((ny,nx),np.float32); A[((R[:,1]-y0)/res).astype(int),((R[:,0]-x0)/res).astype(int)]=1
    A=ndimage.gaussian_filter(A,3); best=None
    for s in s0*np.linspace(1-span,1+span,int(span*200)+1):
        Q=np.c_[P[:,0]*s,-P[:,1]*s]; q0=Q.min(0); Qn=Q-q0; mx_,my_=Qn.max(0)
        B=np.zeros((int(my_/res)+1,int(mx_/res)+1),np.float32); B[(Qn[:,1]/res).astype(int),(Qn[:,0]/res).astype(int)]=1
        B=ndimage.gaussian_filter(B,3)
        C=signal.fftconvolve(A,B[::-1,::-1],mode='full'); k=np.unravel_index(np.argmax(C),C.shape)
        sc=C[k]/np.sqrt((A**2).sum()*(B**2).sum())
        if best is None or sc>best[0]:
            dj=k[0]-(B.shape[0]-1); di=k[1]-(B.shape[1]-1); best=(sc,s,x0+di*res-q0[0],y0+dj*res-q0[1])
    sc,s,tx,ty=best
    M=np.array([[s,0,tx],[0,-s,ty]]); Minit=M.copy(); sub=P[::2]
    for it in range(40):
        E=app(M,sub); d,idx=kdO.query(E); thr=max(6,30*(0.85**it)); mm=d<thr
        if mm.sum()<10: break
        X=sub[mm]; Y=O[idx[mm]]
        Xr=np.c_[X[:,0],-X[:,1]]; mx=Xr.mean(0); my=Y.mean(0)
        H=(Xr-mx).T@(Y-my); Uu,S,Vt=np.linalg.svd(H); Rm=(Uu@Vt).T
        if np.linalg.det(Rm)<0: Vt[-1]*=-1; Rm=(Uu@Vt).T
        scale=S.sum()/((Xr-mx)**2).sum(); t=my-scale*Rm@mx
        M=np.c_[scale*Rm@np.diag([1,-1]),t]
    # sanity: if ICP moved far from the overview-based fit or changed scale a lot, keep the initial one
    c=P.mean(0,keepdims=True); shift=float(np.hypot(*(app(M,c)-app(Minit,c))[0])); sf=np.hypot(M[0,0],M[1,0])
    if shift>40 or abs(sf/s-1)>0.01: M=Minit; shift=-shift
    d1=kdO.query(app(M,sub))[0]
    return M,float(sc),shift,d1
def ll(E):
    lon,lat=toLL.transform(E[:,0],E[:,1]); return [[round(a,6),round(b,6)] for a,b in zip(lon,lat)]
feats=[]; report=[]
for f,pn,cap in page_lines():
    p=fitz.open(f)[pn-1]
    m=re.match(r'Linea\s+(\S+?)(?:/(andata|ritorno|circolare))?\s+(.*?)\s+lunghezza\s+([\d,]+)\s*km',cap)
    if not m: print('NOPARSE',pn,cap); continue
    name,direz,descr,km=m.group(1),m.group(2) or '',m.group(3),float(m.group(4).replace(',','.'))
    if name=='VERDE' and descr.startswith('RINFORZO'): name='VERDE RINFORZO'; descr=descr[len('RINFORZO'):].strip()
    brt=not name[0].isdigit(); group='BRT' if brt else name[0]
    mk={}; labels=[]
    for b in p.get_text('rawdict')['blocks']:
        for l in b.get('lines',[]):
            for s in l['spans']:
                col=(((s['color']>>16)&255)/255,((s['color']>>8)&255)/255,(s['color']&255)/255)
                if s['font'].startswith('ESRI') and s['size']>5 and col!=(1.0,1.0,1.0):
                    mk.setdefault(col,[]).extend(((c['bbox'][0]+c['bbox'][2])/2,(c['bbox'][1]+c['bbox'][3])/2) for c in s['chars'])
                if s['font']=='ArialMT' and s['size']<4.5:
                    t=''.join(c['c'] for c in s['chars']).strip()
                    if t.isdigit(): bb=s['bbox']; labels.append((int(t),((bb[0]+bb[2])/2,(bb[1]+bb[3])/2)))
    color=max(mk,key=lambda k:len(mk[k])); stops=mk[color]
    drs=p.get_drawings()
    panels=[list(d['rect']) for d in drs if d['color'] and max(d['color'])<0.01 and d['items'] and d['items'][0][0] in ('qu','re') and d['rect'].width>200]
    if not panels: panels=[[14.2,14.2,584,392.7]]
    multi=len(panels)>1
    isc=lambda c: np.allclose(c,color,atol=0.02)
    segs_all=polylines(drs,isc)
    gray_all=polylines(drs,lambda c: r2(c)==GRAY) if multi else []
    words=[w for w in p.get_text('words') if w[1]>392]
    nums={w[4]:(w[0]+w[2])/2 for w in words if w[0]>400 and re.fullmatch(r'[\d.]+',w[4])}
    s_bar=None
    if '0' in nums and len(nums)>1:
        mx=max(nums,key=lambda k:float(k.replace('.',''))); s_bar=float(mx.replace('.',''))/(nums[mx]-nums['0'])
    lenpt=sum(np.hypot(*np.diff(s,axis=0).T).sum() for s in segs_all)
    s_len=km*1000/lenpt
    s0,span=(s_bar,0.01) if s_bar else (s_len,0.25)
    R=overview_ref(group)
    key=name+(f"-{direz}" if direz else '')
    props=dict(id=key,linea=name,direzione=direz or None,descrizione=descr,lunghezza_km=km,colore=hexc(color),tipo='BRT' if brt else 'TPL')
    routeU=[]; stopU=[]; stopLab=[]; pinfo=[]
    st_all=np.array(stops)
    regs={}
    for pi,r in enumerate(panels):
        segs=[sg for sg in segs_all if inside(sg.mean(0),r)]
        if not segs: continue
        gsegs=[sg for sg in gray_all if inside(sg.mean(0),r)]
        P=np.vstack([dens(sg,0.3) for sg in segs+gsegs])
        regs[pi]=register(P,R,s0,span)
    # panels of one page show the same map extent: express each transform in panel-local coords
    # and replace outliers with the best-correlated panel's transform
    if len(regs)>1:
        bp=max(regs,key=lambda k:regs[k][1]); Mb=regs[bp][0]; rb=panels[bp]
        for pi in list(regs):
            if pi==bp: continue
            r=panels[pi]; M=regs[pi][0]
            ob=app(Mb,np.array([[rb[0],rb[1]]]))[0]; oi=app(M,np.array([[r[0],r[1]]]))[0]
            if np.hypot(*(ob-oi))>20 or abs(np.hypot(M[0,0],M[1,0])/np.hypot(Mb[0,0],Mb[1,0])-1)>0.003:
                Mn=Mb.copy(); Mn[:,2]=Mb[:,2]+Mb[:,:2]@np.array([rb[0]-r[0],rb[1]-r[1]])
                regs[pi]=(Mn,-regs[pi][1],0.0,None)
    for pi,r in enumerate(panels):
        if pi not in regs: continue
        segs=[sg for sg in segs_all if inside(sg.mean(0),r)]
        M,sc,shift,_=regs[pi]
        Pc=np.vstack([dens(sg,0.3) for sg in segs]); dc=kdO.query(app(M,Pc))[0]
        pinfo.append(dict(panel=pi,corr=round(sc,3),s=round(float(np.hypot(M[0,0],M[1,0])),3),icp_shift=round(shift,1),med_m=round(float(np.median(dc)),1),p90_m=round(float(np.percentile(dc,90)),1)))
        segU=[app(M,sg) for sg in segs]; routeU+=segU
        # stops in this panel: remove systematic glyph bias, then snap to this panel's coloured route
        idx=[i for i,pt in enumerate(stops) if inside(pt,r)]
        if not idx: continue
        Rp=np.vstack([dens(sg,0.02) for sg in segs]); kdp=cKDTree(Rp)
        st=st_all[idx]; dd,ii=kdp.query(st); bias=np.median(Rp[ii]-st,axis=0) if len(st)>=3 else np.zeros(2)
        stc=st+bias
        RU=np.vstack([dens(sg,0.5) for sg in segU]); kdR=cKDTree(RU)
        E=app(M,stc); dsn,ix=kdR.query(E)
        for j,i in enumerate(idx):
            x,y=stops[i]
            cand=[(np.hypot(lx-x,ly-y),n) for n,(lx,ly) in labels if inside((lx,ly),r)]
            n=min(cand)[1] if cand and min(cand)[0]<12 else None
            snapped=dsn[j]<=15
            pos=RU[ix[j]] if snapped else E[j]
            stopU.append((pos,n,round(float(dsn[j]),1),snapped))
    # panels whose route is only raster (e.g. 802 top): rebuild from the grey "rest of route" drawn in other panels,
    # and place stops from their number labels (median label->marker offset learned on vector panels)
    raster_panels=[pi for pi,r in enumerate(panels) if pi not in regs and any(inside(xy,r) for n,xy in labels)]
    approx=[]
    if multi and raster_panels and regs:
        offs=[]
        for n,(lx,ly) in labels:
            d=np.hypot(st_all[:,0]-lx,st_all[:,1]-ly); k=int(np.argmin(d))
            if d[k]<12: offs.append(st_all[k]-np.array([lx,ly]))
        off=np.median(offs,axis=0)
        grayU=[]
        for pi in regs:
            r=panels[pi]; M=regs[pi][0]
            grayU+=[app(M,sg) for sg in gray_all if inside(sg.mean(0),r)]
        routeU+=grayU
        GU=np.vstack([dens(sg,0.5) for sg in grayU]); kdG=cKDTree(GU)
        bp=max(regs,key=lambda k:regs[k][1]); Mb=regs[bp][0]; rb=panels[bp]
        for pi in raster_panels:
            r=panels[pi]; Mn=Mb.copy(); Mn[:,2]=Mb[:,2]+Mb[:,:2]@np.array([rb[0]-r[0],rb[1]-r[1]])
            for n,(lx,ly) in labels:
                if not inside((lx,ly),r): continue
                E=app(Mn,np.array([[lx,ly]])+off)[0]; dd,ii=kdG.query(E)
                pos=GU[ii] if dd<40 else E
                stopU.append((pos,n,round(float(dd),1),dd<40)); approx.append(n)
    feats.append(dict(type='Feature',properties=dict(props,kind='percorso'),geometry=dict(type='MultiLineString',coordinates=[ll(sg) for sg in routeU])))
    # de-duplicate stops (same stop shown in two panels): within 8 m and same number
    kept=[]
    for pos,n,dsv,sn in stopU:
        if multi and any(np.hypot(*(pos-q[0]))<8 and n==q[1] for q in kept): continue
        kept.append((pos,n,dsv,sn))
    for pos,n,dsv,sn in sorted(kept,key=lambda q:(q[1] is None,q[1] or 0)):
        feats.append(dict(type='Feature',properties=dict(id=key,linea=name,direzione=direz or None,kind='fermata',n=n,colore=hexc(color),
            agganciata=bool(sn),distanza_dal_percorso_m=dsv,posizione_approssimata=(n in approx) if approx else False),geometry=dict(type='Point',coordinates=ll(pos[None])[0])))
    nos=[q for q in kept if not q[3]]
    info=dict(id=key,page=f"{'1' if f==F1 else '2'}:{pn}",panels=pinfo,stops=len(kept),stops_unsnapped=[(q[1],q[2]) for q in nos],approx=approx,s_ref=round(s0,3))
    print(info,flush=True); report.append(info)
json.dump(dict(type='FeatureCollection',features=feats),open(GEOJSON,'w'))
json.dump(report,open(REPORT,'w'),indent=1)
with open(QUALITA,'w',newline='') as fo:
    w=csv.writer(fo); w.writerow(['linea','pagina','riquadri','scala_m_per_pt','scarto_mediano_m','scarto_p90_m','fermate','fermate_non_agganciate','fermate_approssimate'])
    for x in report:
        ps=x['panels']
        w.writerow([x['id'],x['page'],len(ps),ps[0]['s'],max(p['med_m'] for p in ps),max(p['p90_m'] for p in ps),x['stops'],
                    ';'.join(f'{n}({d} m)' for n,d in x['stops_unsnapped']),';'.join(map(str,sorted(x.get('approx',[]))))])
print(len(report),'pagine-linea scritte in',GEOJSON.name)
