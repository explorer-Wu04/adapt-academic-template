"""Synthetic interface example, not an evaluation case. Run in a new directory."""
from pathlib import Path
import json, sys
from pptx import Presentation
from pptx.util import Inches
S=Path(__file__).resolve().parents[1]/"scripts"
sys.path.insert(0,str(S))
from sources import index, dump
if any(Path(x).exists() for x in ("case.json","plan.json","target.pptx","old.pptx","paper.txt","ledger")):
    raise SystemExit("use an empty directory")
r=Presentation()
r.save("target.pptx")
r.slide_width=Inches(13.33)
r.slide_height=Inches(7.5)
slide=r.slides.add_slide(r.slide_layouts[1])
slide.shapes.title.text="Elapsed time"
table=slide.shapes.add_table(3,2,Inches(1),Inches(2),Inches(5),Inches(2))
for i,row in enumerate([["Route","Time (s)"],["A","18"],["B","12"]]):
    for j,text in enumerate(row):
        table.table.cell(i,j).text=text
r.save("old.pptx")
quote="In one simulated run, elapsed time in seconds was A: 18 and B: 12."
limit="No replicate runs were recorded."
Path("paper.txt").write_text("Simulation. "+quote+"\fLimitations. "+limit,encoding="utf8")
index([Path("paper.txt")],"ledger")
dump("case.json",dict(case_id="example-only",output_contract={"required":["editable_source",
    "export_artifact","content_map","compliance_checks","exceptions","audience"]}))
def anchor(page,where,text,support):
    return dict(source="S1",page=page,locator=where,quote=text,supports=support)
a=anchor(1,"Simulation, first sentence",quote,"single-run times and units")
b=anchor(2,"Limitations",limit,"generalization boundary")
def page(role,title,blocks,seconds,notes,evidence,**extra):
    return dict(role=role,title=title,claim=title,blocks=blocks,seconds=seconds,notes=notes,evidence=evidence,**extra)
slides=[
    page("cover","Which route took less time?",[dict(text="A single simulated comparison")],12,
        "Compare elapsed time for the two routes in one simulated run. We will first read the recorded times.",[a]),
    page("result","Route B took less time in this run",[
        dict(take=[1,table.shape_id],bindings=[[2,2,1,"A"],[3,2,1,"B"]],caption="Elapsed time in the simulation"),
        dict(text="The same run recorded 18 s for A and 12 s for B.\nThe comparison applies to this run alone.")],
        30,"Read the time column in seconds. Route B finished sooner, but how stable is that ordering?",[a,b],
        reason="Move the editable table to the left and explain the endpoint on the right."),
    page("limit","Repeatability remains unknown",[dict(text="The simulation has no replicate runs.\nA second run could change the ordering.")],
        18,"The source reports no repetitions. The possibility of a reversal is a caveat, not an observed outcome.",[b,a])]
dump("plan.json",dict(mode="adapt",template="target.pptx",starting="old.pptx",thesis="B took less time in this simulation only.",
    coverage=dict(S1=dict(read=[1,2],finding="simulation times; no repetitions")),constraints=dict(
    count=3,seconds=60,full_source=True,preserve_all=True,audience="lab group"),style=dict(
    number=True,footer="Simulation study",contrast=[["dk1","lt1"]]),changes=["Reframe the question, migrate the table, state limits."],
    uncertainty=["Repeatability unknown"],fields=dict(audience="lab group"),slides=slides))
print("Example inputs ready. Build using talk.py --case case.json --out out")
