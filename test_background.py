from PIL import Image,ImageDraw,ImageFont
from editor_core import *
import numpy as np
W,H=650,250
yy,xx=np.mgrid[:H,:W]
# Two-toned translucent caption background with color texture.
rgb=np.stack([135+60*(yy/H)+15*np.sin(xx/30),180+40*(yy/H)+12*np.cos(xx/40),215+20*np.cos((xx+yy)/35)],axis=2).clip(0,255).astype('uint8')
ground=Image.fromarray(rgb)
d=ImageDraw.Draw(ground)
for x in range(10,640,45):d.line((x,0,x,75),fill='#b9cddd',width=2)
original=ground.copy();d=ImageDraw.Draw(original);f=ImageFont.truetype(font_path(),33)
d.text((325,80),'SOUTH KOREA',font=f,fill='black',stroke_width=1,stroke_fill='white',anchor='mm')
d.text((325,140),'APARTMENTS',font=f,fill='black',stroke_width=1,stroke_fill='white',anchor='mm')
a=np.asarray(original);g=np.asarray(ground)
bg,ratio=assess_background(original)
clean,mask=restore_text_background(original,bg,True)
b=np.asarray(clean)
assert np.array_equal(a[mask==0],b[mask==0])
changed=np.any(a!=g,axis=2);coverage=(mask[changed]>0).mean()
assert coverage>.80,(coverage,float(np.mean(mask>0)))
assert float(np.mean(mask>0))<.30
err_old=np.abs(a.astype(float)-g).mean();err_new=np.abs(b.astype(float)-g).mean()
assert err_new<err_old*.4,(err_old,err_new)
page=Page('synthetic',original,[Region([0,0,W,H],'Южная Корея.\nОбычный жилой комплекс.',approved=True,size=40,force=True,bold=True)])
out,w=render_page(page);assert not w,w
# Save local visual comparison, no user images.
sheet=Image.new('RGB',(W*3,H),'white');sheet.paste(original,(0,0));sheet.paste(clean,(W,0));sheet.paste(out,(W*2,0));sheet.save('background_demo.png')
print(f'BACKGROUND: glyph coverage {coverage:.1%}, mask {np.mean(mask>0):.1%}, reconstruction error {err_old:.2f} -> {err_new:.2f}; all pixels outside mask unchanged')

