"""Person 1 – Accounts: register, login, logout, reset / change password, profile.   Run:  pytest tests/test_p1_accounts.py -v"""
import pytest
from config import ApiError
from models.actors import Guest
from models.account import Account
from helpers import customer, admin, login, d
from rules import latest_birth_date

def test_register_success(h): assert Guest(h).sign_up('Lan', 'Lan@12345', 'lan@b.com', '0912345678') is True
def test_register_weak_password(h):
    with pytest.raises(ApiError, match='Password must'): Guest(h).sign_up('Lan', 'abc', 'lan@b.com', '0912345678')
def test_register_password_mismatch(h):
    with pytest.raises(ApiError, match='do not match'): Guest(h).sign_up('Lan', 'Lan@12345', 'lan@b.com', '0912345678', confirm='Lan@1234x')
def test_register_duplicate_email(h):
    with pytest.raises(ApiError, match='already registered'): Guest(h).sign_up('A', 'Lan@12345', 'andrew@gmail.com', '0912345678')
def test_login_success(h): assert customer(h).account.full_name == 'Andrew'
def test_login_returns_admin_actor(h): assert admin(h).admin_id == 1
def test_login_wrong_password(h):
    with pytest.raises(ApiError, match='Wrong email or password'): customer(h, pw='x')
def test_login_unknown_email(h):
    with pytest.raises(ApiError): customer(h, email='no@x.com')
def test_login_locked_account(h):
    admin(h).manage_user('lock', user_id=2)
    with pytest.raises(ApiError, match='locked'): customer(h)
def test_logout(h): c = customer(h); c.account.logout(); assert h.auth.current() is None
def test_reset_password_unknown_email(h):
    with pytest.raises(ApiError): Account().reset_password('no@x.com')
def test_reset_password_success(h):
    sent = []; assert Account().reset_password('andrew@gmail.com', lambda token: sent.append(token) or 'link') is True
    assert customer(h)                                          # asking for a link does NOT change the password: only opening the link does
    h.auth.reset_with_token(sent[0], 'Brand@New1', 'Brand@New1')
    with pytest.raises(ApiError): customer(h)
    assert customer(h, pw='Brand@New1')
def test_change_password_success(h): assert customer(h).account.change_password('Andrew@123', 'New@12345') is True
def test_change_password_wrong_old(h):
    with pytest.raises(ApiError, match='Old password'): customer(h).account.change_password('bad', 'New@12345')
def test_change_password_weak_new(h):
    with pytest.raises(ApiError): customer(h).account.change_password('Andrew@123', 'weak')
def test_update_profile(h): assert customer(h).update_profile('Andrew N', '0911111111', '079099001234', 'Da Nang', 'Male', '1999-01-02')['dob'] == '1999-01-02'
def test_update_profile_invalid_phone(h):
    with pytest.raises(ApiError): customer(h).update_profile('A', '12', '', '', '', '')
def test_private_pages_redirect_to_login(client):
    for u in ('/my', '/profile', '/password', '/booking', '/admin/bookings'): r = client.get(u); assert r.status_code == 302 and '/login' in r.headers['Location']
def test_wrong_login_shows_error_message(client):
    r = client.post('/login', data={'email': 'andrew@gmail.com', 'pw': 'bad'}, headers={'Referer': '/login'}, follow_redirects=True); assert b'Wrong email or password' in r.data
def test_signup_then_login(client):
    client.post('/signup', data={'name': 'Lan', 'email': 'lan@b.com', 'phone': '0912345678', 'pw': 'Lan@12345', 'pw2': 'Lan@12345'}); assert login(client, 'lan@b.com', 'Lan@12345').status_code == 302

def test_register_password_message_names_every_missing_part(h):
    with pytest.raises(ApiError) as e: Guest(h).sign_up('Lan', 'abcdefgh', 'lan@b.com', '0912345678')
    assert all(x in e.value.msg for x in ('uppercase letter', 'digit', 'special character')) and 'lowercase letter (a-z), a digit (0-9)' in e.value.msg and 'still missing: an uppercase letter (A-Z), a digit (0-9), a special character' in e.value.msg
def test_register_duplicate_phone(h):
    with pytest.raises(ApiError, match='already belongs to another account') as e: Guest(h).sign_up('Lan', 'Lan@12345', 'lan@b.com', '0911111111')
    assert e.value.fields == ('phone',)
def test_register_reports_all_mistakes_at_once(h):
    with pytest.raises(ApiError) as e: Guest(h).sign_up('', 'abc', 'bad-email', '12')
    assert e.value.msg.count('(') >= 4 and {'name', 'email', 'phone', 'pw'} <= set(e.value.fields)
def test_signup_error_keeps_data_and_empties_only_wrong_boxes(client):
    r = client.post('/signup', data={'email': 'lan@b.com', 'name': 'Lan Nguyen', 'phone': '12', 'pw': 'abc', 'pw2': 'abc'}, headers={'Referer': '/signup'}, follow_redirects=True)
    assert b'value="lan@b.com"' in r.data and b'value="Lan Nguyen"' in r.data and b'name="phone" value=""' in r.data and b'abc' not in r.data.replace(b'abc.', b'')
def test_profile_rejects_phone_or_idcard_of_another_account(h):
    c = customer(h)
    with pytest.raises(ApiError, match='phone number already belongs'): c.update_profile('A', '0900000000', '', '', '', '')
    h.users.set(1, {'idcard': '079099009999'})
    with pytest.raises(ApiError, match='already belongs') as e: c.update_profile('A', '0911111111', '079099009999', '', '', '')
    assert e.value.fields == ('idcard',)
def test_profile_must_be_at_least_18(h):
    c = customer(h)
    with pytest.raises(ApiError, match='at least 18') as e: c.update_profile('A', '0911111111', '', '', '', d(-365 * 17))
    assert e.value.fields == ('dob',) and latest_birth_date().isoformat() in e.value.msg
    assert c.update_profile('A', '0911111111', '', '', '', latest_birth_date().isoformat())
def test_profile_error_keeps_data(client):
    login(client); r = client.post('/profile', data={'name': 'New Name', 'phone': '0900000000', 'idcard': '', 'address': 'Hue', 'dob': '1999-01-02', 'sex': 'Male'}, headers={'Referer': '/profile'}, follow_redirects=True)
    assert b'value="New Name"' in r.data and b'value="Hue"' in r.data and b'name="phone" value=""' in r.data
