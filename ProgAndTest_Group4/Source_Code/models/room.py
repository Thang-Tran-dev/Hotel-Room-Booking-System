"""Room, RoomType, Service entities + their repositories."""
import datetime as dt
from config import ApiError, today
from models.base import Entity, Repository

class RoomType(Entity): FIELDS = {'type_id': 'type_id', 'type_name': 'type_name', 'description': 'description'}

class Service(Entity): FIELDS = {'service_id': 'code', 'service_name': 'name', 'service_price': 'price', 'description': 'descr'}

class Room(Entity):
    FIELDS = {'room_id': 'id', 'room_number': 'code', 'type_id': 'type', 'price_per_night': 'price', 'capacity': 'cap', 'area': 'area', 'description': 'descr', 'image': 'img'}
    def get_room_detail(self): return self.ctx.room_svc.detail(self.room_number, None)
    def is_available(self, check_in_date=None, check_out_date=None):
        import datetime as dt
        a, b = check_in_date or today().isoformat(), check_out_date or (today() + dt.timedelta(1)).isoformat()
        return not self.ctx.bookings.busy(self.room_id, a, b)

class ServiceRepo(Repository): table, key, cols = 'services', 'code', ('code', 'name', 'price', 'descr')

class RoomRepo(Repository):
    table, key, cols = 'rooms', 'code', ('code', 'type', 'price', 'area', 'cap', 'descr', 'img', 'svc')
    def validate(self, d):
        super().validate(d)
        if not self.db.q('select 1 from roomtypes where type_id=?', (d.get('type'),), True): raise ApiError('Unknown room type. Please choose one from the "Room Type" list (to use a new type, add it first with "+ Add room type").', fields=('type',))
    def rating(self, rid):
        r = self.db.q('select avg(stars) a,count(*) c from reviews where rid=?', (rid,), True); return (round(r['a'], 1) if r['a'] else 0), r['c']
    def active_bookings(self, code):
        """Bookings that still hold this room (pending, confirmed or checked-in)."""
        return self.db.q("select b.code, b.status, b.cin, b.cout from bookings b join rooms r on r.id=b.rid where r.code=? and b.status in('pending','confirmed','checkedin') order by b.cin", (code,))
    def remove(self, v):
        busy = self.active_bookings(v)
        if busy:
            shown = '; '.join(f"{b['code']} ({b['status']}, {b['cin']} → {b['cout']})" for b in busy[:3]) + (f' and {len(busy) - 3} more' if len(busy) > 3 else '')
            raise ApiError(f'Cannot delete room {v}: it is currently booked by {len(busy)} booking(s) – {shown}')
        super().remove(v)

class RoomTypeRepo(Repository):
    table, key, cols = 'roomtypes', 'type_id', ('type_id', 'type_name', 'description')
    def validate(self, d):
        super().validate(d)
        if not (d.get('type_name') or '').strip(): raise ApiError('Please fill in the type name as well (for example Family).', fields=('type_name',))
    def remove(self, v):
        n = len(self.db.q('select 1 from rooms where type=?', (v,)))
        if n: raise ApiError(f'Room type {v} is in use by {n} room(s), so it cannot be deleted. Please change the type of those rooms (or delete them) first.')
        super().remove(v)
