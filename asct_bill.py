"""One paginated layout shared by the PDF, preview, print driver and WhatsApp."""
import unicodedata
from functools import lru_cache

from PIL import Image, ImageDraw
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from asct_type import TAMIL, RUNS, tamil_run, tamil_width, latin_font, latin_path
from asct_tamil import translate

SHEETS={'A6':(105,148),'A5':(148,210)}
SCALE=4  # 288 dpi
WHITE='#FFFFFF'


@lru_cache(2)
def _face(bold):
    file=latin_path(bold)
    if not file:return 'Helvetica-Bold' if bold else 'Helvetica'
    name='ASCTBold' if bold else 'ASCTBody'
    if name not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(name,str(file)))
    return name


def _clusters(word):
    """Avoid splitting vowel signs or a consonant cluster at a line boundary."""
    group=''
    for char in word:
        if (group and not unicodedata.category(char).startswith('M') and
                char not in '\u200c\u200d' and group[-1] not in '\u0bcd\u200d'):
            yield group
            group=''
        group+=char
    if group:yield group


def _wrap(text,limit,measure):
    result=[]
    line=''
    for word in str(text).split():
        candidate=(line+' '+word).strip()
        if measure(candidate)<=limit:
            line=candidate
            continue
        if line:result.append(line)
        line=word
        if measure(word)>limit:
            line=''
            for part in _clusters(word):
                if line and measure(line+part)>limit:
                    result.append(line)
                    line=''
                line+=part
    return result+[line] if line else result or ['']


class Bill:
    def __init__(self,data,shop,logo,paper,language,monochrome=False):
        self.paper=paper
        self.w,self.h=[n*mm for n in SHEETS[paper]]
        self.factor=1.25 if paper=='A5' else 1
        self.width=self.w/self.factor
        self.height=self.h/self.factor
        self.edge=17
        self.area=self.width-2*self.edge
        self.stop=self.height-self.edge-28
        self.ink,self.green,self.muted,self.pale,self.line=(
            ('#000000','#000000','#1B1B1B','#ECECEC','#A8A8A8') if monochrome else
            ('#102F34','#075647','#3F565B','#E8F4EF','#CCDCD9'))
        self.data,self.shop=data,shop
        self.ta=language=='ta'
        self.pages=[]
        self.number=data['number']
        with Image.open(logo) as image:
            logo=image.convert('RGBA')
        self.logo=Image.new('RGB',logo.size,'white')
        self.logo.paste(logo,mask=logo.getchannel('A'))
        if monochrome:self.logo=self.logo.convert('L')
        self._layout()

    def t(self,s):
        return translate(s) if self.ta else s

    def _runs(self,text,size,bold):
        actual=size*self.factor
        px=round(actual*SCALE)
        for part in RUNS.findall(str(text)):
            ta=TAMIL.search(part)
            if ta:
                advance=tamil_width(part,px,bold)/SCALE
            else:
                advance=max(pdfmetrics.stringWidth(part,_face(bold),actual),
                            latin_font(px,bold).getlength(part)/SCALE)
            yield part,advance/self.factor,ta

    def measure(self,text,size,bold=False):
        return sum(w for part,w,ta in self._runs(text,size,bold))

    def wrap(self,text,limit,size,bold=False):
        return _wrap(text,limit-1,lambda s:self.measure(s,size,bold))

    def text(self,x,y,text,size=8,bold=False,color=None,align='left',limit=None):
        if limit:
            width=self.measure(text,size,bold)
            if width>limit:
                size*=limit/width
        if align!='left':
            x-=self.measure(text,size,bold)/(2 if align=='center' else 1)
        for part,advance,ta in self._runs(text,size,bold):
            self.page.append(('ta' if ta else 'latin',x,y,part,size,bold,color or self.ink))
            x+=advance

    def rect(self,x,y,w,h,color):
        self.page.append(('box',x,y,w,h,None,color))

    def new_page(self):
        self.page=[]
        self.pages.append(self.page)
        x=self.edge
        y=x
        if len(self.pages)==1:
            ratio=min(62/self.logo.width,39/self.logo.height)
            lw,lh=self.logo.width*ratio,self.logo.height*ratio
            self.page.append(('logo',x,y,lw,lh,None,None))
            self.y=y
            room=self.area-70
            fields=[(self.shop['shop_name'] or 'AS COCONUT TRADERS',10,True)]
            fields+=[(self.shop[k],7.5,k=='phone') for k in ('phone','address','website') if self.shop[k]]
            if self.shop['gstin']:fields.append(('GSTIN  '+self.shop['gstin'],7.5,True))
            for raw,size,bold in fields:
                for line in self.wrap(raw,room,size,bold):
                    if self.y+size*1.5>self.stop-24:self.new_page()
                    self.text(x+70,self.y+size,line,size,bold,self.green if bold else self.muted)
                    self.y+=size*1.45
            self.y=max(self.y,y+lh)+7
        else:
            self.y=y
            self.text(x,y+8,self.shop['shop_name'] or 'AS COCONUT TRADERS',9,True,self.green,limit=self.area)
            self.y+=15
        self.rect(x,self.y,self.area,21,self.green)
        self.text(x+6,self.y+14,self.t('SALES BILL'),9,True,WHITE,limit=self.area*.40)
        self.text(self.width-x-6,self.y+14,self.number,9,True,WHITE,'right',self.area*.54)
        self.y+=27

    def _detail(self,label,value,bold=False):
        if not value:return
        size=8.25 if bold else 7.75
        left=82 if self.ta else 53
        for i,line in enumerate(self.wrap(value,self.area-left,size,bold)):
            if self.y+12>self.stop:self.new_page()
            if i==0:self.text(self.edge,self.y+8,self.t(label),7.5,False,self.muted,limit=left-6)
            self.text(self.edge+left,self.y+8,line,size,bold)
            self.y+=12

    def _table_header(self):
        if self.y+42>self.stop:self.new_page()
        self.y+=4
        self.rect(self.edge,self.y,self.area,19,self.pale)
        self.text(self.edge+4,self.y+12.5,self.t('Product'),8,True,self.green)
        for pos,key in zip((.56,.75,1),('Qty','Rate','Amount (₹)')):
            self.text(self.edge+self.area*pos-4,self.y+12.5,self.t(key),7.5,True,self.green,'right',
                      self.area*(.22 if pos==1 else .18))
        self.y+=19

    def _item(self,idx,item):
        desc,qty,rate,tax,amount,unit=item
        size=8.25
        lines=self.wrap(f'{idx}. {self.t(desc)}',self.area*.38-6,size)
        if tax:lines.append(f'{tax:g}% GST')
        quantity=f'{qty:,.6f}'.rstrip('0').rstrip('.')
        unit=self.t(unit)
        numeric=[(quantity,.56,.18),(f'{rate:,.2f}',.75,.19),(f'{amount:,.2f}',1,.25)]
        show_unit=self.measure(quantity+' '+unit,7.5)<=self.area*.18-4
        if show_unit:numeric[0]=(quantity+' '+unit,.56,.18)
        n=max(len(lines),1 if show_unit else 2)
        if self.y+min(n*12+6,120)>self.stop:
            self.new_page()
            self._table_header()
        self.y+=3
        for i in range(n):
            if self.y+15>self.stop:
                self.new_page()
                self._table_header()
                self.y+=3
            if i<len(lines):
                self.text(self.edge+3,self.y+8.5,lines[i],size,False,self.muted if tax and i==len(lines)-1 else self.ink)
            if not i:
                for s,pos,portion in numeric:
                    self.text(self.edge+pos*self.area-4,self.y+8.5,s,8 if pos==1 else 7.75,
                              pos==1,self.ink,'right',self.area*portion-4)
            elif i==1 and not show_unit:
                self.text(self.edge+.56*self.area-4,self.y+8.5,unit,7.25,False,self.muted,'right',self.area*.18-4)
            self.y+=12
        self.y+=3
        self.rect(self.edge,self.y,self.area,.45,self.line)

    def _totals(self):
        amounts=self.data['amounts']
        if self.y+len(amounts)*15+23>self.stop:self.new_page()
        self.y+=6
        for i,(label,amount) in enumerate(amounts):
            last=i==len(amounts)-1
            bold=last or label=='Bill total'
            if last:
                self.y+=4
                self.rect(self.edge,self.y,self.area,23,self.green)
            if self.ta and label.startswith('Paid now ('):
                methods=', '.join(self.t(m) for m in label[10:-1].split(', '))
                label=self.t('Paid now')+' ('+methods+')'
            elif self.ta and label=='Subtotal':label='இடை மொத்தம்'
            else:label=self.t(label)
            color=WHITE if last else self.ink
            y=self.y+(15 if last else 10)
            self.text(self.edge+5,y,label,9 if last else 8.25,bold,color,limit=self.area*.58)
            value=('- ' if amount<0 else '')+f'₹{abs(amount):,.2f}'
            self.text(self.width-self.edge-5,y,value,10 if last else 9,bold,color,'right',self.area*.37)
            self.y+=23 if last else 15

    def _layout(self):
        self.new_page()
        d=self.data
        self._detail('Date',d['created'][:16].replace('T',' '))
        self._detail('Customer',self.t(d['name']) if d.get('walkin') else d['name'],True)
        for key in ('Phone','Address','GSTIN'):self._detail(key,d[key.lower()])
        self._table_header()
        for i,item in enumerate(d['items'],1):self._item(i,item)
        self._totals()
        for i,self.page in enumerate(self.pages,1):
            y=self.height-self.edge-16
            self.rect(self.edge,y,self.area,.65,self.line)
            footer=self.t('Thank you for your business!') if i==len(self.pages) else (
                'அடுத்த பக்கத்தில் தொடரும்' if self.ta else 'Continued on next page')
            self.text(self.edge,y+12,footer,8,True,self.green,limit=self.area*.7)
            self.text(self.width-self.edge,y+12,f'{self.paper}     {i} / {len(self.pages)}',7.5,False,self.muted,'right')

    def _draw(self,page,pdf=None):
        f=self.factor
        if not pdf:
            image=Image.new('RGB',(round(self.w*SCALE),round(self.h*SCALE)),'white')
            draw=ImageDraw.Draw(image)
        for kind,x,y,a,b,bold,color in page:
            x,y=x*f,y*f
            if kind=='box':
                if pdf:
                    pdf.setFillColor(colors.HexColor(color))
                    pdf.rect(x,self.h-y-b*f,a*f,b*f,fill=1,stroke=0)
                else:
                    draw.rectangle([round(n*SCALE) for n in (x,y,x+a*f,y+b*f)],fill=color)
            elif kind=='latin':
                if pdf:
                    pdf.setFont(_face(bold),b*f)
                    pdf.setFillColor(colors.HexColor(color))
                    pdf.drawString(x,self.h-y,a)
                else:
                    draw.text((round(x*SCALE),round(y*SCALE)),a,font=latin_font(round(b*f*SCALE),bold),anchor='ls',fill=color)
            else:
                if kind=='logo':
                    art=self.logo
                    w,h=a*f,b*f
                else:
                    art,left,top,_=tamil_run(a,round(b*f*SCALE),bold,color)
                    x+=left/SCALE
                    y+=top/SCALE
                    w,h=art.width/SCALE,art.height/SCALE
                if pdf:
                    pdf.drawImage(ImageReader(art),x,self.h-y-h,width=w,height=h,mask='auto')
                else:
                    if kind=='logo':art=art.resize((round(w*SCALE),round(h*SCALE)),Image.Resampling.LANCZOS)
                    image.paste(art,(round(x*SCALE),round(y*SCALE)),art if kind=='ta' else None)
        if not pdf:return image

    def save(self,output):
        pdf=Canvas(str(output),pagesize=(self.w,self.h),pageCompression=1)
        pdf.setTitle(self.shop['shop_name']+' - '+self.number+' - '+self.paper)
        for page in self.pages:
            self._draw(page,pdf)
            pdf.showPage()
        pdf.save()

    def images(self):
        for page in self.pages:yield self._draw(page)

    def combined_image(self):
        if len(self.pages)==1:return next(self.images())
        # Bound memory for unusually large bills while preserving every page.
        w,h=round(self.w*SCALE),round(self.h*SCALE)
        scale=min(1,(36000000/(w*h*len(self.pages)))**.5)
        w,h=max(1,round(w*scale)),max(1,round(h*scale))
        result=Image.new('RGB',(w,h*len(self.pages)),WHITE)
        for i,page in enumerate(self.images()):
            result.paste(page.resize((w,h),Image.Resampling.LANCZOS) if scale<1 else page,(0,i*h))
        return result
