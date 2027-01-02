# -*- coding: utf-8 -*-
from datetime import datetime
import pytz
from odoo import http, _
from odoo.http import request
from odoo.exceptions import ValidationError, AccessError
from odoo.addons.portal.controllers.portal import CustomerPortal


class PawcarePortal(CustomerPortal):

    def _get_partner(self):
        return request.env.user.partner_id.commercial_partner_id

    def _prepare_home_portal_values(self, counters):
        values = super()._prepare_home_portal_values(counters)
        partner = self._get_partner()
        if 'pet_count' in counters:
            values['pet_count'] = request.env['pawcare.pet'].search_count([('partner_id', 'child_of', partner.id)])
        if 'pawcare_appt_count' in counters:
            values['pawcare_appt_count'] = request.env['pawcare.appointment'].search_count([('partner_id', 'child_of', partner.id)])
        if 'pawcare_vac_count' in counters:
            values['pawcare_vac_count'] = request.env['pawcare.vaccination'].search_count([('partner_id', 'child_of', partner.id)])
        if 'pawcare_boarding_count' in counters:
            values['pawcare_boarding_count'] = request.env['pawcare.boarding.booking'].search_count([('partner_id', 'child_of', partner.id)])
        return values

    @http.route(['/my/pawcare'], type='http', auth='user', website=True)
    def portal_pawcare_home(self, **kw):
        partner = self._get_partner()
        pets = request.env['pawcare.pet'].search([('partner_id', 'child_of', partner.id)])
        appts = request.env['pawcare.appointment'].search([('partner_id', 'child_of', partner.id)], limit=5)
        vacs = request.env['pawcare.vaccination'].search([
            ('partner_id', 'child_of', partner.id),
            ('state', 'in', ('upcoming', 'due_today', 'overdue')),
        ], limit=5)
        boardings = request.env['pawcare.boarding.booking'].search([
            ('partner_id', 'child_of', partner.id),
            ('state', 'in', ('reserved', 'checked_in')),
        ], limit=5)
        invoices = request.env['account.move'].sudo().search([
            ('partner_id', 'child_of', partner.id),
            ('move_type', '=', 'out_invoice'),
            ('state', '=', 'posted'),
        ], limit=5)
        return request.render('pawcare_portal.portal_pawcare_dashboard', {
            'partner': partner,
            'pets': pets,
            'appointments': appts,
            'vaccinations': vacs,
            'boardings': boardings,
            'invoices': invoices,
            'page_name': 'pawcare_home',
        })

    @http.route(['/my/pawcare/pets'], type='http', auth='user', website=True)
    def portal_my_pets(self, **kw):
        partner = self._get_partner()
        pets = request.env['pawcare.pet'].search([('partner_id', 'child_of', partner.id)])
        return request.render('pawcare_portal.portal_my_pets', {
            'pets': pets,
            'page_name': 'pawcare_pets',
        })

    @http.route(['/my/pawcare/pets/<int:pet_id>'], type='http', auth='user', website=True)
    def portal_pet_health_card(self, pet_id, **kw):
        partner = self._get_partner()
        pet = request.env['pawcare.pet'].browse(pet_id).exists()
        if not pet or pet.partner_id.commercial_partner_id.id != partner.id:
            raise AccessError(_('You are not authorized to view this pet record.'))
        consultations = request.env['pawcare.consultation'].search([('pet_id', '=', pet.id)])
        vaccinations = request.env['pawcare.vaccination'].search([('pet_id', '=', pet.id)])
        prescriptions = request.env['pawcare.prescription'].search([('pet_id', '=', pet.id)])
        return request.render('pawcare_portal.portal_pet_health_card', {
            'pet': pet,
            'consultations': consultations,
            'vaccinations': vaccinations,
            'prescriptions': prescriptions,
            'page_name': 'pawcare_pets',
        })

    @http.route(['/my/pawcare/appointments'], type='http', auth='user', website=True)
    def portal_my_appointments(self, **kw):
        partner = self._get_partner()
        appts = request.env['pawcare.appointment'].search([('partner_id', 'child_of', partner.id)])
        pets = request.env['pawcare.pet'].search([('partner_id', 'child_of', partner.id)])
        staff = request.env['pawcare.staff'].search([('role', 'in', ('vet', 'groomer')), ('is_available', '=', True)])
        rooms = request.env['pawcare.room'].search([('active', '=', True)])
        return request.render('pawcare_portal.portal_my_appointments', {
            'appointments': appts,
            'pets': pets,
            'staff_list': staff,
            'rooms': rooms,
            'error': kw.get('error'),
            'success': kw.get('success'),
            'page_name': 'pawcare_appointments',
        })

    @http.route(['/my/pawcare/appointments/book'], type='http', auth='user', methods=['POST'], website=True, csrf=True)
    def portal_book_appointment(self, **post):
        partner = self._get_partner()
        pet_id = int(post.get('pet_id') or 0)
        pet = request.env['pawcare.pet'].browse(pet_id).exists()
        if not pet or pet.partner_id.commercial_partner_id.id != partner.id:
            return request.redirect('/my/pawcare/appointments?error=Invalid+pet+selection')
        service_type = post.get('service_type') or 'consultation'
        start_raw = post.get('start_datetime')
        try:
            clinic_tz = pytz.timezone(request.env.user.tz or 'Asia/Kolkata')
            naive_dt = datetime.strptime(start_raw, '%Y-%m-%dT%H:%M')
            start_utc = clinic_tz.localize(naive_dt).astimezone(pytz.utc).replace(tzinfo=None)
            staff_role = 'groomer' if service_type == 'grooming' else 'vet'
            room_type = 'grooming' if service_type == 'grooming' else 'consultation'
            staff_id = int(post.get('staff_id') or 0)
            if not staff_id:
                staff_rec = request.env['pawcare.staff'].search([('role', '=', staff_role), ('is_available', '=', True)], limit=1)
                staff_id = staff_rec.id
            room = request.env['pawcare.room'].search([('room_type', '=', room_type), ('active', '=', True)], limit=1)
            duration = 60 if service_type == 'grooming' else 20
            request.env['pawcare.appointment'].create({
                'pet_id': pet.id,
                'partner_id': partner.id,
                'service_type': service_type,
                'staff_id': staff_id,
                'room_id': room.id,
                'start_datetime': start_utc,
                'duration_minutes': duration,
                'reason': post.get('reason') or '',
            })
            return request.redirect('/my/pawcare/appointments?success=Appointment+booked+successfully')
        except (ValidationError, ValueError) as e:
            return request.redirect(f'/my/pawcare/appointments?error={str(e)}')

    @http.route(['/my/pawcare/appointments/<int:appt_id>/cancel'], type='http', auth='user', methods=['POST'], website=True, csrf=True)
    def portal_cancel_appointment(self, appt_id, **post):
        partner = self._get_partner()
        appt = request.env['pawcare.appointment'].browse(appt_id).exists()
        if not appt or appt.partner_id.commercial_partner_id.id != partner.id:
            raise AccessError(_('You are not authorized to modify this appointment.'))
        if appt.state == 'confirmed':
            appt.action_cancel()
        return request.redirect('/my/pawcare/appointments?success=Appointment+cancelled')

    @http.route(['/my/pawcare/vaccinations'], type='http', auth='user', website=True)
    def portal_my_vaccinations(self, **kw):
        partner = self._get_partner()
        vacs = request.env['pawcare.vaccination'].search([('partner_id', 'child_of', partner.id)])
        return request.render('pawcare_portal.portal_my_vaccinations', {
            'vaccinations': vacs,
            'page_name': 'pawcare_vaccinations',
        })

    @http.route(['/my/pawcare/boarding'], type='http', auth='user', website=True)
    def portal_my_boarding(self, **kw):
        partner = self._get_partner()
        boardings = request.env['pawcare.boarding.booking'].search([('partner_id', 'child_of', partner.id)])
        return request.render('pawcare_portal.portal_my_boarding', {
            'boardings': boardings,
            'page_name': 'pawcare_boarding',
        })

    @http.route(['/my/pawcare/prescriptions'], type='http', auth='user', website=True)
    def portal_my_prescriptions(self, **kw):
        partner = self._get_partner()
        prescriptions = request.env['pawcare.prescription'].search([('partner_id', 'child_of', partner.id)])
        return request.render('pawcare_portal.portal_my_prescriptions', {
            'prescriptions': prescriptions,
            'page_name': 'pawcare_prescriptions',
        })
