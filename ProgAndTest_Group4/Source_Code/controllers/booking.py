"""Book a room: room page → booking summary (+ voucher) → confirm → payment → success."""
import re
from config import ApiError
from rules import Problems
from flask import render_template, request, redirect, url_for, flash, session
from controllers.blueprints import customer_bp
from controllers.helpers import hotel, require_login, qr_svg, current_customer

def whole_number(text, label, field):
    """'' -> 0; 'abc' or '1.5' -> a friendly error instead of a crash."""
    try: return int((text or '0').strip() or 0)
    except ValueError: raise ApiError(f'{label} must be a whole number such as 1 or 2 (no letters or decimals). Please type it again.', fields=(field,))

def draft():
    d = session.get('draft')
    if not d: raise ApiError('Your booking session is empty or has expired. Please choose a room and click "Book now" again.')
    return d

@customer_bp.post('/book/<code>')
def start_booking(code):
    current_customer(); f = request.form; room = hotel().rooms.get(code); pr = Problems()
    if not room: raise ApiError('This room does not exist or was removed. Please go back to the room list and choose another room.', 404)
    adults = kids = 0
    try: adults = whole_number(f.get('adults'), 'Number of adults', 'adults')
    except ApiError as e: pr.absorb(e)
    try: kids = whole_number(f.get('kids'), 'Number of children', 'kids')
    except ApiError as e: pr.absorb(e)
    if not pr.msgs: pr.run(hotel().book.check_guests, room, adults, kids)
    pr.run(hotel().book.check_stay, f.get('cin'), f.get('cout')); pr.raise_if_any()       # stop here (back on the room page, with everything kept) instead of at the last step
    session['draft'] = dict(rid=room['id'], cin=f.get('cin'), cout=f.get('cout'), adults=adults, kids=kids, svc=[f['service']] if f.get('service') else [], vouchers=[])
    return redirect(url_for('customer.booking'))

@customer_bp.get('/booking')
def booking():
    current_customer(); d = draft(); h = hotel()
    p = h.pricing.quote(d['rid'], d['cin'], d['cout'], d['svc'], d['vouchers'])
    return render_template('booking.html', d=d, p=p, room=h.room_svc.dto(h.rooms.get(d['rid'], 'id')))

@customer_bp.post('/booking/voucher')
def add_voucher():
    c = current_customer(); d = draft(); code = (request.form.get('voucher') or '').strip().upper()
    if not c.apply_voucher(code): raise ApiError(f'Voucher {code or "(empty)"} is invalid or expired. Please check the code you typed (letters and numbers, no spaces), or try another voucher.', fields=('voucher',))
    if code not in d['vouchers']: d['vouchers'].append(code); session.modified = True
    flash(f'Voucher {code} applied', 'ok'); return redirect(url_for('customer.booking'))

@customer_bp.post('/booking/confirm')
def confirm_booking():
    c = current_customer(); d = draft(); f = request.form
    ident = hotel().book.check_guest_info(c.user, f)                    # name, email, phone + CCCD, address, date of birth (18+), sex: every box is required
    c.select_room(d['rid'], d['cin'], d['cout'])
    b = c.create_booking(d['adults'], d['kids'], d['svc'], d['vouchers'], f"Guest: {f['name']} {f['phone']} - ID card {ident['idcard']}")
    hotel().users.set(c.user['id'], ident)                              # saved to the profile → the admin checks it against the guest's ID at check-in
    session.pop('draft', None); session['pay_pref'] = f.get('pm'); return redirect(url_for('customer.pay', code=b['code']))

@customer_bp.route('/pay/<code>', methods=['GET', 'POST'])
def pay(code):
    c = current_customer(); h = hotel(); b = h.book.one(c.user, code)
    if request.method == 'POST':
        f = request.form
        if f.get('method') == 'card':
            pr = Problems('Please enter valid payment details')
            if not (f.get('holder') or '').strip(): pr.add('Card holder name is required: type the name printed on the card.', 'holder')
            if not re.fullmatch(r'[\d\s]{12,19}', f.get('number', '')): pr.add('Card number must be 12 to 19 digits (spaces are allowed).', 'number')
            if not re.fullmatch(r'\d\d\s*/\s*\d\d', f.get('expiry', '')): pr.add('Expiry date must look like MM / YY, for example 08 / 28.', 'expiry')
            if not re.fullmatch(r'\d{3,4}', f.get('cvv', '')): pr.add('CVV must be the 3 or 4 digits on the back of the card.', 'cvv')
            pr.raise_if_any()
        c.pay(code, f.get('method')); return redirect(url_for('customer.success', code=code))
    if b['status'] != 'pending': return redirect(url_for('customer.my_bookings'))
    p = h.pricing.quote(b['rid'], b['cin'], b['cout'], [x for x in b['svc'].split(',') if x], [x for x in b['voucher'].split(',') if x], b['extra'])
    return render_template('payment.html', b=b, p=p, room=h.room_svc.dto(h.rooms.get(b['rid'], 'id')), pref=session.get('pay_pref'), hold_until=(b['hold'] or '')[11:19], qr=qr_svg(f"MOMO|{code}|{b['deposit']}"))

@customer_bp.get('/success/<code>')
def success(code):
    b = hotel().book.one(require_login(), code); return render_template('success.html', b=b, at_hotel=b['method'] == 'hotel')
