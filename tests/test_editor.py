import io,json,tempfile,unittest,zipfile
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
import numpy as np
from editor_core import *

class CoreTest(unittest.TestCase):
    def make(self):
        im=Image.new('RGB',(720,1600),'#e3a8b8')
        d=ImageDraw.Draw(im);d.rounded_rectangle((100,100,620,340),radius=60,fill='white',outline='black',width=4)
        d.text((230,185),'ORIGINAL',font=ImageFont.truetype(font_path(),33),fill='black')
        return Page('01.png',im,[Region([200,150,520,280],'Я уже дома. Всё хорошо.',approved=True,size=36)])
    def test_outside_and_source(self):
        p=self.make();a=np.array(p.image);out,w=render_page(p);self.assertEqual(w,[])
        b=np.array(out);mask=np.ones(a.shape[:2],dtype=bool);mask[150:280,200:520]=False
        self.assertTrue(np.array_equal(a[mask],b[mask]));self.assertFalse(np.array_equal(a,b))
        self.assertTrue(np.array_equal(a,np.array(p.image)))
    def test_unapproved_and_sound(self):
        p=self.make();p.regions[0].approved=False
        self.assertEqual(p.image.tobytes(),render_page(p)[0].tobytes())
        p.regions[0].approved=True;p.regions[0].kind='Звук'
        self.assertEqual(p.image.tobytes(),render_page(p)[0].tobytes())
    def test_overflow(self):
        p=self.make();p.regions[0].text='Оченьдлинноеслово'*200
        self.assertTrue(render_page(p)[1])
    def test_multiline(self):
        p=self.make();r=p.regions[0];r.text='Длинная фраза, которая должна автоматически переноситься на следующую строку.'
        d=choose_text(r.text,320,130,r);self.assertIsNotNone(d);self.assertIn('\n',d[1])
    def test_detect(self):
        p=self.make();r=suggest_regions(p.image);self.assertTrue(r)
        self.assertTrue(any(x.box[0]<230<x.box[2] and x.box[1]<200<x.box[3] for x in r))
    def test_complex_bg(self):
        p=self.make();d=ImageDraw.Draw(p.image);d.rectangle((200,150,360,280),fill='red')
        self.assertTrue(render_page(p)[1])
    def test_zip_and_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp=Path(tmp);p=self.make();src=tmp/'source.zip'
            b=io.BytesIO();p.image.save(b,format='PNG')
            with zipfile.ZipFile(src,'w') as z:
                z.writestr('02.png',b.getvalue());z.writestr('01.png',b.getvalue());z.writestr('10.png',b.getvalue())
            pages=open_source(src);self.assertEqual([x.name for x in pages],['01.png','02.png','10.png'])
            pages[0].regions=p.regions
            cap={};_,errs=render_page(pages[0],preview=True,region_ids={r.region_id for r in p.regions if export_ready(r)},capture_approval=cap)
            self.assertFalse(errs)
            for reg in p.regions:
                if reg.region_id in cap:reg.approved_patch=cap[reg.region_id]
            f=tmp/'project.json';f.write_text(json.dumps(serialize(src,pages),ensure_ascii=False),encoding='utf-8')
            src2,p2=load_project(f);self.assertEqual(p2[0].regions[0].text,p.regions[0].text)
            out=tmp/'result.zip';export_zip(p2,out)
            with zipfile.ZipFile(out) as z:self.assertEqual(z.namelist(),['001.png','002.png','003.png']);self.assertIsNone(z.testzip())
            with self.assertRaises(FileExistsError):export_zip(p2,out)
    def test_bad_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'evil.zip'
            with zipfile.ZipFile(path,'w') as z:z.writestr('../escaped.png',b'x')
            with self.assertRaises(ValueError):open_source(path)
    def test_import(self):
        p=self.make();p.regions[0].text='';p.regions[0].approved=False
        self.assertEqual(import_translations([{'text':'[Звук] Тук'},{'text':'Привет!', 'page':1}],[p],allow_positional=True),1)
        self.assertEqual(p.regions[0].text,'Привет!');self.assertFalse(p.regions[0].approved)

if __name__=='__main__':unittest.main(verbosity=2)

