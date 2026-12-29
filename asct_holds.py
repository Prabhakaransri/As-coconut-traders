"""Cashier's held bills. Keep selection and disposal separate from posted sales."""
from datetime import datetime
import tkinter as tk
from tkinter import ttk

from asct_ui import WHITE, INK, MUTED


def show_held_bills(root, ui, load, resume, discard):
    """A transient, keyboard accessible picker. Rows are addressed by id, not index."""
    px, locale = ui.px, ui.locale
    win = tk.Toplevel(root, bg=WHITE)
    win.title(locale.text('Held bills'))
    win.transient(root)
    pad = px(18)
    win.columnconfigure(0, weight=1)
    win.rowconfigure(2, weight=1)
    tk.Label(win, text='Held bills', font=ui.font(21, 'bold'), bg=WHITE, fg=INK).grid(
        row=0, sticky='w', padx=pad, pady=(pad, 0))
    tk.Label(win, text='These bills do not reserve stock. Check quantities and rates before saving.',
             font=ui.font(14), bg=WHITE, fg=MUTED).grid(row=1, sticky='w', padx=pad, pady=(4, pad))
    body = tk.Frame(win, bg=WHITE)
    body.grid(row=2, sticky='nsew', padx=pad)
    body.columnconfigure(0, weight=1)
    body.rowconfigure(0, weight=1)
    columns = ('#', 'Customer', 'Bill date', 'On hold', 'Total')
    tree = ttk.Treeview(body, columns=columns, height=7, show='headings', selectmode='browse')
    for key, width in zip(columns, (62, 235, 142, 158, 166)):
        align = 'e' if key == 'Total' else 'w'
        tree.heading(key, text=key, anchor=align)
        tree.column(key, width=px(width), minwidth=px(width), stretch=key == 'Customer', anchor=align)
    tree.tag_configure('alt', background='#F3F7FD')
    tree.grid(row=0, column=0, sticky='nsew')
    right = ttk.Scrollbar(body, orient='vertical', command=tree.yview)
    right.grid(row=0, column=1, sticky='ns')
    below = ttk.Scrollbar(body, orient='horizontal', command=tree.xview)
    tree.configure(yscrollcommand=right.set, xscrollcommand=below.set)
    tree.bind('<Configure>', lambda e: below.grid(row=1, sticky='ew')
              if e.width < px(763) else below.grid_remove())

    def populate():
        tree.delete(*tree.get_children())
        for i, (key, customer, day, stamp, total) in enumerate(load()):
            held = datetime.fromisoformat(stamp).strftime('%d/%m  %H:%M')
            person = customer if customer is not None else locale.text('Walk-in')
            tree.insert('', 'end', iid=str(key), values=(f'#{key}', person, day, held, f'₹{total:,.2f}'),
                        tags=('alt',) if i % 2 else ())
        items = tree.get_children()
        if items:
            tree.selection_set(items[0])
            tree.focus(items[0])
        return bool(items)

    def select(event=None):
        if event is not None and event.keysym != 'Return' and not tree.identify_row(event.y):
            return
        if tree.selection() and resume(int(tree.selection()[0])):
            win.destroy()

    def remove():
        if tree.selection() and discard(int(tree.selection()[0])) and not populate():
            win.destroy()

    footer = tk.Frame(win, bg=WHITE)
    footer.grid(row=3, sticky='ew', padx=pad, pady=pad)
    ttk.Button(footer, text='Delete', style='Danger.TButton', command=remove).pack(side='left')
    ttk.Button(footer, text='Resume bill', command=select).pack(side='right')
    ttk.Button(footer, text='Close', style='Soft.TButton', command=win.destroy).pack(side='right', padx=px(10))
    tree.bind('<Double-1>', select)
    tree.bind('<Return>', select)
    win.bind('<Escape>', lambda event: win.destroy())
    populate()
    locale.walk(win)
    win.update_idletasks()
    width = min(win.winfo_reqwidth(), root.winfo_screenwidth() - 30)
    height = min(win.winfo_reqheight(), root.winfo_screenheight() - 90)
    x = max(0, min(root.winfo_screenwidth()-width, root.winfo_rootx()+(root.winfo_width()-width)//2))
    y = max(30, min(root.winfo_screenheight()-height-42, root.winfo_rooty()+(root.winfo_height()-height)//2))
    win.geometry(f'{width}x{height}+{x}+{y}')
    win.grab_set()
    tree.focus_set()
    return win
