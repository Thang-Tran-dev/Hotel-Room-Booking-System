"""Hardening before real use – double booking, check-in date, ID card checks, phone/e-mail spelling, temporary lock, reset link, CSRF, secrets.   Run:  pytest tests/test_p7_hardening.py -v"""
import os, re, sqlite3, contextlib, glob, pytest
import app, config
from config import ApiError, Config
from helpers import d, customer, admin, book, row, login
from models.actors import Guest
from models.account import Account
from rules import latest_birth_date

ANDREW = 2                                                                      # id of the demo customer
def second_customer(h): Guest(h).sign_up('Binh', 'Binh@12345', 'binh@b.com', '0922222222'); return Guest(h).sign_in('binh@b.com', 'Binh@12345')
@contextlib.contextmanager
def csrf_checked():
    app.A.config['CSRF_ENABLED'] = True
    try: yield
    finally: app.A.config['CSRF_ENABLED'] = False
def reset_link(h, email='andrew@gmail.com'): sent = []; Account().reset_password(email, lambda t: sent.append(t) or 'link'); return sent[0]

# 1 ── no double booking ─────────────────────────────────────────────────────────
def test_unpaid_hold_that_ran_out_cannot_be_approved_over_a_newer_booking(h):
    a_code = book(customer(h), rid=2, a=20, b=22)['code']; h.bookings.set(a_code, {'hold': '2000-01-01T00:00:00'})        # A never paid: its 15 minutes are over
    b_code = book(second_customer(h), rid=2, a=20, b=22)['code']                                                         # so B may take the same room
    ad = admin(h)
    with pytest.raises(ApiError): ad.approve_booking(a_code)
    assert row(h.bookings, a_code)['status'] == 'cancelled'
    ad.approve_booking(b_code); assert h.db.q("select count(*) c from bookings where rid=2 and status='confirmed'", (), True)['c'] == 1
def test_approve_refuses_when_the_room_is_already_taken(h):
    c = customer(h); a_code = book(c, rid=2, a=20, b=22)['code']; b_code = book(c, rid=2, a=30, b=32)['code']; ad = admin(h); ad.approve_booking(a_code)
    h.bookings.set(b_code, {'cin': d(21), 'cout': d(23)})                                                                  # B now overlaps the confirmed booking A
    with pytest.raises(ApiError, match='already taken') as e: ad.approve_booking(b_code)
    assert a_code in e.value.msg and row(h.bookings, b_code)['status'] == 'pending'
def test_lists_cancel_unpaid_bookings_whose_hold_ran_out(h):
    code = book(customer(h), rid=2)['code']; h.bookings.set(code, {'hold': '2000-01-01T00:00:00'})
    assert [b['status'] for b in h.bookings.of_user(ANDREW)] == ['cancelled']
def test_cannot_approve_a_stay_that_is_already_over(h):
    code = book(customer(h), rid=2)['code']; h.bookings.set(code, {'cin': d(-5), 'cout': d(-3)})
    with pytest.raises(ApiError, match='already over'): admin(h).approve_booking(code)

# 2 ── check-in only on the right days ───────────────────────────────────────────
def test_check_in_too_early(h):
    code = book(customer(h), rid=2, a=5, b=7)['code']; a = admin(h); a.approve_booking(code)
    with pytest.raises(ApiError, match='Too early') as e: a.check_in(code, '079099001234')
    assert d(5) in e.value.msg and row(h.bookings, code)['status'] == 'confirmed'
def test_check_in_after_the_stay_ended(h):
    code = book(customer(h), rid=2, a=0, b=2)['code']; a = admin(h); a.approve_booking(code); h.bookings.set(code, {'cin': d(-5), 'cout': d(-3)})
    with pytest.raises(ApiError, match='can no longer check in'): a.check_in(code, '079099001234')
def test_check_in_on_the_first_day_works(h):
    code = book(customer(h), rid=2, a=0, b=2)['code']; a = admin(h); a.approve_booking(code); a.check_in(code, '079099001234'); assert row(h.bookings, code)['status'] == 'checkedin'
def test_check_in_with_an_id_used_by_another_account_is_refused_when_profile_is_empty(h):
    c = customer(h); h.users.set(ANDREW, {'idcard': None}); h.users.set(1, {'idcard': '079099009999'})
    code = book(c, rid=2, a=0, b=2)['code']; a = admin(h); a.approve_booking(code)
    with pytest.raises(ApiError, match='already belongs'): a.check_in(code, '079099009999')

# 3 ── ID card must be real-looking and agree with date of birth / sex ───────────
def test_idcard_that_is_not_built_like_a_cccd_is_refused(h):
    with pytest.raises(ApiError, match='4th digit') as e: customer(h).update_profile('A', '0911111111', '063918304722', '', '', '')
    assert e.value.fields == ('idcard',)
def test_idcard_must_agree_with_date_of_birth_and_sex(h):
    c = customer(h)
    with pytest.raises(ApiError, match='male born in 1999') as e: c.update_profile('A', '0911111111', '079099001234', '', 'Female', '2000-05-05')
    assert 'date of birth 2000-05-05' in e.value.msg and 'sex Female' in e.value.msg
    assert c.update_profile('A', '0911111111', '079099001234', '', 'Male', '1999-05-05')
def test_idcard_with_a_2000s_code_matches_a_2000s_birth_year(h):
    h.users.set(ANDREW, {'idcard': None}); assert customer(h).update_profile('A', '0911111111', '079205001234', '', 'Male', '2005-05-05')       # 2 = male born 2000-2099, 05 = 2005
def test_admin_create_customer_checks_idcard_against_birth_date(h):
    with pytest.raises(ApiError, match='born in 1999'): admin(h).manage_user('create', data={'name': 'K', 'phone': '0944444444', 'idcard': '079099001298', 'pw': 'Temp@1234', 'dob': '1985-01-01'})
def test_idcard_cannot_change_while_a_booking_is_not_finished(h):
    c = customer(h); code = book(c, rid=2)['code']
    with pytest.raises(ApiError, match='cannot change your ID card') as e: c.update_profile('A', '0911111111', '079099005678', '', '', '')
    assert e.value.fields == ('idcard',)
    h.bookings.set(code, {'status': 'cancelled'})                                                    # booking finished → the card may be corrected
    assert c.update_profile('A', '0911111111', '079099005678', '', '', '')

# 4 ── one spelling for phone and e-mail ─────────────────────────────────────────
@pytest.mark.parametrize('same_number', ['+84911111111', '84911111111', '0911 111 111', '0911-111-111'])
def test_same_phone_written_differently_is_still_a_duplicate(h, same_number):
    with pytest.raises(ApiError, match='already belongs to another account'): Guest(h).sign_up('Lan', 'Lan@12345', 'lan@b.com', same_number)
def test_phone_is_stored_in_one_spelling(h):
    Guest(h).sign_up('Lan', 'Lan@12345', 'lan@b.com', '+84 933 000 111'); assert row(h.users, 'lan@b.com', 'email')['phone'] == '0933000111'
    customer(h).update_profile('A', '+84911111111', '', '', '', ''); assert row(h.users, ANDREW)['phone'] == '0911111111'
@pytest.mark.parametrize('bad', ['123456789', '0123456789', '091234567', '09123456789', 'abc', '0212345'])
def test_phone_must_be_a_vietnamese_number(h, bad):
    with pytest.raises(ApiError, match='Vietnamese phone number'): Guest(h).sign_up('Lan', 'Lan@12345', 'lan@b.com', bad)
def test_landline_is_accepted(h): Guest(h).sign_up('Lan', 'Lan@12345', 'lan@b.com', '02363888999')
def test_email_is_not_case_sensitive(h):
    with pytest.raises(ApiError, match='already registered'): Guest(h).sign_up('Lan', 'Lan@12345', 'ANDREW@Gmail.com', '0933000111')
    assert Guest(h).sign_in('  ANDREW@GMAIL.COM ', 'Andrew@123')
    Guest(h).sign_up('Lan', 'Lan@12345', 'Lan.Tran@Example.COM', '0933000111'); assert row(h.users, 'lan.tran@example.com', 'email')
def test_old_database_is_upgraded_to_one_spelling_and_new_columns(tmp_path, monkeypatch):
    old = str(tmp_path / 'old.db'); db = sqlite3.connect(old)                                    # a database made before this version
    db.executescript("create table users(id integer primary key,name,email unique,phone,pw,role default 'customer',locked int default 0,fails int default 0,idcard,address,dob,sex);"
                     "insert into users(name,email,phone,pw) values('A','ANDREW@Gmail.com','+84911111111','x'),('B','b@b.com','0911111111','x');"); db.commit(); db.close()
    monkeypatch.setattr(Config, 'DB', old); app.hotel.db.setup(); db = sqlite3.connect(old)
    assert {r[1] for r in db.execute('pragma table_info(users)')} >= {'lock_until', 'reset_hash', 'reset_exp'}
    assert db.execute("select email, phone from users where name='A'").fetchone() == ('andrew@gmail.com', '+84911111111')      # e-mail lower-cased; the phone is left alone because account B already has 0911111111

# 5 ── temporary lock after wrong passwords ──────────────────────────────────────
def test_wrong_password_tells_how_many_attempts_are_left(h):
    with pytest.raises(ApiError, match=r'attempt 1 of 5\). After 4 more') : customer(h, pw='bad')
def test_account_is_locked_for_15_minutes_after_5_wrong_passwords(h):
    for _ in range(4):
        with pytest.raises(ApiError, match='Wrong email or password'): customer(h, pw='bad')
    with pytest.raises(ApiError, match='locked for 15 minutes'): customer(h, pw='bad')
    with pytest.raises(ApiError, match='temporarily locked'): customer(h)                       # even the right password is refused while locked
    h.users.set(ANDREW, {'lock_until': '2000-01-01T00:00:00'}); assert customer(h); assert row(h.users, ANDREW)['fails'] == 0
def test_a_good_login_resets_the_counter(h):
    for _ in range(3):
        with pytest.raises(ApiError): customer(h, pw='bad')
    customer(h)
    with pytest.raises(ApiError, match='attempt 1 of 5'): customer(h, pw='bad')
def test_locked_login_stays_on_the_login_page_and_keeps_the_email(client):
    for _ in range(5): login(client, pw='bad')
    r = client.post('/login', data={'email': 'andrew@gmail.com', 'pw': 'Andrew@123'}, headers={'Referer': '/login'}, follow_redirects=True)
    assert r.request.path == '/login' and b'temporarily locked' in r.data and b'value="andrew@gmail.com"' in r.data

# 6 ── forgot password = e-mailed one-time link ──────────────────────────────────
def test_reset_link_is_single_use_and_only_a_hash_is_stored(h):
    token = reset_link(h); u = row(h.users, ANDREW); assert token not in str(u.values()) and u['reset_hash']
    h.auth.reset_with_token(token, 'Brand@New1', 'Brand@New1'); assert customer(h, pw='Brand@New1')
    with pytest.raises(ApiError, match='not valid any more') as e: h.auth.reset_with_token(token, 'Other@New1', 'Other@New1')
    assert e.value.code == 410
def test_reset_link_expires(h):
    token = reset_link(h); h.users.set(ANDREW, {'reset_exp': '2000-01-01T00:00:00'})
    with pytest.raises(ApiError, match='not valid any more'): h.auth.user_for_token(token)
def test_reset_link_needs_a_strong_password_and_stays_valid(h):
    token = reset_link(h)
    with pytest.raises(ApiError, match='New password must') as e: h.auth.reset_with_token(token, 'weak', 'weak')
    assert {'new', 'new2'} <= set(e.value.fields)
    with pytest.raises(ApiError, match='confirmation does not match'): h.auth.reset_with_token(token, 'Brand@New1', 'Brand@New2')
    assert h.auth.user_for_token(token)
def test_reset_link_cannot_be_requested_again_at_once(h):
    reset_link(h)
    with pytest.raises(ApiError, match='just sent'): reset_link(h)
def test_reset_unlocks_a_temporarily_locked_account(h):
    for _ in range(5):
        with pytest.raises(ApiError): customer(h, pw='bad')
    h.auth.reset_with_token(reset_link(h), 'Brand@New1', 'Brand@New1'); assert customer(h, pw='Brand@New1')
def test_reset_pages_in_the_browser(client):
    client.post('/forgot', data={'email': 'andrew@gmail.com'}); mail = open(Config.MAIL_LOG, encoding='utf8').read()
    assert 'Andrew@123' not in mail; token = re.search(r'/reset/([\w-]+)', mail).group(1)           # the e-mail carries a link, never a password
    assert b'Choose a new password' in client.get('/reset/' + token).data
    r = client.post('/reset/' + token, data={'new': 'Brand@New1', 'new2': 'Brand@New1'}, follow_redirects=True); assert b'Your password has been changed' in r.data
    r = client.get('/reset/' + token, follow_redirects=True); assert r.request.path == '/forgot' and b'not valid any more' in r.data

# 7 ── CSRF ──────────────────────────────────────────────────────────────────────
def test_post_without_token_is_refused(client):
    with csrf_checked():
        r = client.post('/login', data={'email': 'andrew@gmail.com', 'pw': 'Andrew@123'}, follow_redirects=True)
        assert b'could not be verified' in r.data and b'Sign Out' not in r.data and client.get('/profile').status_code in (302, 401)
def test_post_with_a_wrong_token_is_refused(client):
    with csrf_checked():
        client.get('/login'); r = client.post('/login', data={'email': 'andrew@gmail.com', 'pw': 'Andrew@123', 'csrf': 'forged'}, follow_redirects=True)
        assert b'could not be verified' in r.data
def test_post_with_the_page_token_works(client):
    with csrf_checked():
        token = re.search(rb'name="csrf" value="([^"]+)"', client.get('/login').data).group(1).decode()
        assert client.post('/login', data={'email': 'andrew@gmail.com', 'pw': 'Andrew@123', 'csrf': token}).status_code == 302 and client.get('/profile').status_code == 200
def test_every_post_form_carries_the_token():
    for f in glob.glob(os.path.join(os.path.dirname(__file__), '..', 'templates', '**', '*.html'), recursive=True):
        for form in re.findall(r'<form\b[^>]*method="post"[^>]*>.{0,40}', open(f, encoding='utf8').read(), re.S): assert 'csrf_field()' in form, f

# 8 ── no built-in passwords, safe secret key ───────────────────────────────────
def test_admin_password_rules(monkeypatch):
    monkeypatch.delenv('DEMO', raising=False); monkeypatch.delenv('ADMIN_PASSWORD', raising=False)
    pw, generated = Config.admin_password(); assert generated and pw != 'Admin@123' and Config.PW.match(pw) and Config.admin_password()[0] != pw
    monkeypatch.setenv('ADMIN_PASSWORD', 'Prod@Pass123'); assert Config.admin_password() == ('Prod@Pass123', False)
    monkeypatch.setenv('ADMIN_PASSWORD', 'weak')
    with pytest.raises(RuntimeError, match='too weak'): Config.admin_password()
    monkeypatch.delenv('ADMIN_PASSWORD'); monkeypatch.setenv('DEMO', '1'); assert Config.admin_password() == ('Admin@123', False)
def test_a_real_installation_has_no_demo_accounts_or_known_password(tmp_path, monkeypatch, h):
    monkeypatch.delenv('DEMO', raising=False); monkeypatch.setenv('ADMIN_PASSWORD', 'Prod@Pass123'); monkeypatch.setattr(Config, 'DB', str(tmp_path / 'real.db')); app.hotel.db.setup()
    with app.A.test_request_context():
        assert [u['email'] for u in app.hotel.db.q('select email from users')] == ['admin@hotel.com'] and app.hotel.db.q('select 1 from rooms') == []
        assert Guest(app.hotel).sign_in('admin@hotel.com', 'Prod@Pass123')
        with pytest.raises(ApiError): Guest(app.hotel).sign_in('admin@hotel.com', 'Admin@123')
def test_secret_key_is_random_stored_privately_and_reused(tmp_path, monkeypatch):
    monkeypatch.delenv('SECRET', raising=False); monkeypatch.setattr(config, 'BASE', str(tmp_path))
    key = Config.secret(); assert len(key) >= 48 and Config.secret() == key and key != Config.secret.__doc__
    if os.name == 'posix': assert os.stat(tmp_path / 'secret.key').st_mode & 0o777 == 0o600
    monkeypatch.setenv('SECRET', 'from-environment'); assert Config.secret() == 'from-environment'
def test_session_is_renewed_at_sign_in(client):
    with client.session_transaction() as s: s['junk'] = 'planted before sign-in'                 # whatever an attacker put into the old session must not survive sign-in
    client.post('/login', data={'email': 'andrew@gmail.com', 'pw': 'Andrew@123'})
    with client.session_transaction() as s: assert s.get('u') == ANDREW and 'junk' not in s
