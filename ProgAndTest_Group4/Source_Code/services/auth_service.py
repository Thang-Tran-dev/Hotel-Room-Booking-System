"""Use cases: register, sign in, reset / change password, profile."""
import random, string
from flask import session
from werkzeug.security import generate_password_hash as H, check_password_hash as C
from config import Config, ApiError
from rules import Problems, check_name, check_email, check_phone, check_idcard, check_password, check_birth_date

class AuthService:
    def __init__(self, users, mailer): self.users, self.mail = users, mailer
    def current(self): return self.users.get(session['u']) if 'u' in session else None
    def require(self, admin=False):
        u = self.current()
        if not u: raise ApiError('Please sign in', 401)
        if admin and u['role'] != 'admin': raise ApiError('Permission denied: this page is for the hotel administrator only. Please sign in with an administrator account.', 403)
        return u
    def register(self, j):
        n, e, ph, pw = [(j.get(k) or '').strip() for k in ('name', 'email', 'phone', 'pw')]
        pr = Problems(); check_name(pr, n); check_email(pr, e); check_phone(pr, ph, self.users); check_password(pr, pw, 'pw', 'pw2')
        if Config.EMAIL.match(e) and self.users.by_email(e): pr.add('This email is already registered. Please type a different email, or go to "Sign in" (click "Forgot Password?" there if you forgot the password).', 'email')
        if pw and pw != j.get('pw2'): pr.add('Passwords do not match. Please type exactly the same password in "Password" and "Confirm password".', 'pw', 'pw2')
        pr.raise_if_any()
        self.users.add(dict(name=n, email=e, phone=ph, pw=H(pw)))
    def login(self, j):
        u = self.users.by_email((j.get('email') or '').strip())
        if not u: raise ApiError('Wrong email or password. Please check the email you typed and try again, or click "Sign up" if you do not have an account yet.')
        if u['locked']: raise ApiError('This account is locked. Please contact the hotel administrator to unlock it.', 403)
        if not C(u['pw'], j.get('pw') or ''):
            f = u['fails'] + 1; self.users.set(u['id'], {'fails': f})
            if f > 3:
                self.mail.send(u['email'], 'Login warning', 'Your account had more than 3 failed login attempts.')
                self.mail.send('admin@hotel.com', 'Warning', u['email'] + ' had more than 3 failed login attempts')
            raise ApiError(f'Wrong email or password (attempt {f}). Please check them and try again, or click "Forgot Password?" to receive a new password by email.')
        self.users.set(u['id'], {'fails': 0}); session['u'] = u['id']; session.permanent = bool(j.get('remember')); return u
    def forgot(self, e):
        u = self.users.by_email((e or '').strip())
        if not u: raise ApiError('This email is not registered. Please check the spelling, or click "Sign up" to create an account.', fields=('email',))
        p = 'Aa1!' + ''.join(random.choices(string.ascii_letters + string.digits, k=8))
        self.users.set(u['id'], {'pw': H(p)}); self.mail.send(u['email'], 'Your new password', p)
    def change_password(self, u, j):
        n = j.get('new') or ''; pr = Problems()
        if not C(u['pw'], j.get('old') or ''): pr.add('Old password is incorrect. Please type your current password in the "Old password" box.', 'old')
        check_password(pr, n, 'new', 'new2', label='New password')
        if n and n == j.get('old'): pr.add('The new password must be different from the old one. Please choose another password.', 'new', 'new2')
        if n != j.get('new2'): pr.add('The confirmation does not match. Please type exactly the same new password in "confirm password".', 'new2')
        pr.raise_if_any()
        self.users.set(u['id'], {'pw': H(n)}); self.mail.send(u['email'], 'Password changed', 'Your password was just changed')
    def update_profile(self, u, j):
        pr = Problems(); idc = (j.get('idcard') or '').strip(); dob = (j.get('dob') or '').strip()
        check_name(pr, j.get('name')); check_phone(pr, j.get('phone'), self.users, u['id'])
        if idc: check_idcard(pr, idc, self.users, u['id'])                         # optional here, but when typed it must be valid and not used by someone else
        check_birth_date(pr, dob, required=False); pr.raise_if_any()
        self.users.set(u['id'], dict(name=j['name'].strip(), phone=j['phone'], idcard=idc, address=j.get('address'), dob=dob, sex=j.get('sex'))); return self.users.get(u['id'])
