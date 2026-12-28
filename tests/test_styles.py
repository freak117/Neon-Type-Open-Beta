from PIL import Image,ImageDraw,ImageFont
from editor_core import *
from dataclasses import replace
import numpy as np
im=Image.new('RGB',(500,240),'#c4b8ce');d=ImageDraw.Draw(im);d.rectangle((70,50,430,190),fill='white')
base=Region([90,70,410,170],text='Южная Корея.\nПроверка',approved=True,size=40)
outputs=[]
for b,i,u in [(False,False,False),(True,False,False),(False,True,False),(False,False,True),(True,True,True)]:
    r=replace(base,bold=b,italic=i,underline=u)
    out,w=render_page(Page('test.png',im,[r]))
    assert not w,w
    a=np.asarray(out);old=np.asarray(im);mask=np.ones(a.shape[:2],dtype=bool);mask[70:170,90:410]=False
    assert np.array_equal(a[mask],old[mask])
    outputs.append(out.tobytes())
assert len(set(outputs))==5,'Styles must look different'
assert style_font(replace(base,bold=True,italic=True))[0].lower().endswith('comicz.ttf') or style_font(replace(base,bold=True,italic=True))[0].lower().endswith('arialbi.ttf')
assert Region(**{'box':[1,1,20,20]}).bold==False
print('STYLE: regular, bold, italic, underline, combined distinct; outside unchanged; old project defaults compatible')

