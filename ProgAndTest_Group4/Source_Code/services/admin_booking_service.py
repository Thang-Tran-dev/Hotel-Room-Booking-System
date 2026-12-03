"""Admin use cases on bookings: approve / reject, check-in, check-out, charges, revenue, create customer."""
import datetime as dt
from werkzeug.security import generate_password_hash as H
from config import ApiError, Config, num, now, today
from models.booking import Booking, Payment, Invoice
from rules import Problems, check_name, check_phone, check_idcard, check_idcard_matches, check_password, check_birth_date, normalize_email, normalize_phone

class AdminBookingMixin:
    """create_for_guest, admin_action, revenue, create_customer"""
    def create_for_guest(self, uid, j, p):
        code = self.new_code(j['cin']); self.bookings.add(dict(code=code, uid=uid, rid=j['rid'], cin=j['cin'], cout=j['cout'], adults=j.get('adults', 1), kids=j.get('kids', 0), total=p['total'], deposit=p['deposit'], status='confirmed', method='hotel', vat=p['vat'], discount=p['discount'], created=now(), notes='Booked at the front desk - pay at hotel'))
        self.details.add(dict(detail_id='D-' + code, bcode=code, rid=j['rid'], nights=p['nights'], room_price=p['room'] / p['nights'], sub_total=p['room']))
        Payment.new(code, 0, 'hotel').process()
    def admin_action(self, code, act, j):
        self.bookings.expire_holds()                                               # unpaid holds older than 15 minutes are cancelled first
        b = self.bookings.get(code)
        if not b: raise ApiError('This booking was not found. Please refresh the page and try again.', 404)
        S = b['status']; ok = lambda s: S == s
        if act == 'approve' and ok('pending'): self._approve(b)
        elif act == 'reject' and ok('pending'): self._to(b, 'cancelled')
        elif act == 'checkin' and ok('confirmed'):
            cu = self.users.get(b['uid']); idc = (j.get('idcard') or '').strip(); t = today().isoformat()
            if t < b['cin']: raise ApiError(f"Too early to check in: this booking starts on {b['cin']}. Check-in is only possible from that day, today is {t}.")
            if t >= b['cout']: raise ApiError(f"This booking ended on {b['cout']}, so the guest can no longer check in.")
            if not idc: raise ApiError('Please type the guest\'s ID card (CCCD) number in the box next to "Check in", then click "Check in" again.')
            if cu['idcard'] and cu['idcard'] != idc: raise ApiError('The ID card does not match the one registered for this booking. Please look at the guest\'s card again and re-type the 12 digits exactly.')
            if not cu['idcard']:                                                   # the guest never gave a number: accept the one on the card, but only if it is valid and not used by another account
                pr = Problems(); check_idcard(pr, idc, self.users, cu['id']); pr.raise_if_any()
            self.users.set(cu['id'], {'idcard': idc}); self._to(b, 'checkedin')
        elif act == 'charge' and ok('checkedin'):
            a = num(j.get('amount') if j.get('amount') not in (None, '') else -1)
            if a < 0 or not j.get('reason'): raise ApiError('Please type an amount of 0 or more (numbers only) and a reason for the incurred cost, then click "incurred costs" again.')
            self.bookings.set(code, {'extra': b['extra'] + a, 'total': b['total'] + a, 'notes': b['notes'] + f" | +${a}: {j['reason']}"})
        elif act == 'checkout' and ok('checkedin'):
            self._to(b, 'completed', paid=1)
            Invoice.new(code, b['total']).issue_invoice().send_email(self.users.get(b['uid'])['email'])
        else: raise ApiError('This action is not available for the booking in its current status. Please refresh the page to see the latest status.')
    def _approve(self, b):
        """Approve only if the room is still free for these dates (nobody else was confirmed meanwhile) and the stay is not over."""
        if b['cout'] <= today().isoformat(): raise ApiError('The stay dates of this booking are already over, so it cannot be approved. Please reject it.')
        self.db.begin()                                                            # lock: two admins cannot approve overlapping bookings at the same moment
        other = self.bookings.clash(b['rid'], b['cin'], b['cout'], b['id'])
        if other: self.db.rollback(); raise ApiError(f"Cannot approve: this room is already taken from {other['cin']} to {other['cout']} by booking {other['code']} ({other['status']}). Please reject this booking, or ask the guest to choose other dates or another room.")
        self._to(b, 'confirmed', hold=None)
    def _to(self, b, status, **extra):
        Booking.from_row(b).update_status(status)
        if extra: self.bookings.set(b['code'], extra)
    def revenue(self):
        rows = [self.dto(b) for b in self.bookings.newest(True)]
        return dict(rows=rows, total=sum(b['total'] for b in rows if b['status'] == 'completed'), deposits=sum(b['deposit'] for b in rows if b['paid']))
    def create_customer(self, j):
        pr = Problems(); em = normalize_email(j.get('email')); ph = normalize_phone(j.get('phone')); idc = (j.get('idcard') or '').strip(); r = None
        check_name(pr, j.get('name')); check_phone(pr, ph, self.users); check_idcard(pr, idc, self.users)
        check_birth_date(pr, j.get('dob'), required=False); check_password(pr, j.get('pw'), 'pw', label='Temporary password')
        if not pr.msgs: check_idcard_matches(pr, idc, j.get('dob'), j.get('sex'))
        if em and not Config.EMAIL.match(em): pr.add('Email is not valid. Please type it like name@example.com, or leave it empty.', 'email')
        elif em and self.users.by_email(em): pr.add('An account with this email already exists. Please type a different email, or leave it empty.', 'email')
        if j.get('rid'):                                                           # optional booking made together with the account
            r = self.rooms.get(j['rid'], 'id')
            if not r: pr.add('Please choose a room from the "Booking room" list.', 'rid')
            else: pr.run(self.check_stay, j.get('cin'), j.get('cout')); pr.run(self.check_guests, r, j.get('adults', 1), j.get('kids', 0))
        pr.raise_if_any()
        em = em or ph + '@walkin.local'; p = None; self.bookings.expire_holds()
        if r:
            p = self.pricing.quote(j['rid'], j['cin'], j['cout'], [], [])
            if self.bookings.busy(j['rid'], j['cin'], j['cout']): raise ApiError('This room is already booked for these dates. Please choose other check-in / check-out dates, or another room.', 409, fields=('cin', 'cout'))
        self.users.add({'name': j['name'].strip(), 'email': em, 'phone': ph, 'pw': H(j['pw']), 'idcard': idc, 'address': j.get('address'), 'dob': j.get('dob'), 'sex': j.get('sex')})
        self.mail.send(em, 'New account', 'Temporary password: ' + j['pw'])
        if p: self.create_for_guest(self.users.by_email(em)['id'], j, p)
