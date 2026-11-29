import math
from PIL import Image, ImageDraw

BG=(12,18,26); EDGE=(40,58,76); CYAN=(70,214,230); AMBER=(255,178,48)

def layer(S): 
    im=Image.new("RGBA",(S,S),(0,0,0,0)); return im, ImageDraw.Draw(im)

def mark(size, ss=4, tile=True):
    S=size*ss; u=S/100.0; c=50*u; small=size<=24
    im,d=layer(S)
    if tile:
        d.rounded_rectangle((2*u,2*u,98*u,98*u), radius=22*u, fill=BG+(255,), outline=EDGE+(255,), width=max(1,int(2*u)))
    R=35*u
    # sweep trail: 80 degrees behind the arm (arm at 12 o'clock, sweep clockwise => trail counter-clockwise of it)
    sw,sd=layer(S); n=40
    for i in range(n):
        a0=-90-80+i*(80/n); a1=a0+80/n+0.6
        sd.pieslice((c-R,c-R,c+R,c+R), start=a0, end=a1, fill=CYAN+(int(4+(150 if not small else 170)*(i/n)**1.7),))
    im.alpha_composite(sw)
    if not small:
        inner,idr=layer(S); r2=19*u
        idr.ellipse((c-r2,c-r2,c+r2,c+r2), outline=CYAN+(110,), width=int(2.2*u)); im.alpha_composite(inner)
    rw=(9 if small else 5.5)*u
    d=ImageDraw.Draw(im)
    d.ellipse((c-R,c-R,c+R,c+R), outline=CYAN+(255,), width=int(rw))
    aw=(7 if small else 4.5)*u
    d.line((c,c,c,c-R+rw*0.6), fill=CYAN+(255,), width=int(aw))
    cr=(7.5 if small else 5)*u; d.ellipse((c-cr,c-cr,c+cr,c+cr), fill=CYAN+(255,))
    # contact inside the trail
    a=math.radians(-90-36); rr=(21 if small else 22)*u; br=(10 if small else 6.5)*u
    bx,by=c+rr*math.cos(a), c+rr*math.sin(a)
    if not small:
        h,hd=layer(S); hr=br*1.75
        hd.ellipse((bx-hr,by-hr,bx+hr,by+hr), outline=AMBER+(150,), width=int(2.2*u)); im.alpha_composite(h)
        d=ImageDraw.Draw(im)
    d.ellipse((bx-br,by-br,bx+br,by+br), fill=AMBER+(255,))
    return im.resize((size,size), Image.LANCZOS)

if __name__=="__main__":
    sizes=(1024,256,64,32,16); W=sum(sizes)+40*len(sizes)
    out=Image.new("RGBA",(W,2048),(235,236,238,255))
    ImageDraw.Draw(out).rectangle((0,1024,W,2048),fill=(32,32,36,255))
    x=0
    for s in sizes:
        m=mark(s); out.alpha_composite(m,(x,0)); out.alpha_composite(m,(x,1024)); x+=s+40
    out.save("radar2_sheet.png")
    z=Image.new("RGBA",(840,256),(235,236,238,255))
    z.alpha_composite(mark(16).resize((256,256),Image.NEAREST),(0,0))
    z.alpha_composite(mark(24).resize((240,240),Image.NEAREST),(290,0))
    z.alpha_composite(mark(32).resize((256,256),Image.NEAREST),(570,0))
    z.save("radar2_zoom.png")
