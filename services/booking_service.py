"""Booking use cases: create a booking, pay, view."""
import datetime as dt
import random
from config import ApiError, Config, now, today
from models.booking import Booking, Payment, Invoice
from rules import Problems, check_name, check_email, check_phone, check_idcard, check_idcard_matches, check_birth_date

from services.after_booking_service import AfterBookingMixin
from services.admin_booking_service import AdminBookingMixin

class BookingService(AfterBookingMixin, AdminBookingMixin):
    """Booking life-cycle: create + pay live here; the rest is in the two mixins above (one file per owner)."""
    def __init__(self, db, bookings, rooms, users, services, reviews, pricing, mailer, details, payments, invoices):
        self.db, self.bookings, self.rooms, self.users, self.services, self.reviews, self.pricing, self.mail = db, bookings, rooms, users, services, reviews, pricing, mailer
        self.details, self.payments, self.invoices = details, payments, invoices
    def dto(self, b):
        d = dict(b); r = self.rooms.get(b['rid'], 'id')
        d.update(room=r['code'], type=r['type'], img=r['img'], cust=self.users.get(b['uid'])['name'],
                 services=[s['name'] for s in self.services.all() if s['code'] in (b['svc'] or '').split(',')], reviewed=bool(self.reviews.get(b['id'], 'bid')), summary=Booking.from_row(b).get_payment_summary()); return d
    def _owned(self, u, code):
        b = self.bookings.get(code)
        if not b or (b['uid'] != u['id'] and u['role'] != 'admin'): raise ApiError('This booking was not found. Please open "My booking" and choose it from the list.', 404)
        return b
    def mine(self, u): return [self.dto(b) for b in self.bookings.of_user(u['id'])]
    def one(self, u, code): return self.dto(self._owned(u, code))
    def new_code(self, cin): return 'DHH-%s-%04d' % (cin[:4], random.randint(0, 9999))
    def check_guests(self, room, adults, kids):
        """At least 1 adult, no negative children, and adults + children must fit the room's capacity."""
        if adults < 1: raise ApiError('At least 1 adult is required. Please type 1 or more in the "Adult" box.', fields=('adults',))
        if kids < 0: raise ApiError('The number of children cannot be negative. Please type 0 or more in the "Children" box.', fields=('kids',))
        if adults + kids > room['cap']:
            raise ApiError(f"Guests exceed the room capacity: room {room['code']} allows at most {room['cap']} guests (adults + children), but you entered {adults + kids}. "
                           f"Please lower the number of adults or children so the total is {room['cap']} or fewer, or choose a bigger room.", fields=('adults', 'kids'))
    def check_guest_info(self, u, j):
        """Everything the hotel needs to verify the guest's citizen ID card (CCCD) at check-in: every field is required.
        All mistakes are reported together. Returns the cleaned identity values to save in the profile."""
        pr = Problems(); idc, addr, sex = (j.get('idcard') or '').strip(), (j.get('address') or '').strip(), j.get('sex')
        check_name(pr, j.get('name')); check_email(pr, j.get('email')); check_phone(pr, j.get('phone'))
        n = len(pr.msgs); check_idcard(pr, idc, self.users, u['id'])                        # 12 digits, built like a real CCCD, not used by another account
        if len(pr.msgs) == n and u['idcard'] and u['idcard'] != idc:
            pr.add('This ID card does not match the one saved in your profile. Please type the same 12 digits as in your Profile, or correct the number on the Profile page first.', 'idcard')
        if not addr: pr.add('Address is required. Please type your current address in the "Address" box.', 'address')
        if sex not in ('Male', 'Female'): pr.add('Please choose your sex (Male or Female) in the "Sex" box.', 'sex')
        check_birth_date(pr, j.get('dob'))
        if not pr.msgs: check_idcard_matches(pr, idc, j.get('dob'), sex)                  # the CCCD digits must agree with the date of birth and the sex typed
        pr.raise_if_any()
        return dict(idcard=idc, address=addr, sex=sex, dob=j.get('dob'))
    def check_stay(self, cin, cout):
        """Both dates must be filled in, check-in not in the past, check-out at least 1 day after check-in."""
        def day(v):
            try: return dt.date.fromisoformat(v)
            except (TypeError, ValueError): return None
        a, b = day(cin), day(cout)
        if not a or not b: raise ApiError('Please choose both a check-in date and a check-out date in the calendar boxes.', fields=[f for f, d in (('cin', a), ('cout', b)) if not d])
        if a < today(): raise ApiError(f'Check-in cannot be before today. Please choose today ({today()}) or a later date.', fields=('cin',))
        if b <= a: raise ApiError('Check-out must be after check-in. Please choose a check-out date at least 1 day after the check-in date.', fields=('cout',))
    def create(self, u, j):
        try: r = self.rooms.get(j['rid'], 'id'); cin = dt.date.fromisoformat(j['cin'])
        except (KeyError, TypeError, ValueError): raise ApiError('Something is wrong with the booking details. Please go back to the room page, choose the dates and guests again, then click "Book now".')
        if not r: raise ApiError('This room does not exist or was removed. Please go back to the room list and choose another room.', 404)
        self.check_stay(j['cin'], j.get('cout')); self.bookings.expire_holds()           # a hold that ran out must not block the room
        adults, kids = j.get('adults', 0), j.get('kids', 0)
        self.check_guests(r, adults, kids)
        p = self.pricing.quote(j['rid'], j['cin'], j['cout'], j.get('svc', []), j.get('vouchers', []))
        self.db.begin()                                                                # lock → no double booking
        if self.bookings.busy(j['rid'], j['cin'], j['cout']): self.db.rollback(); raise ApiError('This room is already booked for these dates. Please choose other check-in / check-out dates, or pick another room.', 409, fields=('cin', 'cout'))
        code = self.new_code(j['cin']); hold = (dt.datetime.now() + dt.timedelta(minutes=Config.HOLD_MIN)).isoformat()
        self.bookings.add(dict(code=code, uid=u['id'], rid=j['rid'], cin=j['cin'], cout=j['cout'], adults=adults, kids=kids, svc=','.join(j.get('svc', [])), voucher=','.join(j.get('vouchers', [])), total=p['total'], deposit=p['deposit'], vat=p['vat'], discount=p['discount'], hold=hold, created=now(), notes=j.get('notes', '')), commit=False)
        self.details.add(dict(detail_id='D-' + code, bcode=code, rid=j['rid'], nights=p['nights'], room_price=r['price'], sub_total=p['room']), commit=False)
        self.db.commit(); return dict(code=code, hold=hold, **p)
    def pay(self, u, code, method):
        b = self.bookings.get(code)
        if not b or b['uid'] != u['id'] or b['status'] != 'pending': raise ApiError('This booking cannot be paid: it is already paid, cancelled, or belongs to another account. Please check "My booking".')
        if b['hold'] and b['hold'] < now() and not b['paid']: self.bookings.set(code, {'status': 'cancelled'}); raise ApiError('The 15-minute room hold has expired and the booking was cancelled. Please choose the room and book again.', 410)
        if method not in ('momo', 'bank', 'card', 'hotel'): raise ApiError('Please choose a payment method: "Momo / Bank payment" or "Credit / Debit card".')
        Payment.new(code, b['deposit'] if method != 'hotel' else 0, method).process()          # Make payment
        self.bookings.set(code, {'paid': 0 if method == 'hotel' else 1, 'method': method, 'hold': None})
        Invoice.new(code, b['total']).issue_invoice().send_email(u['email'])                  # «include» Issue invoice
