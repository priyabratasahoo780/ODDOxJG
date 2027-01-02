# -*- coding: utf-8 -*-
import re
from datetime import date, datetime, timedelta
import pytz
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError, UserError, AccessError


class PawcareAppointmentsService(models.AbstractModel):
    _name = 'pawcare.appointments.service'
    _description = 'PawCare Appointment Management 3-Page ORM Service'

    def _check_internal_access(self):
        user = self.env.user
        if user._is_public() or (user.has_group('base.group_portal') and not user.has_group('base.group_user')) or (not user.has_group('base.group_user') and not self.env.su):
            raise AccessError(_('Only authorized internal PawCare staff can access appointments.'))
        if not (
            self.env.su
            or user.has_group('pawcare_core.group_pawcare_admin')
            or user.has_group('pawcare_core.group_pawcare_manager')
            or user.has_group('pawcare_core.group_pawcare_front_desk')
            or user.has_group('pawcare_core.group_pawcare_vet')
            or user.has_group('pawcare_core.group_pawcare_groomer')
            or user.has_group('pawcare_core.group_pawcare_caretaker')
        ):
            raise AccessError(_('Your role does not have access to Appointment Management.'))

    def _check_write_access(self):
        self._check_internal_access()
        user = self.env.user
        if not (
            self.env.su
            or user.has_group('pawcare_core.group_pawcare_admin')
            or user.has_group('pawcare_core.group_pawcare_manager')
            or user.has_group('pawcare_core.group_pawcare_front_desk')
            or user.has_group('pawcare_core.group_pawcare_vet')
            or user.has_group('pawcare_core.group_pawcare_groomer')
        ):
            raise AccessError(_('You do not have permission to create or modify appointments.'))

    def _local_today(self):
        return datetime.now(self._get_tz()).date()

    def _get_tz(self):
        return pytz.timezone(self.env.user.tz or 'Asia/Kolkata')

    def _to_local_parts(self, utc_dt):
        if not utc_dt:
            return '', '', ''
        tz = self._get_tz()
        local_dt = pytz.utc.localize(utc_dt).astimezone(tz)
        return local_dt.strftime('%Y-%m-%d'), local_dt.strftime('%H:%M'), local_dt.strftime('%I:%M %p')

    def _from_local_to_utc(self, date_str, time_str):
        tz = self._get_tz()
        try:
            naive = datetime.strptime(f'{date_str} {time_str}', '%Y-%m-%d %H:%M')
        except ValueError:
            raise ValidationError(_('Invalid appointment date or time format.'))
        return tz.localize(naive).astimezone(pytz.utc).replace(tzinfo=None)

    def _serialize_appt(self, a):
        service_map = dict(a._fields['service_type'].selection)
        state_map = dict(a._fields['state'].selection)
        priority_map = dict(a._fields['priority'].selection)
        source_map = dict(a._fields['booking_source'].selection)
        date_str, time_24, time_label = self._to_local_parts(a.start_datetime)
        _, end_24, end_label = self._to_local_parts(a.end_datetime)
        return {
            'id': a.id,
            'name': a.name,
            'pet_id': a.pet_id.id,
            'pet_name': a.pet_id.name,
            'pet_species': a.pet_id.species or 'dog',
            'pet_breed': a.pet_id.breed or '',
            'pet_has_image': bool(a.pet_id.image_128),
            'partner_id': a.partner_id.id,
            'partner_name': a.partner_id.name,
            'partner_phone': a.partner_id.phone or '',
            'partner_email': a.partner_id.email or '',
            'service_type': a.service_type,
            'service_label': service_map.get(a.service_type, a.service_type),
            'staff_id': a.staff_id.id,
            'staff_name': a.staff_id.name,
            'staff_role': a.staff_id.role,
            'room_id': a.room_id.id,
            'room_name': a.room_id.name,
            'room_type': a.room_id.room_type,
            'date_str': date_str,
            'start_time': time_24,
            'time_label': time_label,
            'end_time': end_24,
            'end_label': end_label,
            'duration_minutes': a.duration_minutes or 20,
            'priority': a.priority or 'normal',
            'priority_label': priority_map.get(a.priority or 'normal', 'Normal'),
            'booking_source': a.booking_source or 'phone',
            'booking_source_label': source_map.get(a.booking_source or 'phone', 'Phone'),
            'is_emergency': bool(a.is_emergency),
            'manager_override': bool(a.manager_override),
            'state': a.state,
            'state_label': state_map.get(a.state, a.state),
            'reason': a.reason or '',
            'special_instructions': a.special_instructions or '',
            'notes': a.notes or '',
        }

    @api.model
    def get_resources(self):
        self._check_internal_access()
        staff = self.env['pawcare.staff'].search([('active', '=', True)], order='role, name')
        rooms = self.env['pawcare.room'].search([('active', '=', True)], order='room_type, name')
        pets = self.env['pawcare.pet'].search([('active', '=', True)], order='name')
        return {
            'staff': [{'id': s.id, 'name': s.name, 'role': s.role, 'is_senior': bool(s.is_senior)} for s in staff],
            'rooms': [{'id': r.id, 'name': r.name, 'room_type': r.room_type} for r in rooms],
            'pets': [{
                'id': p.id,
                'name': p.name,
                'code': p.code or '',
                'species': p.species,
                'breed': p.breed or '',
                'partner_id': p.partner_id.id,
                'partner_name': p.partner_id.name,
                'partner_phone': p.partner_phone or '',
                'partner_email': p.partner_email or '',
            } for p in pets],
        }

    def _build_domain(self, search='', service_filter='all', staff_filter='all', room_filter='all', state_filter='all', priority_filter='all', date_from='', date_to=''):
        domain = []
        if service_filter and service_filter != 'all':
            domain.append(('service_type', '=', service_filter))
        if staff_filter and staff_filter != 'all':
            try:
                domain.append(('staff_id', '=', int(staff_filter)))
            except (ValueError, TypeError):
                raise ValidationError(_('Invalid staff filter.'))
        if room_filter and room_filter != 'all':
            try:
                domain.append(('room_id', '=', int(room_filter)))
            except (ValueError, TypeError):
                raise ValidationError(_('Invalid room filter.'))
        if state_filter and state_filter != 'all':
            domain.append(('state', '=', state_filter))
        if priority_filter and priority_filter != 'all':
            domain.append(('priority', '=', priority_filter))
        if date_from:
            domain.append(('start_datetime', '>=', self._from_local_to_utc(date_from, '00:00')))
        if date_to:
            domain.append(('start_datetime', '<=', self._from_local_to_utc(date_to, '23:59')))
        q = (search or '').strip()
        if q:
            domain += [
                '|', '|', '|',
                ('name', 'ilike', q),
                ('pet_id.name', 'ilike', q),
                ('partner_id.name', 'ilike', q),
                ('partner_id.phone', 'ilike', q),
            ]
        return domain

    @api.model
    def get_calendar_data(
        self,
        anchor_date,
        view_mode='week',
        service_filter='all',
        staff_filter='all',
        room_filter='all',
        state_filter='all',
    ):
        self._check_internal_access()
        anchor = fields.Date.from_string(anchor_date) if anchor_date else self._local_today()
        if view_mode == 'day':
            start_d, end_d = anchor, anchor
        elif view_mode == 'month':
            start_d = anchor.replace(day=1)
            end_d = (start_d + timedelta(days=32)).replace(day=1) - timedelta(days=1)
        else:
            start_d = anchor - timedelta(days=anchor.weekday())
            end_d = start_d + timedelta(days=6)

        domain = self._build_domain(
            service_filter=service_filter,
            staff_filter=staff_filter,
            room_filter=room_filter,
            state_filter=state_filter,
            date_from=str(start_d),
            date_to=str(end_d),
        )
        Appt = self.env['pawcare.appointment']
        events = [self._serialize_appt(a) for a in Appt.search(domain, order='start_datetime asc')]

        # Daily summary for anchor date
        day_start = self._from_local_to_utc(str(anchor), '00:00')
        day_end = self._from_local_to_utc(str(anchor), '23:59')
        day_appts = Appt.search([('start_datetime', '>=', day_start), ('start_datetime', '<=', day_end)])
        daily_summary = {
            'total': len(day_appts),
            'confirmed': len(day_appts.filtered(lambda a: a.state in ('confirmed', 'checked_in', 'in_progress'))),
            'pending': len(day_appts.filtered(lambda a: a.state == 'pending')),
            'completed': len(day_appts.filtered(lambda a: a.state == 'completed')),
            'cancelled': len(day_appts.filtered(lambda a: a.state in ('cancelled', 'no_show'))),
        }

        return {
            'anchor_date': str(anchor),
            'range_start': str(start_d),
            'range_end': str(end_d),
            'events': events,
            'daily_summary': daily_summary,
            'resources': self.get_resources(),
        }

    @api.model
    def get_appointments_list(
        self,
        search='',
        date_from='',
        date_to='',
        service_filter='all',
        staff_filter='all',
        room_filter='all',
        state_filter='all',
        priority_filter='all',
        sort_by='start_datetime',
        sort_dir='desc',
        page=1,
        page_size=10,
    ):
        self._check_internal_access()
        Appt = self.env['pawcare.appointment']
        today = self._local_today()
        today_start = self._from_local_to_utc(str(today), '00:00')
        today_end = self._from_local_to_utc(str(today), '23:59')

        all_appts = Appt.search([])
        kpis = {
            'total': len(all_appts),
            'today': Appt.search_count([('start_datetime', '>=', today_start), ('start_datetime', '<=', today_end), ('state', 'not in', ('cancelled', 'no_show'))]),
            'confirmed': len(all_appts.filtered(lambda a: a.state in ('confirmed', 'checked_in', 'in_progress'))),
            'pending': len(all_appts.filtered(lambda a: a.state == 'pending')),
            'completed': len(all_appts.filtered(lambda a: a.state == 'completed')),
        }

        domain = self._build_domain(
            search=search,
            service_filter=service_filter,
            staff_filter=staff_filter,
            room_filter=room_filter,
            state_filter=state_filter,
            priority_filter=priority_filter,
            date_from=date_from,
            date_to=date_to,
        )
        rows = [self._serialize_appt(a) for a in Appt.search(domain)]
        sort_map = {
            'name': lambda r: r['name'],
            'pet_name': lambda r: (r['pet_name'] or '').lower(),
            'partner_name': lambda r: (r['partner_name'] or '').lower(),
            'service_label': lambda r: (r['service_label'] or '').lower(),
            'start_datetime': lambda r: f"{r['date_str']} {r['start_time']}",
            'staff_name': lambda r: (r['staff_name'] or '').lower(),
            'state': lambda r: r['state'],
        }
        rows.sort(key=sort_map.get(sort_by, sort_map['start_datetime']), reverse=(sort_dir == 'desc'))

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
            'resources': self.get_resources(),
        }

    @api.model
    def get_booking_detail(self, appt_id):
        self._check_internal_access()
        appt = self.env['pawcare.appointment'].browse(int(appt_id)).exists()
        if not appt:
            raise UserError(_('Appointment not found.'))
        messages = []
        for msg in self.env['mail.message'].search([
            ('model', '=', 'pawcare.appointment'),
            ('res_id', '=', appt.id),
            ('message_type', 'in', ('comment', 'notification')),
        ], order='date desc', limit=20):
            txt = re.sub(r'<[^>]+>', ' ', msg.body or '').strip()
            if txt:
                messages.append({
                    'id': msg.id,
                    'author': msg.author_id.name or 'System',
                    'date': fields.Datetime.to_string(msg.date)[:16] if msg.date else '',
                    'body': txt,
                })
        return {
            'appt': self._serialize_appt(appt),
            'messages': messages,
            'resources': self.get_resources(),
        }

    @api.model
    def check_availability(self, date_str, start_time, duration_minutes, service_type, staff_id=False, room_id=False, exclude_id=False):
        self._check_internal_access()
        if not date_str or not start_time:
            return {'ok': True, 'conflicts': [], 'alternatives': []}
        duration = max(int(duration_minutes or 20), 5)
        start_utc = self._from_local_to_utc(date_str, start_time)
        end_utc = start_utc + timedelta(minutes=duration)
        conflicts = []
        Appt = self.env['pawcare.appointment']
        base = [
            ('state', 'not in', ('cancelled', 'no_show')),
            ('start_datetime', '<', end_utc),
            ('end_datetime', '>', start_utc),
        ]
        if exclude_id:
            base.append(('id', '!=', int(exclude_id)))
        if staff_id:
            c = Appt.search(base + [('staff_id', '=', int(staff_id))], limit=1)
            if c:
                conflicts.append(_('Staff member is already booked by %s during this slot.', c.name))
        if room_id:
            c = Appt.search(base + [('room_id', '=', int(room_id))], limit=1)
            if c:
                conflicts.append(_('Room/Bay is already reserved by %s during this slot.', c.name))

        alternatives = Appt.get_available_slots(date_str, service_type=service_type, staff_id=staff_id or False)[:6]
        return {'ok': len(conflicts) == 0, 'conflicts': conflicts, 'alternatives': alternatives}

    @api.model
    def save_appointment(self, vals, appt_id=False):
        self._check_write_access()
        pet_id = int(vals.get('pet_id') or 0)
        staff_id = int(vals.get('staff_id') or 0)
        room_id = int(vals.get('room_id') or 0)
        date_str = (vals.get('date_str') or '').strip()
        start_time = (vals.get('start_time') or '').strip()
        duration = int(vals.get('duration_minutes') or 20)

        if not pet_id:
            raise ValidationError(_('Please select a pet.'))
        if not staff_id:
            raise ValidationError(_('Please assign a staff member.'))
        if not room_id:
            raise ValidationError(_('Please select a consultation room or grooming bay.'))
        if not date_str or not start_time:
            raise ValidationError(_('Appointment date and start time are required.'))
        if duration <= 0:
            raise ValidationError(_('Duration must be greater than zero minutes.'))

        start_utc = self._from_local_to_utc(date_str, start_time)
        pet = self.env['pawcare.pet'].browse(pet_id).exists()
        if not pet:
            raise UserError(_('Selected pet not found.'))

        priority = vals.get('priority') or 'normal'
        clean = {
            'pet_id': pet.id,
            'partner_id': pet.partner_id.id,
            'service_type': vals.get('service_type') or 'consultation',
            'staff_id': staff_id,
            'room_id': room_id,
            'start_datetime': start_utc,
            'duration_minutes': duration,
            'priority': priority,
            'is_emergency': (priority == 'emergency' or vals.get('service_type') == 'emergency'),
            'booking_source': vals.get('booking_source') or 'phone',
            'reason': (vals.get('reason') or '').strip() or False,
            'special_instructions': (vals.get('special_instructions') or '').strip() or False,
            'notes': (vals.get('notes') or '').strip() or False,
        }
        if vals.get('manager_override') and self.env.user.has_group('pawcare_core.group_pawcare_manager'):
            clean['manager_override'] = True

        Appt = self.env['pawcare.appointment']
        if appt_id:
            rec = Appt.browse(int(appt_id)).exists()
            if not rec:
                raise UserError(_('Appointment not found.'))
            rec.write(clean)
        else:
            clean['state'] = vals.get('state') or 'confirmed'
            rec = Appt.create(clean)
        return {'ok': True, 'appt': self._serialize_appt(rec)}

    @api.model
    def transition_state(self, appt_id, target_state):
        self._check_write_access()
        rec = self.env['pawcare.appointment'].browse(int(appt_id)).exists()
        if not rec:
            raise UserError(_('Appointment not found.'))
        if target_state == 'confirmed':
            rec.action_confirm()
        elif target_state == 'checked_in':
            rec.action_check_in()
        elif target_state == 'in_progress':
            rec.action_start()
        elif target_state == 'completed':
            rec.action_complete()
        elif target_state == 'cancelled':
            rec.action_cancel()
        elif target_state == 'no_show':
            rec.action_no_show()
        else:
            raise ValidationError(_('Invalid appointment status transition.'))
        return {'ok': True, 'appt': self._serialize_appt(rec)}
