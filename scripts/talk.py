"""Inspect a real template, build the talk and check the exported document."""
import argparse, json, math, re, shutil, tempfile, platform, time, zipfile
from pathlib import Path
from itertools import combinations
from sources import check, norm, dump, run, pages, sha
from deck import Deck, get, xmltext, role, q, parse
import posixpath
from proof import preflight, check_template, history
from fit import arrange
from readback import inspect, check_previews
from urllib.parse import unquote


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8-sig"))


def inputs(s):
    return s.get("blocks",s.get("items",[]))


def required(contract):
    if isinstance(contract,list):
        return [v if isinstance(v,str) else v.get("name",v.get("field")) for v in contract if isinstance(v,(str,dict))]
    if not isinstance(contract,dict):
        return []
    if isinstance(contract.get("properties"),dict):
        return list(contract["properties"])
    for k in ("required_fields","fields","required","result_fields","required_keys"):
        if isinstance(contract.get(k),(list,dict)):
            return required(contract[k])
    return list(contract)


def check_package(path, expected):
    warnings = []
    with zipfile.ZipFile(path) as z:
        if z.testzip():
            raise ValueError("bad zip CRC")
        names = set(z.namelist())
        for n in names:
            if not n.endswith((".xml",".rels")):
                continue
            root = parse(z.read(n))
            if n.endswith(".rels"):
                for v in root:
                    if v.get("TargetMode")=="External":
                        continue
                    target = unquote(v.get("Target").split("#")[0])
                    if not target:
                        continue
                    resolved = posixpath.normpath(posixpath.join(posixpath.dirname(posixpath.dirname(n)),target)).lstrip("/")
                    if resolved not in names:
                        warnings.append(f"missing {resolved} via {n}")
    d = Deck(path)
    if len(d.original)!=expected:
        warnings.append("slide count after save")
    for j,(_,p) in enumerate(d.original,1):
        g = get(d.read(p),"p:cSld/p:spTree")
        if not xmltext(g):
            warnings.append(f"p{j}: no editable text")
        ids = [v.get("id") for v in g.iter(q("p:cNvPr"))]
        if len(ids)!=len(set(ids)):
            warnings.append(f"p{j}: duplicate shape id")
        note = d.target(p,kind="notesSlide")
        if not note or not any(role(s)=="body" and xmltext(s) for s in get(d.read(note),"p:cSld/p:spTree")):
            warnings.append(f"p{j}: empty notes")
        if not d.target(p,kind="slideLayout"):
            warnings.append(f"p{j}: missing layout")
    return warnings


def geometry(j, data, alerts):
    for a,b in combinations(data["visible"],2):
        if not (a["box"] and b["box"] and (a["text"] or a["kind"]=="pic") and (b["text"] or b["kind"]=="pic")):
            continue
        x,y,w,h = a["box"]
        l,t,u,v = b["box"]
        area = max(0,min(x+w,l+u)-max(x,l))*max(0,min(y+h,t+v)-max(y,t))
        if area > .06*min(w*h,u*v):
            alerts.append(f"p{j}: inspect overlapping frames {a['id']}, {b['id']}")
    for e in data["edits"]:
        if e.get("kind")!="sp" or not e.get("pt"):
            continue
        size = e["pt"]
        width,height = e["box"][2:]
        lines = sum(max(1,math.ceil(sum(1 if ord(c)>255 else .53 for c in line)*size/max(1,width-10)))
                    for line in e["now"].split("\n"))
        if 1.12*lines*size > height+1:
            alerts.append(f"p{j}: estimated overflow shape {e['id']}")


def numbers(s):
    return set(re.findall(r"(?<![A-Za-z\d])[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?%?",s.replace("−","-")))


def verify_slide(j,s,root,book,record,alerts):
    evidence = s.get("evidence",[])
    if not evidence:
        alerts.append(f"p{j}: missing evidence")
    for e in evidence:
        e["check"] = check(e,root,book)
        if e["check"] not in ("visual_review_recorded","quote_located"):
            alerts.append(f"p{j}: {e['check']} {e.get('locator','')}")
    visible = "\n".join(k["text"] for k in record["visible"])
    if norm(s["title"]) not in norm(visible):
        alerts.append(f"p{j}: planned title absent")
    if not s.get("notes") or norm(s["notes"]) in norm(visible):
        alerts.append(f"p{j}: notes missing or repeat slide")
    source = " ".join(str(e.get(k,"")) for e in evidence for k in ("quote","locator","visual_check"))
    seen = numbers(source)
    for binding in record.get("bindings",[]):
        if "values" in binding:
            seen |= numbers(str(binding["values"]))
    for derivation in s.get("derived",[]):
        if derivation.get("formula") and derivation.get("inputs"):
            seen |= numbers(str(derivation.get("value","")))
    for mark in s.get("nondata",[]):
        if mark.get("reason"):
            seen |= numbers(str(mark["value"]))
    speech=s["notes"]
    for entry in evidence:
        speech=speech.replace(f"{entry['source']} p.{entry['page']} {entry['locator']}","")
    extra = numbers(visible+"\n"+speech+"\n"+s["claim"])-seen
    if record.get("mapping",{}).get("mode")=="matched":
        for item,a in zip(record["edits"],record["mapping"]["assignments"]):
            if a["kind"]=="footer" and item.get("now")==str(j):
                extra.discard(str(j))
    if extra:
        alerts.append(f"p{j}: numbers to reconcile {sorted(extra)}")
    geometry(j,record,alerts)


def render(src,output,report,warnings,provided=None):
    pdf = src.with_suffix(".pdf")
    if provided:
        path = Path(provided)
        if path.stat().st_mtime < src.stat().st_mtime:
            raise ValueError("stale PDF")
        if path.resolve()!=pdf.resolve():
            shutil.copyfile(path,pdf)
        report["renderer"] = "external, see review"
    else:
        engine = shutil.which("soffice") or shutil.which("libreoffice")
        if not engine:
            raise RuntimeError("no Office renderer found")
        report["renderer"] = run([engine,"--version"],15).strip()
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            tmp = Path(tmp)
            run([engine,"-env:UserInstallation="+(tmp/"profile").as_uri(),"--headless","--convert-to",
                 "pdf","--outdir",tmp,src.resolve()],105)
            shutil.copyfile(tmp/pdf.name,pdf)
    if not pdf.read_bytes().startswith(b"%PDF"):
        raise ValueError("not PDF")
    report["pdf"] = pdf.name
    report["pdf_sha256"] = sha(pdf)
    texts = pages(pdf)
    report["pdf_pages"] = len(texts)
    if len(texts)!=len(report["slides"]):
        warnings.append("PDF page count differs")
    for j,(row,txt) in enumerate(zip(report["slides"],texts),1):
        for s in row["visible"]:
            missing=[line for line in s["text"].splitlines() if norm(line) and norm(line) not in norm(txt)]
            if missing and all(norm(line).upper() in norm(txt) for line in missing):
                row.setdefault("pdf_case_changes",[]).append(s["id"])
                continue
            if missing:
                warnings.append(f"p{j}: PDF text check shape {s['id']} (inspect extraction order or clipping)")
    if shutil.which("pdffonts"):
        report["pdf_fonts"] = run(["pdffonts",pdf]).splitlines()[2:]
    if shutil.which("pdftoppm"):
        run(["pdftoppm","-scale-to",1250,"-png",pdf,output/"preview"])
        report["png"] = sorted((p.name for p in output.glob("preview-*.png")),
                                 key=lambda name:int(re.search(r"-(\d+)",name)[1]))
    else:
        try:
            import fitz
            with fitz.open(pdf) as doc:
                report["png"]=[]
                for j,pg in enumerate(doc,1):
                    name=f"preview-{j:03}.png"
                    pg.get_pixmap(dpi=125).save(output/name)
                    report["png"].append(name)
        except ImportError:
            report["png_note"]="no pdftoppm or PyMuPDF; inspect PDF directly"
    check_previews(output,report,warnings)


def finish(case,plan,out,report):
    issues = report["issues"]
    results = dict(plan.get("fields",{}))
    results.setdefault("editable_source",report.get("deck"))
    results.setdefault("export_artifact",report.get("pdf"))
    results.setdefault("content_map",[{k:v for k,v in r.items() if k not in ("visible","edits")}
                                      for r in report["slides"]])
    results.setdefault("compliance_checks",dict(actual_slides=len(report["slides"]),
        seconds=report.get("seconds"),requirements=report.get("constraints"),
        pdf_pages=report.get("pdf_pages"),template=report.get("template_check"),
        review=report.get("review"),issues=issues))
    results.setdefault("exceptions",list(plan.get("exceptions",[]))+issues)
    results.setdefault("slides",report["slides"])
    results.setdefault("sources",report["sources"])
    results.setdefault("uncertainty",report["uncertainty"])
    results.setdefault("change_log",plan.get("changes",[]))
    results.setdefault("artifacts",{k:report[k] for k in ("deck","pdf","png") if k in report})
    results.setdefault("main_result",plan.get("thesis"))
    results.update(case_id=case["case_id"],status="partial",audit_file="audit.json")
    for key in required(case.get("output_contract",{})):
        if key and (key not in results or results[key] is None or results[key]==""):
            if key not in ("editable_source","export_artifact"):
                issues.append("fill contract field or adapt contract parser: "+key)
            results[key] = None
    if not report.get("review"):
        issues.append("pending visual and scientific review")
    if "exceptions" not in plan.get("fields",{}):
        results["exceptions"]=list(plan.get("exceptions",[]))+issues
    if not issues and report.get("pdf") and not plan.get("partial"):
        results["status"]="complete"
    report["status"] = results["status"]
    if not report.get("deck") and any(i.startswith("failed:") for i in issues):
        report["status"]=results["status"]="failed"
    if report.get("deck"):
        dump(out/"evidence.json",report["slides"])
    report["page_issues"]={str(j):[a for a in issues if re.search(rf"\bp{j}\b",a)]
                           for j in range(1,len(report["slides"])+1)}
    results["issues"] = issues
    dump(out/"audit.json",report)
    dump(out/"result.json",results)
    if report.get("deck"):
        history(out,report,plan)
        dump(out/"changes.json",dict(lineage=report.get("lineage"),changes=report["changes"],
             pages=[dict(page=r["page"],reason=r.get("reason"),edits=r["edits"]) for r in report["slides"]]))
        dump(out/"timing.json",dict(seconds=report.get("seconds"),schedule=[
            dict(page=r["page"],role=r.get("role"),seconds=r["seconds"],title=r["title"]) for r in report["slides"]]))
    print(results["status"],len(report["slides"]),"slides",len(issues),"issues",issues[:12])


def build(args):
    case, plan = load(args.case), load(args.plan)
    out = Path(args.out)
    out.mkdir(parents=True,exist_ok=True)
    root = Path(args.index).parent
    book = load(args.index)
    plan.setdefault("base",plan.get("template"))
    src = Path(plan["base"])
    retired = None
    if args.verify_pdf:
        previous = load(out/"audit.json")
        if (previous["base_sha256"]!=sha(src) or previous["case_sha256"]!=sha(args.case)
            or previous["index_sha256"]!=sha(args.index) or previous["plan_sha256"]!=sha(args.plan)):
            raise ValueError("case, base, index or plan changed: rebuild first")
    elif (out/"audit.json").exists():
        # Retire only artifacts named by the previous build in this case's own output directory.
        old = load(out/"audit.json")
        if old.get("case_id")!=case["case_id"]:
            raise ValueError("use a separate output directory per case")
        for name in [old.get("pdf"), *old.get("png",[]),old.get("deck"),"plan.json","result.json","audit.json","notes.md","timing.json","changes.json","evidence.json"]:
            if not name or Path(name).name!=name or not name.endswith((".pdf",".png",".pptx",".json",".md")):
                continue
            path = out/name
            if path.is_file() and not path.is_symlink():
                if retired is None:
                    retired = Path(tempfile.mkdtemp(prefix="prior-build-",dir=Path.cwd()))
                    print("prior build retained at", retired)
                shutil.copy2(path,retired/name)
    alerts = []
    report = dict(case_id=case["case_id"],issues=alerts,slides=[],sources={k:dict(file=Path(v["file"]).name,
              sha256=v.get("sha256"),error=v.get("error")) for k,v in book.items()},uncertainty=plan.get("uncertainty",[]),
              changes=plan.get("changes",[]),review=None,python=platform.python_version(),
              base=src.name,plan_sha256=sha(args.plan),constraints=plan.get("constraints",{}),
              index_sha256=sha(args.index),case_sha256=sha(args.case))
    start = time.monotonic()
    try:
        if not args.verify_pdf:
            dump(out/"result.json",dict(case_id=case["case_id"],status="partial",issues=["build pending"],
                 **{k:v for k,v in plan.get("fields",{}).items() if k not in ("case_id","status","issues")}))
        for k,v in book.items():
            if not Path(v["file"]).is_file() or sha(v["file"])!=v.get("sha256"):
                alerts.append("missing or changed source "+k)
        d = Deck(src)
        origin=preflight(plan,book,report,alerts)
        report.update(base_sha256=sha(src),points=d.size,theme_fonts=d.inventory()["theme_fonts"])
        slides = plan["slides"]
        if not slides:
            raise ValueError("no slides")
        c = plan.get("constraints",{})
        duration = sum(s.get("seconds",0) for s in slides)
        report["seconds"] = duration
        if not c.get("audience") or not c.get("seconds") or not any(k in c for k in ("count","max","min")):
            alerts.append("record audience, time and slide constraints")
        if not plan.get("thesis") or not plan.get("uncertainty"):
            alerts.append("record thesis and uncertainty")
        if any(s.get("seconds",0)<=0 for s in slides) or duration>c.get("seconds",float("inf")):
            alerts.append("recheck speaking time")
        if len(slides)!=c.get("count",len(slides)) or len(slides)>c.get("max",len(slides)) or len(slides)<c.get("min",1):
            alerts.append("page budget")
        for j,s in enumerate(slides,1):
            if not all(s.get(k) for k in ("title","claim","role","notes")):
                alerts.append(f"p{j}: incomplete story or notes")
            anchors = [f"{e['source']} p.{e['page']} {e['locator']}" for e in s.get("evidence",[])]
            notes = s["notes"] + (("\n\n"+" | ".join(anchors)) if anchors else "")
            compiled,bindings,mapping=arrange(s,d,origin,book,alerts,j,plan.get("style",{}))
            row = d.slide(compiled,notes)
            row["mapping"]=mapping
            row["bindings"]=bindings
            row.update({k:v for k,v in s.items() if k not in ("items","blocks","layout","part","edits","visible","bindings","mapping")})
            row["image_hashes"]=[sha(item["image"]) for item in inputs(s) if "image" in item]
            row["page"] = j
            report["slides"].append(row)
            verify_slide(j,s,root,book,row,alerts)
        alerts.extend(d.warnings)
        target = out/Path(plan.get("filename","presentation.pptx")).name
        if target.suffix!=".pptx" or target.resolve()==src.resolve():
            raise ValueError("use a separate .pptx output")
        if args.verify_pdf:
            if load(out/"audit.json")["deck_sha256"]!=sha(target) or load(out/"audit.json")["plan_sha256"]!=sha(args.plan):
                raise ValueError("regenerate after changes")
        else:
            with tempfile.TemporaryDirectory(dir=out) as tmp:
                candidate=Path(tmp)/target.name
                d.save(candidate)
                alerts.extend(check_package(candidate,len(slides)))
                candidate.replace(target)
            if retired:
                for name in [old.get("pdf"), *old.get("png",[]),old.get("deck")]:
                    if name and Path(name).name==name and (retired/name).is_file() and name!=target.name:
                        shutil.move(str(out/name),retired/("prior-"+name))
        report.update(deck=target.name,deck_sha256=sha(target))
        if args.verify_pdf:
            alerts.extend(check_package(target,len(slides)))
        check_template(plan,report,target,alerts)
        inspect(target,report,plan.get("style",{}),alerts)
        dump(out/"evidence.json",report["slides"])
        (out/"notes.md").write_text("\n\n".join(f"## {j}. {s['title']} ({s.get('seconds',0)}s)\n\n{s['notes']}"
            for j,s in enumerate(slides,1)),encoding="utf8")
        dump(out/"plan.json",plan)
        dump(out/"audit.json",report)
        dump(out/"result.json",dict(case_id=case["case_id"],status="partial",issues=["render pending"],slides=report["slides"]))
        if args.draft:
            alerts.append("draft: no render")
        else:
            render(target,out,report,alerts,args.verify_pdf)
    except Exception as ex:
        if retired and not report.get("deck"):
            report["prior_backup"]=str(retired)
        alerts.append(f"failed: {type(ex).__name__}: {ex}")
        raise
    finally:
        report["script_seconds"]=round(time.monotonic()-start,3)
        finish(case,plan,out,report)


def finalize(args):
    out = Path(args.out)
    case, plan, review = load(args.case), load(args.plan), load(args.finalize)
    report = load(out/"audit.json")
    plan.setdefault("base",plan.get("template"))
    for file,digest in report.get("preview_hashes",{}).items():
        if sha(out/file)!=digest:
            raise ValueError("preview changed: "+file)
    if report["case_id"]!=case["case_id"] or report["plan_sha256"]!=sha(args.plan):
        raise ValueError("case or plan changed: rebuild")
    if (sha(args.case)!=report["case_sha256"] or sha(plan["base"])!=report["base_sha256"]
            or sha(args.index)!=report["index_sha256"]):
        raise ValueError("case, base or index changed: rebuild")
    for key,rec in load(args.index).items():
        if rec.get("sha256") and sha(rec["file"])!=report["sources"][key]["sha256"]:
            raise ValueError("source changed: "+key)
    for k in ("deck","pdf"):
        if not report.get(k) or sha(out/report[k])!=report[k+"_sha256"]:
            raise ValueError("missing or changed artifact: "+k)
    for k,v in report.get("inputs",{}).items():
        if sha(v["file"])!=v["sha256"]:
            raise ValueError("input changed: "+k)
    for s,r in zip(plan["slides"],report["slides"]):
        if [sha(item["image"]) for item in inputs(s) if "image" in item]!=r["image_hashes"]:
            raise ValueError("image changed: "+s["title"])
    if not all(review.get(k) for k in ("science","render","template","contract")):
        raise ValueError("record concrete checks in science, render, template and contract")
    if not isinstance(review["render"],list) or not all(review["render"]) or len(review["render"])!=len(report["slides"]):
        raise ValueError("record one render observation per slide")
    if review.get("deck_sha256")!=report["deck_sha256"] or review.get("pdf_sha256")!=report["pdf_sha256"]:
        raise ValueError("review must identify current deck_sha256 and pdf_sha256")
    report["review"] = review
    report["issues"] = [i for i in report["issues"] if i!="pending visual and scientific review"]
    report["issues"].extend(review.get("unresolved",[]))
    finish(case,plan,out,report)


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--inspect")
    p.add_argument("--case",default="/input/case.json")
    p.add_argument("--index",default="ledger/index.json")
    p.add_argument("--plan",default="plan.json")
    p.add_argument("--out",default="/app/output")
    p.add_argument("--draft",action="store_true")
    p.add_argument("--finalize",help="review JSON for existing deck and PDF")
    p.add_argument("--verify-pdf",help="validate separately exported PDF against unchanged draft")
    a = p.parse_args()
    if a.inspect:
        print(json.dumps(Deck(a.inspect).inventory(),ensure_ascii=False,indent=2))
    elif a.finalize:
        finalize(a)
    else:
        build(a)
