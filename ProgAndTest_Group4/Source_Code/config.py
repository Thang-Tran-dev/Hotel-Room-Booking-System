"""Settings, helpers and the shared ApiError."""
import os, re, secrets, datetime as dt

BASE = os.path.dirname(os.path.abspath(__file__))
def num(x):
    try: return float(x or 0)
    except (TypeError, ValueError): return 0.0
def now(): return dt.datetime.now().isoformat()
def today(): return dt.date.today()

# ───────────── Config & errors ─────────────
class Config:
    DB = os.environ.get('HOTEL_DB') or os.path.join(BASE, 'hotel.db'); MAIL_LOG = os.environ.get('MAIL_LOG') or os.path.join(BASE, 'emails.log')
    VAT = .05; DEPOSIT = .3; HOLD_MIN = 15; MIN_AGE = 18; PAGE = 3; REVIEW_IMAGES = 5
    MAX_FAILS = 5; LOCK_MIN = 15                                  # 5 wrong passwords in a row → the account is locked for 15 minutes
    RESET_MIN = 30; RESET_WAIT_SEC = 120                          # a password-reset link works once, for 30 minutes; a new one can be asked every 2 minutes
    PW = re.compile(r'^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[^\w\s]).{8,}$')
    PHONE = re.compile(r'^(0[35789]\d{8}|02\d{9})$')              # Vietnamese mobile (03 05 07 08 09 + 8 digits) or landline (02 + 9 digits), after rules.normalize_phone()
    IDCARD = re.compile(r'^\d{12}$'); EMAIL = re.compile(r'^[^@\s]+@[^@\s]+\.\w+$'); IMAGES = ('.png', '.jpg', '.jpeg', '.gif', '.webp')
    @staticmethod
    def demo():
        """DEMO=1 → the first start also creates the demo customer and the sample rooms (for presentations only)."""
        return os.environ.get('DEMO') == '1'
    @staticmethod
    def admin_password():
        """(password, was_generated) of the first admin account: ADMIN_PASSWORD from the environment, else the demo password (DEMO=1), else a random one shown once."""
        pw = os.environ.get('ADMIN_PASSWORD')
        if pw:
            if not Config.PW.match(pw): raise RuntimeError('ADMIN_PASSWORD is too weak: use at least 8 characters with an uppercase letter, a lowercase letter, a digit and a special character.')
            return pw, False
        if Config.demo(): return 'Admin@123', False
        return 'Aa1!' + secrets.token_urlsafe(12), True
    @staticmethod
    def secret():
        """Key that signs the session cookies: SECRET from the environment, else a random key created once in secret.key (readable by its owner only)."""
        if os.environ.get('SECRET'): return os.environ['SECRET']
        f = os.path.join(BASE, 'secret.key')
        try:
            with os.fdopen(os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as fh: fh.write(secrets.token_urlsafe(48))
        except FileExistsError: pass
        return open(f).read().strip()

class ApiError(Exception):
    """A mistake the person can fix. `fields` = names of the input boxes that were wrong: only those boxes are emptied, everything else typed is kept."""
    def __init__(self, msg, code=400, fields=()): super().__init__(msg); self.msg, self.code, self.fields = msg, code, tuple(fields)
