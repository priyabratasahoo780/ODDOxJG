# -*- coding: utf-8 -*-
import base64
from datetime import date, datetime
import pytz
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError

_MAX_PHOTO_BYTES = 5 * 1024 * 1024
_ALLOWED_PRIORITIES = {'normal', 'special_care', 'urgent'}
_ALLOWED_SOURCES = {'phone', 'walk_in', 'whatsapp', 'website'}
_ALLOWED_STATES = {'scheduled', 'checked_in', 'in_progress', 'waiting_owner', 'completed', 'cancelled'}


def _is_valid_image_bytes(raw):
    if not raw or len(raw) < 12:
        return False
    if raw.startswith(b'\xff\xd8\xff'):
        return True  # JPEG
    if raw.startswith(b'\x89PNG\r\n\x1a\n'):
        return True  # PNG
    if raw.startswith((b'GIF87a', b'GIF89a')):
        return True  # GIF
    if raw[:4] == b'RIFF' and raw[8:12] == b'WEBP':
        return True  # WEBP
    return False


class PawcareGroomingServiceApi(models.AbstractModel):
    _name = 'pawcare.grooming.service.api'
    _description = 'PawCare Grooming Management 2-Page ORM Service'

    def _get_tz(self):
        tz_name = self.env.user.tz or self.env.context.get('tz') or 'Asia/Kolkata'
        try:
            return pytz.timezone(tz_name)
        except Exception:
            return pytz.timezone('Asia/Kolkata')

    def _local_today(self):
        return datetime.now(self._get_tz()).date()

    def _to_local(self, utc_dt):
        if not utc_dt:
            return '', '', ''
        local_dt = pytz.utc.localize(utc_dt).astimezone(self._get_tz())
        return local_dt.strftime('%Y-%m-%d'), local_dt.strftime('%H:%M'), local_dt.strftime('%I:%M %p')

    def _to_utc(self, date_str, time_str):
        try:
            naive = datetime.strptime(f'{str(date_str).strip()} {str(time_str).strip()}', '%Y-%m-%d %H:%M')
        except Exception:
            raise ValidationError(_('Invalid date or time format. Expected YYYY-MM-DD and HH:MM.'))
        return self._get_tz().localize(naive).astimezone(pytz.utc).replace(tzinfo=None)

    def _safe_int(self, val, label='value'):
        if val in (None, False, '', 'all'):
            return 0
        try:
            return int(val)
        except (ValueError, TypeError):
            raise ValidationError(_('Invalid numeric %(label)s.', label=label))

    def _safe_date(self, val, label='date'):
        if not val:
            return False
        if isinstance(val, date):
            return val
        try:
            d = fields.Date.from_string(str(val).strip())
        except Exception:
            raise ValidationError(_('Invalid %(label)s format. Expected YYYY-MM-DD.', label=label))
        if not d:
            raise ValidationError(_('Invalid %(label)s format. Expected YYYY-MM-DD.', label=label))
        return d

    def _is_manager_or_admin(self):
        user = self.env.user
        return (
            self.env.su
            or user.has_group('pawcare_core.group_pawcare_admin')
            or user.has_group('pawcare_core.group_pawcare_manager')
        )

    def _can_complete(self):
        return (
            self._is_manager_or_admin()
            or self.env.user.has_group('pawcare_core.group_pawcare_groomer')
        )

    def _can_write(self):
        return (
            self._can_complete()
            or self.env.user.has_group('pawcare_core.group_pawcare_front_desk')
        )

    def _can_read(self):
        return (
            self._can_write()
            or self.env.user.has_group('pawcare_core.group_pawcare_vet')
        )

    def _can_bill(self):
        return (
            self._is_manager_or_admin()
            or self.env.user.has_group('pawcare_core.group_pawcare_front_desk')
        )

    def _check_read_access(self):
        if not self._can_read():
            raise AccessError(_('You are not authorized to access Grooming Management records.'))

    def _check_write_access(self):
        if not self._can_write():
            raise AccessError(_('You are not authorized to create or modify grooming bookings.'))

    def _check_groomer_access(self):
        if not self._can_complete():
            raise AccessError(_('Only authorized Groomers or Clinic Managers can perform this grooming action.'))

    def _serialize(self, g):
        d_str, t24, tlbl = self._to_local(g.scheduled_datetime)
        state_map = dict(g._fields['state'].selection)
        prio_map = dict(g._fields['priority'].selection)
        service_names = [sl.service_id.name for sl in g.service_line_ids]
        return {
            'id': g.id,
            'name': g.name,
            'pet_id': g.pet_id.id,
            'pet_name': g.pet_id.name,
            'pet_species': g.pet_id.species or 'dog',
            'pet_breed': g.pet_id.breed or '',
            'pet_age': g.pet_id.age_display or 'Unknown',
            'pet_weight': g.pet_id.weight or 0.0,
            'pet_temperament': g.pet_id.temperament or 'calm',
            'pet_allergies': g.pet_id.allergies or '',
            'pet_conditions': g.pet_id.medical_conditions or '',
            'pet_special_care': g.pet_id.special_care_instructions or '',
            'pet_has_image': bool(g.pet_id.image_128),
            'partner_id': g.partner_id.id,
            'partner_name': g.partner_id.name,
            'partner_phone': g.partner_id.phone or '',
            'groomer_id': g.groomer_id.id,
            'groomer_name': g.groomer_id.name,
            'groomer_senior': bool(g.groomer_id.is_senior),
            'bay_id': g.bay_id.id,
            'bay_name': g.bay_id.name,
            'bay_status': g.bay_id.status or 'available',
            'date_str': d_str,
            'start_time': t24,
            'time_label': tlbl,
            'duration_minutes': g.duration_minutes or 60,
            'price': round(g.price or 0.0, 2),
            'service_summary': ', '.join(service_names) if service_names else 'Full Grooming Session',
            'service_ids': g.service_line_ids.mapped('service_id').ids,
            'priority': g.priority or 'normal',
            'priority_label': prio_map.get(g.priority or 'normal', 'Normal'),
            'booking_source': g.booking_source or 'phone',
            'special_instructions': g.special_instructions or '',
            'notes': g.notes or '',
            'next_recommended_date': str(g.next_recommended_date) if g.next_recommended_date else '',
            'has_before_photo': bool(g.before_photo),
            'has_after_photo': bool(g.after_photo),
            'invoice_id': g.invoice_id.id or False,
            'invoice_name': g.invoice_id.name or '',
            'invoice_state': g.invoice_id.state if g.invoice_id else '',
            'invoice_payment_state': g.invoice_id.payment_state if g.invoice_id else '',
            'state': g.state,
            'state_label': state_map.get(g.state, g.state),
        }

    @api.model
    def get_meta(self):
        self._check_read_access()
        pets = self.env['pawcare.pet'].search([('active', '=', True)], order='name')
        groomers = self.env['pawcare.staff'].search([('role', '=', 'groomer'), ('active', '=', True)], order='is_senior desc, name')
        bays = self.env['pawcare.room'].search([('room_type', '=', 'grooming'), ('active', '=', True)], order='name')
        catalog = self.env['pawcare.grooming.service'].search([('active', '=', True)], order='price, name')
        return {
            'today': str(self._local_today()),
            'can_complete': self._can_complete(),
            'can_write': self._can_write(),
            'can_bill': self._can_bill(),
            'pets': [{
                'id': p.id,
                'name': p.name,
                'species': p.species,
                'temperament': p.temperament,
                'partner_name': p.partner_id.name,
            } for p in pets],
            'groomers': [{
                'id': g.id,
                'name': g.name,
                'is_senior': bool(g.is_senior),
                'is_available': bool(g.is_available),
                'work_start': g.work_start_hour,
                'work_end': g.work_end_hour,
            } for g in groomers],
            'bays': [{
                'id': b.id,
                'name': b.name,
                'status': b.status or 'available',
            } for b in bays],
            'catalog': [{
                'id': c.id,
                'name': c.name,
                'price': c.price,
                'duration': c.duration_minutes,
            } for c in catalog],
        }

    @api.model
    def get_schedule_data(
        self,
        anchor_date='',
        view_mode='list',
        search='',
        date_from='',
        date_to='',
        groomer_id='all',
        service_id='all',
        state='all',
        priority='all',
    ):
        self._check_read_access()
        Grooming = self.env['pawcare.grooming']
        today = self._local_today()
        today_start = self._to_utc(str(today), '00:00')
        today_end = self._to_utc(str(today), '23:59')

        all_recs = Grooming.search([])
        kpis = {
            'total': len(all_recs),
            'today': len(all_recs.filtered(lambda g: g.scheduled_datetime and today_start <= g.scheduled_datetime <= today_end)),
            'in_progress': len(all_recs.filtered(lambda g: g.state in ('checked_in', 'in_progress', 'waiting_owner'))),
            'completed': len(all_recs.filtered(lambda g: g.state == 'completed')),
        }

        domain = []
        gid = self._safe_int(groomer_id, 'groomer ID')
        if gid:
            domain.append(('groomer_id', '=', gid))
        if state and state != 'all':
            if state not in _ALLOWED_STATES:
                raise ValidationError(_('Invalid status filter.'))
            domain.append(('state', '=', state))
        if priority and priority != 'all':
            if priority not in _ALLOWED_PRIORITIES:
                raise ValidationError(_('Invalid priority filter.'))
            domain.append(('priority', '=', priority))
        dt_from = self._safe_date(date_from, 'start date')
        dt_to = self._safe_date(date_to, 'end date')
        if dt_from and dt_to and dt_to < dt_from:
            raise ValidationError(_('End date cannot be earlier than start date.'))
        if dt_from:
            domain.append(('scheduled_datetime', '>=', self._to_utc(str(dt_from), '00:00')))
        if dt_to:
            domain.append(('scheduled_datetime', '<=', self._to_utc(str(dt_to), '23:59')))
        q = (search or '').strip()
        if q:
            domain += [
                '|', '|', '|',
                ('name', 'ilike', q),
                ('pet_id.name', 'ilike', q),
                ('partner_id.name', 'ilike', q),
                ('partner_id.phone', 'ilike', q),
            ]

        recs = Grooming.search(domain, order='scheduled_datetime asc')
        sid = self._safe_int(service_id, 'service ID')
        if sid:
            recs = recs.filtered(lambda g: sid in g.service_line_ids.mapped('service_id').ids)

        rows = [self._serialize(g) for g in recs]

        active_now = all_recs.filtered(lambda g: g.state == 'in_progress')
        meta = self.get_meta()
        groomer_avail = [{
            **gr,
            'busy': bool(active_now.filtered(lambda g, g_id=gr['id']: g.groomer_id.id == g_id)) or not gr['is_available'],
        } for gr in meta['groomers']]
        bay_avail = [{
            **b,
            'busy': bool(active_now.filtered(lambda g, b_id=b['id']: g.bay_id.id == b_id)) or b['status'] in ('occupied', 'cleaning', 'maintenance'),
            'maintenance': b['status'] == 'maintenance',
        } for b in meta['bays']]

        return {
            'kpis': kpis,
            'rows': rows,
            'groomer_avail': groomer_avail,
            'bay_avail': bay_avail,
            'meta': meta,
        }

    @api.model
    def get_detail_data(self, grooming_id):
        self._check_read_access()
        gid = self._safe_int(grooming_id, 'grooming booking ID')
        rec = self.env['pawcare.grooming'].browse(gid).exists()
        if not rec:
            raise UserError(_('Grooming booking not found.'))
        rec._ensure_checklist()
        history_recs = self.env['pawcare.grooming'].search([
            ('pet_id', '=', rec.pet_id.id),
            ('id', '!=', rec.id),
        ], order='scheduled_datetime desc', limit=5)
        checklist_items = [{
            'id': cl.id,
            'name': cl.name,
            'is_done': bool(cl.is_done),
            'done_at': fields.Datetime.to_string(cl.done_at)[:16] if cl.done_at else '',
            'done_by': cl.done_by_id.name or '',
            'notes': cl.notes or '',
        } for cl in rec.checklist_ids]
        return {
            'booking': self._serialize(rec),
            'checklist': checklist_items,
            'checklist_done': len([c for c in checklist_items if c['is_done']]),
            'checklist_total': len(checklist_items),
            'services': [{
                'service_id': sl.service_id.id,
                'name': sl.service_id.name,
                'quantity': sl.quantity,
                'unit_price': sl.unit_price,
                'duration_minutes': sl.duration_minutes,
                'subtotal': sl.subtotal,
            } for sl in rec.service_line_ids],
            'history': [{
                'id': h.id,
                'name': h.name,
                'date_str': self._to_local(h.scheduled_datetime)[0],
                'groomer_name': h.groomer_id.name,
                'state': h.state,
                'state_label': dict(h._fields['state'].selection).get(h.state, h.state),
                'price': round(h.price or 0.0, 2),
            } for h in history_recs],
            'meta': self.get_meta(),
        }

    @api.model
    def save_booking(self, vals, grooming_id=False):
        self._check_write_access()
        if not isinstance(vals, dict):
            raise ValidationError(_('Invalid grooming payload.'))

        Grooming = self.env['pawcare.grooming']
        existing = False
        if grooming_id:
            rec_id = self._safe_int(grooming_id, 'grooming booking ID')
            existing = Grooming.browse(rec_id).exists()
            if not existing:
                raise UserError(_('Grooming booking not found.'))
            if existing.state in ('completed', 'cancelled'):
                raise UserError(_('Grooming session %s is %s and cannot be modified.', existing.name, existing.state))

        pet_id = self._safe_int(vals.get('pet_id'), 'pet ID')
        groomer_id = self._safe_int(vals.get('groomer_id'), 'groomer ID')
        bay_id = self._safe_int(vals.get('bay_id'), 'grooming bay ID')
        date_str = (vals.get('date_str') or '').strip()
        start_time = (vals.get('start_time') or '10:00').strip()

        if not pet_id:
            raise ValidationError(_('Please select a pet.'))
        if not groomer_id:
            raise ValidationError(_('Please assign a groomer.'))
        if not bay_id:
            raise ValidationError(_('Please select a grooming bay.'))
        if not date_str:
            raise ValidationError(_('Booking date is required.'))

        pet = self.env['pawcare.pet'].browse(pet_id).exists()
        if not pet:
            raise UserError(_('Selected pet not found.'))
        if not existing and not pet.active:
            raise ValidationError(_('Cannot create a booking for an archived pet.'))

        groomer = self.env['pawcare.staff'].browse(groomer_id).exists()
        if not groomer or groomer.role != 'groomer' or not groomer.active:
            raise ValidationError(_('Selected groomer is invalid or inactive.'))

        bay = self.env['pawcare.room'].browse(bay_id).exists()
        if not bay or bay.room_type != 'grooming' or not bay.active:
            raise ValidationError(_('Selected grooming bay is invalid or inactive.'))
        if bay.status == 'maintenance':
            raise ValidationError(_('Grooming bay %s is currently under maintenance.', bay.name))

        priority = vals.get('priority') or 'normal'
        if priority not in _ALLOWED_PRIORITIES:
            raise ValidationError(_('Invalid priority value.'))
        booking_source = vals.get('booking_source') or 'phone'
        if booking_source not in _ALLOWED_SOURCES:
            raise ValidationError(_('Invalid booking source value.'))

        raw_service_ids = vals.get('service_ids') or []
        service_ids = [self._safe_int(x, 'service ID') for x in raw_service_ids if x]
        catalog = self.env['pawcare.grooming.service'].browse(service_ids).exists()

        # Derive price & duration strictly from catalogue (never blindly trust client prices)
        if catalog:
            total_price = sum(catalog.mapped('price'))
            total_dur = sum(catalog.mapped('duration_minutes'))
        else:
            default_product = self.env.ref('pawcare_core.product_service_grooming', raise_if_not_found=False)
            total_price = default_product.list_price if default_product else 0.0
            cfg_dur = int(self.env['ir.config_parameter'].sudo().get_param('pawcare.grooming_duration', default='60') or 60)
            total_dur = max(cfg_dur, 15)

        next_rec_dt = self._safe_date(vals.get('next_recommended_date'), 'next recommended date')

        clean = {
            'pet_id': pet.id,
            'partner_id': pet.partner_id.id,
            'groomer_id': groomer.id,
            'bay_id': bay.id,
            'scheduled_datetime': self._to_utc(date_str, start_time),
            'duration_minutes': max(total_dur, 15),
            'price': total_price,
            'priority': priority,
            'booking_source': booking_source,
            'special_instructions': (vals.get('special_instructions') or '').strip() or False,
            'notes': (vals.get('notes') or '').strip() or False,
            'next_recommended_date': next_rec_dt,
        }

        if existing:
            existing.write(clean)
            rec = existing
        else:
            rec = Grooming.create(clean)

        if catalog:
            rec.service_line_ids.unlink()
            Line = self.env['pawcare.grooming.service.line']
            for item in catalog:
                Line.create({
                    'grooming_id': rec.id,
                    'service_id': item.id,
                    'quantity': 1,
                    'unit_price': item.price,
                    'duration_minutes': item.duration_minutes,
                })

        return {'ok': True, 'booking': self._serialize(rec)}

    @api.model
    def toggle_checklist_item(self, line_id, is_done, notes=''):
        self._check_groomer_access()
        lid = self._safe_int(line_id, 'checklist line ID')
        line = self.env['pawcare.grooming.checklist.line'].browse(lid).exists()
        if not line:
            raise UserError(_('Checklist step not found.'))
        vals = {'is_done': bool(is_done), 'notes': (notes or '').strip() or False}
        line.write(vals)
        return {'ok': True}

    @api.model
    def upload_photo(self, grooming_id, slot, data_url):
        self._check_groomer_access()
        if slot not in ('before', 'after'):
            raise ValidationError(_('Invalid photo slot. Must be "before" or "after".'))
        gid = self._safe_int(grooming_id, 'grooming booking ID')
        rec = self.env['pawcare.grooming'].browse(gid).exists()
        if not rec:
            raise UserError(_('Grooming booking not found.'))
        if rec.state == 'cancelled':
            raise UserError(_('Cannot upload photos to a cancelled grooming session.'))
        if not data_url:
            raise ValidationError(_('No image data received.'))
        raw_b64 = data_url.split(',', 1)[1] if ',' in str(data_url) else str(data_url)
        try:
            raw = base64.b64decode(raw_b64, validate=True)
        except Exception:
            raise ValidationError(_('Invalid base64 image file.'))
        if len(raw) > _MAX_PHOTO_BYTES:
            raise ValidationError(_('Image must be under 5 MB.'))
        if not _is_valid_image_bytes(raw):
            raise ValidationError(_('Unsupported image type. Allowed formats: JPEG, PNG, GIF, WEBP.'))
        field = 'before_photo' if slot == 'before' else 'after_photo'
        rec.write({field: raw_b64})
        rec.message_post(body=_('%(slot)s photo updated by %(user)s.', slot=slot.capitalize(), user=self.env.user.name))
        return {'ok': True}

    @api.model
    def delete_photo(self, grooming_id, slot):
        self._check_groomer_access()
        if slot not in ('before', 'after'):
            raise ValidationError(_('Invalid photo slot.'))
        gid = self._safe_int(grooming_id, 'grooming booking ID')
        rec = self.env['pawcare.grooming'].browse(gid).exists()
        if not rec:
            raise UserError(_('Grooming booking not found.'))
        if rec.state in ('completed', 'cancelled'):
            raise UserError(_('Cannot delete photos from a %s grooming session.', rec.state))
        field = 'before_photo' if slot == 'before' else 'after_photo'
        rec.write({field: False})
        rec.message_post(body=_('%(slot)s photo removed by %(user)s.', slot=slot.capitalize(), user=self.env.user.name))
        return {'ok': True}

    @api.model
    def transition_state(self, grooming_id, target_state):
        self._check_write_access()
        if target_state not in _ALLOWED_STATES:
            raise ValidationError(_('Invalid grooming status.'))
        gid = self._safe_int(grooming_id, 'grooming booking ID')
        rec = self.env['pawcare.grooming'].browse(gid).exists()
        if not rec:
            raise UserError(_('Grooming booking not found.'))
        if target_state == 'completed':
            self._check_groomer_access()
            rec.action_complete()
        elif target_state == 'cancelled':
            rec.action_cancel()
        else:
            if target_state in ('in_progress', 'waiting_owner'):
                self._check_groomer_access()
            rec.write({'state': target_state})
        return {'ok': True}

    @api.model
    def create_invoice(self, grooming_id):
        if not self._can_bill():
            raise AccessError(_('Only Front Desk or Clinic Managers can generate grooming invoices.'))
        gid = self._safe_int(grooming_id, 'grooming booking ID')
        rec = self.env['pawcare.grooming'].browse(gid).exists()
        if not rec:
            raise UserError(_('Grooming booking not found.'))
        return rec.action_create_invoice()
