#!/usr/bin/env python3
"""
Combined single-file Cafe Manager (backend + Tkinter GUI)

Run:
    python3 cafe_app_combined.py

This file contains the SQLite-backed functions and the Tkinter GUI in one script.
"""
from __future__ import annotations
import sqlite3
from datetime import datetime
import csv
import os
import sys
import argparse
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog, filedialog

# ---------- Configuration ----------
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DEFAULT_DB = os.path.join(BASE_DIR, "cafe_stdlib.db")

# ---------- DB / Core operations ----------
def get_connection(db_path: str | None = None) -> sqlite3.Connection:
    path = db_path or DEFAULT_DB
    conn = sqlite3.connect(path, detect_types=sqlite3.PARSE_DECLTYPES)
    conn.row_factory = sqlite3.Row
    return conn

def init_db(db_path: str | None = None) -> sqlite3.Connection:
    """Create tables if they don't exist and return a connection."""
    conn = get_connection(db_path)
    cur = conn.cursor()
    cur.executescript(r"""
    CREATE TABLE IF NOT EXISTS items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        price REAL NOT NULL DEFAULT 0.0,
        description TEXT,
        stock INTEGER NOT NULL DEFAULT 0
    );

    CREATE TABLE IF NOT EXISTS orders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        created_at TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS order_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        order_id INTEGER NOT NULL,
        item_id INTEGER NOT NULL,
        quantity INTEGER NOT NULL,
        price_at_order REAL NOT NULL,
        FOREIGN KEY(order_id) REFERENCES orders(id),
        FOREIGN KEY(item_id) REFERENCES items(id)
    );

    CREATE TABLE IF NOT EXISTS reservations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        party_size INTEGER NOT NULL,
        time TEXT,
        created_at TEXT NOT NULL
    );
    """)
    conn.commit()
    return conn

def add_item(name: str, price: float, description: str = "", stock: int = 0, db_path: str | None = None) -> int:
    conn = get_connection(db_path)
    cur = conn.cursor()
    cur.execute('INSERT INTO items (name, price, description, stock) VALUES (?,?,?,?)',
                (name, float(price), description, int(stock)))
    conn.commit()
    return cur.lastrowid

def list_items(db_path: str | None = None) -> list[dict]:
    conn = get_connection(db_path)
    cur = conn.cursor()
    cur.execute('SELECT id, name, price, description, stock FROM items ORDER BY id')
    return [dict(r) for r in cur.fetchall()]

def create_order(items: list[tuple[int, int]], db_path: str | None = None) -> int:
    """
    Create an order.
    items: iterable of (item_id, quantity)
    Returns order_id.
    Raises ValueError if any item not found or insufficient stock.
    """
    conn = get_connection(db_path)
    cur = conn.cursor()
    try:
        cur.execute('BEGIN')
        # check stock and get price
        price_map: dict[int, float] = {}
        for item_id, qty in items:
            cur.execute('SELECT id, stock, price, name FROM items WHERE id = ?', (item_id,))
            row = cur.fetchone()
            if not row:
                raise ValueError(f'Item id {item_id} not found')
            if row['stock'] < qty:
                raise ValueError(f'Not enough stock for {row["name"]} (id={item_id})')
            price_map[item_id] = row['price']

        # create order
        created_at = datetime.utcnow().isoformat()
        cur.execute('INSERT INTO orders (created_at) VALUES (?)', (created_at,))
        order_id = cur.lastrowid

        # add order items and decrement stock
        for item_id, qty in items:
            cur.execute('INSERT INTO order_items (order_id, item_id, quantity, price_at_order) VALUES (?,?,?,?)',
                        (order_id, item_id, int(qty), float(price_map[item_id])))
            cur.execute('UPDATE items SET stock = stock - ? WHERE id = ?', (int(qty), item_id))

        conn.commit()
        return order_id
    except Exception:
        conn.rollback()
        raise

def list_orders(db_path: str | None = None) -> list[dict]:
    conn = get_connection(db_path)
    cur = conn.cursor()
    cur.execute('SELECT id, created_at FROM orders ORDER BY id DESC')
    orders = []
    for row in cur.fetchall():
        o = dict(row)
        cur.execute('SELECT oi.quantity, oi.price_at_order, i.name FROM order_items oi JOIN items i ON oi.item_id = i.id WHERE oi.order_id = ?', (o['id'],))
        o['items'] = [dict(r) for r in cur.fetchall()]
        o['total'] = sum(r['quantity'] * r['price_at_order'] for r in o['items'])
        orders.append(o)
    return orders

def add_reservation(name: str, party_size: int, time: str | None = None, db_path: str | None = None) -> int:
    conn = get_connection(db_path)
    cur = conn.cursor()
    created_at = datetime.utcnow().isoformat()
    cur.execute('INSERT INTO reservations (name, party_size, time, created_at) VALUES (?,?,?,?)',
                (name, int(party_size), time, created_at))
    conn.commit()
    return cur.lastrowid

def list_reservations(db_path: str | None = None) -> list[dict]:
    conn = get_connection(db_path)
    cur = conn.cursor()
    cur.execute('SELECT id, name, party_size, time, created_at FROM reservations ORDER BY id DESC')
    return [dict(r) for r in cur.fetchall()]

def export_sales_csv(csv_path: str, db_path: str | None = None) -> str:
    orders = list_orders(db_path)
    with open(csv_path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['order_id', 'created_at', 'item_name', 'quantity', 'price_at_order', 'order_total'])
        for o in orders:
            for it in o['items']:
                writer.writerow([o['id'], o['created_at'], it['name'], it['quantity'], it['price_at_order'], o['total']])
    return csv_path


def update_item(item_id: int, name: str | None = None, price: float | None = None, description: str | None = None, stock: int | None = None, db_path: str | None = None) -> int:
    """Update fields of an item. Only non-None fields are updated. Returns number of rows updated."""
    conn = get_connection(db_path)
    cur = conn.cursor()
    fields = []
    vals = []
    if name is not None:
        fields.append('name = ?')
        vals.append(name)
    if price is not None:
        fields.append('price = ?')
        vals.append(float(price))
    if description is not None:
        fields.append('description = ?')
        vals.append(description)
    if stock is not None:
        fields.append('stock = ?')
        vals.append(int(stock))
    if not fields:
        return 0
    vals.append(int(item_id))
    cur.execute(f"UPDATE items SET {', '.join(fields)} WHERE id = ?", tuple(vals))
    conn.commit()
    return cur.rowcount


def delete_item(item_id: int, db_path: str | None = None) -> int:
    conn = get_connection(db_path)
    cur = conn.cursor()
    cur.execute('DELETE FROM items WHERE id = ?', (int(item_id),))
    conn.commit()
    return cur.rowcount

# ----------------- GUI (Tkinter) ---------------------------------
class CafeApp(tk.Tk):
    def __init__(self, db_path=None):
        super().__init__()
        self.title('Cafe Manager')
        self.geometry('900x600')
        self.db_path = db_path

        menubar = tk.Menu(self)
        filemenu = tk.Menu(menubar, tearoff=0)
        filemenu.add_command(label='Init & Seed DB', command=self.init_seed)
        filemenu.add_command(label='Export Sales CSV', command=self.export_csv)
        filemenu.add_separator()
        filemenu.add_command(label='Exit', command=self.quit)
        menubar.add_cascade(label='File', menu=filemenu)
        self.config(menu=menubar)

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill='both', expand=True)

        self.menu_frame = ttk.Frame(self.notebook)
        self.orders_frame = ttk.Frame(self.notebook)
        self.res_frame = ttk.Frame(self.notebook)

        self.notebook.add(self.menu_frame, text='Menu')
        self.notebook.add(self.orders_frame, text='Orders')
        self.notebook.add(self.res_frame, text='Reservations')

        self._build_menu_tab()
        self._build_orders_tab()
        self._build_reservations_tab()

        self.status = tk.StringVar(value='Ready')
        status_bar = ttk.Label(self, textvariable=self.status, relief='sunken', anchor='w')
        status_bar.pack(fill='x', side='bottom')

        # initial load
        self.refresh_items()
        self.refresh_orders()
        self.refresh_reservations()

    # ---------------- Menu Tab ----------------
    def _build_menu_tab(self):
        top = ttk.Frame(self.menu_frame)
        top.pack(fill='x', padx=8, pady=8)

        add_btn = ttk.Button(top, text='Add Item', command=self.add_item_dialog)
        add_btn.pack(side='left')
        edit_btn = ttk.Button(top, text='Edit Item', command=self.edit_item_dialog)
        edit_btn.pack(side='left', padx=4)
        delete_btn = ttk.Button(top, text='Delete Item', command=self.delete_item_action)
        delete_btn.pack(side='left', padx=4)
        refresh_btn = ttk.Button(top, text='Refresh', command=self.refresh_items)
        refresh_btn.pack(side='left', padx=4)

        self.items_tree = ttk.Treeview(self.menu_frame, columns=('name','price','stock','desc'), show='headings')
        self.items_tree.heading('name', text='Name')
        self.items_tree.heading('price', text='Price')
        self.items_tree.heading('stock', text='Stock')
        self.items_tree.heading('desc', text='Description')
        self.items_tree.pack(fill='both', expand=True, padx=8, pady=8)

    def refresh_items(self):
        try:
            items = list_items(self.db_path)
        except Exception as e:
            messagebox.showerror('Error', f'Failed to load items: {e}')
            return
        for r in self.items_tree.get_children():
            self.items_tree.delete(r)
        for it in items:
            self.items_tree.insert('', 'end', iid=it['id'], values=(it['name'], f"${it['price']:.2f}", it['stock'], it['description']))
        self.status.set(f'Loaded {len(items)} items')

    def add_item_dialog(self):
        name = simpledialog.askstring('Item name', 'Name:')
        if not name:
            return
        price = simpledialog.askfloat('Price', 'Price:', minvalue=0.0)
        if price is None:
            price = 0.0
        desc = simpledialog.askstring('Description', 'Description:') or ''
        stock = simpledialog.askinteger('Stock', 'Stock (integer):', minvalue=0) or 0
        try:
            add_item(name, price, desc, stock, self.db_path)
            messagebox.showinfo('Success', 'Item added')
            # refresh both Menu and Orders available list so new items appear immediately
            self.refresh_items()
            self.refresh_orders()
        except Exception as e:
            messagebox.showerror('Error', f'Failed to add item: {e}')

    def edit_item_dialog(self):
        sel = self.items_tree.selection()
        if not sel:
            messagebox.showwarning('Select item', 'Please select an item to edit')
            return
        iid = sel[0]
        vals = self.items_tree.item(iid, 'values')
        name = vals[0]
        price_text = vals[1].lstrip('$') if vals[1].startswith('$') else vals[1]
        stock = vals[2]
        desc = vals[3]
        new_name = simpledialog.askstring('Name', 'Name:', initialvalue=name)
        if new_name is None:
            return
        new_price = simpledialog.askfloat('Price', 'Price:', initialvalue=float(price_text))
        if new_price is None:
            new_price = float(price_text)
        new_desc = simpledialog.askstring('Description', 'Description:', initialvalue=desc) or ''
        new_stock = simpledialog.askinteger('Stock', 'Stock (integer):', initialvalue=int(stock))
        if new_stock is None:
            new_stock = int(stock)
        try:
            update_item(iid, name=new_name, price=new_price, description=new_desc, stock=new_stock, db_path=self.db_path)
            messagebox.showinfo('Updated', 'Item updated')
            # refresh menu view and available items in orders
            self.refresh_items()
            self.refresh_orders()
        except Exception as e:
            messagebox.showerror('Error', f'Failed to update item: {e}')

    def delete_item_action(self):
        sel = self.items_tree.selection()
        if not sel:
            messagebox.showwarning('Select item', 'Please select an item to delete')
            return
        iid = sel[0]
        if not messagebox.askyesno('Confirm', f'Are you sure you want to delete item id {iid}?'):
            return
        try:
            delete_item(iid, db_path=self.db_path)
            messagebox.showinfo('Deleted', 'Item deleted')
            # refresh menu and orders lists after deletion
            self.refresh_items()
            self.refresh_orders()
        except Exception as e:
            messagebox.showerror('Error', f'Failed to delete item: {e}')

    # ---------------- Orders Tab ----------------
    def _build_orders_tab(self):
        left = ttk.Frame(self.orders_frame)
        left.pack(side='left', fill='both', expand=True, padx=8, pady=8)

        ttk.Label(left, text='Available Items (double-click to add)').pack(anchor='w')
        self.available_list = tk.Listbox(left)
        self.available_list.pack(fill='both', expand=True)
        self.available_list.bind('<Double-1>', self.on_item_double)

        qty_frame = ttk.Frame(left)
        qty_frame.pack(fill='x', pady=4)
        ttk.Label(qty_frame, text='Quantity:').pack(side='left')
        self.qty_var = tk.IntVar(value=1)
        ttk.Entry(qty_frame, textvariable=self.qty_var, width=6).pack(side='left')

        middle = ttk.Frame(self.orders_frame, width=220)
        middle.pack(side='left', fill='y', padx=4, pady=8)
        ttk.Label(middle, text='Order Selection').pack(anchor='w')
        self.selection_listbox = tk.Listbox(middle, height=10)
        self.selection_listbox.pack(fill='both', expand=True)
        sel_btn_frame = ttk.Frame(middle)
        sel_btn_frame.pack(fill='x')
        ttk.Button(sel_btn_frame, text='Remove Selected', command=self.remove_selection_item).pack(side='left')
        ttk.Button(sel_btn_frame, text='Clear', command=self.clear_selection).pack(side='left', padx=4)
        ttk.Button(middle, text='Create Order', command=self.create_order_from_selection).pack(fill='x', pady=6)

        right = ttk.Frame(self.orders_frame)
        right.pack(side='right', fill='both', expand=True, padx=8, pady=8)
        ttk.Label(right, text='Recent Orders').pack(anchor='w')
        self.orders_tree = ttk.Treeview(right, columns=('total','created'), show='headings')
        self.orders_tree.heading('total', text='Total')
        self.orders_tree.heading('created', text='Created At')
        self.orders_tree.pack(fill='both', expand=True)

    def refresh_orders(self):
        try:
            items = list_items(self.db_path)
        except Exception as e:
            messagebox.showerror('Error', f'Failed to load items: {e}')
            return
        self.available_list.delete(0, 'end')
        for it in items:
            self.available_list.insert('end', f"{it['id']}: {it['name']} (${it['price']:.2f}) [stock {it['stock']}]")

        for r in self.orders_tree.get_children():
            self.orders_tree.delete(r)
        try:
            orders = list_orders(self.db_path)
        except Exception as e:
            messagebox.showerror('Error', f'Failed to load orders: {e}')
            return
        for o in orders:
            self.orders_tree.insert('', 'end', iid=o['id'], values=(f"${o['total']:.2f}", o['created_at']))
        self.status.set(f'Loaded {len(orders)} orders and {len(items)} items')

    def on_item_double(self, event):
        sel = self.available_list.curselection()
        if not sel:
            return
        idx = sel[0]
        text = self.available_list.get(idx)
        try:
            item_id = int(text.split(':',1)[0])
        except Exception:
            return
        if not hasattr(self, '_order_selection'):
            self._order_selection = []
        qty = max(1, int(self.qty_var.get() or 1))
        self._order_selection.append((item_id, qty))
        try:
            items = list_items(self.db_path)
            lookup = {it['id']: it for it in items}
            entry = lookup.get(item_id)
            if entry:
                self.selection_listbox.insert('end', f"{entry['name']} x{qty} (${entry['price']:.2f})")
            else:
                self.selection_listbox.insert('end', f"{item_id} x{qty}")
        except Exception:
            self.selection_listbox.insert('end', f"{item_id} x{qty}")
        self.status.set(f'Added item {item_id} x{qty} to selection')

    def create_order_from_selection(self):
        sel = getattr(self, '_order_selection', [])
        if not sel:
            messagebox.showwarning('No items', 'No items selected for order (double-click items to add)')
            return
        try:
            oid = create_order(sel, self.db_path)
            self.show_receipt(oid)
            self._order_selection = []
            self.clear_selection()
            self.refresh_orders()
        except Exception as e:
            messagebox.showerror('Failed', f'Failed to create order: {e}')

    def remove_selection_item(self):
        sel = self.selection_listbox.curselection()
        if not sel:
            return
        idx = sel[0]
        self.selection_listbox.delete(idx)
        if hasattr(self, '_order_selection') and idx < len(self._order_selection):
            self._order_selection.pop(idx)
        self.status.set('Removed selection item')

    def clear_selection(self):
        self.selection_listbox.delete(0, 'end')
        self._order_selection = []
        self.status.set('Cleared selection')

    def show_receipt(self, order_id):
        orders = list_orders(self.db_path)
        order = next((o for o in orders if o['id'] == order_id), None)
        if not order:
            messagebox.showinfo('Order created', f'Order id {order_id} created')
            return
        top = tk.Toplevel(self)
        top.title(f'Receipt - Order {order_id}')
        txt = tk.Text(top, wrap='word', width=60, height=20)
        txt.pack(fill='both', expand=True)
        lines = []
        lines.append(f"Order #{order['id']}")
        lines.append(f"Created: {order['created_at']}")
        lines.append('')
        lines.append('Items:')
        for it in order['items']:
            lines.append(f"  {it['quantity']} x {it['name']} @ ${it['price_at_order']:.2f}")
        lines.append('')
        lines.append(f"Total: ${order['total']:.2f}")
        txt.insert('1.0', '\n'.join(lines))
        txt.config(state='disabled')

    # ---------------- Reservations Tab ----------------
    def _build_reservations_tab(self):
        top = ttk.Frame(self.res_frame)
        top.pack(fill='x', padx=8, pady=8)
        add_btn = ttk.Button(top, text='Add Reservation', command=self.add_reservation_dialog)
        add_btn.pack(side='left')
        refresh_btn = ttk.Button(top, text='Refresh', command=self.refresh_reservations)
        refresh_btn.pack(side='left', padx=4)

        self.res_list = ttk.Treeview(self.res_frame, columns=('party','time','created'), show='headings')
        self.res_list.heading('party', text='Party')
        self.res_list.heading('time', text='Time')
        self.res_list.heading('created', text='Created')
        self.res_list.pack(fill='both', expand=True, padx=8, pady=8)

    def refresh_reservations(self):
        for r in self.res_list.get_children():
            self.res_list.delete(r)
        try:
            res = list_reservations(self.db_path)
        except Exception as e:
            messagebox.showerror('Error', f'Failed to load reservations: {e}')
            return
        for r in res:
            self.res_list.insert('', 'end', iid=r['id'], values=(r['party_size'], r['time'] or '', r['created_at']))
        self.status.set(f'Loaded {len(res)} reservations')

    def add_reservation_dialog(self):
        name = simpledialog.askstring('Name', 'Customer name:')
        if not name:
            return
        party = simpledialog.askinteger('Party size', 'Party size (integer):', minvalue=1) or 1
        time = simpledialog.askstring('Time', 'Time (free text):')
        try:
            add_reservation(name, party, time, self.db_path)
            messagebox.showinfo('Added', 'Reservation added')
            self.refresh_reservations()
        except Exception as e:
            messagebox.showerror('Error', f'Failed to add reservation: {e}')

    # ---------------- Menu actions ----------------
    def init_seed(self):
        try:
            init_db(self.db_path)
            seed_sample(self.db_path)
            messagebox.showinfo('Done', 'DB initialized and sample items added (if DB was empty)')
            self.refresh_items()
            self.refresh_orders()
            self.refresh_reservations()
        except Exception as e:
            messagebox.showerror('Error', f'Init failed: {e}')

    def export_csv(self):
        path = filedialog.asksaveasfilename(defaultextension='.csv', filetypes=[('CSV files','*.csv'),('All files','*.*')])
        if not path:
            return
        try:
            export_sales_csv(path, self.db_path)
            messagebox.showinfo('Exported', f'Sales exported to {path}')
        except Exception as e:
            messagebox.showerror('Error', f'Export failed: {e}')

# ---------- Seeder (used by GUI) ----------
def seed_sample(db_path: str | None = None):
    init_db(db_path)
    existing = list_items(db_path)
    if existing:
        return
    sample = [
        ('Espresso', 2.5, 'Strong shot', 20),
        ('Cappuccino', 3.5, 'Milk and foam', 15),
        ('Blueberry Muffin', 2.0, 'Freshly baked', 10),
    ]
    for name, price, desc, stock in sample:
        add_item(name, price, desc, stock, db_path)


def main():
    # Provide basic CLI flags: --init, --export, --cli (simple)
    parser = argparse.ArgumentParser(prog='cafe_app_combined.py', description='Cafe Manager (combined backend+GUI)')
    parser.add_argument('--db', '-d', help='Path to sqlite DB file', default=None)
    parser.add_argument('--init', action='store_true', help='Initialize DB and seed sample items')
    parser.add_argument('--export', metavar='CSV', help='Export sales to CSV and exit')
    parser.add_argument('--cli', action='store_true', help='Run a simple command-line interface')
    args = parser.parse_args()
    db_path = args.db

    if args.init:
        seed_sample(db_path)
        print('DB initialized and sample items seeded (if DB was empty).')
        return

    if args.export:
        init_db(db_path)
        export_sales_csv(args.export, db_path)
        print('Exported to', args.export)
        return

    if args.cli:
        # simple CLI flows (minimal, using functions in this script)
        def clear_screen():
            os.system('cls' if os.name == 'nt' else 'clear')

        def pause():
            input('\nPress Enter to continue...')

        def show_main_menu():
            print('''\nCafe Manager - Command Line\n1) Manage Menu (list/add)\n2) Create Order\n3) List Orders\n4) Reservations (list/add)\n5) Export Sales CSV\n0) Exit\n''')

        def manage_menu_flow(db_path: str | None = None):
            while True:
                clear_screen()
                items = list_items(db_path)
                print('Menu Items')
                for it in items:
                    print(f"{it['id']}: {it['name']} - ${it['price']:.2f} (stock: {it['stock']})")
                print('\nA) Add item')
                print('B) Back')
                choice = input('Choice: ').strip().lower()
                if choice == 'a':
                    name = input('Name: ').strip()
                    price = input('Price: ').strip() or '0'
                    desc = input('Description: ').strip()
                    stock = input('Stock (int): ').strip() or '0'
                    try:
                        add_item(name, float(price), desc, int(stock), db_path)
                        print('Item added.')
                    except Exception as e:
                        print('Failed to add item:', e)
                    pause()
                else:
                    break

        def create_order_flow(db_path: str | None = None):
            items = list_items(db_path)
            if not items:
                print('No items available. Add menu items first.')
                pause()
                return
            print('Available items:')
            for it in items:
                print(f"{it['id']}: {it['name']} - ${it['price']:.2f} (stock: {it['stock']})")
            selections: list[tuple[int,int]] = []
            while True:
                s = input('Enter item id to add (or blank to finish): ').strip()
                if not s:
                    break
                try:
                    iid = int(s)
                except ValueError:
                    print('Invalid id')
                    continue
                qty = input('Quantity: ').strip() or '1'
                try:
                    qty = int(qty)
                except ValueError:
                    print('Invalid quantity')
                    continue
                selections.append((iid, qty))
            if not selections:
                print('No items selected')
                pause()
                return
            try:
                oid = create_order(selections, db_path)
                print(f'Order created with id {oid}')
            except Exception as e:
                print('Failed to create order:', e)
            pause()

        def list_orders_flow(db_path: str | None = None):
            orders = list_orders(db_path)
            if not orders:
                print('No orders yet.')
            for o in orders:
                print(f"Order {o['id']} at {o['created_at']} - Total: ${o['total']:.2f}")
                for it in o['items']:
                    print(f"  {it['quantity']} x {it['name']} @ ${it['price_at_order']:.2f}")
            pause()

        def reservations_flow(db_path: str | None = None):
            while True:
                clear_screen()
                res = list_reservations(db_path)
                print('Reservations:')
                for r in res:
                    print(f"{r['id']}: {r['name']} - {r['party_size']} people at {r['time']} (created {r['created_at']})")
                print('\nA) Add reservation')
                print('B) Back')
                c = input('Choice: ').strip().lower()
                if c == 'a':
                    name = input('Name: ').strip()
                    party = input('Party size: ').strip() or '1'
                    time = input('Time (free text): ').strip()
                    try:
                        add_reservation(name, int(party), time, db_path)
                        print('Reservation added.')
                    except Exception as e:
                        print('Failed to add reservation:', e)
                    pause()
                else:
                    break

        # initialize DB file if needed
        init_db(db_path)
        while True:
            clear_screen()
            show_main_menu()
            choice = input('Select: ').strip()
            if choice == '1':
                manage_menu_flow(db_path)
            elif choice == '2':
                create_order_flow(db_path)
            elif choice == '3':
                list_orders_flow(db_path)
            elif choice == '4':
                reservations_flow(db_path)
            elif choice == '5':
                path = input('CSV path to export to (e.g. sales.csv): ').strip() or 'sales.csv'
                try:
                    export_sales_csv(path, db_path)
                    print('Exported to', path)
                except Exception as e:
                    print('Export failed:', e)
                pause()
            elif choice == '0':
                print('Goodbye')
                break
            else:
                print('Unknown option')
                pause()

    # default: start GUI
    # ensure DB exists
    if not os.path.exists(os.path.join(os.path.dirname(__file__), 'cafe_stdlib.db')):
        init_db()
    app = CafeApp()
    app.mainloop()


if __name__ == '__main__':
    main()
