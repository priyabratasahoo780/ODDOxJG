# -*- coding: utf-8 -*-
from datetime import datetime, time, timedelta
from urllib.parse import quote_plus
import pytz
from odoo import http, fields, _
from odoo.http import request
from odoo.exceptions import ValidationError, AccessError, UserError
from odoo.addons.portal.controllers.portal import CustomerPortal

_ALLOWED_SERVICE_TYPES = {'consultation', 'vaccination', 'grooming', 'follow_up'}
_ALLOWED_SPECIES = {'dog', 'cat', 'bird', 'rabbit', 'other'}
_ALLOWED_GENDERS = {'male', 'female', 'unknown'}


class PawcarePortal(CustomerPortal):

    def _get_partner(self):
        return request.env.user.partner_id.commercial_partner_id

    def _get_clinic_tz(self):
        tz_name = request.env.user.tz or request.env.context.get('tz') or 'Asia/Kolkata'
        try:
            return pytz.timezone(tz_name)
        except Exception:
            return pytz.timezone('Asia/Kolkata')

    def _local_today(self):
        return datetime.now(self._get_clinic_tz()).date()

    def _safe_int(self, val, default=0):
        try:
            return int(val)
        except (ValueError, TypeError):
            return default

    def _safe_date(self, val):
        if not val:
            return False
        try:
            return datetime.strptime(str(val).strip(), '%Y-%m-%d').date()
        except (ValueError, TypeError):
            return None

    def _get_clinic_info(self):
        company = request.env.company
        address_parts = [company.street, company.street2, company.city, company.state_id.name if company.state_id else '', company.zip]
        address = ', '.join(p for p in address_parts if p) or 'Ahmedabad, Gujarat, India'
        hours = request.env['ir.config_parameter'].sudo().get_param(
            'pawcare.clinic_working_hours', 'Mon – Sat: 9:00 AM – 8:00 PM · Sun: 10:00 AM – 2:00 PM'
        )
        return {
            'name': company.name or 'PashuMitra Pet Care',
            'phone': company.phone or '+91 79 4000 0000',
            'email': company.email or 'care@pawcare.example',
            'address': address,
            'hours': hours,
        }

    def _format_local_dt(self, dt_utc):
        if not dt_utc:
            return ''
        clinic_tz = self._get_clinic_tz()
        return pytz.utc.localize(dt_utc).astimezone(clinic_tz).strftime('%d %b %Y, %I:%M %p')

    def _compute_available_slots(self, service_type, date_str, staff_id=0):
        if service_type not in _ALLOWED_SERVICE_TYPES:
            return []
        clinic_tz = self._get_clinic_tz()
        target_date = self._safe_date(date_str)
        if not target_date:
            return []
        today_local = datetime.now(clinic_tz).date()
        if target_date < today_local:
            return []

        duration = 60 if service_type == 'grooming' else 20
        staff_role = 'groomer' if service_type == 'grooming' else 'vet'
        room_type = 'grooming' if service_type == 'grooming' else 'consultation'

        Staff = request.env['pawcare.staff'].sudo()
        staff_domain = [('role', '=', staff_role), ('is_available', '=', True), ('active', '=', True)]
        sid = self._safe_int(staff_id, 0)
        if sid:
            requested = Staff.browse(sid).exists()
            if requested and requested.role == staff_role and requested.active and requested.is_available:
                staff_domain.append(('id', '=', sid))
        staff_list = Staff.search(staff_domain)
        rooms = request.env['pawcare.room'].sudo().search([
            ('room_type', '=', room_type),
            ('active', '=', True),
            ('status', '!=', 'maintenance'),
        ])
        if not staff_list or not rooms:
            return []

        # Respect staff shift hours bounded by clinic hours (09:00–20:00 IST)
        min_hr = max(9, int(min(s.work_start_hour or 9.0 for s in staff_list)))
        max_hr = min(20, int(max(s.work_end_hour or 19.0 for s in staff_list)))
        if max_hr <= min_hr:
            min_hr, max_hr = 9, 19

        day_start_local = clinic_tz.localize(datetime.combine(target_date, time(min_hr, 0)))
        day_end_local = clinic_tz.localize(datetime.combine(target_date, time(max_hr, 0)))
        day_start_utc = day_start_local.astimezone(pytz.utc).replace(tzinfo=None)
        day_end_utc = day_end_local.astimezone(pytz.utc).replace(tzinfo=None)

        existing = request.env['pawcare.appointment'].sudo().search([
            ('state', 'not in', ('cancelled', 'no_show')),
            ('start_datetime', '<', day_end_utc),
            ('end_datetime', '>', day_start_utc),
        ])

        now_utc = fields.Datetime.now()
        step = timedelta(minutes=30 if duration >= 30 else 20)
        cur = day_start_local
        slots = []
        while cur + timedelta(minutes=duration) <= day_end_local:
            slot_start_utc = cur.astimezone(pytz.utc).replace(tzinfo=None)
            slot_end_utc = slot_start_utc + timedelta(minutes=duration)
            local_start_hr = cur.hour + cur.minute / 60.0
            local_end_hr = local_start_hr + duration / 60.0
            if slot_start_utc > now_utc + timedelta(minutes=15):
                free_staff = False
                for st in staff_list:
                    sh_start = st.work_start_hour if st.work_start_hour is not None else 9.0
                    sh_end = st.work_end_hour if st.work_end_hour is not None else 20.0
                    if local_start_hr < sh_start or local_end_hr > sh_end:
                        continue
                    busy = existing.filtered(lambda a, s_id=st.id: a.staff_id.id == s_id and a.start_datetime < slot_end_utc and a.end_datetime > slot_start_utc)
                    if not busy and st.is_available_for_slot(slot_start_utc, slot_end_utc):
                        free_staff = st
                        break
                free_room = False
                for rm in rooms:
                    busy = existing.filtered(lambda a, r_id=rm.id: a.room_id.id == r_id and a.start_datetime < slot_end_utc and a.end_datetime > slot_start_utc)
                    if not busy:
                        free_room = rm
                        break
                if free_staff and free_room:
                    slots.append({
                        'value': cur.strftime('%Y-%m-%dT%H:%M'),
                        'label': cur.strftime('%I:%M %p'),
                        'staff_id': free_staff.id,
                        'staff_name': free_staff.name,
                        'room_id': free_room.id,
                        'room_name': free_room.name,
                    })
            cur += step
        return slots

    def _prepare_home_portal_values(self, counters):
        values = super()._prepare_home_portal_values(counters)
        partner = self._get_partner()
        if 'pet_count' in counters:
            values['pet_count'] = request.env['pawcare.pet'].sudo().search_count([
                ('partner_id', 'child_of', partner.id), ('active', '=', True),
            ])
        if 'pawcare_appt_count' in counters:
            values['pawcare_appt_count'] = request.env['pawcare.appointment'].sudo().search_count([
                ('partner_id', 'child_of', partner.id),
            ])
        if 'pawcare_vac_count' in counters:
            values['pawcare_vac_count'] = request.env['pawcare.vaccination'].sudo().search_count([
                ('partner_id', 'child_of', partner.id),
            ])
        if 'pawcare_boarding_count' in counters:
            values['pawcare_boarding_count'] = request.env['pawcare.boarding.booking'].sudo().search_count([
                ('partner_id', 'child_of', partner.id),
            ])
        return values

    # ============================================================
    # PAGE 1: CUSTOMER PORTAL DASHBOARD
    # ============================================================
    @http.route(['/my/pawcare'], type='http', auth='user', website=True)
    def portal_pawcare_home(self, **kw):
        partner = self._get_partner()
        today = self._local_today()
        now = fields.Datetime.now()
        exp_cutoff = today + timedelta(days=30)

        pets = request.env['pawcare.pet'].sudo().search([
            ('partner_id', 'child_of', partner.id),
            ('active', '=', True),
        ], order='name asc')

        upcoming_appts = request.env['pawcare.appointment'].sudo().search([
            ('partner_id', 'child_of', partner.id),
            ('state', 'in', ('pending', 'confirmed', 'checked_in', 'in_progress')),
            ('start_datetime', '>=', now - timedelta(hours=2)),
        ], order='start_datetime asc', limit=6)

        vacs_due = request.env['pawcare.vaccination'].sudo().search([
            ('partner_id', 'child_of', partner.id),
            ('state', 'in', ('upcoming', 'due_today', 'overdue')),
        ], order='next_due_date asc', limit=6)

        active_memberships = request.env['pawcare.membership'].sudo().search([
            ('partner_id', 'child_of', partner.id),
            ('state', '=', 'active'),
        ], order='expiry_date asc')

        expiring_memberships = active_memberships.filtered(
            lambda m: m.expiry_date and m.expiry_date <= exp_cutoff
        )

        invoices = request.env['account.move'].sudo().search([
            ('partner_id', 'child_of', partner.id),
            ('move_type', '=', 'out_invoice'),
            ('state', '=', 'posted'),
        ], order='invoice_date desc, id desc', limit=5)

        unpaid_invoices = request.env['account.move'].sudo().search([
            ('partner_id', 'child_of', partner.id),
            ('move_type', '=', 'out_invoice'),
            ('state', '=', 'posted'),
            ('amount_residual', '>', 0),
        ])
        pending_payments_total = sum(unpaid_invoices.mapped('amount_residual'))

        activity = []
        for c in request.env['pawcare.consultation'].sudo().search([
            ('partner_id', 'child_of', partner.id),
            ('state', '=', 'done'),
        ], order='consultation_date desc', limit=3):
            activity.append({
                'date': str(c.consultation_date or ''),
                'icon': 'fa-stethoscope',
                'title': f'Consultation for {c.pet_id.name}',
                'sub': f'Dr. {c.vet_id.name}' if c.vet_id else 'Veterinary visit',
            })
        for g in request.env['pawcare.grooming'].sudo().search([('partner_id', 'child_of', partner.id)], order='scheduled_datetime desc', limit=3):
            activity.append({
                'date': fields.Datetime.to_string(g.scheduled_datetime)[:10] if g.scheduled_datetime else '',
                'icon': 'fa-scissors',
                'title': f'Grooming visit — {g.pet_id.name}',
                'sub': g.state.replace('_', ' ').title(),
            })
        for v in request.env['pawcare.vaccination'].sudo().search([
            ('partner_id', 'child_of', partner.id),
            ('is_completed', '=', True),
            ('is_cancelled', '=', False),
            ('date_administered', '!=', False),
        ], order='date_administered desc', limit=3):
            activity.append({
                'date': str(v.date_administered),
                'icon': 'fa-medkit',
                'title': f'Vaccine: {v.vaccine_name} ({v.pet_id.name})',
                'sub': 'Completed',
            })
        for pay in request.env['account.payment'].sudo().search([
            ('partner_id', 'child_of', partner.id),
            ('payment_type', '=', 'inbound'),
            ('partner_type', '=', 'customer'),
            ('state', 'not in', ('draft', 'canceled', 'rejected')),
        ], order='date desc', limit=3):
            activity.append({
                'date': str(pay.date or ''),
                'icon': 'fa-inr',
                'title': f'Payment received: ₹{int(pay.amount):,}',
                'sub': pay.name or 'Receipt',
            })
        activity.sort(key=lambda x: x['date'], reverse=True)

        return request.render('pawcare_portal.portal_pawcare_dashboard', {
            'partner': partner,
            'pets': pets,
            'upcoming_appts': upcoming_appts,
            'vacs_due': vacs_due,
            'active_memberships': active_memberships,
            'expiring_memberships': expiring_memberships,
            'invoices': invoices,
            'pending_payments_total': pending_payments_total,
            'recent_activity': activity[:6],
            'clinic': self._get_clinic_info(),
            'page_name': 'pawcare_home',
        })

    # ============================================================
    # PAGE 2: MY PETS & PET DETAILS
    # ============================================================
    @http.route(['/my/pawcare/pets'], type='http', auth='user', website=True)
    def portal_my_pets(self, **kw):
        partner = self._get_partner()
        pets = request.env['pawcare.pet'].sudo().search([
            ('partner_id', 'child_of', partner.id),
            ('active', '=', True),
        ], order='name asc')
        pending_requests = request.env['pawcare.pet.request'].sudo().search([
            ('partner_id', 'child_of', partner.id),
        ], order='create_date desc', limit=10)
        return request.render('pawcare_portal.portal_my_pets', {
            'partner': partner,
            'pets': pets,
            'pending_requests': pending_requests,
            'selected_pet': False,
            'clinic': self._get_clinic_info(),
            'error': kw.get('error'),
            'success': kw.get('success'),
            'page_name': 'pawcare_pets',
        })

    @http.route(['/my/pawcare/pets/<int:pet_id>'], type='http', auth='user', website=True)
    def portal_pet_health_card(self, pet_id, **kw):
        partner = self._get_partner()
        pet = request.env['pawcare.pet'].sudo().browse(pet_id).exists()
        if not pet or pet.partner_id.commercial_partner_id.id != partner.id:
            raise AccessError(_('You are not authorized to view this pet record.'))

        pets = request.env['pawcare.pet'].sudo().search([
            ('partner_id', 'child_of', partner.id),
            ('active', '=', True),
        ], order='name asc')
        # Show only finalized (done) consultations so draft internal vet notes are never exposed
        consultations = request.env['pawcare.consultation'].sudo().search([
            ('pet_id', '=', pet.id),
            ('state', '=', 'done'),
        ], order='consultation_date desc')
        vaccinations = request.env['pawcare.vaccination'].sudo().search([('pet_id', '=', pet.id)], order='next_due_date desc, date_administered desc')
        appointments = request.env['pawcare.appointment'].sudo().search([('pet_id', '=', pet.id)], order='start_datetime desc')
        groomings = request.env['pawcare.grooming'].sudo().search([('pet_id', '=', pet.id)], order='scheduled_datetime desc')
        prescriptions = request.env['pawcare.prescription'].sudo().search([('pet_id', '=', pet.id)], order='prescription_date desc')
        pet_requests = request.env['pawcare.pet.request'].sudo().search([
            ('partner_id', 'child_of', partner.id),
            ('pet_id', '=', pet.id),
        ], order='create_date desc', limit=5)

        return request.render('pawcare_portal.portal_pet_health_card', {
            'partner': partner,
            'pets': pets,
            'pet': pet,
            'consultations': consultations,
            'vaccinations': vaccinations,
            'appointments': appointments,
            'groomings': groomings,
            'prescriptions': prescriptions,
            'pet_requests': pet_requests,
            'clinic': self._get_clinic_info(),
            'error': kw.get('error'),
            'success': kw.get('success'),
            'page_name': 'pawcare_pets',
        })

    @http.route(['/my/pawcare/pets/request'], type='http', auth='user', methods=['POST'], website=True, csrf=True)
    def portal_request_new_pet(self, **post):
        partner = self._get_partner()
        name = (post.get('pet_name') or '').strip()
        if not name:
            return request.redirect('/my/pawcare/pets?error=' + quote_plus('Pet name is required.'))
        species = post.get('species') or 'dog'
        if species not in _ALLOWED_SPECIES:
            return request.redirect('/my/pawcare/pets?error=' + quote_plus('Invalid species selected.'))
        gender = post.get('gender') or 'unknown'
        if gender not in _ALLOWED_GENDERS:
            return request.redirect('/my/pawcare/pets?error=' + quote_plus('Invalid gender selected.'))
        dob = False
        if post.get('date_of_birth'):
            dob = self._safe_date(post.get('date_of_birth'))
            if dob is None or dob > self._local_today():
                return request.redirect('/my/pawcare/pets?error=' + quote_plus('Enter a valid date of birth (not in the future).'))
        weight = 0.0
        if post.get('weight'):
            try:
                weight = float(post.get('weight'))
                if weight < 0:
                    return request.redirect('/my/pawcare/pets?error=' + quote_plus('Weight cannot be negative.'))
            except ValueError:
                return request.redirect('/my/pawcare/pets?error=' + quote_plus('Enter a valid numeric weight.'))
        try:
            request.env['pawcare.pet.request'].sudo().create({
                'request_type': 'new_pet',
                'partner_id': partner.id,
                'pet_name': name,
                'species': species,
                'breed': (post.get('breed') or '').strip() or False,
                'gender': gender,
                'date_of_birth': dob,
                'weight': weight,
                'color': (post.get('color') or '').strip() or False,
                'notes': (post.get('notes') or '').strip() or False,
                'state': 'pending',
            })
            return request.redirect('/my/pawcare/pets?success=' + quote_plus('Pet request submitted! Status: Pending Approval by clinic staff.'))
        except (ValidationError, ValueError) as exc:
            return request.redirect('/my/pawcare/pets?error=' + quote_plus(str(exc)))

    @http.route(['/my/pawcare/pets/<int:pet_id>/request-update'], type='http', auth='user', methods=['POST'], website=True, csrf=True)
    def portal_request_pet_update(self, pet_id, **post):
        partner = self._get_partner()
        pet = request.env['pawcare.pet'].sudo().browse(pet_id).exists()
        if not pet or pet.partner_id.commercial_partner_id.id != partner.id:
            raise AccessError(_('You are not authorized to request updates for this pet.'))
        name = (post.get('pet_name') or pet.name).strip()
        gender = post.get('gender') or pet.gender
        if gender not in _ALLOWED_GENDERS:
            return request.redirect(f'/my/pawcare/pets/{pet_id}?error=' + quote_plus('Invalid gender selected.'))
        dob = pet.date_of_birth or False
        if post.get('date_of_birth'):
            parsed = self._safe_date(post.get('date_of_birth'))
            if parsed is None or parsed > self._local_today():
                return request.redirect(f'/my/pawcare/pets/{pet_id}?error=' + quote_plus('Enter a valid date of birth (not in the future).'))
            dob = parsed
        weight = pet.weight or 0.0
        if post.get('weight'):
            try:
                weight = float(post.get('weight'))
                if weight < 0:
                    return request.redirect(f'/my/pawcare/pets/{pet_id}?error=' + quote_plus('Weight cannot be negative.'))
            except ValueError:
                return request.redirect(f'/my/pawcare/pets/{pet_id}?error=' + quote_plus('Enter a valid numeric weight.'))
        try:
            request.env['pawcare.pet.request'].sudo().create({
                'request_type': 'update_pet',
                'partner_id': partner.id,
                'pet_id': pet.id,
                'pet_name': name,
                'species': pet.species,
                'breed': (post.get('breed') or pet.breed or '').strip() or False,
                'gender': gender,
                'date_of_birth': dob,
                'weight': weight,
                'color': (post.get('color') or pet.color or '').strip() or False,
                'notes': (post.get('notes') or '').strip() or False,
                'state': 'pending',
            })
            return request.redirect(f'/my/pawcare/pets/{pet_id}?success=' + quote_plus('Update request submitted for clinic verification. Verified records stay unchanged until approved.'))
        except (ValidationError, ValueError) as exc:
            return request.redirect(f'/my/pawcare/pets/{pet_id}?error=' + quote_plus(str(exc)))

    # ============================================================
    # PAGE 3: MY APPOINTMENTS & BOOKING
    # ============================================================
    @http.route(['/my/pawcare/appointments/slots'], type='jsonrpc', auth='user', website=True)
    def portal_appointment_slots(self, service_type='consultation', date_str='', staff_id=0, **kw):
        slots = self._compute_available_slots(service_type, date_str, staff_id=staff_id)
        return {'slots': slots}

    @http.route(['/my/pawcare/appointments'], type='http', auth='user', website=True)
    def portal_my_appointments(self, **kw):
        partner = self._get_partner()
        all_appts = request.env['pawcare.appointment'].sudo().search([
            ('partner_id', 'child_of', partner.id),
        ], order='start_datetime desc')
        upcoming_appts = all_appts.filtered(lambda a: a.state in ('pending', 'confirmed', 'checked_in', 'in_progress'))
        completed_appts = all_appts.filtered(lambda a: a.state == 'completed')
        cancelled_appts = all_appts.filtered(lambda a: a.state in ('cancelled', 'no_show'))

        pets = request.env['pawcare.pet'].sudo().search([('partner_id', 'child_of', partner.id), ('active', '=', True)])
        pending_pet_requests = request.env['pawcare.pet.request'].sudo().search_count([
            ('partner_id', 'child_of', partner.id),
            ('request_type', '=', 'new_pet'),
            ('state', '=', 'pending'),
        ])
        staff = request.env['pawcare.staff'].sudo().search([('role', 'in', ('vet', 'groomer')), ('is_available', '=', True), ('active', '=', True)])
        today_local = self._local_today()
        today_str = today_local.strftime('%Y-%m-%d')
        default_date = (today_local + timedelta(days=1)).strftime('%Y-%m-%d')
        preselected_service = (kw.get('service') or 'consultation').strip()
        if preselected_service not in _ALLOWED_SERVICE_TYPES:
            preselected_service = 'consultation'
        initial_slots = self._compute_available_slots(preselected_service, default_date)
        now_local_min = (datetime.now(self._get_clinic_tz()) + timedelta(hours=2)).strftime('%Y-%m-%dT%H:%M')

        return request.render('pawcare_portal.portal_my_appointments', {
            'partner': partner,
            'upcoming_appts': upcoming_appts,
            'completed_appts': completed_appts,
            'cancelled_appts': cancelled_appts,
            'pets': pets,
            'pending_pet_requests': pending_pet_requests,
            'staff_list': staff,
            'today_str': today_str,
            'now_local_min': now_local_min,
            'default_date': default_date,
            'preselected_service': preselected_service,
            'initial_slots': initial_slots,
            'fmt_dt': self._format_local_dt,
            'clinic': self._get_clinic_info(),
            'error': kw.get('error'),
            'success': kw.get('success'),
            'page_name': 'pawcare_appointments',
        })

    @http.route(['/my/pawcare/appointments/book'], type='http', auth='user', methods=['POST'], website=True, csrf=True)
    def portal_book_appointment(self, **post):
        partner = self._get_partner()
        pet_id = self._safe_int(post.get('pet_id'), 0)
        pet = request.env['pawcare.pet'].sudo().browse(pet_id).exists()
        if not pet or not pet.active or pet.partner_id.commercial_partner_id.id != partner.id:
            return request.redirect('/my/pawcare/appointments?error=' + quote_plus('Invalid pet selection.'))

        service_type = (post.get('service_type') or 'consultation').strip()
        if service_type not in _ALLOWED_SERVICE_TYPES:
            return request.redirect('/my/pawcare/appointments?error=' + quote_plus('Invalid appointment service selected.'))

        start_raw = (post.get('start_datetime') or '').strip()
        if not start_raw:
            return request.redirect('/my/pawcare/appointments?error=' + quote_plus('Please select an available time slot.'))

        try:
            clinic_tz = self._get_clinic_tz()
            naive_dt = datetime.strptime(start_raw, '%Y-%m-%dT%H:%M')
            start_utc = clinic_tz.localize(naive_dt).astimezone(pytz.utc).replace(tzinfo=None)
            now_utc = fields.Datetime.now()
            if start_utc <= now_utc + timedelta(minutes=10):
                return request.redirect('/my/pawcare/appointments?error=' + quote_plus('Please choose a future appointment time slot.'))

            duration = 60 if service_type == 'grooming' else 20
            end_utc = start_utc + timedelta(minutes=duration)
            staff_role = 'groomer' if service_type == 'grooming' else 'vet'
            room_type = 'grooming' if service_type == 'grooming' else 'consultation'

            Appt = request.env['pawcare.appointment'].sudo()
            existing = Appt.search([
                ('state', 'not in', ('cancelled', 'no_show')),
                ('start_datetime', '<', end_utc),
                ('end_datetime', '>', start_utc),
            ])

            requested_staff_id = self._safe_int(post.get('staff_id'), 0)
            Staff = request.env['pawcare.staff'].sudo()
            if requested_staff_id:
                candidates = Staff.browse(requested_staff_id).exists()
                if not candidates or candidates.role != staff_role or not candidates.active or not candidates.is_available:
                    return request.redirect('/my/pawcare/appointments?error=' + quote_plus('Selected specialist is unavailable for this service.'))
            else:
                candidates = Staff.search([('role', '=', staff_role), ('active', '=', True), ('is_available', '=', True)])

            free_staff = False
            for st in candidates:
                busy = existing.filtered(lambda a, s_id=st.id: a.staff_id.id == s_id)
                if not busy and st.is_available_for_slot(start_utc, end_utc):
                    free_staff = st
                    break
            if not free_staff:
                return request.redirect('/my/pawcare/appointments?error=' + quote_plus('No specialist is available for the selected slot. Please pick another time.'))

            rooms = request.env['pawcare.room'].sudo().search([
                ('room_type', '=', room_type),
                ('active', '=', True),
                ('status', '!=', 'maintenance'),
            ])
            free_room = False
            for rm in rooms:
                if not existing.filtered(lambda a, r_id=rm.id: a.room_id.id == r_id):
                    free_room = rm
                    break
            if not free_room:
                return request.redirect('/my/pawcare/appointments?error=' + quote_plus('No room or grooming bay is available for the selected slot.'))

            appt = Appt.create({
                'pet_id': pet.id,
                'partner_id': partner.id,
                'service_type': service_type,
                'staff_id': free_staff.id,
                'room_id': free_room.id,
                'start_datetime': start_utc,
                'duration_minutes': duration,
                'booking_source': 'portal',
                'reason': (post.get('reason') or '').strip(),
                'state': 'pending',
            })
            return request.redirect('/my/pawcare/appointments?success=' + quote_plus(f'Booking submitted as Pending ({appt.name}). Our clinic will finalize shortly.'))
        except (ValidationError, UserError, ValueError) as e:
            return request.redirect('/my/pawcare/appointments?error=' + quote_plus(str(e)))

    @http.route(['/my/pawcare/appointments/<int:appt_id>/request-cancel'], type='http', auth='user', methods=['POST'], website=True, csrf=True)
    def portal_request_cancel_appointment(self, appt_id, **post):
        partner = self._get_partner()
        appt = request.env['pawcare.appointment'].sudo().browse(appt_id).exists()
        if not appt or appt.partner_id.commercial_partner_id.id != partner.id:
            raise AccessError(_('You are not authorized to modify this appointment.'))
        try:
            appt.action_request_cancel(reason=post.get('reason') or '')
            return request.redirect('/my/pawcare/appointments?success=' + quote_plus(f'Cancellation request submitted for {appt.name}.'))
        except (UserError, ValidationError) as e:
            return request.redirect('/my/pawcare/appointments?error=' + quote_plus(str(e)))

    @http.route(['/my/pawcare/appointments/<int:appt_id>/request-reschedule'], type='http', auth='user', methods=['POST'], website=True, csrf=True)
    def portal_request_reschedule_appointment(self, appt_id, **post):
        partner = self._get_partner()
        appt = request.env['pawcare.appointment'].sudo().browse(appt_id).exists()
        if not appt or appt.partner_id.commercial_partner_id.id != partner.id:
            raise AccessError(_('You are not authorized to modify this appointment.'))
        raw_dt = (post.get('new_datetime') or '').strip()
        try:
            clinic_tz = self._get_clinic_tz()
            naive_dt = datetime.strptime(raw_dt, '%Y-%m-%dT%H:%M')
            new_utc = clinic_tz.localize(naive_dt).astimezone(pytz.utc).replace(tzinfo=None)
            appt.action_request_reschedule(new_utc, reason=post.get('reason') or '')
            return request.redirect('/my/pawcare/appointments?success=' + quote_plus(f'Reschedule request submitted for {appt.name}.'))
        except (UserError, ValidationError, ValueError) as e:
            return request.redirect('/my/pawcare/appointments?error=' + quote_plus(str(e)))

    # ============================================================
    # PAGE 4: MY BILLING, PAYMENTS & MEMBERSHIPS
    # ============================================================
    @http.route(['/my/pawcare/billing'], type='http', auth='user', website=True)
    def portal_my_billing(self, **kw):
        partner = self._get_partner()
        today = self._local_today()
        exp_cutoff = today + timedelta(days=30)

        pets = request.env['pawcare.pet'].sudo().search([
            ('partner_id', 'child_of', partner.id),
            ('active', '=', True),
        ], order='name asc')

        invoices = request.env['account.move'].sudo().search([
            ('partner_id', 'child_of', partner.id),
            ('move_type', 'in', ('out_invoice', 'out_refund')),
            ('state', '=', 'posted'),
        ], order='invoice_date desc, id desc')

        # Exclude draft, canceled, and rejected payments from customer payment history
        payments = request.env['account.payment'].sudo().search([
            ('partner_id', 'child_of', partner.id),
            ('payment_type', '=', 'inbound'),
            ('partner_type', '=', 'customer'),
            ('state', 'not in', ('draft', 'canceled', 'rejected')),
        ], order='date desc, id desc', limit=30)

        memberships = request.env['pawcare.membership'].sudo().search([
            ('partner_id', 'child_of', partner.id),
        ], order='start_date desc, id desc')

        available_packages = request.env['pawcare.service.package'].sudo().search([
            ('active', '=', True),
        ], order='price asc')

        out_invs = invoices.filtered(lambda inv: inv.move_type == 'out_invoice')
        total_billed = sum(out_invs.mapped('amount_total'))
        total_due = sum(inv.amount_residual for inv in out_invs if inv.amount_residual > 0)
        total_paid = max(total_billed - total_due, 0.0)
        active_mem_count = len(memberships.filtered(lambda m: m.state == 'active'))
        pending_pkg_ids = set(memberships.filtered(lambda m: m.state == 'draft').mapped('package_id').ids)
        active_pkg_ids = set(memberships.filtered(lambda m: m.state == 'active').mapped('package_id').ids)

        has_online_provider = False
        if 'payment.provider' in request.env:
            has_online_provider = bool(request.env['payment.provider'].sudo().search_count([('state', 'in', ('enabled', 'test'))]))

        return request.render('pawcare_portal.portal_my_billing', {
            'partner': partner,
            'pets': pets,
            'today': today,
            'exp_cutoff': exp_cutoff,
            'invoices': invoices,
            'payments': payments,
            'memberships': memberships,
            'available_packages': available_packages,
            'pending_pkg_ids': pending_pkg_ids,
            'active_pkg_ids': active_pkg_ids,
            'total_billed': total_billed,
            'total_paid': total_paid,
            'total_due': total_due,
            'active_mem_count': active_mem_count,
            'has_online_provider': has_online_provider,
            'clinic': self._get_clinic_info(),
            'error': kw.get('error'),
            'success': kw.get('success'),
            'page_name': 'pawcare_billing',
        })

    @http.route(['/my/pawcare/memberships/<int:mem_id>/cancel-request'], type='http', auth='user', methods=['POST'], website=True, csrf=True)
    def portal_cancel_membership_request(self, mem_id, **post):
        partner = self._get_partner()
        mem = request.env['pawcare.membership'].sudo().browse(mem_id).exists()
        if not mem or mem.partner_id.commercial_partner_id.id != partner.id:
            raise AccessError(_('You are not authorized to access this membership.'))
        if mem.state != 'draft':
            return request.redirect('/my/pawcare/billing?error=' + quote_plus('Only pending requests can be cancelled online. Please contact the clinic.'))
        mem.write({'state': 'cancelled'})
        mem.message_post(body=_('Customer cancelled their pending package request via portal.'))
        return request.redirect('/my/pawcare/billing?success=' + quote_plus(f'Pending request {mem.name} has been cancelled.'))

    @http.route(['/my/pawcare/memberships/<int:mem_id>/request-renewal'], type='http', auth='user', methods=['POST'], website=True, csrf=True)
    def portal_request_membership_renewal(self, mem_id, **post):
        partner = self._get_partner()
        mem = request.env['pawcare.membership'].sudo().browse(mem_id).exists()
        if not mem or mem.partner_id.commercial_partner_id.id != partner.id:
            raise AccessError(_('You are not authorized to access this membership.'))
        if mem.state not in ('active', 'expired'):
            return request.redirect('/my/pawcare/billing?error=' + quote_plus('Only active or expired memberships can request renewal.'))
        mem.message_post(body=_('Customer requested membership renewal via portal. Please prepare renewal invoice & confirm payment.'))
        return request.redirect('/my/pawcare/billing?success=' + quote_plus(f'Renewal request sent for {mem.name}. Clinic staff will share your renewal invoice.'))

    @http.route(['/my/pawcare/packages/<int:pkg_id>/request-purchase'], type='http', auth='user', methods=['POST'], website=True, csrf=True)
    def portal_request_package_purchase(self, pkg_id, **post):
        partner = self._get_partner()
        pkg = request.env['pawcare.service.package'].sudo().browse(pkg_id).exists()
        if not pkg or not pkg.active:
            return request.redirect('/my/pawcare/billing?error=' + quote_plus('Selected package is no longer available.'))
        existing = request.env['pawcare.membership'].sudo().search([
            ('partner_id', '=', partner.id),
            ('package_id', '=', pkg.id),
            ('state', '=', 'draft'),
        ], limit=1)
        if existing:
            return request.redirect('/my/pawcare/billing?error=' + quote_plus(f'A pending request already exists for {pkg.name} ({existing.name}).'))
        if not pkg.allow_duplicate_active:
            active_dup = request.env['pawcare.membership'].sudo().search([
                ('partner_id', '=', partner.id),
                ('package_id', '=', pkg.id),
                ('state', '=', 'active'),
            ], limit=1)
            if active_dup:
                return request.redirect('/my/pawcare/billing?error=' + quote_plus(f'You already have an active membership for {pkg.name} ({active_dup.name}).'))
        today = self._local_today()
        pet_id = self._safe_int(post.get('pet_id'), 0)
        pet = request.env['pawcare.pet'].sudo().browse(pet_id).exists() if pet_id else False
        if pet and pet.partner_id.commercial_partner_id.id != partner.id:
            pet = False
        mem_vals = {
            'partner_id': partner.id,
            'package_id': pkg.id,
            'purchase_date': today,
            'start_date': today,
            'total_price': pkg.price,
            'state': 'draft',
        }
        if pet:
            mem_vals['pet_id'] = pet.id
        mem = request.env['pawcare.membership'].sudo().create(mem_vals)
        mem.message_post(body=_('Customer requested package purchase via portal. Awaiting payment verification before activation.'))
        return request.redirect('/my/pawcare/billing?success=' + quote_plus(f'Purchase request {mem.name} created for {pkg.name}. Activation follows verified payment.'))

    # Existing secondary compatibility routes preserved (upgraded to full portal UX)
    @http.route(['/my/pawcare/vaccinations'], type='http', auth='user', website=True)
    def portal_my_vaccinations(self, **kw):
        partner = self._get_partner()
        pets = request.env['pawcare.pet'].sudo().search([
            ('partner_id', 'child_of', partner.id),
            ('active', '=', True),
        ], order='name asc')
        all_vacs = request.env['pawcare.vaccination'].sudo().search([
            ('partner_id', 'child_of', partner.id),
        ], order='next_due_date asc, date_administered desc')

        total_count = len(all_vacs)
        upcoming_count = len(all_vacs.filtered(lambda v: v.state == 'upcoming'))
        due_today_count = len(all_vacs.filtered(lambda v: v.state == 'due_today'))
        overdue_count = len(all_vacs.filtered(lambda v: v.state == 'overdue'))
        completed_count = len(all_vacs.filtered(lambda v: v.state == 'completed'))

        pet_filter = self._safe_int(kw.get('pet_id'), 0)
        state_filter = (kw.get('state') or '').strip()
        q = (kw.get('q') or '').strip()

        vacs = all_vacs
        if pet_filter:
            vacs = vacs.filtered(lambda v: v.pet_id.id == pet_filter)
        if state_filter in ('upcoming', 'due_today', 'overdue', 'completed', 'cancelled'):
            vacs = vacs.filtered(lambda v: v.state == state_filter)
        if q:
            ql = q.lower()
            vacs = vacs.filtered(lambda v: (
                ql in (v.vaccine_name or '').lower()
                or ql in (v.batch_number or '').lower()
                or ql in (v.name or '').lower()
                or ql in (v.pet_id.name or '').lower()
            ))

        has_filters = bool(pet_filter or state_filter or q)

        return request.render('pawcare_portal.portal_my_vaccinations', {
            'partner': partner,
            'pets': pets,
            'vaccinations': vacs,
            'total_count': total_count,
            'upcoming_count': upcoming_count,
            'due_today_count': due_today_count,
            'overdue_count': overdue_count,
            'completed_count': completed_count,
            'pet_filter': pet_filter,
            'state_filter': state_filter,
            'search_q': q,
            'has_filters': has_filters,
            'clinic': self._get_clinic_info(),
            'page_name': 'pawcare_vaccinations',
        })

    @http.route(['/my/pawcare/boarding'], type='http', auth='user', website=True)
    def portal_my_boarding(self, **kw):
        partner = self._get_partner()
        today_local = self._local_today()
        pets = request.env['pawcare.pet'].sudo().search([
            ('partner_id', 'child_of', partner.id),
            ('active', '=', True),
        ], order='name asc')
        all_boardings = request.env['pawcare.boarding.booking'].sudo().search([
            ('partner_id', 'child_of', partner.id),
        ], order='check_in_date desc, id desc')

        active_stays = all_boardings.filtered(lambda b: b.state == 'checked_in')
        upcoming_stays = all_boardings.filtered(lambda b: b.state in ('draft', 'reserved', 'confirmed'))
        completed_stays = all_boardings.filtered(lambda b: b.state == 'checked_out')
        cancelled_stays = all_boardings.filtered(lambda b: b.state == 'cancelled')

        kennels = request.env['pawcare.kennel'].sudo().search([('active', '=', True)], order='kennel_type, code')
        avail_kennels = kennels.filtered(lambda k: k.status == 'available')
        dog_avail = len(avail_kennels.filtered(lambda k: k.kennel_type == 'dog'))
        cat_avail = len(avail_kennels.filtered(lambda k: k.kennel_type == 'cat'))
        nightly_rate = float(request.env['ir.config_parameter'].sudo().get_param('pawcare.boarding_nightly_rate', 900.0))

        default_in = (today_local + timedelta(days=1)).strftime('%Y-%m-%d')
        default_out = (today_local + timedelta(days=3)).strftime('%Y-%m-%d')

        return request.render('pawcare_portal.portal_my_boarding', {
            'partner': partner,
            'pets': pets,
            'boardings': all_boardings,
            'active_stays': active_stays,
            'upcoming_stays': upcoming_stays,
            'completed_stays': completed_stays,
            'cancelled_stays': cancelled_stays,
            'kennels': kennels,
            'avail_kennels': avail_kennels,
            'total_kennels': len(kennels),
            'dog_avail': dog_avail,
            'cat_avail': cat_avail,
            'nightly_rate': nightly_rate,
            'today_str': today_local.strftime('%Y-%m-%d'),
            'default_in': default_in,
            'default_out': default_out,
            'error': kw.get('error'),
            'success': kw.get('success'),
            'clinic': self._get_clinic_info(),
            'page_name': 'pawcare_boarding',
        })

    @http.route(['/my/pawcare/boarding/request'], type='http', auth='user', methods=['POST'], website=True, csrf=True)
    def portal_request_boarding(self, **post):
        partner = self._get_partner()
        pet_id = self._safe_int(post.get('pet_id'), 0)
        pet = request.env['pawcare.pet'].sudo().browse(pet_id).exists()
        if not pet or not pet.active or pet.partner_id.commercial_partner_id.id != partner.id:
            return request.redirect('/my/pawcare/boarding?error=' + quote_plus('Please select a valid pet linked to your account.'))

        check_in = self._safe_date(post.get('check_in_date'))
        check_out = self._safe_date(post.get('check_out_date'))
        today_local = self._local_today()
        if not check_in or not check_out:
            return request.redirect('/my/pawcare/boarding?error=' + quote_plus('Please enter valid check-in and check-out dates.'))
        if check_in < today_local:
            return request.redirect('/my/pawcare/boarding?error=' + quote_plus('Check-in date cannot be in the past.'))
        if check_out <= check_in:
            return request.redirect('/my/pawcare/boarding?error=' + quote_plus('Check-out date must be after check-in date.'))

        Kennel = request.env['pawcare.kennel'].sudo()
        species = pet.species if pet.species in ('dog', 'cat') else 'dog'
        available = Kennel.get_available_kennels(check_in, check_out, species=species)
        requested_kid = self._safe_int(post.get('kennel_id'), 0)
        kennel = available.filtered(lambda k: k.id == requested_kid)[:1] if requested_kid else available[:1]
        if not kennel:
            return request.redirect('/my/pawcare/boarding?error=' + quote_plus(f'No compatible {species} kennels are available for those dates. Please pick different dates.'))

        nightly_rate = float(request.env['ir.config_parameter'].sudo().get_param('pawcare.boarding_nightly_rate', 900.0))
        try:
            booking = request.env['pawcare.boarding.booking'].sudo().create({
                'pet_id': pet.id,
                'partner_id': partner.id,
                'kennel_id': kennel.id,
                'check_in_date': check_in,
                'check_out_date': check_out,
                'nightly_rate': nightly_rate,
                'special_diet': (post.get('special_diet') or '').strip() or False,
                'notes': (post.get('notes') or '').strip() or False,
                'emergency_contact': partner.emergency_contact_phone or partner.phone or False,
                'state': 'draft',
            })
            return request.redirect('/my/pawcare/boarding?success=' + quote_plus(f'Boarding enquiry {booking.name} submitted for {pet.name} ({kennel.name}). Clinic staff will confirm shortly.'))
        except (ValidationError, UserError, ValueError) as exc:
            return request.redirect('/my/pawcare/boarding?error=' + quote_plus(str(exc)))

    @http.route(['/my/pawcare/prescriptions'], type='http', auth='user', website=True)
    def portal_my_prescriptions(self, **kw):
        partner = self._get_partner()
        pets = request.env['pawcare.pet'].sudo().search([
            ('partner_id', 'child_of', partner.id),
            ('active', '=', True),
        ], order='name asc')
        # Exclude draft internal prescriptions from customer portal
        all_rx = request.env['pawcare.prescription'].sudo().search([
            ('partner_id', 'child_of', partner.id),
            ('state', '!=', 'draft'),
        ], order='prescription_date desc, id desc')

        total_rx = len(all_rx)
        active_rx = len(all_rx.filtered(lambda r: r.state == 'active'))
        dispensed_rx = len(all_rx.filtered(lambda r: r.state == 'dispensed'))
        total_meds = sum(len(r.line_ids) for r in all_rx)

        pet_filter = self._safe_int(kw.get('pet_id'), 0)
        state_filter = (kw.get('state') or '').strip()
        q = (kw.get('q') or '').strip()

        prescriptions = all_rx
        if pet_filter:
            prescriptions = prescriptions.filtered(lambda r: r.pet_id.id == pet_filter)
        if state_filter in ('active', 'dispensed', 'cancelled'):
            prescriptions = prescriptions.filtered(lambda r: r.state == state_filter)
        if q:
            ql = q.lower()
            prescriptions = prescriptions.filtered(lambda r: (
                ql in (r.name or '').lower()
                or ql in (r.pet_id.name or '').lower()
                or ql in (r.vet_id.name or '').lower()
                or any(ql in (ln.product_id.name or '').lower() for ln in r.line_ids)
            ))

        has_filters = bool(pet_filter or state_filter or q)

        return request.render('pawcare_portal.portal_my_prescriptions', {
            'partner': partner,
            'pets': pets,
            'prescriptions': prescriptions,
            'total_rx': total_rx,
            'active_rx': active_rx,
            'dispensed_rx': dispensed_rx,
            'total_meds': total_meds,
            'pet_filter': pet_filter,
            'state_filter': state_filter,
            'search_q': q,
            'has_filters': has_filters,
            'clinic': self._get_clinic_info(),
            'page_name': 'pawcare_prescriptions',
        })

    # ============================================================
    # CONTACT CLINIC & SUPPORT ENQUIRIES
    # ============================================================
    @http.route(['/my/pawcare/contact'], type='http', auth='user', website=True)
    def portal_contact_clinic(self, **kw):
        import re as _re
        partner = self._get_partner()
        pets = request.env['pawcare.pet'].sudo().search([
            ('partner_id', 'child_of', partner.id),
            ('active', '=', True),
        ], order='name asc')
        enquiries = request.env['pawcare.enquiry'].sudo().search([
            ('partner_id', 'child_of', partner.id),
        ], order='create_date desc, id desc', limit=20)
        clinic = self._get_clinic_info()
        phone_digits = _re.sub(r'\D', '', clinic.get('phone') or '')
        service_labels = dict(request.env['pawcare.enquiry']._fields['interested_service'].selection)

        return request.render('pawcare_portal.portal_contact_clinic', {
            'partner': partner,
            'pets': pets,
            'enquiries': enquiries,
            'clinic': clinic,
            'phone_digits': phone_digits,
            'service_labels': service_labels,
            'error': kw.get('error'),
            'success': kw.get('success'),
            'page_name': 'pawcare_contact',
        })

    @http.route(['/my/pawcare/contact/submit'], type='http', auth='user', methods=['POST'], website=True, csrf=True)
    def portal_contact_submit(self, **post):
        partner = self._get_partner()
        allowed_services = {'consultation', 'vaccination', 'grooming', 'boarding', 'puppy_pack', 'wellness', 'pharmacy'}
        service = (post.get('interested_service') or 'consultation').strip()
        if service not in allowed_services:
            service = 'consultation'
        message = (post.get('message') or '').strip()
        if not message:
            return request.redirect('/my/pawcare/contact?error=' + quote_plus('Please write a message before submitting.'))

        phone = (post.get('phone') or partner.phone or '').strip()
        email = (post.get('email') or partner.email or request.env.user.email or '').strip()
        pet_id = self._safe_int(post.get('pet_id'), 0)
        pet = request.env['pawcare.pet'].sudo().browse(pet_id).exists() if pet_id else False
        if pet and pet.partner_id.commercial_partner_id.id != partner.id:
            pet = False

        vals = {
            'contact_name': partner.name or request.env.user.name,
            'partner_id': partner.id,
            'phone': phone or False,
            'email': email or False,
            'source': 'website',
            'interested_service': service,
            'notes': message,
            'state': 'new',
        }
        if pet:
            vals.update({
                'pet_id': pet.id,
                'pet_name': pet.name,
                'pet_species': pet.species or False,
                'pet_breed': pet.breed or False,
            })
        try:
            enq = request.env['pawcare.enquiry'].sudo().create(vals)
            return request.redirect('/my/pawcare/contact?success=' + quote_plus(f'Thank you! Your message ({enq.name}) has been sent to our clinic team. We will get back to you shortly.'))
        except (ValidationError, UserError, ValueError) as exc:
            return request.redirect('/my/pawcare/contact?error=' + quote_plus(str(exc)))
