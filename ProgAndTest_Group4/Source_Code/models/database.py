"""Database connection, table creation / migration, sample data, and the (simulated) e-mail sender."""
import os, sys, sqlite3, datetime as dt
from flask import g
from werkzeug.security import generate_password_hash as H
from config import BASE, Config

# ───────────── Infrastructure ─────────────
class Database:
    SCHEMA = '''
create table if not exists users(id integer primary key,name,email unique,phone,pw,role default 'customer',locked int default 0,fails int default 0,idcard,address,dob,sex,lock_until text,reset_hash text,reset_exp text);
create table if not exists rooms(id integer primary key,code unique,type,price real,area real,cap int,descr,img,svc default '',beds default 'King Bed',view default 'Ocean View');
create table if not exists services(id integer primary key,code unique,name,price real,descr);
create table if not exists vouchers(id integer primary key,code unique,pct real,start,end,cond,active int default 1);
create table if not exists bookings(id integer primary key,code unique,uid,rid,cin,cout,adults,kids,svc default '',voucher default '',total real,deposit real,status default 'pending',paid int default 0,method,extra real default 0,vat real default 0,discount real default 0,notes default '',hold text,created text);
create table if not exists reviews(id integer primary key,uid,rid,bid unique,stars int,text,img,at text);
create table if not exists roomtypes(id integer primary key,type_id unique,type_name,description);
create table if not exists booking_details(id integer primary key,detail_id unique,bcode,rid,nights int,room_price real,sub_total real);
create table if not exists payments(id integer primary key,payment_id unique,bcode,amount real,method,paid_at text,status,refund_amount real default 0);
create table if not exists invoices(id integer primary key,invoice_id unique,bcode,issued text,total_amount real);'''
    def conn(self):
        if 'd' not in g: g.d = sqlite3.connect(Config.DB); g.d.row_factory = sqlite3.Row
        return g.d
    def close(self, _=None):
        d = g.pop('d', None)
        if d: d.close()
    def q(self, sql, args=(), one=False, commit=True):
        c = self.conn().execute(sql, args)
        if commit: self.conn().commit()
        r = c.fetchall(); return (r[0] if r else None) if one else r
    def begin(self): self.conn().execute('begin immediate')
    def commit(self): self.conn().commit()
    def rollback(self): self.conn().rollback()
    def setup(self):
        d = sqlite3.connect(Config.DB); d.executescript(self.SCHEMA)
        if not d.execute('select 1 from users').fetchone(): self.seed(d)
        self.migrate(d); d.commit(); d.close()
    def seed(self, d):
        """First start only. The admin password comes from ADMIN_PASSWORD, or is generated and shown once. Demo accounts + sample rooms only when DEMO=1."""
        pw, generated = Config.admin_password()
        d.execute("insert into users(name,email,phone,pw,role) values('Admin','admin@hotel.com','0900000000',?,'admin')", (H(pw),))
        if generated: print(f"\n{'=' * 64}\n  FIRST START – administrator account created\n  e-mail   : admin@hotel.com\n  password : {pw}\n  (shown only this once – sign in and keep it safe)\n{'=' * 64}\n", file=sys.stderr)
        if not Config.demo(): return
        d.execute("insert into users(name,email,phone,pw,idcard) values('Andrew','andrew@gmail.com','0911111111',?,'079099001234')", (H('Andrew@123'),))
        for r in [('302-DLX','DLX',100,38,2,'Sea view, private bathroom, vanity table','r1.jpg','S120,S715'),('105-STD','STD',82,20,2,'2 Guests · 1 King Bed · Private Bathroom','r2.jpg','S090'),('401-SUI','SUI',120,50,4,'4 Guests · 2 kingbed · free breakfast','r3.jpg','S120,S090,S715'),('204-SUP','SUP',20,15,2,'2 Guests · 1 kingbed','r4.jpg','')]:
            d.execute('insert into rooms(code,type,price,area,cap,descr,img,svc) values(?,?,?,?,?,?,?,?)', r)
        for s in [('S120','Breakfast',10,'Buffet breakfast'),('S090','Laundry Service',10,'Same-day laundry'),('S715','Airport Shuttle',25,'Airport pick-up'),('S005','Spa',40,'Relaxing spa')]:
            d.execute('insert into services(code,name,price,descr) values(?,?,?,?)', s)
        d.execute("insert into vouchers(code,pct,start,end,cond) values('WELCOME10',30,'2026-01-01','2027-12-31','First booking'),('SAVE20OFF',35,'2026-12-09','2027-01-01','')")
    def migrate(self, d):
        """Idempotent upgrade for databases created before RoomType / BookingDetail / Payment / Invoice existed."""
        for c in ('lock_until', 'reset_hash', 'reset_exp'):                        # columns added for the temporary lock and the password-reset link
            if c not in {r[1] for r in d.execute('pragma table_info(users)')}: d.execute(f'alter table users add column {c} text')
        from rules import normalize_phone                                          # one spelling for every phone / e-mail (skipped when it would clash with another account)
        for uid, em, ph in d.execute('select id,email,phone from users').fetchall():
            em2, ph2 = (em or '').strip().lower(), normalize_phone(ph)
            if em2 != em and not d.execute('select 1 from users where email=? and id!=?', (em2, uid)).fetchone(): d.execute('update users set email=? where id=?', (em2, uid))
            if ph2 != ph and ph and not d.execute('select 1 from users where phone=? and id!=?', (ph2, uid)).fetchone(): d.execute('update users set phone=? where id=?', (ph2, uid))
        cols = {r[1] for r in d.execute('pragma table_info(bookings)')}
        for c in ('vat', 'discount'):
            if c not in cols: d.execute(f'alter table bookings add column {c} real default 0')
        if not d.execute('select 1 from roomtypes').fetchone():
            d.executemany('insert into roomtypes(type_id,type_name,description) values(?,?,?)', [('STD', 'Standard', 'Standard room'), ('DLX', 'Deluxe', 'Deluxe room'), ('SUI', 'Suite', 'Suite'), ('SUP', 'Superior', 'Superior room')])
        d.execute("insert or ignore into roomtypes(type_id,type_name,description) select distinct type,type,'' from rooms")
        d.execute("insert into booking_details(detail_id,bcode,rid,nights,room_price,sub_total) select 'D-'||b.code,b.code,b.rid,max(1,cast(julianday(b.cout)-julianday(b.cin) as int)),r.price,r.price*max(1,cast(julianday(b.cout)-julianday(b.cin) as int)) from bookings b join rooms r on r.id=b.rid where not exists(select 1 from booking_details x where x.bcode=b.code)")
        d.execute("insert into payments(payment_id,bcode,amount,method,paid_at,status,refund_amount) select 'P-'||b.code,b.code,b.deposit,coalesce(b.method,'hotel'),b.created,'paid',0 from bookings b where b.paid=1 and not exists(select 1 from payments p where p.bcode=b.code)")
