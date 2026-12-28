from PIL import Image,ImageDraw,ImageFont
from editor_core import suggest_regions,font_path
im=Image.new('RGB',(720,5200),'#98b7d5')
d=ImageDraw.Draw(im);f=ImageFont.truetype(font_path(),31)
expected=[]
for y,caption in [(260,'HELLO THERE'),(990,'THANK YOU'),(1700,'A NEW DAY'),(2400,'WHERE ARE YOU'),(3900,'SEE YOU SOON')]:
    d.rounded_rectangle((100,y-80,620,y+80),radius=55,fill='white',outline='black',width=4)
    d.text((360,y),caption,font=f,anchor='mm',fill='black')
    expected.append((360,y))
# Text on a tinted graphic area, no closed white bubble.
d.rectangle((75,2950,650,3230),fill='#b2c9d6')
d.text((360,3070),'A SIMPLE CAPTION',font=f,anchor='mm',fill='black')
expected.append((360,3070))
# Mouth-like artwork: enclosed white teeth with red/pink and dark details.
d.ellipse((250,4390,470,4520),fill='#bf475b',outline='#512833',width=5)
d.ellipse((270,4410,450,4480),fill='white',outline='#47262b',width=4)
d.line((275,4446,445,4446),fill='#47262b',width=6)
for x in (310,350,390):d.line((x,4415,x,4446),fill='#aa7780',width=2)
boxes=[r.box for r in suggest_regions(im)]
for x,y in expected:
    assert any(b[0]<=x<=b[2] and b[1]<=y<=b[3] for b in boxes),f'missed text center {x,y}: {boxes}'
assert not any(b[1]<4520 and b[3]>4390 for b in boxes),f'false positive mouth: {boxes}'
assert len(boxes)==len(expected),f'expected {len(expected)} regions, got {len(boxes)}: {boxes}'
print('REGRESSION: 6/6 text blocks, 0 false-positive mouth, including non-white caption')

