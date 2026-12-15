"""Inspect the saved package independently of layout selection."""
import hashlib, struct, shutil, re, io
from pathlib import Path
from deck import Deck, get, q, role, pi, sid, coords, val, xmltext
from sources import run, norm, sha, dump
from fit import TITLES

def palette(deck,theme):
    colors={}
    root=deck.read(theme)
    for el in get(root,"a:themeElements/a:clrScheme"):
        if len(el):
            colors[el.tag.split("}")[-1]]=el[0].get("lastClr",el[0].get("val"))
    fonts={}
    for f in ("majorFont","minorFont"):
        node=get(root,"a:themeElements/a:fontScheme/a:"+f)
        if node is not None:
            fonts[f]={v.get("script",v.tag.split("}")[-1]):v.get("typeface")
                      for v in node if v.get("script") in (None,"Hans","Hant","Jpan","Hang")}
    return dict(colors=colors,fonts=fonts)

def luminance(rgb):
    def channel(x):
        z=int(x,16)/255
        return z/12.92 if z<=.04045 else ((z+.055)/1.055)**2.4
    return sum(k*channel(rgb[i:i+2]) for i,k in [(0,.2126),(2,.7152),(4,.0722)])

def inspect(path,report,policy,alerts):
    d=Deck(path)
    themes={}
    seen={}
    explicit=set()
    for j,((_,p),rec) in enumerate(zip(d.original,report["slides"]),1):
        def issue(msg):
            alerts.append(f"p{j}: {msg}")
        root=d.read(p)
        layout=d.target(p,kind="slideLayout")
        master=d.target(layout,kind="slideMaster")
        theme=d.target(master,kind="theme")
        if theme not in themes:
            themes[theme]=palette(d,theme)
        if layout!=rec["layout"] or master is None or root.get("show") in ("false","0"):
            issue("layout mismatch or hidden slide")
        slots={pi(s):s for s in get(d.read(layout),"p:cSld/p:spTree") if pi(s) is not None}
        note=d.target(p,kind="notesSlide")
        actual=next((xmltext(x) for x in get(d.read(note),"p:cSld/p:spTree") if role(x)=="body"),"") if note else ""
        if not actual or not norm(actual).startswith(norm(rec["notes"])) or d.target(note,kind="slide")!=p:
            issue("notes do not map back to page")
        data=rec["readback"]=dict(master=master,theme=theme,objects=[],notes_hash=hashlib.sha256(actual.encode()).hexdigest())
        ids=set()
        for x in get(root,"p:cSld/p:spTree"):
            if sid(x)<0:
                continue
            idx=pi(x)
            box=d.box(x,layout)
            obj=dict(id=sid(x),slot=idx,type=role(x),box=box,geometry="local" if coords(x) else "inherited")
            data["objects"].append(obj)
            if idx is not None:
                if idx in ids or idx not in slots or role(slots[idx])!=role(x):
                    issue(f"duplicate or mismatched slot {idx}")
                ids.add(idx)
                if idx in slots:
                    obj["layout_box"]=d.box(slots[idx],layout)
            if box and (min(box[:2])<-.5 or any(box[i]+box[i+2]>d.size[i]+.5 for i in (0,1))):
                issue(f"shape {sid(x)} out of bounds")
            if role(x) in (*TITLES,"sldNum","ftr") and box:
                key=(layout,idx)
                if key in seen and seen[key]!=box and not rec.get("position_reason"):
                    issue("inconsistent position for slot "+str(idx))
                seen[key]=box
            obj["pt"]=sorted({int(n.get("sz"))/100 for n in x.iter(q("a:rPr")) if n.get("sz")})
            for n in x.iter():
                name=n.get("typeface")
                if name and not name.startswith("+"):
                    explicit.add(name)
            blip=get(x,"p:blipFill/a:blip")
            if blip is not None and box:
                part=d.target(p,blip.get(q("r:embed")))
                if not part or part not in d.files:
                    issue("unresolved image "+str(sid(x)))
                    continue
                raw=d.files[part]
                obj.update(media=part,sha256=hashlib.sha256(raw).hexdigest())
                try:
                    if raw.startswith(b"\x89PNG"):
                        w,h=struct.unpack(">II",raw[16:24])
                    else:
                        from PIL import Image
                        w,h=Image.open(io.BytesIO(raw)).size
                    ratio=box[2]/box[3]/(w/h)
                    obj.update(px=[w,h],ppi=round(w*72/box[2]),aspect_error=round(abs(1-ratio),5))
                    if abs(1-ratio)>.005:
                        issue("check crop/aspect "+part)
                    if obj["ppi"]<policy.get("min_ppi",100):
                        issue("low effective resolution "+part)
                except Exception:
                    issue("unknown image dimensions "+part)
        if slots and not ids and not rec.get("fallback_reason"):
            issue("no template slots used")
        if rec["mapping"]["mode"]=="matched":
            for a in rec["mapping"]["assignments"]:
                if a["slot"] is not None and a["slot"] not in ids:
                    issue("assigned slot missing on disk")
        for f in rec.get("image_hashes",[]):
            if not any(v.get("sha256")==f for v in data["objects"]):
                issue("image changed in saved deck")
        for ref in rec.get("figures",[]):
            ev=ref.get("evidence",0)
            text="\n".join(v["text"] for v in rec["visible"])
            if not (ref.get("label") and norm(ref["label"]) in norm(text) and
                    1<=ev<=len(rec.get("evidence",[])) and ref.get("original") and
                    norm(ref["original"]) in norm(rec["evidence"][ev-1]["locator"])):
                issue("figure label/locator mismatch")
        if any("media" in o for o in data["objects"]) and not rec.get("figures") and not rec.get("decorative"):
            issue("map images via figures or explain decorative media")
    report["themes"]=themes
    report["font_matches"]={}
    if shutil.which("fc-match"):
        for font in sorted(explicit|set(policy.get("check_fonts",[]))):
            match=run(["fc-match","-f","%{family}",font],8)
            report["font_matches"][font]=match
            if font.casefold() not in match.casefold().split(","):
                alerts.append("font substitution: "+font+" -> "+match)
    else:
        report["font_probe"]="fc-match unavailable; check exported fonts"
    for theme,v in themes.items():
        pairs=[]
        for fg,bg in policy.get("contrast",[]):
            a,b=[v["colors"].get(key,key) for key in (fg,bg)]
            if not all(re.fullmatch("[0-9a-fA-F]{6}",s or "") for s in (a,b)):
                alerts.append("unknown contrast colors")
                continue
            x,y=sorted((luminance(a),luminance(b)))
            ratio=round((y+.05)/(x+.05),2)
            pairs.append([fg,bg,ratio])
            if ratio<policy.get("min_contrast",4.5):
                alerts.append(f"low declared contrast {fg}/{bg} {ratio}")
        v["declared_contrast"]=pairs

def check_previews(out,report,alerts):
    files=report.get("png",[])
    report["preview_hashes"]={n:sha(out/n) for n in files}
    if not files:
        return
    if len(files)!=len(report["slides"]):
        alerts.append("preview count mismatch")
    try:
        from PIL import Image, ImageStat
    except ImportError:
        report["pixel_check"]="Pillow unavailable"
        return
    W,H=report["points"]
    for rec,name in zip(report["slides"],files):
        with Image.open(out/name) as src:
            im=src.convert("L")
            if abs(im.width/im.height-W/H)>.01:
                alerts.append("preview size mismatch "+name)
            rec["preview"]=name
            for o in rec["readback"]["objects"]:
                if "media" not in o:
                    continue
                x,y,w,h=o["box"]
                crop=im.crop((round(x*im.width/W),round(y*im.height/H),
                              round((x+w)*im.width/W),round((y+h)*im.height/H)))
                o["render_stddev"]=round(ImageStat.Stat(crop).stddev[0],2)
                if o["render_stddev"]<2:
                    alerts.append(f"{name}: near blank image frame {o['id']}")
