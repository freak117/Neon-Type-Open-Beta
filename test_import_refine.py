from pathlib import Path
import json,time,hashlib,os
from editor_core import *
from editor_core import _intersect,_area
def run():
    b=Path(os.environ["NEON092_LAB"])/"Benchmark Blue Archive" if os.environ.get("NEON092_LAB") else next(Path(".").glob("*/Benchmark Blue Archive"))
    rows=json.loads((b/'blue_archive_ru_draft.json').read_text(encoding='utf-8'))
    pages=open_source(b); baseline=open_source(b)
    report={};t=time.monotonic()
    assert import_translations(rows,baseline,allow_positional=True)==295
    assert import_translations(rows,pages,refine_boxes=True,refine_report=report,allow_positional=True)==295
    changes=[]
    for i,(p,q) in enumerate(zip(pages,baseline),1):
        assert len(p.regions)==len(q.regions)
        assert p.image.tobytes()==q.image.tobytes()
        for j,(r,s) in enumerate(zip(p.regions,q.regions),1):
            assert (r.kind,r.text,r.approved,r.source_text)==(s.kind,s.text,s.approved,s.source_text)
            assert normalized_box(r.box,p.image)==tuple(r.box)
            assert _intersect(r.box,s.box)==_area(s.box)
            if r.box!=s.box:changes.append({'page':i,'region':j,'before':s.box,'after':r.box})
    assert report['changed']==len(changes)>0
    # Five examples include page 2 right vertical caption, shifted single-column
    # text and three-column caption; independent CTD must catch their bounds.
    for j in (2,7,11):
        assert pages[1].regions[j-1].box!=baseline[1].regions[j-1].box,(j,pages[1].regions[j-1].box)
    assert pages[1].regions[6].box[2]>=315
    assert pages[1].regions[1].box[3]>=261
    # Second import may update text only, not re-expand or duplicate.
    # Preserve pre-existing manually edited geometry, using original box overlap.
    sample=Page('manual',Image.new('RGB',(400,400),'white'),[Region([20,20,90,120],text='old')])
    original=sample.regions[0].box[:]
    assert import_translations([{'text':'new','box':[22,22,88,118]}],[sample],refine_boxes=True,allow_positional=True)==1
    assert sample.regions[0].box==original and len(sample.regions)==1
    out={'report':report,'total':295,'pages':len(pages),'seconds':round(time.monotonic()-t,2),'changes':changes}
    Path(os.environ.get('NEON_IMPORT_REPORT','Лаборатория/UI_review_080/082_import_benchmark.json')).write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in out.items() if k!='changes'}))
    print('page 2', [x for x in changes if x['page']==2])
if __name__=='__main__':run()
