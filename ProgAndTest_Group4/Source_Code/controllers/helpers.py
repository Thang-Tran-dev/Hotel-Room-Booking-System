"""Small helpers shared by all controllers: login checks, image upload, QR code, template filters, error handling."""
import hmac, os, random, secrets, string
from urllib.parse import urlparse
from flask import current_app, flash, redirect, request, session, url_for
from markupsafe import Markup
from config import Config, ApiError
from rules import latest_birth_date
from models.actors import Customer, Admin

def hotel(): return current_app.hotel                    # the object that wires repositories + services (see app.py)
def current_user(): return hotel().auth.current()
def require_login(): return hotel().auth.require()
def require_admin(): return hotel().auth.require(admin=True)
def current_customer(): return Customer(hotel(), require_login())      # the signed-in customer as a Customer object
def current_admin(): return Admin(hotel(), require_admin())            # the signed-in admin as an Admin object
def done(msg='Done', to=None):
    """Green message + go back (used by admin forms)."""
    flash(msg, 'ok'); return redirect(to or request.referrer or url_for('admin.bookings'))

def save_image(file_storage):
    """Save an uploaded image into static/uploads and return its path ('uploads/xxx.png'), or None if no file was chosen."""
    if not file_storage or not file_storage.filename: return None
    ext = os.path.splitext(file_storage.filename)[1].lower()
    if ext not in Config.IMAGES: raise ApiError('Please choose an image file (png, jpg, gif or webp).')
    folder = os.path.join(current_app.root_path, 'static', 'uploads'); os.makedirs(folder, exist_ok=True)
    name = ''.join(random.choices(string.ascii_lowercase + string.digits, k=12)) + ext
    file_storage.save(os.path.join(folder, name)); return 'uploads/' + name

def save_images(files, limit=None):
    """Save several uploaded images (the review form) and return their paths joined by commas ('uploads/a.png,uploads/b.jpg'), or None if nothing was chosen."""
    files = [f for f in files if f and f.filename]; limit = limit or Config.REVIEW_IMAGES
    if len(files) > limit: raise ApiError(f'You can add up to {limit} images. Please choose {limit} images or fewer and submit again.')
    if any(os.path.splitext(f.filename)[1].lower() not in Config.IMAGES for f in files): raise ApiError('Please choose image files only (png, jpg, gif or webp) and submit again.')   # check all first, so nothing is half-saved
    return ','.join(save_image(f) for f in files) or None

def qr_svg(text):
    """QR code as inline SVG (needs the small pure-Python package `segno`); returns None if it is not installed."""
    try: import segno
    except ImportError: return None
    return Markup(segno.make(text, error='m').svg_inline(scale=5, border=1))

def money(x):
    s = f'{float(x or 0):.2f}'; return '$' + (s[:-3] if s.endswith('.00') else s)

def room_image(path):
    path = path or 'r1.jpg'; return url_for('static', filename=path if path.startswith('uploads/') else 'images/' + path)

SECRET_FIELDS = {'pw', 'pw2', 'old', 'new', 'new2', 'number', 'expiry', 'cvv', 'next', 'csrf'}      # never remembered: passwords and card details

def keep_form(back, wrong):
    """After a mistake, remember what the person typed (except SECRET_FIELDS) and empty only the boxes in `wrong`.
    The page we go back to shows it again through v('box name', default) – see setup_web()."""
    data, size = {}, 0
    for k, val in request.form.items():
        if k in SECRET_FIELDS: continue
        val = '' if k in wrong else val[:1000]; size += len(val)
        if size > 2500: break                                   # the session lives in a cookie (about 4 KB)
        data[k] = val
    session['old'] = dict(path=urlparse(back).path, data=data)

def csrf_token():
    """One random token per browser session. Every POST form carries it in a hidden box; a request without it (for example sent by another web site) is refused."""
    if 'csrf' not in session: session['csrf'] = secrets.token_urlsafe(32)
    return session['csrf']

def setup_web(app):
    """Register Jinja filters, values available in every template, and the single error handler."""
    import datetime as dt
    app.add_template_filter(money, 'money'); app.add_template_filter(room_image, 'room_image')
    app.add_template_global(lambda: Markup(f'<input type="hidden" name="csrf" value="{csrf_token()}">'), 'csrf_field')
    @app.before_request
    def check_csrf():
        if request.method in ('POST', 'PUT', 'PATCH', 'DELETE') and app.config.get('CSRF_ENABLED', True):
            if not hmac.compare_digest(request.form.get('csrf', ''), session.get('csrf', '\0')):
                raise ApiError('This page has expired or the request could not be verified. The page was reloaded: please check your information and send it again.')
    @app.context_processor
    def common():
        u = current_user(); t = dt.date.today(); old = session.pop('old', None) or {}
        typed = old.get('data', {}) if old.get('path') == request.path else {}       # what the person typed before the mistake (only for the page we came back to)
        return {'user': dict(u) if u else None, 'today': t.isoformat(), 'tomorrow': (t + dt.timedelta(1)).isoformat(), 'adult_max': latest_birth_date().isoformat(),
                'v': lambda name, default='': typed[name] if name in typed else ('' if default is None else default)}
    @app.errorhandler(ApiError)
    def show_error(e):
        flash(e.msg, 'error')
        if e.code == 401:
            back = urlparse(request.referrer or '').path if request.method == 'POST' else request.full_path.rstrip('?')
            return redirect(url_for('guest.login', next=back or ''))
        if e.code == 403: return redirect(url_for('guest.home'))
        back = request.referrer or url_for('guest.home')
        if request.method == 'POST': keep_form(back, e.fields)
        return redirect(back)
