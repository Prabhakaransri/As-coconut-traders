"""Translate presentation only. Page, column, customer and stock keys stay unchanged."""
import tkinter as tk
from tkinter import ttk
from PIL import Image, ImageTk
from asct_type import caption_image, TAMIL
from asct_tamil import translate


class Localizer:
    def __init__(self,root,ui,options):
        self.root,self.ui,self.options=root,ui,options
        self.images={}
        self.dialog=None

    def text(self,s):
        return translate(s) if self.options.app_language=='ta' else s

    def photo(self,text,size,bold,color):
        key=text,size,bold,color
        if key not in self.images:
            self.images[key]=ImageTk.PhotoImage(caption_image(*key))
        return self.images[key]

    def update(self,w,source,**kw):
        w._source=source
        w.configure(text=source,**kw)
        self.caption(w)

    def caption(self,w):
        if getattr(w,'_skip_locale',False):return
        variable=str(w.cget('textvariable')) if 'textvariable' in w.keys() else ''
        source=self.root.getvar(variable) if variable else w.cget('text')
        if not variable:
            if source!=getattr(w,'_shown',None):w._source=source
            source=w._source
        shown=self.text(source)
        tamil=isinstance(shown,str) and TAMIL.search(shown)
        if not tamil and not getattr(w,'_translated',False):
            return
        if not variable:
            w._shown=shown
            w.configure(text=shown)
        if isinstance(w,ttk.LabelFrame):
            if not hasattr(w,'_label'):
                w._label=ttk.Label(w,style='TLabelframe.Label')
                w._label._skip_locale=True
            if tamil:
                w._label.configure(image=self.photo(shown,self.ui.px(16),True,'#11243E'))
                w.configure(labelwidget=w._label)
            else:w.configure(labelwidget='')
        elif tamil:
            if isinstance(w,ttk.Checkbutton):
                color,size,bold='#11243E',self.ui.px(15),False
            elif isinstance(w,ttk.Button):
                style=w.cget('style')
                color={'Soft.TButton':'#174DB3','Danger.TButton':'#942E1D'}.get(str(style),'#FFFFFF')
                size,bold=self.ui.px(14),True
            else:
                color=str(w.cget('foreground')) or '#11243E'
                if not color.startswith('#'):
                    color='#%02x%02x%02x'%tuple(n//257 for n in w.winfo_rgb(color))
                font=w.cget('font') or 'TkDefaultFont'
                spec=int(w.tk.call('font','configure',font,'-size')) if str(font) in w.tk.splitlist(w.tk.call('font','names')) else 0
                size=-spec if spec<0 else self.ui.px(15)
                bold=w.tk.call('font','actual',font,'-weight')=='bold'
            original=getattr(w,'_icon',None)
            if original:
                icon=ImageTk.getimage(original)
                label=caption_image(shown,size,bold,color)
                combined=Image.new('RGBA',(icon.width+label.width,max(icon.height,label.height)))
                combined.alpha_composite(icon,(0,(combined.height-icon.height)//2))
                combined.alpha_composite(label,(icon.width,(combined.height-label.height)//2))
                w._local_image=ImageTk.PhotoImage(combined)
            else:
                w._local_image=ImageTk.PhotoImage(caption_image(shown,size,bold,color))
            w.configure(image=w._local_image,compound='none')
        else:
            icon=getattr(w,'_icon',None)
            w.configure(image=icon or '',compound='left' if icon else 'none')
            w._local_image=None
        w._translated=bool(tamil)

    def watch(self,label,var):
        def written(*_):
            if label.winfo_exists():self.caption(label)
        var.trace_add('write',written)

    def walk(self,parent):
        for w in parent.winfo_children():
            if getattr(w,'_inactive_page',False):continue
            if isinstance(w,ChoiceBox):
                w.refresh_labels()
            elif isinstance(w,ttk.Treeview):
                if not hasattr(w,'_headers'):
                    w._headers={key:w.heading(key,'text') for key in w['columns']}
                for col,source in w._headers.items():
                    shown=self.text(source)
                    if TAMIL.search(shown):
                        picture=self.photo(shown,self.ui.px(13),True,'#324A66')
                        w.heading(col,image=picture,text='')
                    else:w.heading(col,image='',text=shown)
            elif isinstance(w,ttk.Notebook) and w.cget('style')!='NoTabs.TNotebook':
                for tab in w.tabs():
                    widget=self.root.nametowidget(tab)
                    if not hasattr(widget,'_tab_name'):widget._tab_name=w.tab(tab,'text')
                    shown=self.text(widget._tab_name)
                    if TAMIL.search(shown):
                        w.tab(tab,image=self.photo(shown,self.ui.px(14),True,'#183653'),compound='none',text=shown)
                    else:w.tab(tab,image='',text=shown)
            elif isinstance(w,(ttk.Label,tk.Label,ttk.Button,ttk.LabelFrame,ttk.Checkbutton)):
                self.caption(w)
            if w is not self.dialog:self.walk(w)

    def apply(self):
        self.images={}
        self.walk(self.root)

    def switch_language(self):
        opt=self.options
        try:
            opt.save('ta' if opt.app_language=='en' else 'en',opt.bill_language,opt.paper)
        except OSError as error:
            from tkinter import messagebox
            messagebox.showerror('Settings',str(error),parent=self.root)
            return
        self.ui._apply()

    def choose(self):
        """Single bilingual dialog, reachable regardless of current language."""
        if self.dialog and self.dialog.winfo_exists():
            self.dialog.lift()
            return
        win=tk.Toplevel(self.root)
        self.dialog=win
        win.title('தமிழ் / English  •  A6 / A5')
        win.transient(self.root)
        win.resizable(False,False)
        px=self.ui.px
        opt=self.options
        choices=[opt.app_language,opt.bill_language,opt.paper,opt.print_colour]
        bg='#FFFFFF'
        win.configure(bg='#B7CBE5',padx=1,pady=1)
        page=tk.Frame(win,bg=bg)
        page.pack(padx=px(20),pady=px(16))
        def title(text,size,bold=True):
            widget=tk.Label(page,bg=bg,bd=0)
            widget.art=ImageTk.PhotoImage(caption_image(text,px(size),bold,'#11243E'))
            widget.config(image=widget.art)
            return widget
        def button(text,callback,primary):
            base='#2059D8' if primary else '#ECF2FB'
            b=tk.Button(page,command=callback,bd=0,relief='flat',bg=base,activebackground=base,
                        highlightthickness=1,highlightbackground=base,cursor='hand2',height=px(38),width=px(161))
            b.art=ImageTk.PhotoImage(caption_image(text,px(14),True,'#FFFFFF' if primary else '#193D75'))
            b.configure(image=b.art)
            return b
        title('மொழி & அச்சு  /  Language & print',19).grid(row=0,column=0,columnspan=3,sticky='w',pady=(0,px(14)))
        rows=[('செயலி / App language',[('ta','தமிழ்'),('en','English')]),
              ('பில் / Bill language',[('ta','தமிழ்'),('en','English')]),
              ('தாள் / Paper size',[('A6','A6'),('A5','A5')]),
              ('அச்சு / Print mode',[(False,self.text('Black & white')),(True,self.text('Colour'))])]
        def pick(i,key,focus=True):
            choices[i]=key
            for j,(value,caption) in enumerate(rows[i][1],1):
                selected=key==value
                btn=buttons[i,j]
                bg='#2059D8' if selected else '#ECF2FB'
                label=caption
                btn.art=ImageTk.PhotoImage(caption_image(label,px(15),True,'#FFFFFF' if selected else '#193D75'))
                btn.configure(image=btn.art,bg=bg,activebackground=bg)
                if focus and selected:btn.focus_set()
        buttons={}
        for i,(label,values) in enumerate(rows):
            title(label,15).grid(row=i+1,column=0,sticky='w',padx=(0,px(18)))
            for j,(key,caption) in enumerate(values,1):
                b=button(caption,lambda i=i,k=key:pick(i,k),False)
                b.grid(row=i+1,column=j,padx=px(3),pady=px(5))
                buttons[i,j]=b
            pick(i,choices[i],False)
        title('A6  105 × 148 mm   ·   A5  148 × 210 mm',12,False).grid(
            row=5,column=0,columnspan=3,sticky='e',pady=(px(3),px(12)))
        def close():
            self.dialog=None
            win.destroy()
        def submit():
            try:opt.save(*choices)
            except OSError as error:
                from tkinter import messagebox
                messagebox.showerror('Settings',str(error),parent=win)
                return
            close()
            self.ui._apply()
        button('ரத்து / Cancel',close,False).grid(row=6,column=1,padx=px(3))
        button('சேமி / Save',submit,True).grid(row=6,column=2,padx=px(3))
        win.protocol('WM_DELETE_WINDOW',close)
        win.bind('<Escape>',lambda event:close())
        win.bind('<Return>',lambda event:submit())
        win.update_idletasks()
        x=self.root.winfo_rootx()+(self.root.winfo_width()-win.winfo_reqwidth())//2
        y=self.root.winfo_rooty()+(self.root.winfo_height()-win.winfo_reqheight())//2
        win.geometry(f'+{max(0,x)}+{max(0,y)}')
        win.grab_set()
        win.focus_set()


class Dialogs:
    """Keep standard Windows dialogs, including their native confirmation behaviour."""
    def __init__(self,base,locale):
        self.base,self.locale=base,locale

    def __getattr__(self,name):
        fn=getattr(self.base,name)
        def call(title=None,message=None,**kwargs):
            return fn(self.locale.text(title),self.locale.text(message),**kwargs)
        return call


class ChoiceBox(ttk.Combobox):
    """Fixed choices have display captions and independent values used by SQLite."""
    def __init__(self,master,locale,*,values,**kw):
        self.locale=locale
        self.codes=tuple(values)
        super().__init__(master,values=[locale.text(s) for s in self.codes],**kw)

    def refresh_labels(self):
        current=self.get()
        self.configure(values=[self.locale.text(s) for s in self.codes])
        self.set(current)

    def get(self):
        index=self.current()
        return self.codes[index] if index>=0 else super().get()

    def set(self,value):
        if value in self.codes:self.current(self.codes.index(value))
        else:super().set(value)
