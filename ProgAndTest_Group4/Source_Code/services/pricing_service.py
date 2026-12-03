"""Price calculation: nights × price + services − vouchers + VAT, deposit 30 %."""
import datetime as dt
from config import Config, ApiError
from models.booking import Voucher

class PricingService:
    def __init__(self, rooms, services, vouchers): self.rooms, self.services, self.vouchers = rooms, services, vouchers
    def quote(self, rid, cin, cout, svc, codes, extra=0):
        r = self.rooms.get(rid, 'id')
        try: n = (dt.date.fromisoformat(cout) - dt.date.fromisoformat(cin)).days
        except (TypeError, ValueError): raise ApiError('Please choose a valid check-in date and check-out date.', fields=('cin', 'cout'))
        if not r: raise ApiError('This room does not exist or was removed. Please go back to the room list and choose another room.', 404)
        if n < 1: raise ApiError('Check-out must be after check-in. Please choose a check-out date at least 1 day after the check-in date.', fields=('cout',))
        s = sum(x['price'] for x in self.services.all() if x['code'] in svc); base = r['price'] * n; pc = 0
        for c in codes:
            v = self.vouchers.get(c)
            if not v or not Voucher.from_row(v).is_valid(): raise ApiError(f'Voucher {c} is invalid or expired. Please check the code you typed (letters and numbers, no spaces), or try another voucher.', fields=('voucher',))
            pc += v['pct']
        disc = round((base + s) * min(pc, 100) / 100, 2); vat = round((base + s - disc) * Config.VAT, 2); tot = round(base + s - disc + vat + extra, 2)
        return dict(nights=n, room=base, extra_service=s, discount=disc, vat=vat, total=tot, deposit=round(tot * Config.DEPOSIT, 2), remaining=round(tot * (1 - Config.DEPOSIT), 2))
