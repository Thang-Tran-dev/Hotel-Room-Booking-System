"""Person 3 – Booking and payment: book room, voucher, extra service price, pay, invoice.   Run:  pytest tests/test_p3_booking.py -v"""
import re, pytest
from config import ApiError
from helpers import d, customer, book, row, login
from rules import latest_birth_date

ID = {'idcard': '079099001234', 'address': 'Da Nang', 'dob': '1999-01-02', 'sex': 'Male'}

def test_book_room_success(h): assert 'code' in book(customer(h))
def test_book_room_in_the_past(h):
    with pytest.raises(ApiError, match='before today'): book(customer(h), a=-1, b=1)
def test_book_room_over_capacity(h):
    with pytest.raises(ApiError, match='capacity'): book(customer(h), rid=2, adults=5)
def test_book_room_no_double_booking(h):
    c = customer(h); book(c)
    with pytest.raises(ApiError) as e: book(c, a=11, b=13)
    assert e.value.code == 409
def test_apply_voucher(h): c = customer(h); assert c.apply_voucher('WELCOME10') is True and c.apply_voucher('NOPE') is False
def test_book_with_voucher_discount(h): assert book(customer(h), vouchers=['WELCOME10'])['discount'] > 0
def test_book_with_invalid_voucher(h):
    with pytest.raises(ApiError, match='invalid'): book(customer(h), vouchers=['NOPE'])
def test_book_with_extra_service_costs_more(h): assert h.pricing.quote(1, d(10), d(12), ['S120'], [])['total'] > h.pricing.quote(1, d(10), d(12), [], [])['total']
def test_pay_online_creates_payment_and_invoice(h):
    c = customer(h); code = book(c)['code']; assert c.pay(code, 'momo') is True
    assert row(h.payments, code, 'bcode')['status'] == 'paid' and row(h.invoices, 'INV-' + code)
def test_pay_invalid_method(h):
    c = customer(h); code = book(c)['code']
    with pytest.raises(ApiError): c.pay(code, 'x')
def test_pay_at_hotel_is_pending(h): c = customer(h); code = book(c)['code']; c.pay(code, 'hotel'); assert row(h.payments, code, 'bcode')['status'] == 'pending'
def test_full_booking_flow_with_forms(client):
    login(client); client.post('/book/302-DLX', data={'cin': d(10), 'cout': d(12), 'adults': 1, 'kids': 0, 'service': 'S120'})
    assert client.get('/booking').status_code == 200
    client.post('/booking/voucher', data={'voucher': 'WELCOME10'})
    r = client.post('/booking/confirm', data={'name': 'Andrew', 'email': 'andrew@gmail.com', 'phone': '0911111111', 'pm': 'momo', **ID}); pay_url = r.headers['Location']; assert '/pay/' in pay_url
    page = client.get(pay_url); assert b'Momo / Bank payment' in page.data and b'Credit / Debit card' in page.data
    assert client.post(pay_url, data={'method': 'momo'}).headers['Location'].startswith('/success/')
    assert b'PENDING' in client.get('/my').data
    code = pay_url.rsplit('/', 1)[1]; assert client.get(f'/my/{code}/cancel').status_code == 200
    client.post(f'/my/{code}/cancel', data={'accept': 'on'}); assert b'CANCELLED' in client.get('/my').data
def test_card_payment_needs_valid_details(client):
    login(client); client.post('/book/302-DLX', data={'cin': d(10), 'cout': d(12), 'adults': 1, 'kids': 0}); code = client.post('/booking/confirm', data={'name': 'A', 'email': 'a@b.com', 'phone': '0911111111', 'pm': 'card', **ID}).headers['Location']
    r = client.post(code, data={'method': 'card', 'holder': ''}, headers={'Referer': code}, follow_redirects=True); assert b'valid payment details' in r.data

def _confirm(client, **over):
    login(client); client.post('/book/302-DLX', data={'cin': d(10), 'cout': d(12), 'adults': 1, 'kids': 0})
    f = {'name': 'Andrew', 'email': 'andrew@gmail.com', 'phone': '0911111111', 'pm': 'momo', **ID, **over}
    return client.post('/booking/confirm', data=f, headers={'Referer': '/booking'}, follow_redirects=True)
def test_booking_form_asks_for_identity_fields(client):
    login(client); client.post('/book/302-DLX', data={'cin': d(10), 'cout': d(12), 'adults': 1, 'kids': 0}); page = client.get('/booking').data
    assert all(x in page for x in (b'name="idcard"', b'name="address"', b'name="dob"', b'name="sex"'))
def test_booking_needs_every_identity_field(client):
    for k, msg in (('idcard', b'12 digits'), ('address', b'Address is required'), ('sex', b'choose your sex'), ('dob', b'date of birth')):
        assert msg in _confirm(client, **{k: ''}).data, k
def test_booking_rejects_idcard_not_12_digits(client): assert b'12 digits' in _confirm(client, idcard='12345').data
def test_booking_rejects_future_birth_date(client): assert b'in the past' in _confirm(client, dob=d(5)).data
def test_booking_rejects_idcard_different_from_profile(client): assert b'does not match' in _confirm(client, idcard='111111111111').data
def test_booking_saves_identity_to_profile(h, client):
    login(client, 'andrew@gmail.com', 'Andrew@123'); h.users.set(2, {'idcard': None})
    r = _confirm(client, idcard='079099005678'); u = row(h.users, 2); assert '/pay/' in r.request.path and u['idcard'] == '079099005678' and u['address'] == 'Da Nang'

def test_booking_guest_must_be_18(client): assert b'at least 18' in _confirm(client, dob=d(-365 * 17)).data
def test_booking_guest_exactly_18_is_accepted(h, client):
    h.users.set(2, {'idcard': None}); born = latest_birth_date()                    # the CCCD digits must agree with the date of birth: 2 = male born in the 2000s
    assert '/pay/' in _confirm(client, dob=born.isoformat(), idcard=f'0792{born.year % 100:02d}001234').request.path
def test_booking_rejects_idcard_of_another_account(h, client):
    h.users.set(1, {'idcard': '079099009999'}); assert b'already belongs to another account' in _confirm(client, idcard='079099009999').data
def test_guest_count_over_room_capacity_says_how_to_fix(h):
    with pytest.raises(ApiError) as e: book(customer(h), rid=2, adults=5)
    assert 'at most' in e.value.msg and 'lower the number of adults or children' in e.value.msg and 'choose a bigger room' in e.value.msg and set(e.value.fields) == {'adults', 'kids'}
def test_room_page_keeps_dates_and_empties_wrong_guest_boxes(client):
    login(client); r = client.post('/book/302-DLX', data={'cin': d(10), 'cout': d(12), 'adults': 9, 'kids': 0}, headers={'Referer': '/rooms/302-DLX'}, follow_redirects=True)
    assert f'value="{d(10)}"'.encode() in r.data and f'value="{d(12)}"'.encode() in r.data and re.search(rb'name="adults"[^>]*value=""', r.data) and b'room capacity' in r.data
def test_booking_error_keeps_typed_guest_info(client):
    r = _confirm(client, address='', name='Andrew Tran', phone='0922222222'); assert b'value="Andrew Tran"' in r.data and b'value="0922222222"' in r.data and b'value="079099001234"' in r.data
def test_card_error_keeps_holder_but_never_card_number(client):
    b = book_and_get_pay(client); r = client.post(b, data={'method': 'card', 'holder': 'ANDREW', 'number': '4111111111111111', 'expiry': '', 'cvv': '123'}, headers={'Referer': b}, follow_redirects=True)
    assert b'value="ANDREW"' in r.data and b'4111111111111111' not in r.data and b'MM / YY' in r.data

def book_and_get_pay(client):
    r = _confirm(client); return r.request.path
