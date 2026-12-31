"""Windows-native type, scalable controls and navigation for AS Coconut Traders."""
from functools import lru_cache
import sys
from asct_roles import GROUPS
import tkinter as tk
from tkinter import ttk
from PIL import Image, ImageDraw, ImageTk
from asct_type import caption_image, TAMIL

DARK = '#101F36'
BLUE = '#2059D8'
GREEN = '#08684D'
BG = '#F1F5FA'
INK = '#11243E'
MUTED = '#465B74'
EDGE = '#D9E2EE'
WHITE = '#FFFFFF'

# Each glyph is drawn at high resolution for a consistent appearance on Windows.
GLYPHS = {
    'Dashboard': [[3,3,10,3,10,10,3,10,3,3],[14,3,21,3,21,10,14,10,14,3],
                  [3,14,10,14,10,21,3,21,3,14],[14,14,21,14,21,21,14,21,14,14]],
    'New Bill': [[5,3,19,3,19,22,15,19,12,22,9,19,5,22,5,3],[8,10,16,10],[12,6,12,14]],
    'Payments & History': [[3,6,21,6,21,19,3,19,3,6],[3,10,21,10],[6,15,10,15]],
    'Daily & Customer Sales': [[3,4,3,21,22,21],[6,15,11,10,14,13,21,5],[15,5,21,5,21,11]],
    'Customers': [[12,3,15,4,16,7,15,10,12,11,9,10,8,7,9,4,12,3],[4,21,4,18,7,15,17,15,20,18,20,21]],
    'Customer Ledger': [[12,6,9,4,2,4,2,19,9,19,12,21,15,19,22,19,22,4,15,4,12,6,12,21]],
    'Products & Stock': [[3,7,12,2,21,7,21,17,12,22,3,17,3,7,12,12,21,7],[12,12,12,22],[7,5,16,10]],
    'Daily Stock Register': [[8,5,4,5,4,21,20,21,20,5,16,5],[8,3,16,3,16,7,8,7,8,3],[8,13,11,16,16,11]],
    'Purchases': [[2,3,5,3,8,16,19,16,22,7,6,7],[9,20,10,20],[17,20,18,20]],
    'Packing Bags': [[4,8,20,8,21,21,3,21,4,8],[8,11,8,6,10,3,14,3,16,6,16,11]],
    'Reports & Backup': [[4,3,15,3,20,8,20,21,4,21,4,3],[15,3,15,8,20,8],[8,12,16,12],[8,16,14,16]],
    'Profit & Loss': [[3,20,21,20],[6,16,6,10],[12,16,12,4],[18,16,18,7]],
    'Recycle Bin': [[3,6,21,6],[6,6,7,21,17,21,18,6],[9,6,9,3,15,3,15,6],[10,10,10,17],[14,10,14,17]],
    'Shop Settings': [[3,6,8,6],[12,6,21,6],[3,12,14,12],[18,12,21,12],[3,18,6,18],[10,18,21,18],
                      [8,4,12,4,12,8,8,8,8,4],[14,10,18,10,18,14,14,14,14,10],[6,16,10,16,10,20,6,20,6,16]],
    'due': [[12,2,17,3,21,8,22,12,21,16,17,21,12,22,7,21,3,16,2,12,3,8,7,3,12,2],[12,6,12,12,16,14]],
    'extra': [[4,6,20,6,20,20,4,20,4,6,17,2,17,6],[20,11,14,11,14,15,20,15]],
}


GLYPHS.update({
    'backup': [[4,14,4,20,20,20,20,14],[12,3,12,15],[7,10,12,15,17,10]],
    'calendar': [[4,5,20,5,20,21,4,21,4,5],[4,10,20,10],[8,2,8,7],[16,2,16,7],[8,14,10,14],[14,14,16,14],[8,17,10,17]],
    'plus': [[4,12,20,12],[12,4,12,20]],
    'minus': [[4,12,20,12]],
    'arrow': [[3,12,21,12],[14,5,21,12,14,19]],
    'save': [[3,3,17,3,21,7,21,21,3,21,3,3],[8,3,8,10,16,10,16,3],[8,21,8,15,16,15,16,21]],
    'print': [[6,8,6,3,18,3,18,8],[6,17,2,17,2,8,22,8,22,17,18,17],[6,13,18,13,18,22,6,22,6,13],[17,11,19,11]],
    'sales': [[3,17,10,10,14,14,21,5],[14,5,21,5,21,12]],
    'received': [[5,5,5,19,19,19],[5,19,20,4]],
    'cost': [[5,5,19,5,19,19],[5,19,19,5]],
    'menu': [[3,5,21,5],[3,12,21,12],[3,19,21,19]],
    'folder': [[2,5,9,5,12,8,22,8,22,20,2,20,2,5],[2,11,22,11]],
})


GLYPHS['Account overview']=GLYPHS['sales']
GLYPHS['expand']=[[8,5,15,12,8,19]]
GLYPHS['collapse']=[[5,8,12,15,19,8]]
GLYPHS['Purchase history']=GLYPHS['folder']
GLYPHS['Supplier accounts']=GLYPHS['Customers']


@lru_cache(180)
def icon(key, color, size=18, tile=None, pad=0):
    # Only pictograms are images. All labels and money values use native Tk fonts.
    scale = 4
    edge = size * scale
    im = Image.new('RGBA', (edge, edge))
    draw = ImageDraw.Draw(im)
    if tile:
        draw.rounded_rectangle((0,0,edge-1,edge-1), radius=edge//4, fill=tile)
    unit = (size - 2*pad) * scale / 24
    for coords in GLYPHS[key]:
        draw.line([round(v*unit + pad*scale) for v in coords], fill=color,
                  width=max(4,round(1.9*unit)), joint='curve')
    return ImageTk.PhotoImage(im.resize((size, size), Image.Resampling.LANCZOS))


@lru_cache(100)
def corners(bg, fill, border, r):
    im = Image.new('RGB', (r*8, r*8), bg)
    ImageDraw.Draw(im).rounded_rectangle((0,0,r*8-1,r*8-1), radius=4*r,
                                        fill=fill, outline=border, width=4)
    im = im.resize((2*r,2*r), Image.Resampling.LANCZOS)
    return [ImageTk.PhotoImage(im.crop((x,y,x+r,y+r))) for x,y in ((0,0),(r,0),(0,r),(r,r))]


def rounded(canvas, x, y, w, h, fill, radius=10, outline=None, bg=None):
    """Stretch the straight edges only. Render corners at the current DPI."""
    radius = min(radius, int(w)//2, int(h)//2)
    if radius < 1:
        return
    outline = outline or fill
    canvas.create_rectangle(x,y,x+w-1,y+h-1,fill=fill,outline=outline)
    pieces = corners(bg or canvas.cget('bg'), fill, outline, radius)
    canvas.parts.extend(pieces)
    for image,(xx,yy) in zip(pieces, ((x,y),(x+w-radius,y),(x,y+h-radius),(x+w-radius,y+h-radius))):
        canvas.create_image(xx,yy,image=image,anchor='nw')


class Panel(tk.Frame):
    def __init__(self, parent, ui, color=WHITE, padx=16, pady=14, radius=13):
        super().__init__(parent, bg=BG)
        canvas=tk.Canvas(self, bg=BG, bd=0, highlightthickness=0)
        canvas.place(relwidth=1, relheight=1)
        self.body=tk.Frame(self, bg=color)
        self.body.pack(fill='both',expand=True)
        def repaint(event=None):
            canvas.delete('all')
            canvas.parts=[]
            rounded(canvas,0,0,canvas.winfo_width(),canvas.winfo_height(),color,ui.px(radius),
                    EDGE if color==WHITE else color)
        def apply():
            self.body.pack_configure(padx=ui.px(padx),pady=ui.px(pady))
            repaint()
        canvas.bind('<Configure>',repaint)
        ui.listen(apply)


class Action(tk.Canvas):
    """Keyboard and pointer button with a single focus target and native text."""
    def __init__(self,parent,ui,text,command,*,glyph=None,kind='primary',size=15,
                 height=40,align='center',pad=14,background=WHITE):
        super().__init__(parent,bg=background,highlightthickness=0,bd=0,cursor='hand2',takefocus=1)
        self.ui,self.text,self.command=ui,text,command
        self.kind,self.glyph,self.pad,self.align=kind,glyph,pad,align
        self.size,self.h=size,height
        self.over=self.focused=self.pressed=False
        self.bind('<Configure>',self.draw)
        self.bind('<Enter>',lambda e:self.state('over',True))
        self.bind('<Leave>',lambda e:self.state('over',False))
        self.bind('<FocusIn>',lambda e:self.state('focused',True))
        self.bind('<FocusOut>',lambda e:self.state('focused',False))
        self.bind('<ButtonPress-1>',self.press)
        self.bind('<ButtonRelease-1>',self.release)
        self.bind('<Return>',lambda e:self.invoke())
        self.bind('<space>',lambda e:self.invoke())
        ui.listen(self.resize)

    def invoke(self):
        return self.command()

    def press(self,event):
        self.focus_set()
        self.state('pressed',True)

    def release(self,event):
        pressed=self.pressed
        self.state('pressed',False)
        if pressed and 0<=event.x<self.winfo_width() and 0<=event.y<self.winfo_height():
            self.invoke()

    def state(self,key,value):
        setattr(self,key,value)
        self.draw()

    def set(self, **options):
        for key,value in options.items():
            setattr(self,key,value)
        self.resize()

    def resize(self):
        px=self.ui.px
        self.typeface=self.ui.font(self.size,'normal' if self.kind=='nav' else 'bold')
        gap=px(27 if self.text else 20) if self.glyph else 0
        self.displayed=self.ui.locale.text(self.text)
        self.word_width=(caption_image(self.displayed,px(self.size),self.kind!='nav',INK).width
                         if TAMIL.search(self.displayed) else self.typeface.measure(self.displayed))
        self.configure(width=self.word_width+gap+px(self.pad*2+2),height=px(self.h))
        self.draw()

    def draw(self,event=None):
        self.delete('all')
        self.parts=[]
        width,height=self.winfo_width(),self.winfo_height()
        if min(width,height)<3:return
        px=self.ui.px
        bg=self.cget('bg')
        base,hover,fg={'primary':(BLUE,'#1647AF',WHITE),'soft':('#E9F0FE','#D7E5FF','#154CB3'),
                       'line':(WHITE,'#EFF5FF',INK),'danger':('#FFF0EE','#FFE2DC','#A73420'),
                       'link':(bg,'#EBF2FF',BLUE),'nav':(DARK,'#213651','#E4EDF9'),
                       'section':('#192F4C','#254364','#D2E4FF'),
                       'active':(BLUE,'#306AE1',WHITE),'plain':(bg,'#E4EAF5',INK)}[self.kind]
        if getattr(self.ui,'role',None)=='stock':
            if self.kind in ('primary','active'):base,hover='#08785C','#05634B'
            if self.kind=='soft':base,hover,fg='#DFF6ED','#CCEDE1','#05634B'
        fill=hover if self.over or self.pressed else base
        edge=('#80ABFF' if self.focused else '#C9D5E5' if self.kind=='line' else fill)
        rounded(self,0,0,width,height,fill,px(8),edge)
        center=height//2+int(self.pressed)
        art=None
        span=self.word_width
        if TAMIL.search(self.displayed):
            reserve=px(27 if self.glyph else 0)+px(2*self.pad if self.align=='left' else 6)
            for size in range(self.size,10,-1):
                art=caption_image(self.displayed,px(size),self.kind!='nav',fg)
                span=art.width
                if span<=width-reserve:break
        left=px(self.pad) if self.align=='left' else (width-span
                -(px(27) if self.glyph and self.text else 0))//2
        if self.glyph:
            glyph=icon(self.glyph,fg,px(19))
            self.parts.append(glyph)
            self.create_image(left+px(9) if self.text else width//2,center,image=glyph)
            left+=px(27)
        if art is not None:
            photo=ImageTk.PhotoImage(art)
            self.parts.append(photo)
            self.create_image(left,center,image=photo,anchor='w')
        elif self.text:self.create_text(left,center,text=self.displayed,font=self.typeface,fill=fg,anchor='w')


def configure(root,ui):
    root.configure(bg=BG)
    style=ttk.Style(root)
    style.theme_use('clam')
    style.layout('NoTabs.TNotebook.Tab', [])
    # Centre image-based Tamil headings within each column.
    def centre_images(nodes):
        for key,settings in nodes:
            if key=='Treeheading.image':settings.pop('side',None)
            centre_images(settings.get('children',[]))
    heading=style.layout('Treeview.Heading')
    centre_images(heading)
    style.layout('Treeview.Heading',heading)
    style.configure('NoTabs.TNotebook',borderwidth=0,lightcolor=BG,darkcolor=BG,bordercolor=BG)
    def apply():
        px,face=ui.px,ui.font
        style.configure('.',font=face(15),background=BG,foreground=INK)
        style.configure('TFrame',background=BG)
        style.configure('TLabel',background=BG,foreground=INK)
        style.configure('TLabelframe',background=BG,bordercolor='#CFD9E7',lightcolor=EDGE,darkcolor=EDGE,padding=px(10))
        style.configure('TLabelframe.Label',background=BG,foreground=INK,font=face(17,'bold'))
        style.configure('TNotebook',background=BG,borderwidth=0)
        style.configure('TNotebook.Tab',padding=(px(14),px(8)),font=face(15,'bold'),background='#DFE8F5',foreground=DARK)
        style.map('TNotebook.Tab',background=[('selected',WHITE)],foreground=[('selected',BLUE)])
        style.layout('Treeview',[('Treeview.treearea', {'sticky':'nswe'})])
        style.configure('Treeview',rowheight=px(39),font=face(15),background=WHITE,
                        fieldbackground=WHITE,foreground=INK,borderwidth=0)
        style.configure('Treeview.Heading',font=face(14,'bold'),background='#ECF2F9',foreground='#354B65',
                        borderwidth=0,relief='flat',padding=(px(6),px(8)))
        style.map('Treeview',background=[('selected','#D9E8FF')],foreground=[('selected','#0D388E')])
        for name,base,fg,hover in [('TButton',BLUE,WHITE,'#1647B7'),('Accent.TButton',GREEN,WHITE,'#025239'),
                                   ('Soft.TButton','#E2ECFF','#174DB3','#D3E4FF'),
                                   ('Danger.TButton','#FCE7E4','#942E1D','#F4D8CD')]:
            style.configure(name,font=face(14,'bold'),padding=(px(11),px(9)),background=base,foreground=fg,
                            borderwidth=0,relief='flat',anchor='center')
            style.map(name,background=[('disabled','#E3E9E7'),('active',hover)],
                      foreground=[('disabled','#74847E'),('active',fg)])
        for name in ('TEntry','TCombobox'):
            style.configure(name,padding=px(7),arrowsize=px(16),bordercolor='#AABBD1',lightcolor=WHITE,
                            darkcolor=WHITE,fieldbackground=WHITE,foreground=INK)
            style.map(name,bordercolor=[('focus',BLUE)],fieldbackground=[('readonly',WHITE)])
        style.configure('TScrollbar',background='#C0CDE0',troughcolor=BG,borderwidth=0,arrowsize=px(13))
    ui.listen(apply)
    return style


class Navigation:
    groups = (
        ('BUSINESS', ('Dashboard','New Bill','Payments & History','Daily & Customer Sales','Customers','Customer Ledger')),
        ('INVENTORY', ('Products & Stock','Daily Stock Register','Purchases','Packing Bags')),
        ('MANAGEMENT', ('Reports & Backup','Profit & Loss','Recycle Bin','Shop Settings')))
    titles={'Daily & Customer Sales':'Sales reports','Payments & History':'Bill history','Daily Stock Register':'Stock register',
            'Customer Ledger':'Customer ledger','Products & Stock':'Products & stock','Packing Bags':'Packing bags',
            'New Bill':'New bill','Reports & Backup':'Reports & backup','Profit & Loss':'Profit & loss',
            'Recycle Bin':'Recycle bin','Shop Settings':'Shop settings'}

    def __init__(self,root,ui,logo_path,select):
        self.root,self.ui=root,ui
        self.role=getattr(ui,'role','full')
        self.groups=GROUPS.get(self.role,type(self).groups)
        self.buttons={}
        self.active=None
        self.sections={}
        self.expanded=1
        self.tip=None
        self.force=None
        self.last=None
        self.frame=tk.Frame(root,bg=DARK)
        self.frame.pack(side='left',fill='y')
        self.frame.pack_propagate(False)
        with Image.open(logo_path) as im:self.source=im.convert('RGBA')
        self.logo_label=tk.Label(self.frame,bg=WHITE,cursor='hand2',bd=0,padx=0,pady=0)
        self.logo_label.bind('<Button-1>',lambda e:select(next(iter(self.buttons))))
        stock=self.role=='stock'
        combined=self.role=='all'
        self.role_label=tk.Label(self.frame,text='All-in-One' if combined else 'Purchase & Stock' if stock else 'Sales',
                                 fg=WHITE,bg='#A9440B' if combined else '#08785C' if stock else BLUE,
                                 font=ui.font(16,'bold'),bd=0)
        self.foot=tk.Label(self.frame,text='ASCT   /   V82.6',bg=DARK,fg='#BDD2F3',font=ui.font(13,'bold'))
        self.menu=tk.Canvas(self.frame,bg=DARK,highlightthickness=0,bd=0)
        self.scroll=ttk.Scrollbar(self.frame,orient='vertical',command=self.menu.yview)
        self.menu.configure(yscrollcommand=self.scroll.set)
        self.inside=tk.Frame(self.menu,bg=DARK)
        self.window=self.menu.create_window((0,0),window=self.inside,anchor='nw')
        self.headings=[]
        for idx,(group,names) in enumerate(self.groups):
            if combined and idx:
                self.sections[idx]=Action(self.inside,ui,group,lambda n=idx:self.toggle_section(n),
                    glyph='expand',kind='section',align='left',size=14,pad=10,height=37,background=DARK)
            self.headings.append(tk.Label(self.inside,text=group,fg='#AEC2E0',bg=DARK,
                                          font=ui.font(12,'bold'),anchor='w',padx=0,pady=0))
            for name in names:
                b=Action(self.inside,ui,self.titles.get(name,name),lambda n=name:select(n),glyph=name,
                         kind='nav',align='left',height=38,pad=12,background=DARK)
                self.buttons[name]=b
                b.bind('<Enter>',lambda e,n=name:self.show_tip(n),add='+')
                b.bind('<Leave>',lambda e:self.hide_tip(),add='+')
                b.bind('<FocusIn>',lambda e,n=name:self.reveal(n),add='+')
        self.menu.bind('<Configure>',self.size_menu)
        self.inside.bind('<Configure>',self.size_menu)
        root.bind('<Configure>',lambda e:self.resize() if e.widget is root else None,add='+')
        ui.listen(self.resize)

    def show_tip(self,name):
        if not self.compact:return
        self.hide_tip()
        btn=self.buttons[name]
        self.tip=tk.Toplevel(self.frame)
        self.tip.overrideredirect(True)
        self.tip.geometry(f'+{btn.winfo_rootx()+btn.winfo_width()+3}+{btn.winfo_rooty()}')
        label=tk.Label(self.tip,text=self.titles.get(name,name),bg=DARK,fg=WHITE,
                 font=self.ui.font(15,'bold'),padx=12,pady=6)
        self.ui.locale.caption(label)
        label.pack()

    def hide_tip(self):
        if self.tip:
            self.tip.destroy()
            self.tip=None

    def size_menu(self,event=None):
        h=max(self.menu.winfo_height(),self.inside.winfo_reqheight())
        if h>self.menu.winfo_height():
            if not self.scroll.winfo_manager() and self.menu.winfo_manager():
                self.scroll.pack(side='right',fill='y',before=self.menu)
        elif self.scroll.winfo_manager():
            self.scroll.pack_forget()
        self.menu.itemconfigure(self.window,width=self.menu.winfo_width(),height=h)
        self.menu.configure(scrollregion=(0,0,self.menu.winfo_width(),h))

    def reveal(self,name):
        b=self.buttons[name]
        top=self.menu.canvasy(0)
        height=self.menu.winfo_height()
        y=b.winfo_y()
        if y<top or y+b.winfo_height()>top+height:
            self.menu.yview_moveto(max(0,y-height//2)/max(1,self.inside.winfo_height()))

    def toggle_section(self,idx):
        self.expanded=None if self.expanded==idx else idx
        self.last=None
        self.resize()
        # Keep the first child in view after opening a group on a small screen.
        if self.expanded:
            name=self.groups[idx][1][0]
            self.root.after_idle(lambda:self.reveal(name))

    def toggle(self):
        self.force=not self.compact
        self.resize()

    def resize(self):
        ui=self.ui
        px=ui.px
        w,h=self.root.winfo_width(),self.root.winfo_height()
        if w<=1:w,h=self.root.winfo_screenwidth(),self.root.winfo_screenheight()
        compact=w<px(1150) if self.force is None else self.force
        low=h<px(810)
        tiny=h<px(700)
        state=compact,low,tiny,ui.scale
        if self.last==state:return
        self.last=state
        self.compact=compact
        self.hide_tip()
        width=px(72 if compact else 236 if self.role=='all' else 224)
        self.frame.config(width=width)
        for kid in self.frame.winfo_children():kid.pack_forget()
        for kid in self.inside.winfo_children():kid.pack_forget()
        logo=self.source.copy()
        logo.thumbnail((width-px(12),px(35 if compact else 66 if low else 78)),Image.Resampling.LANCZOS)
        self.logo=ImageTk.PhotoImage(logo)
        if sys.platform=='win32' and getattr(sys,'frozen',False):
            try:self.root.iconbitmap(default=sys.executable)
            except tk.TclError:self.root.iconphoto(True,self.logo)
        else:self.root.iconphoto(True,self.logo)
        self.logo_label.configure(image=self.logo)
        self.logo_label.pack(fill='x',ipady=px(8 if not compact else 12))
        if self.role in GROUPS:
            if compact:
                self.role_label._skip_locale=True
                symbol={'stock':'Purchases','all':'Dashboard','sales':'New Bill'}[self.role]
                self.role_label.config(image=icon(symbol,WHITE,px(22)),compound='none')
            else:
                self.role_label._skip_locale=False
                self.role_label.configure(image='')
                ui.locale.caption(self.role_label)
            self.role_label.pack(fill='x',ipady=px(7))
        if not low and not compact:self.foot.pack(side='bottom',fill='x',pady=px(7))
        self.menu.pack(fill='both',expand=True,padx=px(9),pady=px(5))
        for idx,(_,names) in enumerate(self.groups):
            if idx in self.sections and not compact:
                section=self.sections[idx]
                section.set(glyph='collapse' if self.expanded==idx else 'expand', h=32 if tiny else 37)
                section.pack(fill='x',pady=(px(8),px(3)))
                if self.expanded!=idx:continue
            elif not compact and not tiny and (idx or self.role not in GROUPS):
                self.headings[idx].pack(fill='x',padx=px(12),pady=(px(5 if low else 10),px(3)))
            for name in names:
                b=self.buttons[name]
                height=30 if tiny else 32 if low else 36
                if self.role=='all':
                    if not idx:height+=7
                    if compact:height=32
                elif self.role in GROUPS:height+=10
                b.set(text='' if compact else self.titles.get(name,name),h=height)
                b.pack(fill='both',expand=self.role not in GROUPS,pady=px(1 if self.role=='all' else 2))
        self.size_menu()

    def highlight(self,name):
        self.hide_tip()
        if self.active:self.buttons[self.active].set(kind='nav')
        self.active=name
        for idx in self.sections:
            if name in self.groups[idx][1] and self.expanded!=idx:
                self.toggle_section(idx)
                break
        self.buttons[name].set(kind='active')
        self.reveal(name)


class Header(tk.Frame):
    def __init__(self, root, ui, title, today, toggle, backup, new_bill):
        super().__init__(root, bg=WHITE)
        self.pack(fill='x')
        self.ui=ui
        self.title=title
        self.toggle=Action(self,ui,'',toggle,glyph='menu',kind='plain',pad=8)
        self.heading=tk.Label(self,text='',bg=WHITE,fg=INK,font=ui.font(25,'bold'))
        self.heading._skip_locale=True
        self.today=tk.Label(self,textvariable=today,bg=WHITE,fg=MUTED,font=ui.font(15),compound='left')
        ui.locale.watch(self.today,today)
        self.backup=Action(self,ui,'Back up',backup,glyph='backup',kind='line')
        self.primary=Action(self,ui,'New bill   F2',new_bill,glyph='plus')
        self.stock=getattr(ui,'role',None)=='stock'
        self.language=Action(self,ui,'தமிழ் / EN',ui.locale.switch_language if self.stock else ui.locale.choose,kind='soft',size=14,pad=10)
        self.zoom_frame=tk.Frame(self,bg=WHITE)
        self.decrease=Action(self.zoom_frame,ui,'',lambda:ui.step(-1),glyph='minus',kind='plain',pad=6,height=34)
        self.zoom=Action(self.zoom_frame,ui,'100%',lambda:ui.step(0),kind='plain',size=14,pad=4,height=34)
        self.increase=Action(self.zoom_frame,ui,'',lambda:ui.step(1),glyph='plus',kind='plain',pad=6,height=34)
        for b in (self.decrease,self.zoom,self.increase):b.pack(side='left')
        self.toggle.pack(side='left')
        # Keep the zoom controls reachable even in a very small window.
        self.primary.pack(side='right')
        self.backup.pack(side='right')
        self.language.pack(side='right')
        self.zoom_frame.pack(side='right')
        self.heading.pack(side='left')
        tk.Frame(root,height=1,bg=EDGE).pack(fill='x')
        self.bind('<Configure>',self.resize)
        title.trace_add('write',lambda *_: self.resize())
        ui.listen(self.scale)

    def scale(self):
        px=self.ui.px
        self.toggle.pack_configure(padx=(px(12),px(7)),pady=px(14))
        self.primary.pack_configure(padx=(px(10),px(22)))
        if self.backup.winfo_manager():self.backup.pack_configure(padx=(px(7),0))
        self.zoom_frame.pack_configure(padx=px(7))
        self.language.pack_configure(padx=px(4))
        self.zoom.set(text=f'{self.ui.zoom}%')
        self.resize()

    def resize(self,event=None):
        ui=self.ui
        w=self.winfo_width()/ui.scale
        if w>=680 and not self.backup.winfo_manager():
            self.backup.pack(side='right',padx=(ui.px(7),0),before=self.language)
        elif w<680:
            self.backup.pack_forget()
        if w>1150:
            if not self.today.winfo_manager():self.today.pack(side='right',padx=ui.px(8))
        else:self.today.pack_forget()
        compact=w<940
        opt=ui.locale.options
        self.language.set(text='தமிழ் / EN' if self.stock else ('தமிழ் / EN' if w>=715 else 'தமிழ்')+'  ·  '+opt.paper)
        self.backup.set(text='' if compact else 'Back up')
        billing=self.title.get()=='New Bill'
        if getattr(ui,'role',None)=='all' and self.title.get()=='Purchases':
            self.primary.set(text='Save' if compact else 'Save purchase   Ctrl+S',glyph='save')
        elif self.title.get()=='Customers':
            self.primary.set(text='Save' if compact else 'Save   Ctrl+S',glyph='save')
        elif self.stock:
            catalog=self.title.get()=='Purchases'
            self.primary.set(text=('Stock' if compact else 'Products & stock') if catalog else
                             ('Purchases' if compact else 'New purchase'),glyph='Products & Stock' if catalog else 'plus')
        else:
            self.primary.set(text=('Save' if compact else 'Save bill   Ctrl+S') if billing else
                             ('New bill' if compact else 'New bill   F2'),glyph='save' if billing else 'plus')
        space=self.winfo_width()-ui.px(135)-sum(item.winfo_reqwidth() for item in
                   [self.primary,self.backup,self.language,self.zoom_frame,self.today] if item.winfo_manager())
        title=ui.locale.text(self.title.get())
        if TAMIL.search(title):
            for n in range(22,12,-1):
                picture=ui.locale.photo(title,ui.px(n),True,INK)
                if picture.width()<=space:break
            self.heading.art=picture
            self.heading.configure(text=title,image=picture,compound='none')
        else:self.heading.configure(text=title,image='',font=ui.fit(title,space,25,16))


class SalesChart(tk.Canvas):
    def __init__(self,parent,ui):
        super().__init__(parent,bg=WHITE,bd=0,highlightthickness=0)
        self.ui=ui
        self.days=[]
        self.hover=None
        self.day_labels=[]
        self.bind('<Configure>',self.draw)
        self.bind('<Motion>',self.motion)
        self.bind('<Leave>',lambda e:self.show(None))
        ui.listen(self.scale)

    def scale(self):
        self.configure(width=self.ui.px(300),height=self.ui.px(178))
        self.draw()

    def update_days(self,days):
        self.days=days
        self.draw()

    def motion(self,event):
        if self.days and self.winfo_width()>1:
            self.show(min(6,int(7*max(0,event.x)/self.winfo_width())))

    def show(self,index):
        if self.hover!=index:
            self.hover=index
            self.draw()

    def draw(self,event=None):
        self.delete('all')
        self.day_labels=[]
        ui=self.ui
        px=ui.px
        w,h=self.winfo_width(),self.winfo_height()
        if not self.days or w<px(100) or h<px(60):return
        # Seven equally spaced samples, with exact totals on hover.
        step=w/7
        floor=h-px(35)
        peak=max(max(v for _,v in self.days),1)
        points=[(round((i+.5)*step),round(floor-(floor-px(38))*v/peak))
                for i,(_,v) in enumerate(self.days)]
        for i in range(4):
            y=floor-(floor-px(38))*i/3
            self.create_line(0,y,w,y,fill='#E2E9F3',dash=(4,4))
        # Supersample only the vector curve and gradient, never the labels.
        fac=3 if ui.scale < 1.2 else 2
        plane=Image.new('RGBA',(w*fac,h*fac))
        curve=[]
        for (x,y),(end,last) in zip(points,points[1:]):
            for n in range(31):
                t=n/30
                curve.append((round((x+t*(end-x))*fac),round((y+(last-y)*t*t*(3-2*t))*fac)))
        mask=Image.new('L',plane.size)
        ImageDraw.Draw(mask).polygon([*curve,(curve[-1][0],floor*fac),(curve[0][0],floor*fac)],fill=255)
        fade=Image.new('RGBA',(1,plane.height))
        fade.putdata([(45,111,248,round(66*max(0,1-y/(floor*fac)))) for y in range(plane.height)])
        plane.paste(fade.resize(plane.size),mask=mask)
        line=ImageDraw.Draw(plane)
        line.line(curve,fill=BLUE,width=px(3)*fac,joint='curve')
        for i,(x,y) in enumerate(points):
            r=px(7 if self.hover==i else 5)*fac
            line.ellipse((x*fac-r,y*fac-r,x*fac+r,y*fac+r),fill=WHITE,outline=BLUE,width=px(3)*fac)
        self.layer=ImageTk.PhotoImage(plane.resize((w,h),Image.Resampling.LANCZOS))
        self.create_image(0,0,image=self.layer,anchor='nw')
        for i,((day,amount),(x,y)) in enumerate(zip(self.days,points)):
            date=day if step>=px(63) else day.split()[0]
            date=ui.locale.text(date)
            if TAMIL.search(date):
                art=ui.locale.photo(date,px(13),i==6,BLUE if i==6 else MUTED)
                self.day_labels.append(art)
                self.create_image(x,h-px(13),image=art)
            else:self.create_text(x,h-px(13),text=date,fill=BLUE if i==6 else MUTED,
                                  font=ui.font(14,'bold' if i==6 else 'normal'))
            label=f'{amount:,.0f}' if amount>=1 or not amount else f'{amount:.2f}'
            if ui.font(13,'bold').measure(label)>step-px(4):
                label=f'{amount/100000:.1f}L' if amount>=100000 else f'{amount/1000:.1f}k'
            if self.hover is None:
                self.create_text(x,y-px(19),text=label,fill=INK,font=ui.fit(label,step-px(3),14,11))
        if self.hover is not None:
            x,y=points[self.hover]
            text=f'₹{self.days[self.hover][1]:,.2f}'
            font=ui.font(15,'bold')
            size=font.measure(text)+px(20)
            x=max(size//2,min(w-size//2,x))
            self.parts=[]
            rounded(self,x-size//2,y-px(37),size,px(28),DARK,px(7))
            self.create_text(x,y-px(23),text=text,fill=WHITE,font=font)
