"""Use cases: register, sign in (+ temporary lock), forgot password by e-mailed link, change password, profile."""
import datetime as dt, hashlib, secrets
from flask import session
from werkzeug.security import generate_password_hash as H, check_password_hash as C
from config import Config, ApiError, now
from rules import Problems, check_name, check_email, check_phone, check_idcard, check_idcard_matches, check_password, check_birth_date, normalize_email, normalize_phone

def later(minutes=0, seconds=0): return (dt.datetime.now() + dt.timedelta(minutes=minutes, seconds=seconds)).isoformat()

class AuthService:
    def __init__(self, users, mailer): self.users, self.mail = users, mailer
    def current(self): return self.users.get(session['u']) if 'u' in session else None
    def require(self, admin=False):
        u = self.current()
        if not u: raise ApiError('Please sign in', 401)
        if admin and u['role'] != 'admin': raise ApiError('Permission denied: this page is for the hotel administrator only. Please sign in with an administrator account.', 403)
        return u
    def register(self, j):
        n, e, ph, pw = (j.get('name') or '').strip(), normalize_email(j.get('email')), normalize_phone(j.get('phone')), (j.get('pw') or '').strip()
        pr = Problems(); check_name(pr, n); check_email(pr, e); check_phone(pr, ph, self.users); check_password(pr, pw, 'pw', 'pw2')
        if Config.EMAIL.match(e) and self.users.by_email(e): pr.add('This email is already registered. Please type a different email, or go to "Sign in" (click "Forgot Password?" there if you forgot the password).', 'email')
        if pw and pw != j.get('pw2'): pr.add('Passwords do not match. Please type exactly the same password in "Password" and "Confirm password".', 'pw', 'pw2')
        pr.raise_if_any()
        self.users.add(dict(name=n, email=e, phone=ph, pw=H(pw)))
    def login(self, j):
        u = self.users.by_email(j.get('email'))
        if not u: raise ApiError('Wrong email or password. Please check the email you typed and try again, or click "Sign up" if you do not have an account yet.')
        if u['locked']: raise ApiError('This account is locked. Please contact the hotel administrator to unlock it.', 423)
        if u['lock_until'] and u['lock_until'] > now():
            raise ApiError(f"Too many wrong passwords: this account is temporarily locked until {u['lock_until'][11:16]}. Please try again after that time, or click \"Forgot Password?\" to choose a new password by email.", 423)
        if not C(u['pw'], j.get('pw') or ''):
            f = u['fails'] + 1
            if f >= Config.MAX_FAILS:                                              # too many mistakes in a row → lock for a while, warn the owner and the admin
                until = later(minutes=Config.LOCK_MIN); self.users.set(u['id'], {'fails': 0, 'lock_until': until})
                self.mail.send(u['email'], 'Login warning', f'Your account was locked for {Config.LOCK_MIN} minutes after {Config.MAX_FAILS} wrong passwords. If this was not you, please choose a new password with "Forgot Password?".')
                self.mail.send('admin@hotel.com', 'Warning', u['email'] + f' was locked after {Config.MAX_FAILS} failed login attempts')
                raise ApiError(f'Wrong password {Config.MAX_FAILS} times in a row: this account is locked for {Config.LOCK_MIN} minutes (until {until[11:16]}). Please try again later, or click "Forgot Password?" to choose a new password by email.', 423)
            self.users.set(u['id'], {'fails': f})
            raise ApiError(f'Wrong email or password (attempt {f} of {Config.MAX_FAILS}). After {Config.MAX_FAILS - f} more wrong attempt(s) this account will be locked for {Config.LOCK_MIN} minutes. Please check them and try again, or click "Forgot Password?" to choose a new password by email.')
        self.users.set(u['id'], {'fails': 0, 'lock_until': None})
        session.clear(); session['u'] = u['id']; session.permanent = bool(j.get('remember')); return u      # fresh session after sign-in (no session fixation)
    def forgot(self, e, link_for):
        """E-mail a one-time link (valid RESET_MIN minutes). The password is NOT changed until the owner opens the link and chooses a new one."""
        u = self.users.by_email(e)
        if not u: raise ApiError('This email is not registered. Please check the spelling, or click "Sign up" to create an account.', fields=('email',))
        if u['reset_exp'] and u['reset_exp'] > later(minutes=Config.RESET_MIN, seconds=-Config.RESET_WAIT_SEC):
            raise ApiError(f'A reset link was just sent to this email. Please check your inbox (and the spam folder), or wait {Config.RESET_WAIT_SEC // 60} minutes before asking for another one.')
        token = secrets.token_urlsafe(32)                                          # only a hash is stored: a leaked database cannot be used to reset passwords
        self.users.set(u['id'], {'reset_hash': hashlib.sha256(token.encode()).hexdigest(), 'reset_exp': later(minutes=Config.RESET_MIN)})
        self.mail.send(u['email'], 'Reset your password', f'Open this link to choose a new password (it works once and expires in {Config.RESET_MIN} minutes): {link_for(token)}\n'
                       'If you did not ask for this, ignore this e-mail: your password has not been changed.')
    def user_for_token(self, token):
        u = self.users.get(hashlib.sha256((token or '').encode()).hexdigest(), 'reset_hash')
        if not u or not u['reset_exp'] or u['reset_exp'] < now(): raise ApiError('This reset link is not valid any more (it was already used or has expired). Please click "Forgot password" to receive a new link.', 410)
        return u
    def reset_with_token(self, token, new, new2):
        u = self.user_for_token(token); pr = Problems(); new = new or ''
        check_password(pr, new, 'new', 'new2', label='New password')
        if new != (new2 or ''): pr.add('The confirmation does not match. Please type exactly the same new password in "Confirm password".', 'new2')
        pr.raise_if_any()
        self.users.set(u['id'], {'pw': H(new), 'reset_hash': None, 'reset_exp': None, 'fails': 0, 'lock_until': None}); self.mail.send(u['email'], 'Password changed', 'Your password was just changed with the reset link.')
    def change_password(self, u, j):
        n = j.get('new') or ''; pr = Problems()
        if not C(u['pw'], j.get('old') or ''): pr.add('Old password is incorrect. Please type your current password in the "Old password" box.', 'old')
        check_password(pr, n, 'new', 'new2', label='New password')
        if n and n == j.get('old'): pr.add('The new password must be different from the old one. Please choose another password.', 'new', 'new2')
        if n != j.get('new2'): pr.add('The confirmation does not match. Please type exactly the same new password in "confirm password".', 'new2')
        pr.raise_if_any()
        self.users.set(u['id'], {'pw': H(n)}); self.mail.send(u['email'], 'Password changed', 'Your password was just changed')
    def update_profile(self, u, j):
        pr = Problems(); idc = (j.get('idcard') or '').strip(); dob = (j.get('dob') or '').strip(); sex = j.get('sex'); phone = normalize_phone(j.get('phone')); old = (u['idcard'] or '').strip()
        check_name(pr, j.get('name')); check_phone(pr, phone, self.users, u['id'])
        if idc:                                                                    # optional here, but when typed it must be valid, not used by someone else, and agree with date of birth / sex
            n = len(pr.msgs); check_idcard(pr, idc, self.users, u['id'])
            if len(pr.msgs) == n and old and idc != old and self.users.has_active_booking(u['id']):
                pr.add('You cannot change your ID card number while you have a booking that is not finished (pending, confirmed or checked in): the hotel checks this card when you arrive. Please change it after your stay, or contact the hotel.', 'idcard')
        check_birth_date(pr, dob, required=False)
        if idc and not pr.msgs: check_idcard_matches(pr, idc, dob, sex)
        pr.raise_if_any()
        self.users.set(u['id'], dict(name=j['name'].strip(), phone=phone, idcard=idc, address=j.get('address'), dob=dob, sex=sex)); return self.users.get(u['id'])
