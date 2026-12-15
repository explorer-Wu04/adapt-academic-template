"""Run a synthetic migration and independent fault injections, without Office."""
import sys, json, subprocess, tempfile, copy
from pathlib import Path
from pptx import Presentation
from PIL import Image

K=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
    root=Path(folder)
    def run(*args):
        return subprocess.run([sys.executable,"-B",*args],cwd=root,capture_output=True,text=True)
    def get(path):
        return json.loads((root/path).read_text(encoding="utf8"))
    demo=run(K/"examples/demo.py")
    assert demo.returncode==0,demo.stderr
    gold=get("plan.json")
    def build(name,change=None,expected=None,failure=False):
        plan=copy.deepcopy(gold)
        if change:
            change(plan)
        (root/"plan.json").write_text(json.dumps(plan),encoding="utf8")
        r=run(K/"scripts/talk.py","--case","case.json","--out",name,"--draft")
        assert bool(r.returncode)==failure,(name,r.stderr)
        a=get(name+"/audit.json")
        real=[x for x in a["issues"] if x not in ("draft: no render","pending visual and scientific review")]
        if expected:
            assert any(expected in msg for msg in real),(name,expected,real)
        else:
            assert not real,(name,real)
        assert a["status"]==("failed" if failure else "partial")
        print("PASS",name,expected or "no unscheduled warnings")
        return a
    good=build("good")
    file=root/"good"/good["deck"]
    slides=Presentation(file).slides
    assert len(slides)==3 and all(s.notes_slide.notes_text_frame.text for s in slides)
    assert [s["mapping"]["layout"] for s in good["slides"]]==[1,4,2]
    assert good["template_check"]["changed"]==[] and good["template_check"]["same_size"]
    table=next(s.table for s in slides[1].shapes if s.has_table)
    assert [table.cell(i,1).text for i in (1,2)]==["18","12"]
    assert all(sum(s.is_placeholder for s in slide.shapes)>=2 for slide in slides)
    build("long",lambda p:p["slides"][2].update(title="超长标题"*80),"needs ~")
    build("number",lambda p:p["slides"][2].update(claim="92 s"),"numbers to reconcile")
    build("wrong_quote",lambda p:p["slides"][0]["evidence"][0].update(quote="something else"),"quote_mismatch")
    build("coverage",lambda p:p["coverage"]["S1"].update(read=[1]),"full source")
    build("slot",lambda p:p["slides"][1].update(layout=6),"insufficient compatible slots")
    build("missing_layout",lambda p:p["slides"][1].update(layout=500),"no compatible layout",True)
    build("missing_source",lambda p:p["slides"][1]["blocks"][0].update(take=[2,20]),"starting slide 2",True)
    build("time",lambda p:p["constraints"].update(seconds=20),"speaking time")
    build("count",lambda p:p["constraints"].update(count=2),"page budget")
    build("contract",lambda p:p.update(fields={}),"contract field")
    build("contrast",lambda p:p["style"].update(contrast=[["lt1","lt1"]]),"low declared contrast")
    def swapped(p):
        p["slides"][1]["blocks"][0].update(bindings=[[2,2,1,"B"]])
    build("swapped",swapped,"disagrees")
    # Geometry fixture only, no scientific claim.
    im=Image.new("RGB",(1200,360),"white")
    im.paste("black",(0,0,600,360))
    im.save(root/"wide.png")
    def picture(p):
        p["slides"][2].update(blocks=[dict(image="wide.png",alt="geometry fixture")],
                               decorative="synthetic aspect target")
    check=build("wide",picture)
    obj=next(o for o in check["slides"][2]["readback"]["objects"] if "media" in o)
    assert obj["aspect_error"]<.001 and obj["ppi"]>=100
    def mismatch(p):
        picture(p)
        p["slides"][2].update(figures=[dict(label="Figure missing",original="Fig. Z",evidence=1)])
    build("label",mismatch,"figure label")
    (root/"ledger/S1-0001.txt").write_text("tampered",encoding="utf8")
    build("stale",None,"changed_ledger_page")
    print("All synthetic checks passed.")
