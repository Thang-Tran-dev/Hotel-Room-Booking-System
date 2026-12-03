"""Account entity + UserRepo (users table)."""
from config import Config
from flask import session
from models.base import Entity, Repository

class Account(Entity):
    FIELDS = {'account_id': 'id', 'full_name': 'name', 'email': 'email', 'password': 'pw', 'phone_number': 'phone'}
    def logout(self): session.clear()
    def reset_password(self, email, link_for=None): self.ctx.auth.forgot(email, link_for or (lambda token: '/reset/' + token)); return True      # sends an e-mail with a one-time link; the password changes only when the link is used
    def change_password(self, old_password, new_password, confirm=None):
        self.ctx.auth.change_password(self.ctx.users.get(self.account_id), {'old': old_password, 'new': new_password, 'new2': new_password if confirm is None else confirm}); return True
    def validate_password(self, password): return bool(Config.PW.match(password or ''))
    def send_notice(self, content): self.ctx.mail.send(self.email, 'Notice', content)

class UserRepo(Repository):
    table, key = 'users', 'id'
    @staticmethod
    def public(u): return {k: u[k] for k in ('id', 'name', 'email', 'phone', 'role', 'idcard', 'address', 'dob', 'sex', 'locked')}
    def by_email(self, e): return self.db.q('select * from users where lower(email)=?', ((e or '').strip().lower(),), True)
    def has_active_booking(self, uid): return self.db.q("select 1 from bookings where uid=? and status in('pending','confirmed','checkedin')", (uid,), True) is not None
    def taken(self, col, value, ignore_id=None):
        """True if another account already uses this phone / idcard (col is 'phone' or 'idcard')."""
        return self.db.q(f'select 1 from users where {col}=? and id!=?', (value, ignore_id or 0), True) is not None
    def customers(self): return self.db.q("select * from users where role='customer'")
    def toggle_lock(self, i): self.db.q("update users set locked=1-locked,fails=0,lock_until=null where id=? and role='customer'", (i,))
