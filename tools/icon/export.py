from PIL import Image, ImageDraw
import mark as radar2
from mark import mark, BG
SMALL=(16,20,24,32)
# Windows .ico: hand-tuned glyph for the small sizes, full art above
frames=[mark(s) for s in (16,20,24,32,40,48,64,128,256)]
frames[-1].save("out/scsig.ico", format="ICO", append_images=frames[:-1],
                sizes=[f.size for f in frames])
# tray images at the exact system small-icon sizes (100%..200% scaling)
for s in (16,20,24,32,40,48):
    mark(s).save(f"out/tray-{s}.png")
# iOS: full-bleed square, the system applies its own mask
def fullbleed(size):
    big=mark(size*1)  # tile art
    sq=Image.new("RGBA",(size,size),BG+(255,))
    # re-render without the rounded tile so the mark sits on a full square
    m=radar2.mark(size, tile=False)
    sq.alpha_composite(m)
    return sq.convert("RGB")
fullbleed(1024).save("out/icon-1024.png")
mark(512).save("out/preview-512.png")
print("ok")
