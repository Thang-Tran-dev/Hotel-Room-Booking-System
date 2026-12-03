import os, sys, tempfile, pytest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_tmp = tempfile.mkdtemp()                                                   # tests never touch the real hotel.db / emails.log
os.environ.update(DEMO='1', HOTEL_DB=os.path.join(_tmp, 'import.db'), MAIL_LOG=os.path.join(_tmp, 'emails.log'))    # DEMO=1 → demo customer + sample rooms exist
import config, app
app.A.config['CSRF_ENABLED'] = False                                        # forms are posted without a token here; tests/test_p7_hardening.py switches it on

def _fresh_database(tmp_path, monkeypatch):
    monkeypatch.setattr(config.Config, 'DB', str(tmp_path / 'test.db'))     # every test gets its own empty, seeded database
    monkeypatch.setattr(config.Config, 'MAIL_LOG', str(tmp_path / 'emails.log'))
    app.hotel.db.setup()

@pytest.fixture
def h(tmp_path, monkeypatch):
    """The `Hotel` object (repositories + services) inside a request context – for unit tests of actors / services."""
    _fresh_database(tmp_path, monkeypatch)
    with app.A.test_request_context(): yield app.hotel

@pytest.fixture
def client(tmp_path, monkeypatch):
    """A browser-like test client – for tests of the HTML pages."""
    _fresh_database(tmp_path, monkeypatch); return app.A.test_client()
