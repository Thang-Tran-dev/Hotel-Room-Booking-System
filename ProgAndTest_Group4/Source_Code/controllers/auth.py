"""Sign in, sign up, forgot password, logout."""
from flask import render_template, request, redirect, url_for, flash
from models.account import Account
from controllers.blueprints import guest_bp
from controllers.helpers import hotel
from config import ApiError, Config
from models.actors import Guest

@guest_bp.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'GET': return render_template('auth/login.html')
    f = request.form; who = Guest(hotel()).sign_in(f.get('email'), f.get('pw'), bool(f.get('remember')))
    nxt = f.get('next') or ''
    if nxt.startswith('/') and not nxt.startswith('//'): return redirect(nxt)
    return redirect(url_for('admin.bookings') if who.user['role'] == 'admin' else url_for('guest.home'))

@guest_bp.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'GET': return render_template('auth/signup.html')
    f = request.form; Guest(hotel()).sign_up(f.get('name'), f.get('pw'), f.get('email'), f.get('phone'), f.get('pw2'))
    flash('Registration successful! Please sign in.', 'ok'); return redirect(url_for('guest.login'))

@guest_bp.route('/forgot', methods=['GET', 'POST'])
def forgot():
    if request.method == 'GET': return render_template('auth/forgot.html')
    Account().reset_password(request.form.get('email'), lambda token: url_for('guest.reset', token=token, _external=True))
    flash(f'A link to choose a new password has been sent to your email (see emails.log). It works once and expires in {Config.RESET_MIN} minutes.', 'ok')
    return redirect(url_for('guest.login'))

@guest_bp.route('/reset/<token>', methods=['GET', 'POST'])
def reset(token):
    """The page opened from the e-mailed link: the password changes here, and only here."""
    try:
        if request.method == 'GET': hotel().auth.user_for_token(token); return render_template('auth/reset.html')
        f = request.form; hotel().auth.reset_with_token(token, f.get('new'), f.get('new2'))
    except ApiError as e:
        if e.code != 410: raise
        flash(e.msg, 'error'); return redirect(url_for('guest.forgot'))                 # link used up or expired → ask for a new one
    flash('Your password has been changed. Please sign in with the new password.', 'ok'); return redirect(url_for('guest.login'))

@guest_bp.post('/logout')
def logout(): Account().logout(); return redirect(url_for('guest.home'))
