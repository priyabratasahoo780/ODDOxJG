# -*- coding: utf-8 -*-
import base64
import re
from datetime import date, datetime, timedelta
import pytz
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError

_MAX_PHOTO_BYTES = 5 * 1024 * 1024
_ALLOWED_BOOKING_STATES = {'draft', 'reserved', 'confirmed', 'checked_in', 'checked_out', 'cancelled'}
_ALLOWED_APPETITES = {'normal', 'reduced', 'none'}
_ALLOWED_ACTIVITY = {'active', 'calm', 'lethargic'}
_TASK_BOOL_FIELDS = {
    'morning_feeding',
    'afternoon_feeding',
    'evening_feeding',
    'morning_walk',
    'kennel_cleaned',
    'toilet_checked',
    'medication_given',
    'water_check',
}


def _is_valid_image_bytes(raw):
    if not raw or len(raw) < 12:
        return False
    if raw.startswith(b'\xff\xd8\xff'):
        return True
    if raw.startswith(b'\x89PNG\r\n\x1a\n'):
        return True
    if raw.startswith((b'GIF87a', b'GIF89a')):
        return True
    if raw[:4] == b'RIFF' and raw[8:12] == b'WEBP':
        return True
    return False


class PawcareBoardingServiceApi(models.AbstractModel):
    _name = 'pawcare.boarding.service.api'
    _description = 'PawCare Boarding & Kennel 3-Page ORM Service'

    def _local_today(self):
        tz_name = self.env.user.tz or self.env.context.get('tz') or 'Asia/Kolkata'
        try:
            tz = pytz.timezone(tz_name)
        except Exception:
            tz = pytz.timezone('Asia/Kolkata')
        return datetime.now(tz).date()

    def _is_manager(self):
        user = self.env.user
        return (
            self.env.su
            or user.has_group('pawcare_core.group_pawcare_admin')
            or user.has_group('pawcare_core.group_pawcare_manager')
        )

    def _can_manage_billing(self):
        return (
            self._is_manager()
            or self.env.user.has_group('pawcare_core.group_pawcare_front_desk')
        )

    def _can_care(self):
        return (
            self._is_manager()
            or self.env.user.has_group('pawcare_core.group_pawcare_caretaker')
        )

    def _can_health_log(self):
        return (
            self._can_care()
            or self.env.user.has_group('pawcare_core.group_pawcare_vet')
        )

    def _can_read(self):
        return (
            self._can_manage_billing()
            or self._can_care()
            or self.env.user.has_group('pawcare_core.group_pawcare_vet')
        )

    def _check_read_access(self):
        if not self._can_read():
            raise AccessError(_('You are not authorized to access Boarding & Kennel Management.'))

    def _check_booking_access(self):
        if not self._can_manage_billing():
            raise AccessError(_('Only Front Desk or Clinic Managers can manage boarding reservations and billing.'))

    def _check_care_access(self):
        if not self._can_care():
            raise AccessError(_('Only Boarding Caretakers or Clinic Managers can update daily care records.'))

    def _check_kennel_status_access(self):
        if not (self._can_manage_billing() or self._can_care()):
            raise AccessError(_('You are not authorized to update kennel statuses.'))

    def _safe_int(self, val, label='value'):
        if val in (None, False, '', 'all'):
            return 0
        try:
            return int(val)
        except (ValueError, TypeError):
            raise ValidationError(_('Invalid numeric %(label)s.', label=label))

    def _safe_float(self, val, label='amount'):
        try:
            return float(val)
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

    def _serialize_booking(self, b):
        state_map = dict(b._fields['state'].selection)
        pay_status = 'unpaid'
        if b.invoice_id and b.invoice_id.state == 'posted':
            if b.outstanding_amount <= 0:
                pay_status = 'paid'
            elif b.paid_amount > 0:
                pay_status = 'partial'
        return {
            'id': b.id,
            'name': b.name,
            'pet_id': b.pet_id.id,
            'pet_name': b.pet_id.name,
            'pet_species': b.pet_species or 'dog',
            'pet_breed': b.pet_id.breed or '',
            'pet_allergies': b.pet_id.allergies or '',
            'pet_conditions': b.pet_id.medical_conditions or '',
            'pet_special_care': b.pet_id.special_care_instructions or '',
            'pet_has_image': bool(b.pet_id.image_128),
            'partner_id': b.partner_id.id,
            'partner_name': b.partner_id.name,
            'partner_phone': b.partner_id.phone or '',
            'emergency_contact': b.emergency_contact or b.partner_id.emergency_contact_phone or '',
            'kennel_id': b.kennel_id.id,
            'kennel_name': b.kennel_id.name,
            'kennel_code': b.kennel_id.code,
            'kennel_type': b.kennel_id.kennel_type,
            'caretaker_id': b.caretaker_id.id or False,
            'caretaker_name': b.caretaker_id.name if b.caretaker_id else 'Unassigned',
            'check_in_date': str(b.check_in_date) if b.check_in_date else '',
            'check_out_date': str(b.check_out_date) if b.check_out_date else '',
            'actual_check_out_at': fields.Datetime.to_string(b.actual_check_out_at)[:16] if b.actual_check_out_at else '',
            'nights': b.nights or 0,
            'nightly_rate': round(b.nightly_rate or 0.0, 2),
            'total_amount': round(b.total_amount or 0.0, 2),
            'advance_required': round(b.advance_required or 0.0, 2),
            'paid_amount': round(b.paid_amount or 0.0, 2),
            'outstanding_amount': round(b.outstanding_amount or 0.0, 2),
            'payment_status': pay_status,
            'advance_override': bool(b.advance_override),
            'advance_override_reason': b.advance_override_reason or '',
            'special_diet': b.special_diet or '',
            'medication_instructions': b.medication_instructions or '',
            'notes': b.notes or '',
            'invoice_id': b.invoice_id.id or False,
            'invoice_name': b.invoice_id.name or '',
            'state': b.state,
            'state_label': state_map.get(b.state, b.state),
        }

    @api.model
    def get_meta(self):
        self._check_read_access()
        pets = self.env['pawcare.pet'].search([('active', '=', True)], order='name')
        kennels = self.env['pawcare.kennel'].search([('active', '=', True)], order='kennel_type, code')
        caretakers = self.env['pawcare.staff'].search([('role', '=', 'caretaker'), ('active', '=', True)], order='name')
        rate = float(self.env['ir.config_parameter'].sudo().get_param('pawcare.boarding_nightly_rate', 900.0))
        return {
            'today': str(self._local_today()),
            'nightly_rate': rate,
            'is_manager': self._is_manager(),
            'can_manage_billing': self._can_manage_billing(),
            'can_care': self._can_care(),
            'can_health_log': self._can_health_log(),
            'can_update_kennel': self._can_manage_billing() or self._can_care(),
            'pets': [{
                'id': p.id,
                'name': p.name,
                'species': p.species,
                'partner_name': p.partner_id.name,
                'diet': p.dietary_requirements or '',
            } for p in pets],
            'kennels': [{
                'id': k.id,
                'name': k.name,
                'code': k.code,
                'kennel_type': k.kennel_type,
                'status': k.status,
            } for k in kennels],
            'caretakers': [{'id': c.id, 'name': c.name} for c in caretakers],
        }

    @api.model
    def get_kennel_board(self, kennel_type='all', status='all', pet_search=''):
        self._check_read_access()
        Kennel = self.env['pawcare.kennel']
        Booking = self.env['pawcare.boarding.booking']
        today = self._local_today()

        all_k = Kennel.search([('active', '=', True)], order='kennel_type, code')
        occ_cnt = len(all_k.filtered(lambda k: k.status == 'occupied'))
        kpis = {
            'total': len(all_k),
            'occupied': occ_cnt,
            'available': len(all_k.filtered(lambda k: k.status == 'available')),
            'reserved': len(all_k.filtered(lambda k: k.status == 'reserved')),
            'cleaning': len(all_k.filtered(lambda k: k.status == 'cleaning')),
            'maintenance': len(all_k.filtered(lambda k: k.status == 'maintenance')),
            'occupancy_pct': round((occ_cnt / len(all_k)) * 100) if all_k else 0,
        }

        state_prio = {'checked_in': 0, 'confirmed': 1, 'reserved': 2}
        active_bookings = Booking.search([('state', 'in', ('checked_in', 'confirmed', 'reserved'))], order='check_in_date asc')
        by_kennel = {}
        for ab in active_bookings:
            kid = ab.kennel_id.id
            cur = by_kennel.get(kid)
            if not cur or state_prio.get(ab.state, 9) < state_prio.get(cur.state, 9):
                by_kennel[kid] = ab

        cards = []
        q = (pet_search or '').strip().lower()
        for k in all_k:
            if kennel_type != 'all' and k.kennel_type != kennel_type:
                continue
            if status != 'all' and k.status != status:
                continue
            active_b = by_kennel.get(k.id)
            if q and (not active_b or q not in (active_b.pet_id.name or '').lower()):
                continue
            cards.append({
                'id': k.id,
                'name': k.name,
                'code': k.code,
                'kennel_type': k.kennel_type,
                'size': k.size,
                'status': k.status,
                'booking_id': active_b.id if active_b else False,
                'booking_name': active_b.name if active_b else '',
                'pet_id': active_b.pet_id.id if active_b else False,
                'pet_name': active_b.pet_id.name if active_b else '',
                'pet_has_image': bool(active_b.pet_id.image_128) if active_b else False,
                'partner_name': active_b.partner_id.name if active_b else '',
                'check_in_date': str(active_b.check_in_date) if active_b else '',
                'check_out_date': str(active_b.check_out_date) if active_b else '',
                'caretaker_name': active_b.caretaker_id.name if active_b and active_b.caretaker_id else '',
            })

        upcoming_checkouts = Booking.search([
            ('state', '=', 'checked_in'),
            ('check_out_date', '>=', today),
            ('check_out_date', '<=', today + timedelta(days=2)),
        ], order='check_out_date asc', limit=6)

        return {
            'kpis': kpis,
            'dog_kennels': [c for c in cards if c['kennel_type'] == 'dog'],
            'cat_kennels': [c for c in cards if c['kennel_type'] == 'cat'],
            'upcoming_checkouts': [self._serialize_booking(b) for b in upcoming_checkouts],
            'meta': self.get_meta(),
        }

    @api.model
    def set_kennel_status(self, kennel_id, new_status):
        self._check_kennel_status_access()
        kid = self._safe_int(kennel_id, 'kennel ID')
        k = self.env['pawcare.kennel'].browse(kid).exists()
        if not k:
            raise UserError(_('Kennel not found.'))
        if new_status not in ('available', 'cleaning', 'maintenance'):
            raise ValidationError(_('Invalid manual kennel status.'))
        if k.status == 'occupied' and new_status in ('available', 'cleaning'):
            raise ValidationError(_('Cannot manually release occupied kennel %s; check out the guest first.', k.name))
        if new_status == 'maintenance' and not self._is_manager():
            raise AccessError(_('Only Clinic Managers or Admins can place a kennel into maintenance.'))
        if k.status == 'maintenance' and new_status == 'available' and not self._is_manager():
            raise AccessError(_('Only Clinic Managers or Admins can release a kennel from maintenance.'))
        k.write({'status': new_status})
        return {'ok': True}

    @api.model
    def get_bookings_list(self, search='', state='all', kennel_type='all', species='all', payment_status='all', date_from='', date_to='', sort_by='check_in_date', sort_dir='desc', page=1, page_size=10):
        self._check_read_access()
        Booking = self.env['pawcare.boarding.booking']
        today = self._local_today()
        all_b = Booking.search([])
        kpis = {
            'total': len(all_b),
            'boarding': len(all_b.filtered(lambda b: b.state == 'checked_in')),
            'arrivals_today': len(all_b.filtered(lambda b: b.check_in_date == today and b.state in ('reserved', 'confirmed'))),
            'checkouts_today': len(all_b.filtered(lambda b: b.check_out_date == today and b.state == 'checked_in')),
            'upcoming': len(all_b.filtered(lambda b: b.check_in_date and b.check_in_date > today and b.state in ('reserved', 'confirmed'))),
        }

        domain = []
        if state and state != 'all':
            if state not in _ALLOWED_BOOKING_STATES:
                raise ValidationError(_('Invalid booking status filter.'))
            domain.append(('state', '=', state))
        if kennel_type and kennel_type != 'all':
            domain.append(('kennel_id.kennel_type', '=', kennel_type))
        if species and species != 'all':
            domain.append(('pet_id.species', '=', species))
        dt_from = self._safe_date(date_from, 'check-in start date')
        dt_to = self._safe_date(date_to, 'check-out end date')
        if dt_from and dt_to and dt_to < dt_from:
            raise ValidationError(_('End date cannot be earlier than start date.'))
        if dt_from:
            domain.append(('check_in_date', '>=', dt_from))
        if dt_to:
            domain.append(('check_out_date', '<=', dt_to))
        q = (search or '').strip()
        if q:
            domain += ['|', '|', '|', ('name', 'ilike', q), ('pet_id.name', 'ilike', q), ('partner_id.name', 'ilike', q), ('partner_id.phone', 'ilike', q)]

        rows = [self._serialize_booking(b) for b in Booking.search(domain)]
        if payment_status and payment_status != 'all':
            rows = [r for r in rows if r['payment_status'] == payment_status]

        sort_map = {
            'name': lambda r: r['name'],
            'pet_name': lambda r: (r['pet_name'] or '').lower(),
            'check_in_date': lambda r: r['check_in_date'],
            'check_out_date': lambda r: r['check_out_date'],
            'total_amount': lambda r: r['total_amount'],
            'state': lambda r: r['state'],
        }
        rows.sort(key=sort_map.get(sort_by, sort_map['check_in_date']), reverse=(sort_dir == 'desc'))

        total = len(rows)
        page_num = max(self._safe_int(page, 'page') or 1, 1)
        size_num = min(max(self._safe_int(page_size, 'page size') or 10, 1), 100)
        total_pages = max((total + size_num - 1) // size_num, 1)
        page_num = min(page_num, total_pages)
        start = (page_num - 1) * size_num
        return {
            'kpis': kpis,
            'rows': rows[start:start + size_num],
            'export_rows': rows,
            'pagination': {'page': page_num, 'page_size': size_num, 'total_records': total, 'total_pages': total_pages},
            'meta': self.get_meta(),
        }

    @api.model
    def save_booking(self, vals, booking_id=False):
        self._check_booking_access()
        if not isinstance(vals, dict):
            raise ValidationError(_('Invalid boarding payload.'))

        Booking = self.env['pawcare.boarding.booking']
        existing = False
        if booking_id:
            bid = self._safe_int(booking_id, 'booking ID')
            existing = Booking.browse(bid).exists()
            if not existing:
                raise UserError(_('Boarding booking not found.'))
            if existing.state in ('checked_out', 'cancelled'):
                raise UserError(_('Boarding booking %s is %s and cannot be modified.', existing.name, existing.state))

        pet_id = self._safe_int(vals.get('pet_id'), 'pet ID')
        kennel_id = self._safe_int(vals.get('kennel_id'), 'kennel ID')
        caretaker_id = self._safe_int(vals.get('caretaker_id'), 'caretaker ID') or False
        if not pet_id or not kennel_id:
            raise ValidationError(_('Please select a pet and compatible kennel.'))

        ci_dt = self._safe_date(vals.get('check_in_date'), 'check-in date')
        co_dt = self._safe_date(vals.get('check_out_date'), 'check-out date')
        if not ci_dt or not co_dt:
            raise ValidationError(_('Check-in and check-out dates are required.'))
        if co_dt <= ci_dt:
            raise ValidationError(_('Check-out date must be after check-in date.'))

        pet = self.env['pawcare.pet'].browse(pet_id).exists()
        if not pet:
            raise UserError(_('Selected pet not found.'))
        if not existing and not pet.active:
            raise ValidationError(_('Cannot create a boarding booking for an archived pet.'))

        kennel = self.env['pawcare.kennel'].browse(kennel_id).exists()
        if not kennel or not kennel.active:
            raise UserError(_('Selected kennel not found or inactive.'))
        if kennel.status in ('cleaning', 'maintenance') and (not existing or existing.kennel_id.id != kennel.id):
            raise ValidationError(_('Kennel %s is currently %s and cannot accept bookings.', kennel.name, kennel.status))

        if caretaker_id and not self.env['pawcare.staff'].browse(caretaker_id).exists():
            raise ValidationError(_('Selected caretaker not found.'))

        configured_rate = float(self.env['ir.config_parameter'].sudo().get_param('pawcare.boarding_nightly_rate', 900.0))
        if vals.get('nightly_rate') not in (None, False, '') and self._is_manager():
            nightly_rate = self._safe_float(vals.get('nightly_rate'), 'nightly rate')
            if nightly_rate <= 0:
                raise ValidationError(_('Nightly rate must be greater than zero.'))
        else:
            nightly_rate = existing.nightly_rate if existing else configured_rate

        clean = {
            'pet_id': pet.id,
            'partner_id': pet.partner_id.id,
            'kennel_id': kennel.id,
            'caretaker_id': caretaker_id,
            'check_in_date': ci_dt,
            'check_out_date': co_dt,
            'nightly_rate': nightly_rate,
            'special_diet': (vals.get('special_diet') or '').strip() or False,
            'medication_instructions': (vals.get('medication_instructions') or '').strip() or False,
            'emergency_contact': (vals.get('emergency_contact') or '').strip() or False,
            'notes': (vals.get('notes') or '').strip() or False,
        }

        if vals.get('advance_override'):
            if not self._is_manager():
                raise AccessError(_('Only Clinic Managers or Admins can enable advance payment override.'))
            clean['advance_override'] = True
            clean['advance_override_reason'] = (vals.get('advance_override_reason') or '').strip() or 'Manager approved'

        if existing:
            old_kennel = existing.kennel_id
            existing.write(clean)
            rec = existing
            if old_kennel.id != kennel.id:
                rec._sync_kennel_release(old_kennel)
                if rec.state == 'checked_in':
                    kennel.sudo().write({'status': 'occupied'})
                elif rec.state in ('reserved', 'confirmed') and kennel.status == 'available':
                    kennel.sudo().write({'status': 'reserved'})
        else:
            target_state = vals.get('state') or 'reserved'
            if target_state not in ('draft', 'reserved'):
                target_state = 'reserved'
            clean['state'] = target_state
            rec = Booking.create(clean)
            if target_state == 'reserved':
                if kennel.status == 'available':
                    kennel.sudo().write({'status': 'reserved'})
                rec._generate_daily_tasks()
        return {'ok': True, 'booking': self._serialize_booking(rec)}

    @api.model
    def transition_booking(self, booking_id, action_name):
        self._check_booking_access()
        bid = self._safe_int(booking_id, 'booking ID')
        rec = self.env['pawcare.boarding.booking'].browse(bid).exists()
        if not rec:
            raise UserError(_('Booking not found.'))
        if action_name == 'confirm':
            rec.action_confirm()
        elif action_name == 'check_in':
            rec.action_check_in()
        elif action_name == 'check_out':
            rec.action_check_out()
        elif action_name == 'cancel':
            rec.action_cancel()
        else:
            raise ValidationError(_('Invalid boarding action.'))
        return {'ok': True}

    @api.model
    def get_detail_data(self, booking_id):
        self._check_read_access()
        bid = self._safe_int(booking_id, 'booking ID')
        rec = self.env['pawcare.boarding.booking'].browse(bid).exists()
        if not rec:
            raise UserError(_('Booking not found.'))
        tasks = [{
            'id': t.id,
            'task_date': str(t.task_date),
            'morning_feeding': bool(t.morning_feeding),
            'afternoon_feeding': bool(t.afternoon_feeding),
            'evening_feeding': bool(t.evening_feeding),
            'morning_walk': bool(t.morning_walk),
            'kennel_cleaned': bool(t.kennel_cleaned),
            'toilet_checked': bool(t.toilet_checked),
            'medication_given': bool(t.medication_given),
            'water_check': bool(t.water_check),
            'health_observation': t.health_observation or '',
            'updated_by': t.updated_by_id.name or '',
            'updated_at': fields.Datetime.to_string(t.updated_at)[:16] if t.updated_at else '',
        } for t in rec.task_ids]
        health_logs = [{
            'id': h.id,
            'date': fields.Datetime.to_string(h.log_datetime)[:16],
            'appetite': h.appetite,
            'activity_level': h.activity_level,
            'behaviour': h.behaviour or '',
            'symptoms': h.symptoms or '',
            'escalated_to_vet': bool(h.escalated_to_vet),
            'logged_by': h.logged_by_id.name or '',
        } for h in rec.health_log_ids]
        photos = [{
            'id': ph.id,
            'caption': ph.caption or '',
            'uploaded_at': fields.Datetime.to_string(ph.uploaded_at)[:16],
            'uploaded_by': ph.uploaded_by_id.name or '',
        } for ph in rec.photo_ids]
        msgs = [{
            'id': m.id,
            'author': m.author_id.name or 'System',
            'date': fields.Datetime.to_string(m.date)[:16],
            'body': re.sub(r'<[^>]+>', ' ', m.body or '').strip(),
        } for m in self.env['mail.message'].search([('model', '=', 'pawcare.boarding.booking'), ('res_id', '=', rec.id)], order='date desc', limit=25) if (m.body or '').strip()]
        return {
            'booking': self._serialize_booking(rec),
            'tasks': tasks,
            'health_logs': health_logs,
            'photos': photos,
            'timeline': msgs,
            'meta': self.get_meta(),
        }

    @api.model
    def update_task_field(self, task_id, field_name, value):
        self._check_care_access()
        allowed = _TASK_BOOL_FIELDS.union({'health_observation'})
        if field_name not in allowed:
            raise ValidationError(_('Invalid care checklist field.'))
        tid = self._safe_int(task_id, 'task ID')
        task = self.env['pawcare.boarding.task'].browse(tid).exists()
        if not task:
            raise UserError(_('Task not found.'))
        clean_val = (str(value or '').strip() or False) if field_name == 'health_observation' else bool(value)
        task.write({
            field_name: clean_val,
            'updated_by_id': self.env.user.id,
            'updated_at': fields.Datetime.now(),
        })
        return {'ok': True}

    @api.model
    def add_health_log(self, booking_id, vals):
        if not self._can_health_log():
            raise AccessError(_('Only Caretakers, Veterinarians, or Clinic Managers can log boarding health updates.'))
        if not isinstance(vals, dict):
            raise ValidationError(_('Invalid health log payload.'))
        bid = self._safe_int(booking_id, 'booking ID')
        rec = self.env['pawcare.boarding.booking'].browse(bid).exists()
        if not rec:
            raise UserError(_('Booking not found.'))
        appetite = vals.get('appetite') or 'normal'
        if appetite not in _ALLOWED_APPETITES:
            raise ValidationError(_('Invalid appetite value.'))
        activity = vals.get('activity_level') or 'active'
        if activity not in _ALLOWED_ACTIVITY:
            raise ValidationError(_('Invalid activity level value.'))
        escalate = bool(vals.get('escalated_to_vet'))
        self.env['pawcare.boarding.health.log'].create({
            'booking_id': rec.id,
            'appetite': appetite,
            'activity_level': activity,
            'behaviour': (vals.get('behaviour') or '').strip() or False,
            'symptoms': (vals.get('symptoms') or '').strip() or False,
            'escalated_to_vet': escalate,
        })
        if escalate:
            rec.message_post(body=_('HEALTH CONCERN ESCALATED TO VET: %s', (vals.get('symptoms') or vals.get('behaviour') or 'Requires checkup').strip()))
        return {'ok': True}

    @api.model
    def upload_daily_photo(self, booking_id, caption, data_url):
        self._check_care_access()
        bid = self._safe_int(booking_id, 'booking ID')
        rec = self.env['pawcare.boarding.booking'].browse(bid).exists()
        if not rec:
            raise UserError(_('Booking not found.'))
        if rec.state == 'cancelled':
            raise UserError(_('Cannot upload photos to a cancelled boarding booking.'))
        if not data_url:
            raise ValidationError(_('No image data received.'))
        raw_b64 = data_url.split(',', 1)[1] if ',' in str(data_url) else str(data_url)
        try:
            raw = base64.b64decode(raw_b64, validate=True)
        except Exception:
            raise ValidationError(_('Invalid base64 photo file.'))
        if len(raw) > _MAX_PHOTO_BYTES:
            raise ValidationError(_('Photo must be under 5 MB.'))
        if not _is_valid_image_bytes(raw):
            raise ValidationError(_('Unsupported image format. Allowed: JPEG, PNG, GIF, WEBP.'))
        self.env['pawcare.boarding.photo'].create({
            'booking_id': rec.id,
            'image': raw_b64,
            'caption': (caption or '').strip() or f'Daily update {self._local_today()}',
        })
        rec.message_post(body=_('Daily boarding photo uploaded by %s.', self.env.user.name))
        return {'ok': True}

    @api.model
    def change_kennel(self, booking_id, new_kennel_id):
        self._check_booking_access()
        bid = self._safe_int(booking_id, 'booking ID')
        nkid = self._safe_int(new_kennel_id, 'kennel ID')
        rec = self.env['pawcare.boarding.booking'].browse(bid).exists()
        new_k = self.env['pawcare.kennel'].browse(nkid).exists()
        if not rec or not new_k:
            raise UserError(_('Booking or kennel not found.'))
        if rec.state in ('checked_out', 'cancelled'):
            raise UserError(_('Cannot change kennel on a %s booking.', rec.state))
        if new_k.status in ('cleaning', 'maintenance'):
            raise ValidationError(_('Kennel %s is currently %s and cannot accept guests.', new_k.name, new_k.status))
        old_k = rec.kennel_id
        rec.write({'kennel_id': new_k.id})
        rec._sync_kennel_release(old_k)
        if rec.state == 'checked_in':
            new_k.sudo().write({'status': 'occupied'})
        elif rec.state in ('reserved', 'confirmed') and new_k.status == 'available':
            new_k.sudo().write({'status': 'reserved'})
        rec.message_post(body=_('Kennel changed from %s to %s by %s.', old_k.name, new_k.name, self.env.user.name))
        return {'ok': True}

    @api.model
    def create_invoice(self, booking_id):
        self._check_booking_access()
        bid = self._safe_int(booking_id, 'booking ID')
        rec = self.env['pawcare.boarding.booking'].browse(bid).exists()
        if not rec:
            raise UserError(_('Booking not found.'))
        return rec.action_create_invoice()
