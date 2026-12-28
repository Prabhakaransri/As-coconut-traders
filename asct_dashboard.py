"""The business overview uses live account data, separate from any invoice mutations."""
from datetime import datetime, timedelta
from tkinter import ttk
import tkinter as tk

from asct_ui import WHITE, BG, INK, MUTED, BLUE, GREEN, icon, Action, Panel, SalesChart


class Dashboard:
    def __init__(self, page, ui, navigate, money, open_invoice, remove_invoice):
        self.page, self.ui, self.money = page, ui, money
        self.navigate = navigate
        self.cards = tk.Frame(page,bg=BG)
        self.cards.pack(fill='x')
        self.metrics, self.blocks, self.glyphs = {}, [], []
        self.images=[]
        self.overview=tk.Frame(page,bg=BG)
        self.overview.pack(fill='x',before=self.cards)
        tk.Label(self.overview,text='Account overview',font=ui.font(19,'bold'),fg=INK,bg=BG).pack(side='left')
        tk.Label(self.overview,text='All time',font=ui.font(15),fg=MUTED,bg=BG).pack(side='left',padx=12)
        for key,title,glyph,color,tile in [
            ('sales','Total sales','sales',WHITE,'#4275E6'),
            ('received','Payments received','received','#067154','#DDF8ED'),
            ('due','Outstanding','due','#A34B08','#FFEDD4'),
            ('extra','Customer advances','extra','#6744BE','#EEE8FF')]:
            bg=BLUE if key=='sales' else WHITE
            panel=Panel(self.cards,ui,color=bg,padx=15,pady=12)
            self.blocks.append(panel)
            label=tk.Label(panel.body,text='  '+title,compound='left',font=ui.font(15,'bold'),anchor='w',
                           bg=bg,fg=WHITE if key=='sales' else '#30455F',padx=0,pady=0,bd=0)
            label.pack(fill='x')
            self.glyphs.append((label,glyph,color,tile,title))
            value=tk.Label(panel.body,bg=bg,fg=WHITE if key=='sales' else INK,anchor='w',bd=0,padx=0,pady=0)
            value.pack(fill='x',pady=(4,0))
            self.metrics[key]=value
            panel.body.bind('<Configure>',lambda e,k=key:self.fit_amount(k,e.width))

        self.insights=tk.Frame(page,bg=BG)
        self.insights.pack(fill='x')
        self.trend=Panel(self.insights,ui,padx=16,pady=12)
        trend_head=self.title(self.trend,'Last 7 days')
        self.mode=0
        self.series=[[],[]]
        self.selectors=[]
        for i,label in enumerate(('Sales','Collections')):
            button=Action(trend_head,ui,label,lambda j=i:self.switch_series(j),
                          kind='soft' if not i else 'plain',height=33,pad=10,size=14)
            self.selectors.append(button)
        for button in reversed(self.selectors):button.pack(side='right',padx=2)
        self.chart=SalesChart(self.trend.body,ui)
        self.chart.pack(fill='both',expand=True)
        self.today=Panel(self.insights,ui,padx=17,pady=12)
        top=self.title(self.today,'Today')
        self.today_link=Action(top,ui,'0 bills',lambda:navigate('Daily & Customer Sales'),kind='link',
                               glyph='New Bill',height=33,pad=9,size=14)
        self.today_link.pack(side='right')
        self.daily=[]
        for i,(title,glyph,color,tile) in enumerate([
                ('Sales','sales',BLUE,'#E7EFFF'),('Collected','received',GREEN,'#E0F6ED'),
                ('Purchases','Purchases','#6744BE','#F0EBFF'),('Expenses','cost','#AC4123','#FFE9E1')]):
            if i:tk.Frame(self.today.body,bg='#E8EDF5',height=1).pack(fill='x')
            row=tk.Frame(self.today.body,bg=WHITE)
            row.pack(fill='x',expand=True,pady=4)
            label=tk.Label(row,text='  '+title,bg=WHITE,fg=MUTED,font=ui.font(15),
                           compound='left',anchor='w',padx=0,pady=0,bd=0)
            label.pack(side='left')
            amount=tk.Label(row,bg=WHITE,fg=INK,font=ui.font(17,'bold'),padx=0,pady=0,bd=0)
            amount.pack(side='right')
            self.daily.append((label,amount,glyph,color,tile))

        self.recent_panel=Panel(page,ui,padx=16,pady=12)
        self.recent_panel.pack(fill='x')
        line=self.title(self.recent_panel,'Recent invoices','View all','Payments & History')
        self.recycle=Action(line,ui,'Recycle',remove_invoice,glyph='Recycle Bin',kind='danger',size=14,height=34,pad=10)
        self.open=Action(line,ui,'Open PDF',open_invoice,kind='soft',size=14,height=34,pad=10)
        self.recent=self.table(self.recent_panel,('Invoice','Date','Customer','Total','Paid','Bill balance'),
                               (186,112,150,116,116,122),5)
        self.recent.bind('<Double-1>',lambda e:open_invoice() if self.recent.identify_row(e.y) else None)
        self.recent.bind('<Return>',lambda e:open_invoice())
        self.recent.bind('<<TreeviewSelect>>',self.selection_changed)
        self.empty=tk.Label(self.recent,text='Your first saved invoice will appear here.',
                            fg=MUTED,bg=WHITE,font=ui.font(15))
        self.accounts=tk.Frame(page,bg=BG)
        self.accounts.pack(fill='x')
        self.debit=Panel(self.accounts,ui)
        self.title(self.debit,'Customer dues','Ledger','Customer Ledger')
        self.pending=self.table(self.debit,('Customer','Phone','Outstanding'),(125,114,126),4)
        self.credit=Panel(self.accounts,ui)
        self.title(self.credit,'Customer advances','Ledger','Customer Ledger')
        self.advances=self.table(self.credit,('Customer','Phone','Advance'),(125,114,126),4)
        self.inventory=Panel(page,ui)
        self.inventory.pack(fill='x')
        self.title(self.inventory,'Available stock','Manage stock','Products & Stock')
        self.stock=self.table(self.inventory,('Product','Unit','Available'),(300,110,130),7)
        self.layout_key=None
        page.bind('<Configure>',self.layout,add='+')
        ui.listen(self.scale)

    def selection_changed(self,event=None):
        if self.recent.selection():
            self.open.pack(side='right',padx=5)
            self.recycle.pack(side='right',padx=5)
        else:
            self.open.pack_forget()
            self.recycle.pack_forget()

    def fit_amount(self,key,width):
        if width<10:return
        label=self.metrics[key]
        face=self.ui.fit(label.cget('text'),width-2,30,15)
        if str(label.cget('font'))!=str(face):label.configure(font=face)

    def title(self,panel,text,action=None,target=None):
        bar=tk.Frame(panel.body,bg=WHITE)
        bar.pack(fill='x',pady=(0,self.ui.px(8)))
        tk.Label(bar,text=text,bg=WHITE,fg=INK,font=self.ui.font(19,'bold'),bd=0,padx=0).pack(side='left')
        if action:
            Action(bar,self.ui,action+'  ›',lambda:self.navigate(target),kind='link',
                   size=14,pad=8,height=34).pack(side='right')
        return bar

    def table(self,parent,columns,widths,rows):
        area=tk.Frame(parent.body,bg=WHITE)
        area.pack(fill='both',expand=True)
        area.columnconfigure(0,weight=1)
        area.rowconfigure(0,weight=1)
        tree=ttk.Treeview(area,columns=columns,show='headings',selectmode='browse',height=rows)
        for key in columns:
            align='e' if key in ('Total','Paid','Bill balance','Advance','Outstanding','Available') else 'w'
            tree.heading(key,text=key,anchor=align)
            tree.column(key,anchor=align,width=40,stretch=False)
        for axis,position,sticky in [('x',(1,0),'ew'),('y',(0,1),'ns')]:
            bar=ttk.Scrollbar(area,orient='horizontal' if axis=='x' else 'vertical',command=getattr(tree,axis+'view'))
            def changed(start,end,b=bar,pos=position,side=sticky):
                b.set(start,end)
                if float(end)-float(start)<.9999:
                    if not b.winfo_manager():b.grid(row=pos[0],column=pos[1],sticky=side)
                elif b.winfo_manager():b.grid_remove()
            tree.configure(**{axis+'scrollcommand':changed})
        tree.grid(row=0,column=0,sticky='nsew')
        tree.tag_configure('alt',background='#F6F9FD')
        def fit(event=None):
            width=tree.winfo_width()
            if width<5:return
            sizes=[self.ui.px(b) for b in widths]
            amount_cols=('Total','Paid','Bill balance','Advance','Outstanding','Available')
            for i,key in enumerate(columns):
                if key in amount_cols or key=='Invoice':
                    sizes[i]=max(sizes[i],max((self.ui.font(15).measure(tree.set(item,key))+self.ui.px(13)
                                               for item in tree.get_children()),default=0))
            spare=max(0,width-sum(sizes))
            for i,key in enumerate(columns):
                extra=spare//(len(columns)-i)
                tree.column(key,width=sizes[i]+extra)
                spare-=extra
        tree.bind('<Configure>',fit)
        tree.fit_columns=fit
        self.ui.listen(fit)
        return tree

    def layout(self,event=None):
        width=self.page.winfo_width()/self.ui.scale
        four=width>=975
        split=width>=875
        key=(four,split,self.ui.scale)
        if key==self.layout_key:return
        self.layout_key=key
        px=self.ui.px
        for i in range(4):
            self.cards.columnconfigure(i,weight=int(four or i<2),uniform='cards' if four or i<2 else '')
            row,col=divmod(i,4 if four else 2)
            self.blocks[i].grid(row=row,column=col,sticky='nsew',padx=px(6),pady=px(6))
        for group,a,b,ratio in [(self.insights,self.trend,self.today,(3,2)),
                                (self.accounts,self.debit,self.credit,(1,1))]:
            group.columnconfigure(0,weight=ratio[0],uniform='row')
            group.columnconfigure(1,weight=ratio[1] if split else 0,uniform='row' if split else '')
            a.grid(row=0,column=0,sticky='nsew',padx=px(6),pady=px(6))
            b.grid(row=int(not split),column=int(split),sticky='nsew',padx=px(6),pady=px(6))

    def scale(self):
        ui=self.ui
        px=ui.px
        self.images=[]
        for label,glyph,color,tile,title in self.glyphs:
            image=icon(glyph,color,px(32),tile,px(6))
            self.images.append(image)
            label._icon=image
            label.configure(image=image)
        for label,_,glyph,color,tile in self.daily:
            image=icon(glyph,color,px(28),tile,px(6))
            self.images.append(image)
            label._icon=image
            label.configure(image=image)
        self.overview.pack_configure(padx=px(14),pady=(px(9),px(4)))
        for row in (self.cards,self.insights,self.accounts):row.pack_configure(padx=px(6))
        for card in (self.recent_panel,self.inventory):card.pack_configure(padx=px(12),pady=px(6))
        self.layout()
        for key,w in self.metrics.items():self.fit_amount(key,w.winfo_width())

    def switch_series(self,index):
        self.mode=index
        for i,button in enumerate(self.selectors):
            button.set(kind='soft' if i==index else 'plain')
        self.chart.update_days(self.series[index])

    def refresh(self,con,balances,totals,daily,fill):
        money=self.money
        for key,val in totals.items():
            value=self.metrics[key]
            value.configure(text=money(val))
            self.fit_amount(key,value.winfo_width())
        fill(self.pending,[(n,p,money(v)) for n,p,_,_,v in balances if round(v,2)>0])
        fill(self.advances,[(n,p,money(-v)) for n,p,_,_,v in reversed(balances) if round(v,2)<0])
        fill(self.stock,[(n,u,f'{q:,.4f}'.rstrip('0').rstrip('.')) for n,u,q in con.execute(
            'SELECT name,unit,stock FROM products WHERE active=1 OR stock<>0 ORDER BY id')])
        selected=self.recent.selection()
        self.recent.delete(*self.recent.get_children())
        for i,(iid,number,created,name,total,paid) in enumerate(con.execute('''SELECT i.id,i.number,i.created,
                COALESCE(c.name,"Walk-in Customer"),i.total,i.paid FROM invoices i
                LEFT JOIN customers c ON c.id=i.customer_id ORDER BY i.created DESC,i.id DESC LIMIT 20''')):
            self.recent.insert('', 'end',iid=str(iid),tags=('alt',) if i%2 else (),
                               values=(number,created[:10],name,money(total),money(paid),money(total-paid)))
        if selected and self.recent.exists(selected[0]):self.recent.selection_set(selected)
        self.selection_changed()
        if self.recent.get_children():self.empty.place_forget()
        else:self.empty.place(relx=.5,rely=.58,anchor='center')
        for tree in (self.pending,self.advances,self.stock,self.recent):tree.fit_columns()
        days=[datetime.now().date()-timedelta(days=i) for i in range(6,-1,-1)]
        start=days[0].isoformat()
        sales=dict(con.execute('''SELECT substr(created,1,10),SUM(total) FROM invoices
                                 WHERE created>=? GROUP BY substr(created,1,10)''',(start,)))
        receipts=dict(con.execute('''SELECT substr(created,1,10),SUM(amount) FROM (
                SELECT created,amount FROM payments WHERE created>=?
                UNION ALL SELECT created,amount FROM customer_payments WHERE created>=?)
                GROUP BY substr(created,1,10)''',(start,start)))
        self.series=[[(day.strftime('%d %b'),data.get(day.isoformat(),0)) for day in days]
                     for data in (sales,receipts)]
        self.chart.update_days(self.series[self.mode])
        count=daily['Bills']
        self.today_link.set(text=f"{count} bill"+('s' if count!=1 else ''))
        for (_,label,_,_,_),key in zip(self.daily,('Sales','Total collection','Purchases','Expenses')):
            label.configure(text=money(daily[key]))
