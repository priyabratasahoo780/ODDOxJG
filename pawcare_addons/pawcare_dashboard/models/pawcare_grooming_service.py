# -*- coding: utf-8 -*-
import base64
from datetime import date, datetime, timedelta
import pytz
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError, UserError


class PawcareGroomingServiceApi(models.AbstractModel):
    _name = 'pawcare.grooming.service.api'
    _description = 'PawCare Grooming Management 2-Page ORM Service'

    def _get_tz(self):
        return pytz.timezone(self.env.user.tz or 'Asia/Kolkata')

    def _to_local(self, utc_dt):
        if not utc_dt:
            return '', '', ''
        local_dt = pytz.utc.localize(utc_dt).astimezone(self._get_tz())
        return local_dt.strftime('%Y-%m-%d'), local_dt.strftime('%H:%M'), local_dt.strftime('%I:%M %p')

    def _to_utc(self, date_str, time_str):
        naive = datetime.strptime(f'{date_str} {time_str}', '%Y-%m-%d %H:%M')
        return self._get_tz().localize(naive).astimezone(pytz.utc).replace(tzinfo=None)

    def _can_complete(self):
        return (
            self.env.user.has_group('pawcare_core.group_pawcare_groomer')
            or self.env.user.has_group('pawcare_core.group_pawcare_manager')
            or self.env.su
        )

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
            'state': g.state,
            'state_label': state_map.get(g.state, g.state),
        }

    @api.model
    def get_meta(self):
        pets = self.env['pawcare.pet'].search([('active', '=', True)], order='name')
        groomers = self.env['pawcare.staff'].search([('role', '=', 'groomer'), ('active', '=', True)], order='is_senior desc, name')
        bays = self.env['pawcare.room'].search([('room_type', '=', 'grooming'), ('active', '=', True)], order='name')
        catalog = self.env['pawcare.grooming.service'].search([('active', '=', True)], order='price, name')
        return {
            'can_complete': self._can_complete(),
            'pets': [{'id': p.id, 'name': p.name, 'species': p.species, 'temperament': p.temperament, 'partner_name': p.partner_id.name} for p in pets],
            'groomers': [{'id': g.id, 'name': g.name, 'is_senior': bool(g.is_senior)} for g in groomers],
            'bays': [{'id': b.id, 'name': b.name} for b in bays],
            'catalog': [{'id': c.id, 'name': c.name, 'price': c.price, 'duration': c.duration_minutes} for c in catalog],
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
        Grooming = self.env['pawcare.grooming']
        today = date.today()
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
        if groomer_id and groomer_id != 'all':
            domain.append(('groomer_id', '=', int(groomer_id)))
        if state and state != 'all':
            domain.append(('state', '=', state))
        if priority and priority != 'all':
            domain.append(('priority', '=', priority))
        if date_from:
            domain.append(('scheduled_datetime', '>=', self._to_utc(date_from, '00:00')))
        if date_to:
            domain.append(('scheduled_datetime', '<=', self._to_utc(date_to, '23:59')))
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
        if service_id and service_id != 'all':
            sid = int(service_id)
            recs = recs.filtered(lambda g: sid in g.service_line_ids.mapped('service_id').ids)

        rows = [self._serialize(g) for g in recs]

        # Groomer & bay availability now
        active_now = all_recs.filtered(lambda g: g.state == 'in_progress')
        meta = self.get_meta()
        groomer_avail = [{
            **gr,
            'busy': bool(active_now.filtered(lambda g, gid=gr['id']: g.groomer_id.id == gid)),
        } for gr in meta['groomers']]
        bay_avail = [{
            **b,
            'busy': bool(active_now.filtered(lambda g, bid=b['id']: g.bay_id.id == bid)),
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
        rec = self.env['pawcare.grooming'].browse(int(grooming_id)).exists()
        if not rec:
            raise UserError(_('Grooming booking not found.'))
        rec._ensure_checklist()
        return {
            'booking': self._serialize(rec),
            'checklist': [{
                'id': cl.id,
                'name': cl.name,
                'is_done': bool(cl.is_done),
                'done_at': fields.Datetime.to_string(cl.done_at)[:16] if cl.done_at else '',
                'done_by': cl.done_by_id.name or '',
                'notes': cl.notes or '',
            } for cl in rec.checklist_ids],
            'services': [{
                'service_id': sl.service_id.id,
                'name': sl.service_id.name,
                'quantity': sl.quantity,
                'unit_price': sl.unit_price,
                'duration_minutes': sl.duration_minutes,
                'subtotal': sl.subtotal,
            } for sl in rec.service_line_ids],
            'meta': self.get_meta(),
        }

    @api.model
    def save_booking(self, vals, grooming_id=False):
        pet_id = int(vals.get('pet_id') or 0)
        groomer_id = int(vals.get('groomer_id') or 0)
        bay_id = int(vals.get('bay_id') or 0)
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

        service_ids = [int(x) for x in (vals.get('service_ids') or []) if x]
        catalog = self.env['pawcare.grooming.service'].browse(service_ids).exists()
        total_price = sum(catalog.mapped('price')) if catalog else float(vals.get('price') or 1500.0)
        total_dur = sum(catalog.mapped('duration_minutes')) if catalog else int(vals.get('duration_minutes') or 60)

        clean = {
            'pet_id': pet.id,
            'partner_id': pet.partner_id.id,
            'groomer_id': groomer_id,
            'bay_id': bay_id,
            'scheduled_datetime': self._to_utc(date_str, start_time),
            'duration_minutes': max(total_dur, 15),
            'price': total_price,
            'priority': vals.get('priority') or 'normal',
            'booking_source': vals.get('booking_source') or 'phone',
            'special_instructions': (vals.get('special_instructions') or '').strip() or False,
            'notes': (vals.get('notes') or '').strip() or False,
            'next_recommended_date': fields.Date.from_string(vals['next_recommended_date']) if vals.get('next_recommended_date') else False,
        }

        Grooming = self.env['pawcare.grooming']
        if grooming_id:
            rec = Grooming.browse(int(grooming_id)).exists()
            if not rec:
                raise UserError(_('Grooming booking not found.'))
            rec.write(clean)
        else:
            rec = Grooming.create(clean)

        if catalog:
            rec.service_line_ids.unlink()
            for item in catalog:
                self.env['pawcare.grooming.service.line'].create({
                    'grooming_id': rec.id,
                    'service_id': item.id,
                    'quantity': 1,
                    'unit_price': item.price,
                    'duration_minutes': item.duration_minutes,
                })

        return {'ok': True, 'booking': self._serialize(rec)}

    @api.model
    def toggle_checklist_item(self, line_id, is_done, notes=''):
        line = self.env['pawcare.grooming.checklist.line'].browse(int(line_id)).exists()
        if not line:
            raise UserError(_('Checklist step not found.'))
        vals = {'is_done': bool(is_done), 'notes': (notes or '').strip() or False}
        if is_done:
            vals['done_at'] = fields.Datetime.now()
            vals['done_by_id'] = self.env.user.id
        else:
            vals['done_at'] = False
            vals['done_by_id'] = False
        line.write(vals)
        return {'ok': True}

    @api.model
    def upload_photo(self, grooming_id, slot, data_url):
        rec = self.env['pawcare.grooming'].browse(int(grooming_id)).exists()
        if not rec:
            raise UserError(_('Grooming booking not found.'))
        raw_b64 = data_url.split(',', 1)[1] if ',' in (data_url or '') else (data_url or '')
        try:
            raw = base64.b64decode(raw_b64)
        except Exception:
            raise ValidationError(_('Invalid image file.'))
        if len(raw) > 5 * 1024 * 1024:
            raise ValidationError(_('Image must be under 5 MB.'))
        field = 'before_photo' if slot == 'before' else 'after_photo'
        rec.write({field: raw_b64})
        return {'ok': True}

    @api.model
    def transition_state(self, grooming_id, target_state):
        rec = self.env['pawcare.grooming'].browse(int(grooming_id)).exists()
        if not rec:
            raise UserError(_('Grooming booking not found.'))
        if target_state == 'completed':
            if not self._can_complete():
                raise UserError(_('Only authorized Groomers or Clinic Managers can mark a grooming session completed.'))
            rec._ensure_checklist()
            done_count = len(rec.checklist_ids.filtered(lambda c: c.is_done))
            if done_count < 3:
                raise ValidationError(_('Please complete at least 3 grooming checklist steps before marking the session completed.'))
            rec.action_complete()
        elif target_state == 'cancelled':
            rec.action_cancel()
        else:
            rec.write({'state': target_state})
        return {'ok': True}

    @api.model
    def create_invoice(self, grooming_id):
        rec = self.env['pawcare.grooming'].browse(int(grooming_id)).exists()
        if not rec:
            raise UserError(_('Grooming booking not found.'))
        return rec.action_create_invoice()
