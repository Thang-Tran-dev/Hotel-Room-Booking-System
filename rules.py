"""Rules shared by every form (sign up, profile, booking, admin).
Each message says WHAT is wrong and HOW to fix it. `fields` = the input boxes to empty; everything else the person typed is kept (see controllers/helpers.py)."""
import re, datetime as dt
from config import Config, ApiError, today

class Problems:
    """Collects every mistake of one form, so the person can fix them all in one go instead of one error at a time."""
    def __init__(self, header=None): self.header, self.msgs, self.fields = header, [], []
    def add(self, msg, *fields): self.msgs.append(msg); self.fields.extend(fields)
    def absorb(self, error): self.add(error.msg, *error.fields)            # take over a message raised by another check
    def run(self, check, *args):
        """Run a check that raises ApiError and keep its message instead of stopping."""
        try: check(*args)
        except ApiError as e: self.absorb(e)
    def raise_if_any(self):
        if not self.msgs: return
        if len(self.msgs) == 1 and not self.header: text = self.msgs[0]
        else: text = (self.header or 'Please fix the following') + ': ' + ' '.join(f'({i}) {m}' for i, m in enumerate(self.msgs, 1))
        raise ApiError(text, fields=self.fields)

def normalize_email(email): return (email or '').strip().lower()               # ANDREW@Gmail.com and andrew@gmail.com are the same mailbox

def normalize_phone(phone):
    """+84912345678, 84912345678, 0912 345 678 and 0912-345-678 are all stored as 0912345678, so nobody can use the same number twice by writing it differently."""
    s = re.sub(r'[\s.\-()]', '', phone or '')
    if s.startswith('+84'): s = '0' + s[3:]
    elif s.startswith('84') and len(s) == 11: s = '0' + s[2:]
    return s

def password_missing(pw):
    """What the password still lacks, as a list of plain words (empty list = the password is fine)."""
    pw = pw or ''
    need = [(len(pw) >= 8, 'at least 8 characters'), (re.search('[A-Z]', pw), 'an uppercase letter (A-Z)'), (re.search('[a-z]', pw), 'a lowercase letter (a-z)'),
            (re.search(r'\d', pw), 'a digit (0-9)'), (re.search(r'[^\w\s]', pw), 'a special character (for example ! @ # $ %)')]
    return [text for ok, text in need if not ok]

def check_password(p, pw, *fields, label='Password'):
    miss = password_missing(pw)
    if miss: p.add(f"{label} must have at least 8 characters, including an uppercase letter (A-Z), a lowercase letter (a-z), a digit (0-9) and a special character (for example ! @ # $ %). "
                   f"Yours is still missing: {', '.join(miss)}. Example of a valid password: Hotel@2026.", *fields)

def check_name(p, name, field='name'):
    if not (name or '').strip(): p.add('Full name is required. Please type your full name in the "Full name" box.', field)

def check_email(p, email, field='email'):
    if not Config.EMAIL.match(email or ''): p.add('Email is not valid. Please type it like name@example.com (no spaces).', field)

def check_phone(p, phone, users=None, ignore_id=None, field='phone'):
    """Vietnamese phone format + (when `users` is given) nobody else may already use this number."""
    ph = normalize_phone(phone)
    if not Config.PHONE.match(ph): p.add('Phone number is not valid. Please type a Vietnamese phone number: 10 digits starting with 03, 05, 07, 08 or 09 (for example 0912345678). The +84 form, for example +84912345678, is accepted too.', field)
    elif users is not None and users.taken('phone', ph, ignore_id): p.add('This phone number already belongs to another account. Each phone number can only be used once, so please type a different number.', field)

def check_idcard(p, idcard, users=None, ignore_id=None, field='idcard'):
    """12-digit citizen ID card (CCCD) that is built like a real one + (when `users` is given) nobody else may already use this number."""
    idc = (idcard or '').strip()
    if not Config.IDCARD.match(idc): p.add('Identity card (CCCD) is required and must be exactly 12 digits. Please type the 12-digit number printed on the citizen ID card (numbers only, no spaces).', field)
    elif idc[3] not in '0123': p.add('This identity card (CCCD) number does not look right: its 4th digit must be 0, 1, 2 or 3 (it shows the gender and the century of birth). Please check the 12 digits on the card and type them again.', field)
    elif users is not None and users.taken('idcard', idc, ignore_id): p.add('This identity card (CCCD) number already belongs to another account. Each ID card can only be used once, so please check the 12 digits and type them again.', field)

def idcard_facts(idcard):
    """What the 12 digits of a CCCD tell: 3 digits province, 1 digit gender + century (0/1 = 1900s, 2/3 = 2000s; even = male, odd = female), 2 digits year of birth, 6 digits random."""
    code = int(idcard[3]); return dict(sex='Male' if code % 2 == 0 else 'Female', year=1900 + 100 * (code // 2) + int(idcard[4:6]))

def check_idcard_matches(p, idcard, dob, sex):
    """The CCCD digits must agree with the date of birth and the sex the person typed (only what was typed is compared)."""
    idc = (idcard or '').strip()
    if not Config.IDCARD.match(idc) or idc[3] not in '0123': return                     # already reported by check_idcard
    facts, said = idcard_facts(idc), []
    try: born = dt.date.fromisoformat(dob or '')
    except ValueError: born = None
    if born and born.year != facts['year']: said.append(f'date of birth {born}')
    if sex in ('Male', 'Female') and sex != facts['sex']: said.append(f'sex {sex}')
    if said: p.add(f"The ID card number {idc} belongs to a {facts['sex'].lower()} born in {facts['year']}, but you entered {' and '.join(said)}. Please check the ID card number, the date of birth and the sex so that all three match the citizen ID card.")

def latest_birth_date(day=None):
    """The most recent birth date that is still old enough (MIN_AGE years before `day`)."""
    day = day or today()
    try: return day.replace(year=day.year - Config.MIN_AGE)
    except ValueError: return day.replace(year=day.year - Config.MIN_AGE, day=28)          # 29 February

def check_birth_date(p, dob, required=True, field='dob'):
    if not (dob or '').strip():
        if required: p.add('Date of birth is required. Please choose your date of birth in the calendar box.', field)
        return
    try: born = dt.date.fromisoformat(dob)
    except ValueError: p.add('Please enter a valid date of birth: choose it in the calendar box (year-month-day).', field); return
    if born >= today(): p.add('Date of birth must be in the past. Please choose a date before today.', field)
    elif born.year < 1900: p.add('Please enter a valid date of birth: the year must be 1900 or later.', field)
    elif born > latest_birth_date(): p.add(f'You must be at least {Config.MIN_AGE} years old. Please choose a date of birth on or before {latest_birth_date()}.', field)
