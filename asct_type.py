"""Shape Tamil once with HarfBuzz. Render the same glyphs on screen, paper and PNG."""
from functools import lru_cache
from io import BytesIO
from pathlib import Path
import re
import os

import freetype
import uharfbuzz as hb
from PIL import Image, ImageFont, ImageChops, ImageDraw

FONTS = Path(__file__).resolve().parent / 'fonts'
TAMIL = re.compile(r'[\u0b80-\u0bff]')
RUNS = re.compile(r'[\u0b80-\u0bff\u200c\u200d]+|[^\u0b80-\u0bff\u200c\u200d]+')


@lru_cache(2)
def _font(bold):
    data=(FONTS/('NotoSansTamil-Bold.ttf' if bold else 'NotoSansTamil-Regular.ttf')).read_bytes()
    return hb.Font(hb.Face(data)), freetype.Face(BytesIO(data))


@lru_cache(768)
def _shape(text, size, bold):
    font, _ = _font(bold)
    font.scale = (size*64, size*64)
    buf=hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(font,buf)
    pen=0
    shaped=[]
    for g,p in zip(buf.glyph_infos,buf.glyph_positions):
        shaped.append((g.codepoint,round((pen+p.x_offset)/64),-round(p.y_offset/64)))
        pen+=p.x_advance
    return shaped,pen/64


def tamil_width(text, size, bold):
    return _shape(text,size,bold)[1]


@lru_cache(1536)
def _glyph(index, size, bold):
    _,face=_font(bold)
    face.set_pixel_sizes(0,size)
    face.load_glyph(index,freetype.FT_LOAD_RENDER | freetype.FT_LOAD_NO_HINTING)
    g=face.glyph
    b=g.bitmap
    if b.width==0 or b.rows==0:return None
    mask=Image.frombytes('L',(b.width,b.rows),bytes(b.buffer),'raw','L',b.pitch)
    return mask,g.bitmap_left,-g.bitmap_top


def tamil_run(text,size,bold,color):
    shaped,width=_shape(text,size,bold)
    masks=[]
    for index,x,y in shaped:
        glyph=_glyph(index,size,bold)
        if glyph:
            mask,left,top=glyph
            masks.append((mask,x+left,y+top))
    if not masks:return Image.new('RGBA',(1,1)),0,0,width
    left=min(x for m,x,y in masks)
    top=min(y for m,x,y in masks)
    right=max(x+m.width for m,x,y in masks)
    bottom=max(y+m.height for m,x,y in masks)
    alpha=Image.new('L',(right-left,bottom-top))
    for mask,x,y in masks:
        box=(x-left,y-top,x-left+mask.width,y-top+mask.height)
        alpha.paste(ImageChops.lighter(alpha.crop(box),mask),box)
    im=Image.new('RGBA',alpha.size,color)
    im.putalpha(alpha)
    return im,left,top,width


def latin_path(bold):
    win=Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'
    candidates=[win/('arialbd.ttf' if bold else 'arial.ttf'),
                win/('segoeuib.ttf' if bold else 'segoeui.ttf'),
                Path('/usr/share/fonts/truetype/dejavu')/('DejaVuSans-Bold.ttf' if bold else 'DejaVuSans.ttf')]
    return next((path for path in candidates if path.is_file()),None)


@lru_cache(64)
def latin_font(size,bold):
    path=latin_path(bold)
    return ImageFont.truetype(str(path),size) if path else ImageFont.load_default(size=size)


@lru_cache(384)
def caption_image(text,size,bold,color):
    """Native resolution caption for Tk builds that cannot shape Indic scripts."""
    art=[]
    for line in text.split('\n'):
        pen=0
        runs=[]
        for part in RUNS.findall(line):
            if TAMIL.search(part):
                image,x,y,advance=tamil_run(part,size,bold,color)
            else:
                font=latin_font(size,bold)
                x,y,r,b=font.getbbox(part,anchor='ls')
                image=Image.new('RGBA',(max(1,r-x),max(1,b-y)))
                ImageDraw.Draw(image).text((-x,-y),part,font=font,anchor='ls',fill=color)
                advance=font.getlength(part)
            runs.append((image,round(pen)+x,y))
            pen+=advance
        left=min([0]+[x for im,x,y in runs])
        right=max([round(pen)]+[x+im.width for im,x,y in runs])
        top=min([-round(size*.86)]+[y for im,x,y in runs])
        bottom=max([round(size*.22)]+[y+im.height for im,x,y in runs])
        row=Image.new('RGBA',(max(1,right-left),bottom-top+2))
        for image,x,y in runs:row.alpha_composite(image,(x-left,y-top+1))
        art.append(row)
    result=Image.new('RGBA',(max(line.width for line in art),sum(line.height for line in art)))
    y=0
    for line in art:
        result.alpha_composite(line,(0,y))
        y+=line.height
    return result
