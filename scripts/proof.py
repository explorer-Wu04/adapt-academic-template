"""Bind source cells and old objects, compare actual template parts and versions."""
from copy import deepcopy
from pathlib import Path
import csv, hashlib, json, re, zipfile
from deck import Deck, NS, get, sid, xmltext, q
from sources import sha, norm, dump

def objects(deck, n):
    if not 1<=n<=len(deck.original):
        raise ValueError(f"starting slide {n} missing")
    part=deck.original[n-1][1]
    return part,{sid(x):x for x in get(deck.read(part),"p:cSld/p:spTree") if sid(x)>=0}

def transfer(old, item):
    page,i=item["take"]
    part,shapes=objects(old,page)
    x=shapes[i]
    table=get(x,"a:graphic/a:graphicData/a:tbl")
    img=get(x,"p:blipFill/a:blip")
    if table is not None:
        if any(v.get("gridSpan") or v.get("rowSpan") for v in table.iter(q("a:tc"))):
            raise ValueError("rebuild merged table manually")
        item["rows"]=[[xmltext(c) for c in r.findall("a:tc",NS)] for r in table.findall("a:tr",NS)]
    elif img is not None:
        crop=get(x,"p:blipFill/a:srcRect")
        if crop is not None and any(int(v) for v in crop.attrib.values()):
            raise ValueError("original image is cropped; verify and crop from source")
        item["_blob"]=old.files[old.target(part,img.get(q("r:embed")))]
        item["image"]="embedded"
    elif get(x,"p:txBody") is not None and xmltext(x):
        item["text"]=xmltext(x)
    else:
        raise ValueError("unsupported object migration, inspect source shape")

def compile_page(s, old, book, alerts, n):
    page=deepcopy(s)
    log=[]
    for i,item in enumerate(page.get("items",[]),1):
        if "take" in item:
            if not old or any(k in item for k in ("rows","image","text")):
                raise ValueError("take needs starting deck and an empty target slot")
            transfer(old,item)
        if "csv" in item:
            spec=item["csv"]
            f=Path(book[spec["source"]]["file"])
            with f.open(encoding="utf-8-sig",newline="") as fp:
                rows=list(csv.reader(fp,delimiter=spec.get("delimiter",",")))
            rr,cc=spec["rows"],spec["cols"]
            if not rr or not cc or min(rr+cc)<1:
                raise ValueError("CSV uses positive 1-based indices including header")
            item["rows"]=[[rows[r-1][c-1] for c in cc] for r in rr]
            log.append(dict(item=i,source=spec["source"],rows=rr,columns=cc,values=item["rows"],sha256=sha(f)))
        for binding in item.get("bindings",[]):
            # An exact transcription check for a single source fragment or keyed row.
            r,c,e,key=binding
            if min(r,c,e)<1 or not key:
                raise ValueError("invalid row, column, evidence index or key")
            value=str(item["rows"][r-1][c-1])
            quote=s["evidence"][e-1].get("quote","")
            start=quote.find(key)
            match=start>=0 and quote.count(key)==1 and bool(value) and bool(re.match(
                r"[\s:=]*"+re.escape(value)+r"(?![\dA-Za-z%]|\.\d)",quote[start+len(key):]))
            log.append(dict(item=i,cell=[r,c],value=value,key=key,evidence=e,matched=match))
            if not match:
                alerts.append(f"p{n} item {i} cell {r},{c} disagrees with {key} in evidence {e}")
    return page,log

def preflight(plan, book, report, alerts):
    origin=plan.get("starting")
    old=Deck(origin) if origin else None
    template=plan.get("template")
    report["inputs"]={k:{"file":str(plan[k]),"sha256":sha(plan[k])}
                      for k in ("starting","template","workorder","material") if plan.get(k)}
    report["mode"]=plan.get("mode","unspecified")
    if report["mode"] in ("edit","adapt") and not old:
        alerts.append("missing starting deck for edit/adapt")
    if not template:
        alerts.append("no target template declared")
    elif report["mode"]=="adapt" and sha(template)!=sha(plan["base"]):
        alerts.append("adapt must build on target template")
    if not plan.get("changes"):
        alerts.append("describe changes and rationale")
    coverage=report["coverage"]=plan.get("coverage",{})
    for k,v in book.items():
        pages=set(map(int,v.get("pages",{})))
        entry=coverage.get(k,{})
        if not v.get("pages"):
            alerts.append("no pages indexed "+k)
        if v.get("error"):
            alerts.append("source extraction failed "+k)
        if not entry.get("finding") or not entry.get("read"):
            alerts.append("record actual reading scope for "+k)
        if not set(entry.get("read",[])).issubset(pages):
            alerts.append("invalid page in coverage "+k)
        if plan.get("constraints",{}).get("full_source") and pages!=set(entry.get("read",[])):
            alerts.append("check full source pages "+k)
    changes=[]
    if old:
        for j,s in enumerate(plan["slides"],1):
            if "reuse" in s and sha(plan["base"])!=sha(origin):
                raise ValueError("reuse must refer to actual starting deck, use take for cross-template transfer")
            old_pages=s.get("from_pages",[s["reuse"]] if "reuse" in s else [])
            old_pages=sorted(set(old_pages+[x["take"][0] for x in s.get("blocks",s.get("items",[])) if "take" in x]))
            if old_pages and not s.get("reason"):
                alerts.append(f"p{j}: record migration reason")
            for num in old_pages:
                part,shapes=objects(old,num)
                changes.append(dict(original=num,part=part,page=j,reason=s.get("reason"),
                    previous={i:xmltext(v) for i,v in shapes.items()}))
        missing=set(range(1,len(old.original)+1))-{v["original"] for v in changes}
        for num in sorted(missing):
            reason=plan.get("omitted",{}).get(str(num))
            if not reason or plan.get("constraints",{}).get("preserve_all"):
                alerts.append(f"check omitted starting page {num}")
            changes.append(dict(original=num,page=None,reason=reason))
    report["lineage"]=changes
    return old

def check_template(plan,report,target,alerts):
    template=plan.get("template")
    if not template:
        return
    d=Deck(target)
    with zipfile.ZipFile(template) as z:
        keys=[k for k in z.namelist() if k.startswith(("ppt/slideMasters/","ppt/slideLayouts/","ppt/theme/"))]
        changed=[k for k in keys if d.files.get(k)!=z.read(k)]
        size=get(Deck(template).pres,"p:sldSz")
        target_size=[round(int(size.get(k))/12700,2) for k in ("cx","cy")]
    refs=[]
    for j,(_,part) in enumerate(d.original,1):
        layout=d.target(part,kind="slideLayout")
        master=d.target(layout,kind="slideMaster") if layout else None
        refs.append(dict(page=j,layout=layout,master=master))
        if layout not in keys or master not in keys:
            alerts.append(f"p{j}: layout or master outside template")
    report["template_check"]=dict(parts=len(keys),changed=changed,pages=refs,
        same_size=target_size==d.size,template_sha256=sha(template))
    if changed or target_size!=d.size:
        alerts.append("inspect changed template parts or size")

def history(out,report,plan):
    path=out/"versions.json"
    versions=json.loads(path.read_text(encoding="utf8")) if path.exists() else []
    if versions and versions[-1]["case_id"]!=report["case_id"]:
        raise ValueError("different case in output history")
    current={str(r["page"]):hashlib.sha256(json.dumps(r,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
             for r in report["slides"]}
    previous=versions[-1]["pages"] if versions else {}
    entry=dict(case_id=report["case_id"],revision=len(versions)+1,pages=current,
        changed_pages=sorted(int(i) for i in set(current)|set(previous) if current.get(i)!=previous.get(i)),
        deck_sha256=report.get("deck_sha256"),pdf_sha256=report.get("pdf_sha256"),
        plan_sha256=report["plan_sha256"],changes=plan.get("changes"),status=report["status"])
    if versions and versions[-1]["deck_sha256"]==entry["deck_sha256"] and versions[-1]["plan_sha256"]==entry["plan_sha256"]:
        versions[-1].update(pdf_sha256=entry["pdf_sha256"],status=entry["status"])
    else:
        versions.append(entry)
    dump(path,versions)
