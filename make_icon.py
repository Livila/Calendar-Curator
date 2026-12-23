from pathlib import Path
from PIL import Image, ImageDraw
folder = Path(__file__).resolve().parent / "assets"
folder.mkdir(exist_ok=True)
im = Image.new("RGBA",(256,256),(0,0,0,0))
d = ImageDraw.Draw(im)
d.rounded_rectangle((18,24,238,238),radius=28,fill="#18314a")
d.rounded_rectangle((35,65,221,219),radius=15,fill="#f4f1e8")
d.rounded_rectangle((35,49,221,91),radius=12,fill="#277e83")
for x in (74,169):
    d.rounded_rectangle((x,33,x+15,68),radius=7,fill="#e9b65a")
for y in (112,152,192):
    for x in (66,108,150,192):
        d.rounded_rectangle((x-10,y-9,x+9,y+8),radius=4,fill="#277e83" if (x+y)%3 else "#e9b65a")
im.save(folder/"calendar.png")
im.save(folder/"calendar.ico",sizes=[(16,16),(32,32),(48,48),(64,64),(128,128),(256,256)])
