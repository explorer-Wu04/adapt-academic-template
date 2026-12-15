"""Inventory real inputs before choosing edit, adaptation or generation."""
from pathlib import Path
import argparse, json, shutil, sys
from deck import Deck, get, xmltext, role, sid
from sources import dump, sha, run

def scan_deck(path):
    d = Deck(path)
    inv = d.inventory()
    inv["masters"] = []
    for name in sorted(d.files):
        if name.startswith("ppt/slideMasters/slideMaster") and name.endswith(".xml"):
            tree=get(d.read(name),"p:cSld/p:spTree")
            inv["masters"].append(dict(part=name,shapes=[dict(id=sid(v),text=xmltext(v),
                role=role(v),box=d.box(v,name)) for v in tree if sid(v)>=0]))
    for row in inv["layouts"]:
        row["master"]=d.target(row["part"],kind="slideMaster")
    for row in inv["slides"]:
        path=row["part"]
        note=d.target(path,kind="notesSlide")
        row["notes"]=next((xmltext(x) for x in get(d.read(note),"p:cSld/p:spTree")
                            if role(x)=="body"),"") if note else ""
        for obj,node in zip(row["shapes"],[v for v in get(d.read(path),"p:cSld/p:spTree") if sid(v)>=0]):
            obj["text"]=xmltext(node)
    return inv

def collect(root, out):
    root=Path(root).resolve()
    out=Path(out)
    out.mkdir(exist_ok=True,parents=True)
    info={"tools":{k:shutil.which(k) for k in ("soffice","libreoffice","pdftotext","pdffonts",
                "pdftoppm","tesseract","fc-match")},"python":sys.version,"files":{}}
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.is_symlink() or out.resolve() in p.parents:
            continue
        rel=p.relative_to(root).as_posix()
        row=info["files"][rel]={"bytes":p.stat().st_size,"sha256":sha(p)}
        print(rel,row["bytes"])
        try:
            if p.name in ("case.json","slide-workorder.json","material.json"):
                data=json.loads(p.read_text(encoding="utf-8-sig"))
                row["keys"]=list(data) if isinstance(data,dict) else type(data).__name__
                if p.name!="material.json":
                    print(json.dumps(data,ensure_ascii=False,indent=2)[:9500])
            if p.suffix.lower() in (".pptx",".potx"):
                inv=scan_deck(p)
                row["inventory"]=str(len(info["files"]))+"-"+p.stem+".json"
                dump(out/row["inventory"],inv)
                print(" ",inv["points"],len(inv["slides"]),"slides",row["inventory"])
                for layout in inv["layouts"]:
                    print(" ",layout["layout"],layout["name"],[(s["slot"],s["role"]) for s in layout["shapes"] if s["slot"] is not None])
        except Exception as ex:
            row["error"]=str(ex)
            print(" inspect manually:",ex)
    dump(out/"inventory.json",info)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",nargs="?",default="/input")
    p.add_argument("--out",default="intake")
    a=p.parse_args()
    collect(a.root,a.out)
