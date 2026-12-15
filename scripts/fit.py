"""Assign semantic blocks to compatible template placeholders; all lengths in pt."""
from itertools import permutations
from math import ceil
import unicodedata, re
from deck import get, role, pi, ph, val, q
from proof import compile_page

TITLES = ("title", "ctrTitle")
CONTENT = ("body", "subTitle", "obj", "pic", "tbl", "chart")
TYPE = {"body": ("body","obj","subTitle"), "subtitle": ("subTitle","body","obj"),
        "picture": ("pic","obj"), "table": ("tbl","obj")}
DEFAULT = dict(title=[34,32,30,28,26], cover=[40,36,34,32,28], body=[24,22,20,18],
               subtitle=[22,20,18], table=[18,16,14], caption=[15,14], footer=[12])

def glyphs(text):
    return sum(1 if unicodedata.east_asian_width(c) in "WF" else
               .32 if c in " .,il!:|" else .83 if c in "WMO@" else .57 for c in str(text))

def need(text,w,pt,gap):
    lines=str(text).split("\n")
    return sum(max(1,ceil(glyphs(l)*pt/max(1,w-16))) for l in lines)*pt*1.25+8+gap*(len(lines)-1)

def fit(item, kind, box, policy, warnings, label):
    if kind=="picture":
        return
    scale=policy.get("sizes",{}).get(kind,DEFAULT[kind])
    if not scale or min(scale)<=0:
        raise ValueError("invalid font ladder: "+kind)
    if "pt" in item and item["pt"]<min(scale):
        warnings.append(label+" below configured minimum")
    if policy.get("font"):
        item.setdefault("font",policy["font"])
    if policy.get("colors",{}).get(kind):
        item.setdefault("color",policy["colors"][kind])
    if kind=="table":
        rows=item["rows"]
        weights=item.get("weights",[1]*len(rows[0]))
    for pt in [item["pt"]] if "pt" in item else scale:
        item["pt"]=pt
        if kind=="table":
            h=max(need(c,box[2]*weights[k]/sum(weights),pt,0) for row in rows for k,c in enumerate(row))*len(rows)
        else:
            item.setdefault("gap",4 if kind=="body" else 0)
            h=need(item["text"],box[2],pt,item["gap"])
        if h<=box[3]+1:
            return
    warnings.append(f"{label} needs ~{h:.0f} pt in {box[3]:.0f} pt; shorten, redistribute or change layout")

def classify(b, cover):
    if "image" in b:
        return "picture"
    if "rows" in b:
        return "table"
    return "subtitle" if cover else "body"

def available(d,path):
    layout=d.read(path)
    g=get(layout,"p:cSld/p:spTree")
    slots=[]
    for x in g:
        if pi(x) is None:
            continue
        b=d.box(x,path)
        if not b or min(b[2:])<=0 or min(b[:2])<-.5 or any(b[i]+b[i+2]>d.size[i]+.5 for i in (0,1)):
            continue
        slots.append(dict(slot=pi(x),type=role(x),box=b,vertical=ph(x).get("orient")=="vert"))
    return slots

def choose(d,blocks,kinds,cover,fixed,master,page):
    options=[]
    for path in d.layouts:
        n=int(re.search(r"(\d+)\.xml$",path)[1])
        if fixed is not None and n!=int(fixed):
            continue
        if master and d.target(path,kind="slideMaster").split("/")[-1]!=master:
            continue
        slots=available(d,path)
        title=next((x for x in slots if x["type"] in TITLES),None)
        rest=[x for x in slots if x["type"] in CONTENT]
        score=0 if title else -110
        layout_type=d.read(path).get("type","")
        if layout_type=="secHead":
            score+=35 if page.get("role")=="section" else -45
        if layout_type in ("vertTx","vertTitleAndTx"):
            score-=75
        if title:
            tw,th=title["box"][2:]
            score-=min(60,max(0,need(page["title"],tw,28,0)-th)/2)
        if layout_type in ("twoObj","twoTxTwoObj") and len(blocks)==2:
            score+=12
        if title:
            score+=30 if (title["type"]=="ctrTitle")==cover else -18
        score-=6*abs(len(rest)-len(blocks))
        best=None
        # Select distinct slots jointly: a flexible text slot must not displace the only picture.
        for seq in permutations(rest,len(blocks)) if len(rest)<=12 else []:
            s=score
            if not all(x["type"] in TYPE[k] and x["slot"]==b.get("slot",x["slot"])
                       for x,b,k in zip(seq,blocks,kinds)):
                continue
            for i,(x,b,k) in enumerate(zip(seq,blocks,kinds)):
                a,t,w,h=x["box"]
                s+=10 if x["type"]==TYPE[k][0] else 0
                s-=60 if x["vertical"] else 0
                s+=min(12,w*h/15000)
                if k in ("body","subtitle"):
                    s-=min(90,max(0,need(b["text"],w,18,4)-h)/3)
                if k in ("picture","table") and h<130:
                    s-=25
                if i and (round(t/20),a)<(round(seq[i-1]["box"][1]/20),seq[i-1]["box"][0]):
                    s-=4
            if best is None or s>best[0]:
                best=(s,seq)
        if best is None:
            if any("slot" in b for b in blocks):
                continue
            best=(score-140,())
        options.append((round(best[0],2),n,title,best[1],slots))
    if not options:
        raise ValueError("no compatible layout; inspect layout number, master, block types and slot ids")
    options.sort(key=lambda v:-v[0])
    return options[0],[(a,b) for a,b,*_ in options[:3]]

def split(area,count):
    x,y,w,h=area
    cols=1 if count<=1 else 2
    rows=ceil(count/cols)
    w=(w-14*(cols-1))/cols
    h=(h-14*(rows-1))/rows
    if min(w,h)<=0:
        raise ValueError("no usable content region")
    return [[x+i%cols*(w+14),y+i//cols*(h+14),w,h] for i in range(count)]

def arrange(s,d,origin,book,alerts,j,policy):
    if "blocks" not in s:
        page,log=compile_page(s,origin,book,alerts,j)
        return page,log,{"mode":"explicit"}
    if any(x in s for x in ("items","reuse")):
        raise ValueError("blocks and raw slide modes are exclusive")
    spec,log=compile_page(dict(s,items=s["blocks"]),origin,book,alerts,j)
    blocks=spec["items"]
    if len(blocks)>4:
        raise ValueError("use at most four blocks or explicit items")
    cover=s.get("role")=="cover"
    kinds=[classify(b,cover) for b in blocks]
    (score,n,title,seq,slots),top=choose(d,blocks,kinds,cover,s.get("layout"),s.get("master",policy.get("master")),s)
    w,h=d.size
    info=dict(mode="matched",layout=n,candidates=top,exceptions=[],slots=slots,assignments=[])
    items=[]
    def emit(it,kind,slot,box):
        if slot:
            it["slot"]=slot["slot"]
        if not slot or slot["box"]!=box:
            it["box"]=box
        it.setdefault("name",kind.capitalize()+" "+str(len(items)+1))
        fit(it,kind,box,policy,alerts,f"p{j} {it['name']}")
        info["assignments"].append(dict(kind=kind,slot=it.get("slot"),frame=box,pt=it.get("pt")))
        items.append(it)
    def exception(reason):
        info["exceptions"].append(reason)
        if not s.get("fallback_reason"):
            alerts.append(f"p{j}: {reason}; inspect and document fallback_reason or remap")
    tbox=title["box"] if title else [.055*w,.045*h,.89*w,.14*h]
    if not title:
        exception("no title slot; editable title in safe area")
    emit(dict(text=s["title"],**s.get("title_style",{})),"cover" if cover else "title",title,tbox)
    if blocks and not seq:
        exception("insufficient compatible slots; divide a safe content region")
        y=max(.2*h,tbox[1]+tbox[3]+10)
        body=next((x for x in slots if x["type"] in ("body","obj") and x["box"][2]>.6*w),None)
        region=s.get("area") or (body["box"] if body else [.055*w,y,.89*w,.9*h-y])
        boxes=split(region,len(blocks))
        seq=[body if i==0 and body and body["type"] in TYPE[k] else None for i,k in enumerate(kinds)]
    else:
        boxes=[x["box"] for x in seq]
    for b,k,slot,box in zip(blocks,kinds,seq,boxes):
        box=b.get("box",box)
        cap=b.pop("caption",None)
        if k=="picture" and not b.get("alt"):
            raise ValueError("provide figure alt text")
        if cap:
            ch=b.pop("caption_h",32)
            x,y,u,v=box
            if v<=ch+12:
                raise ValueError("caption exhausts frame")
            box=[x,y,u,v-ch-6]
        emit(b,k,slot,box)
        if cap:
            emit(dict(text=cap,align="ctr"),"caption",None,[x,y+v-ch,u,ch])
    for key,typ in [("footer","ftr"),("number","sldNum")]:
        value=policy.get(key)
        if not value or (cover and not policy.get("cover_footer")):
            continue
        slot=next((x for x in slots if x["type"]==typ),None)
        if not slot and key+"_box" not in policy:
            exception("no "+typ+" placeholder; specify "+key+"_box")
            continue
        box=policy.get(key+"_box",slot["box"] if slot else None)
        emit(dict(text=str(j) if key=="number" else str(value),align="r" if key=="number" else "ctr"),
             "footer",slot,box)
    spec.update(layout=n,items=items)
    return spec,log,info
