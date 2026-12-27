"""Shared desktop styling, original artwork and local sales chart."""
from tkinter import ttk
import tkinter as tk
from PIL import Image, ImageDraw, ImageTk

DARK = '#0B302B'
GREEN = '#07684F'
GOLD = '#F5C763'
BG = '#F3F6F5'
INK = '#19342F'
MUTED = '#586E68'
EDGE = '#DAE5E0'
WHITE = '#FFFFFF'
FONT = 'Segoe UI'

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


def icon(key, color, size=18):
    im = Image.new('RGBA', (96, 96))
    draw = ImageDraw.Draw(im)
    for coords in GLYPHS[key]:
        draw.line([v*4 for v in coords], fill=color, width=7, joint='curve')
    return ImageTk.PhotoImage(im.resize((size, size), Image.Resampling.LANCZOS))


def configure(root):
    root.configure(bg=BG)
    style=ttk.Style(root)
    style.theme_use('clam')
    style.configure('.',font=(FONT,10),background=BG,foreground=INK)
    style.configure('TFrame',background=BG)
    style.configure('TLabel',background=BG,foreground=INK)
    style.configure('TLabelframe',background=BG,bordercolor=EDGE,lightcolor=EDGE,darkcolor=EDGE,padding=10)
    style.configure('TLabelframe.Label',background=BG,foreground=GREEN,font=(FONT,11,'bold'))
    style.configure('TNotebook',background=BG,borderwidth=0)
    style.configure('TNotebook.Tab',padding=(14,8),font=(FONT,10,'bold'),background='#E3EBE5',foreground=DARK)
    style.map('TNotebook.Tab',background=[('selected',WHITE)],foreground=[('selected',GREEN)])
    style.layout('NoTabs.TNotebook.Tab', [])
    style.configure('NoTabs.TNotebook',borderwidth=0,lightcolor=BG,darkcolor=BG,bordercolor=BG)
    style.configure('Treeview',rowheight=33,font=(FONT,10),background=WHITE,fieldbackground=WHITE,foreground=INK,borderwidth=0)
    style.configure('Treeview.Heading',font=(FONT,9,'bold'),background='#E6EFEB',foreground='#31584E',
                    borderwidth=0,relief='flat',padding=(6,8))
    style.map('Treeview',background=[('selected','#C6EADC')],foreground=[('selected',DARK)])
    for name,base,fg,hover in [('TButton',GREEN,WHITE,'#0C8263'),('Accent.TButton',GOLD,DARK,'#FFD887'),
                               ('Soft.TButton','#DDECE6',DARK,'#CDE5DB'),('Danger.TButton','#F9E7E0','#942E1D','#F4D8CD')]:
        style.configure(name,font=(FONT,9,'bold'),padding=(11,9),background=base,foreground=fg,
                        borderwidth=0,relief='flat',anchor='center')
        style.map(name,background=[('disabled','#E3E9E7'),('active',hover)],
                  foreground=[('disabled','#74847E'),('active',fg)])
    for name in ('TEntry','TCombobox'):
        style.configure(name,padding=6,bordercolor='#BACEC5',lightcolor=WHITE,darkcolor=WHITE,fieldbackground=WHITE)
        style.map(name,bordercolor=[('focus',GREEN)],fieldbackground=[('readonly',WHITE)])
    style.configure('TScrollbar',background='#CFDBD6',troughcolor=BG,borderwidth=0,arrowsize=12)
    return style


class Navigation:
    def __init__(self,root,logo_path,select):
        self.buttons={}
        self.icons={}
        self.active=None
        frame=tk.Frame(root,bg=DARK,width=212)
        frame.pack(side='left',fill='y')
        frame.pack_propagate(False)
        with Image.open(logo_path) as im:
            logo=im.convert('RGBA')
            logo.thumbnail((150,77),Image.Resampling.LANCZOS)
        self.logo=ImageTk.PhotoImage(logo)
        root.iconphoto(True,self.logo)
        tk.Label(frame,image=self.logo,bg='#FFFEF7',cursor='hand2',pady=7).pack(fill='x',ipady=7)
        frame.winfo_children()[0].bind('<Button-1>',lambda e:select('Dashboard'))
        tk.Frame(frame,bg=GOLD,height=2).pack(fill='x')
        foot=tk.Label(frame,text='PREMIUM    /    V82',bg=DARK,fg=GOLD,font=(FONT,8,'bold'),pady=9)
        foot.pack(side='bottom',fill='x')
        menu=tk.Frame(frame,bg=DARK)
        menu.pack(fill='both',expand=True,padx=9,pady=4)
        for group, names in [
            ('SALES', ('Dashboard','New Bill','Payments & History','Daily & Customer Sales','Customers','Customer Ledger')),
            ('INVENTORY', ('Products & Stock','Daily Stock Register','Purchases','Packing Bags')),
            ('MANAGEMENT', ('Reports & Backup','Profit & Loss','Recycle Bin','Shop Settings'))]:
            tk.Label(menu,text=group,bg=DARK,fg='#91B5AA',font=(FONT,8,'bold'),anchor='w',padx=10,pady=0).pack(fill='x',pady=(5,2))
            for name in names:
                self.icons[name]=icon(name,'#DDF2EB')
                b=tk.Button(menu,text='  '+{'Daily & Customer Sales':'Sales reports'}.get(name,name),
                            image=self.icons[name],compound='left',font=(FONT,10),
                            bg=DARK,fg='#E2EFEA',anchor='w',activebackground='#175344',
                            activeforeground=WHITE,relief='flat',bd=0,highlightthickness=0,padx=10,pady=0,
                            cursor='hand2',command=lambda n=name:select(n))
                b.pack(fill='both',expand=True,pady=1)
                self.buttons[name]=b
                b.bind('<Enter>',lambda e,n=name:self.hover(n,True))
                b.bind('<Leave>',lambda e,n=name:self.hover(n,False))

    def hover(self,name,over):
        if name!=self.active:
            self.buttons[name].configure(bg='#15483D' if over else DARK)

    def highlight(self,name):
        self.active=name
        for label,b in self.buttons.items():
            b.configure(bg='#136550' if label==name else DARK,
                        fg=WHITE if label==name else '#E2EFEA',font=(FONT,10,'bold' if label==name else 'normal'))


class SalesChart(tk.Canvas):
    def __init__(self,parent):
        super().__init__(parent,height=164,width=340,bg=WHITE,highlightthickness=0)
        self.days=[]
        self.bind('<Configure>',self.draw)

    def update_days(self,days):
        self.days=days
        self.draw()

    def draw(self,event=None):
        self.delete('all')
        if not self.days:return
        width=self.winfo_width()
        step=(width-8)/len(self.days)
        maximum=max(max(v for _,v in self.days),1)
        for y in (28,60,92,124):
            self.create_line(4,y,width-4,y,fill='#E6EEEA',dash=(3,4))
        for i,(day,amount) in enumerate(self.days):
            x=4+step*(i+.5)
            y=124-96*amount/maximum
            bar=min(24,step*.29)
            self.create_rectangle(x-bar,y,x+bar,126,fill=(GREEN if i==6 else '#97D4BC') if amount else EDGE,outline='')
            label=f'{amount:,.0f}'
            if len(label)>8:label=f'{amount/100000:.1f}L'
            if amount and amount<1:label=f'{amount:.2f}'
            self.create_text(x,y-11,text=label,font=(FONT,8,'bold'),fill=INK)
            self.create_text(x,144,text=day,font=(FONT,9),fill=GREEN if i==6 else MUTED)
