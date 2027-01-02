# -*- coding: utf-8 -*-
import base64
import re
from datetime import date, timedelta
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError, UserError


class PawcareBoardingServiceApi(models.AbstractModel):
    _name = 'pawcare.boarding.service.api'
    _description = 'PawCare Boarding & Kennel 3-Page ORM Service'

    def _can_manage_billing(self):
        return (
            self.env.user.has_group('pawcare_core.group_pawcare_front_desk')
            or self.env.user.has_group('pawcare_core.group_pawcare_manager')
            or self.env.su
        )

    def _is_manager(self):
        return self.env.user.has_group('pawcare_core.group_pawcare_manager') or self.env.su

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
            'nights': b.nights or 0,
            'nightly_rate': round(b.nightly_rate or 900.0, 2),
            'total_amount': round(b.total_amount or 0.0, 2),
            'advance_required': round(b.advance_required or 0.0, 2),
            'paid_amount': round(b.paid_amount or 0.0, 2),
            'outstanding_amount': round(b.outstanding_amount or 0.0, 2),
            'payment_status': pay_status,
            'advance_override': bool(b.advance_override),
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
        pets = self.env['pawcare.pet'].search([('active', '=', True)], order='name')
        kennels = self.env['pawcare.kennel'].search([('active', '=', True)], order='kennel_type, code')
        caretakers = self.env['pawcare.staff'].search([('role', '=', 'caretaker'), ('active', '=', True)], order='name')
        rate = float(self.env['ir.config_parameter'].sudo().get_param('pawcare.boarding_nightly_rate', 900.0))
        return {
            'nightly_rate': rate,
            'is_manager': self._is_manager(),
            'can_manage_billing': self._can_manage_billing(),
            'pets': [{'id': p.id, 'name': p.name, 'species': p.species, 'partner_name': p.partner_id.name, 'diet': p.dietary_requirements or ''} for p in pets],
            'kennels': [{'id': k.id, 'name': k.name, 'code': k.code, 'kennel_type': k.kennel_type, 'status': k.status} for k in kennels],
            'caretakers': [{'id': c.id, 'name': c.name} for c in caretakers],
        }

    @api.model
    def get_kennel_board(self, kennel_type='all', status='all', pet_search=''):
        Kennel = self.env['pawcare.kennel']
        Booking = self.env['pawcare.boarding.booking']
        today = date.today()

        all_k = Kennel.search([('active', '=', True)], order='kennel_type, code')
        kpis = {
            'total': len(all_k),
            'occupied': len(all_k.filtered(lambda k: k.status == 'occupied')),
            'available': len(all_k.filtered(lambda k: k.status == 'available')),
            'reserved': len(all_k.filtered(lambda k: k.status == 'reserved')),
            'cleaning': len(all_k.filtered(lambda k: k.status == 'cleaning')),
            'occupancy_pct': round((len(all_k.filtered(lambda k: k.status == 'occupied')) / len(all_k)) * 100) if all_k else 0,
        }

        cards = []
        q = (pet_search or '').strip().lower()
        for k in all_k:
            if kennel_type != 'all' and k.kennel_type != kennel_type:
                continue
            if status != 'all' and k.status != status:
                continue
            active_b = Booking.search([
                ('kennel_id', '=', k.id),
                ('state', 'in', ('checked_in', 'confirmed', 'reserved')),
            ], order='state desc, check_in_date asc', limit=1)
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
        k = self.env['pawcare.kennel'].browse(int(kennel_id)).exists()
        if not k:
            raise UserError(_('Kennel not found.'))
        if new_status not in ('available', 'cleaning', 'maintenance'):
            raise ValidationError(_('Invalid manual kennel status.'))
        k.write({'status': new_status})
        return {'ok': True}

    @api.model
    def get_bookings_list(self, search='', state='all', kennel_type='all', species='all', payment_status='all', date_from='', date_to='', sort_by='check_in_date', sort_dir='desc', page=1, page_size=10):
        Booking = self.env['pawcare.boarding.booking']
        today = date.today()
        all_b = Booking.search([])
        kpis = {
            'total': len(all_b),
            'boarding': len(all_b.filtered(lambda b: b.state == 'checked_in')),
            'arrivals_today': len(all_b.filtered(lambda b: b.check_in_date == today and b.state in ('reserved', 'confirmed'))),
            'checkouts_today': len(all_b.filtered(lambda b: b.check_out_date == today and b.state == 'checked_in')),
            'upcoming': len(all_b.filtered(lambda b: b.check_in_date and b.check_in_date > today and b.state in ('reserved', 'confirmed'))),
        }

        domain = []
        if state != 'all':
            domain.append(('state', '=', state))
        if kennel_type != 'all':
            domain.append(('kennel_id.kennel_type', '=', kennel_type))
        if species != 'all':
            domain.append(('pet_id.species', '=', species))
        if date_from:
            domain.append(('check_in_date', '>=', date_from))
        if date_to:
            domain.append(('check_out_date', '<=', date_to))
        q = (search or '').strip()
        if q:
            domain += ['|', '|', '|', ('name', 'ilike', q), ('pet_id.name', 'ilike', q), ('partner_id.name', 'ilike', q), ('partner_id.phone', 'ilike', q)]

        rows = [self._serialize_booking(b) for b in Booking.search(domain)]
        if payment_status != 'all':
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
        page = max(int(page or 1), 1)
        page_size = max(int(page_size or 10), 1)
        total_pages = max((total + page_size - 1) // page_size, 1)
        page = min(page, total_pages)
        start = (page - 1) * page_size
        return {
            'kpis': kpis,
            'rows': rows[start:start + page_size],
            'export_rows': rows,
            'pagination': {'page': page, 'page_size': page_size, 'total_records': total, 'total_pages': total_pages},
            'meta': self.get_meta(),
        }

    @api.model
    def save_booking(self, vals, booking_id=False):
        pet_id = int(vals.get('pet_id') or 0)
        kennel_id = int(vals.get('kennel_id') or 0)
        if not pet_id or not kennel_id:
            raise ValidationError(_('Please select a pet and compatible kennel.'))
        check_in = vals.get('check_in_date')
        check_out = vals.get('check_out_date')
        if not check_in or not check_out:
            raise ValidationError(_('Check-in and check-out dates are required.'))

        pet = self.env['pawcare.pet'].browse(pet_id).exists()
        kennel = self.env['pawcare.kennel'].browse(kennel_id).exists()
        if kennel.status in ('cleaning', 'maintenance') and not booking_id:
            raise ValidationError(_('Kennel %s is currently %s and cannot accept new bookings.', kennel.name, kennel.status))

        clean = {
            'pet_id': pet.id,
            'partner_id': pet.partner_id.id,
            'kennel_id': kennel.id,
            'caretaker_id': int(vals['caretaker_id']) if vals.get('caretaker_id') else False,
            'check_in_date': fields.Date.from_string(check_in),
            'check_out_date': fields.Date.from_string(check_out),
            'nightly_rate': float(vals.get('nightly_rate') or 900.0),
            'special_diet': (vals.get('special_diet') or '').strip() or False,
            'medication_instructions': (vals.get('medication_instructions') or '').strip() or False,
            'emergency_contact': (vals.get('emergency_contact') or '').strip() or False,
            'notes': (vals.get('notes') or '').strip() or False,
        }
        if vals.get('advance_override') and self._is_manager():
            clean['advance_override'] = True

        Booking = self.env['pawcare.boarding.booking']
        if booking_id:
            rec = Booking.browse(int(booking_id)).exists()
            rec.write(clean)
        else:
            clean['state'] = vals.get('state') or 'reserved'
            rec = Booking.create(clean)
            if clean['state'] in ('reserved', 'confirmed'):
                if kennel.status == 'available':
                    kennel.status = 'reserved'
                rec._generate_daily_tasks()
        return {'ok': True, 'booking': self._serialize_booking(rec)}

    @api.model
    def transition_booking(self, booking_id, action_name):
        rec = self.env['pawcare.boarding.booking'].browse(int(booking_id)).exists()
        if not rec:
            raise UserError(_('Booking not found.'))
        if action_name == 'confirm':
            if rec.paid_amount < rec.advance_required and not rec.advance_override:
                raise ValidationError(_(
                    '50%% advance payment (INR %.2f) is required before confirming. Record payment on invoice or enable Manager Override.',
                    rec.advance_required,
                ))
            rec.write({'state': 'confirmed'})
            rec._generate_daily_tasks()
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
        rec = self.env['pawcare.boarding.booking'].browse(int(booking_id)).exists()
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
        allowed = {'morning_feeding', 'afternoon_feeding', 'evening_feeding', 'morning_walk', 'kennel_cleaned', 'toilet_checked', 'medication_given', 'water_check', 'health_observation'}
        if field_name not in allowed:
            raise ValidationError(_('Invalid care checklist field.'))
        task = self.env['pawcare.boarding.task'].browse(int(task_id)).exists()
        if not task:
            raise UserError(_('Task not found.'))
        task.write({
            field_name: value,
            'updated_by_id': self.env.user.id,
            'updated_at': fields.Datetime.now(),
        })
        return {'ok': True}

    @api.model
    def add_health_log(self, booking_id, vals):
        rec = self.env['pawcare.boarding.booking'].browse(int(booking_id)).exists()
        if not rec:
            raise UserError(_('Booking not found.'))
        escalate = bool(vals.get('escalated_to_vet'))
        self.env['pawcare.boarding.health.log'].create({
            'booking_id': rec.id,
            'appetite': vals.get('appetite') or 'normal',
            'activity_level': vals.get('activity_level') or 'active',
            'behaviour': (vals.get('behaviour') or '').strip() or False,
            'symptoms': (vals.get('symptoms') or '').strip() or False,
            'escalated_to_vet': escalate,
        })
        if escalate:
            rec.message_post(body=_('HEALTH CONCERN ESCALATED TO VET: %s', vals.get('symptoms') or vals.get('behaviour') or 'Requires checkup'))
        return {'ok': True}

    @api.model
    def upload_daily_photo(self, booking_id, caption, data_url):
        rec = self.env['pawcare.boarding.booking'].browse(int(booking_id)).exists()
        if not rec:
            raise UserError(_('Booking not found.'))
        raw_b64 = data_url.split(',', 1)[1] if ',' in (data_url or '') else (data_url or '')
        try:
            raw = base64.b64decode(raw_b64)
        except Exception:
            raise ValidationError(_('Invalid photo file.'))
        if len(raw) > 5 * 1024 * 1024:
            raise ValidationError(_('Photo must be under 5 MB.'))
        self.env['pawcare.boarding.photo'].create({
            'booking_id': rec.id,
            'image': raw_b64,
            'caption': (caption or '').strip() or f'Daily update {date.today()}',
        })
        rec.message_post(body=_('Daily boarding photo uploaded by %s.', self.env.user.name))
        return {'ok': True}

    @api.model
    def change_kennel(self, booking_id, new_kennel_id):
        rec = self.env['pawcare.boarding.booking'].browse(int(booking_id)).exists()
        new_k = self.env['pawcare.kennel'].browse(int(new_kennel_id)).exists()
        if not rec or not new_k:
            raise UserError(_('Booking or kennel not found.'))
        old_k = rec.kennel_id
        rec.write({'kennel_id': new_k.id})
        if rec.state == 'checked_in':
            old_k.status = 'cleaning'
            new_k.status = 'occupied'
        elif rec.state in ('reserved', 'confirmed'):
            if old_k.status == 'reserved':
                old_k.status = 'available'
            if new_k.status == 'available':
                new_k.status = 'reserved'
        rec.message_post(body=_('Kennel changed from %s to %s.', old_k.name, new_k.name))
        return {'ok': True}

    @api.model
    def create_invoice(self, booking_id):
        rec = self.env['pawcare.boarding.booking'].browse(int(booking_id)).exists()
        if not rec:
            raise UserError(_('Booking not found.'))
        return rec.action_create_invoice()
