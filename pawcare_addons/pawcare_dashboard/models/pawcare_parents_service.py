# -*- coding: utf-8 -*-
import re
from datetime import date, timedelta
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError, UserError, AccessError

EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')


class PawcareParentsService(models.AbstractModel):
    _name = 'pawcare.parents.service'
    _description = 'PawCare Pet Parents 3-Page ORM Service'

    def _check_internal_access(self):
        user = self.env.user
        if user._is_public() or (user.has_group('base.group_portal') and not user.has_group('base.group_user')) or (not user.has_group('base.group_user') and not self.env.su):
            raise AccessError(_('Only authorized internal PawCare staff can access pet parent records.'))

    def _check_write_access(self):
        self._check_internal_access()
        user = self.env.user
        if not (
            self.env.su
            or user.has_group('pawcare_core.group_pawcare_admin')
            or user.has_group('pawcare_core.group_pawcare_manager')
            or user.has_group('pawcare_core.group_pawcare_front_desk')
        ):
            raise AccessError(_('Only Front Desk staff or Clinic Managers can create, edit, archive, or log notes on pet parents.'))

    def _can_view_billing(self):
        user = self.env.user
        return (
            self.env.su
            or user.has_group('pawcare_core.group_pawcare_admin')
            or user.has_group('pawcare_core.group_pawcare_manager')
            or user.has_group('pawcare_core.group_pawcare_front_desk')
            or user.has_group('account.group_account_invoice')
            or user.has_group('account.group_account_manager')
        )

    def _can_view_medical(self):
        user = self.env.user
        return (
            self.env.su
            or user.has_group('pawcare_core.group_pawcare_admin')
            or user.has_group('pawcare_core.group_pawcare_manager')
            or user.has_group('pawcare_core.group_pawcare_vet')
        )

    def _serialize_parent_summary(self, p, can_view_billing=True):
        return {
            'id': p.id,
            'code': p.pawcare_code or '',
            'name': p.name or '',
            'email': p.email or '',
            'phone': p.phone or '',
            'parent_alt_phone': p.parent_alt_phone or '',
            'parent_gender': p.parent_gender or '',
            'parent_dob': str(p.parent_dob) if p.parent_dob else '',
            'preferred_contact_method': p.preferred_contact_method or 'phone',
            'street': p.street or '',
            'street2': p.street2 or '',
            'city': p.city or '',
            'state_id': p.state_id.id if p.state_id else False,
            'state_name': p.state_id.name if p.state_id else '',
            'zip': p.zip or '',
            'country_id': p.country_id.id if p.country_id else False,
            'country_name': p.country_id.name if p.country_id else '',
            'emergency_contact_name': p.emergency_contact_name or '',
            'emergency_contact_relationship': p.emergency_contact_relationship or '',
            'emergency_contact_phone': p.emergency_contact_phone or '',
            'emergency_contact_alt_phone': p.emergency_contact_alt_phone or '',
            'customer_source': p.customer_source or '',
            'assigned_staff_id': p.assigned_staff_id.id if p.assigned_staff_id else False,
            'assigned_staff_name': p.assigned_staff_id.name if p.assigned_staff_id else '',
            'pet_parent_notes': p.pet_parent_notes or '',
            'registration_date': str(p.registration_date) if p.registration_date else '',
            'active': bool(p.active),
            'pet_count': p.pet_count,
            'outstanding_amount': round(p.pawcare_outstanding_amount or 0.0, 2) if can_view_billing else 0.0,
            'has_image': bool(p.image_128),
        }

    @api.model
    def get_form_options(self, parent_id=False):
        self._check_internal_access()
        user = self.env.user
        india = self.env['res.country'].sudo().search([('code', '=', 'IN')], limit=1)
        states = []
        default_state_id = False
        if india:
            state_recs = self.env['res.country.state'].sudo().search(
                [('country_id', '=', india.id)], order='name asc'
            )
            states = [{'id': s.id, 'name': s.name} for s in state_recs]
            gujarat = state_recs.filtered(lambda s: (s.code or '').upper() == 'GJ' or (s.name or '').lower() == 'gujarat')
            if gujarat:
                default_state_id = gujarat[0].id
        staff_recs = self.env['res.users'].sudo().search(
            [('share', '=', False), ('active', '=', True)], order='name asc'
        )
        staff = [{'id': u.id, 'name': u.name, 'role_label': self._get_role_label(u)} for u in staff_recs]
        existing_pets = []
        if parent_id:
            for pt in self.env['pawcare.pet'].sudo().search([('partner_id', '=', int(parent_id)), ('active', '=', True)], order='id asc'):
                existing_pets.append({
                    'id': pt.id,
                    'name': pt.name,
                    'species': pt.species or 'dog',
                    'breed': pt.breed or '',
                    'has_image': bool(pt.image_128),
                })
        can_vac = (
            user.has_group('pawcare_core.group_pawcare_admin')
            or user.has_group('pawcare_core.group_pawcare_manager')
            or user.has_group('pawcare_core.group_pawcare_front_desk')
            or user.has_group('pawcare_core.group_pawcare_vet')
        )
        unread_alerts = self.env['pawcare.vaccination'].sudo().search_count([('state', 'in', ('overdue', 'due_today'))]) if can_vac else 0
        return {
            'states': states,
            'staff': staff,
            'default_country_id': india.id if india else False,
            'default_country_name': india.name if india else 'India',
            'default_state_id': default_state_id,
            'default_staff_id': user.id,
            'existing_pets': existing_pets,
            'today_label': date.today().strftime('%a, %b %d, %Y'),
            'unread_alerts': unread_alerts,
            'user': {
                'id': user.id,
                'full_name': user.name or 'User',
                'role_label': self._get_role_label(user),
            },
        }

    def _get_role_label(self, user):
        if user.has_group('pawcare_core.group_pawcare_admin'):
            return 'System Administrator'
        if user.has_group('pawcare_core.group_pawcare_manager'):
            return 'Clinic Manager'
        if user.has_group('pawcare_core.group_pawcare_vet'):
            return 'Veterinarian'
        if user.has_group('pawcare_core.group_pawcare_groomer'):
            return 'Groomer'
        if user.has_group('pawcare_core.group_pawcare_caretaker'):
            return 'Boarding Caretaker'
        if user.has_group('pawcare_core.group_pawcare_pharmacy'):
            return 'Pharmacy Staff'
        return 'Front Desk Staff'

    @api.model
    def get_parents_list(
        self,
        search='',
        filter_key='all',
        sort_by='name',
        sort_dir='asc',
        page=1,
        page_size=10,
        city='',
        reg_date_from='',
        reg_date_to='',
    ):
        self._check_internal_access()
        can_bill = self._can_view_billing()
        user = self.env.user
        Partner = self.env['res.partner'].with_context(active_test=False)
        Pet = self.env['pawcare.pet'].sudo()
        Appt = self.env['pawcare.appointment'].sudo()
        today = date.today()
        month_start = today.replace(day=1)
        prev_month_end = month_start - timedelta(days=1)
        prev_month_start = prev_month_end.replace(day=1)

        # KPI counts (all pet parents — 100% live DB records)
        all_parents = Partner.search([('is_pet_parent', '=', True)])
        total_parents = len(all_parents)
        active_parents = len(all_parents.filtered(lambda p: p.active))
        active_pct = round((active_parents / total_parents) * 100) if total_parents else 0
        new_registrations = len(all_parents.filtered(
            lambda p: p.registration_date and p.registration_date >= month_start
        ))
        prev_registrations = len(all_parents.filtered(
            lambda p: p.registration_date and prev_month_start <= p.registration_date <= prev_month_end
        ))
        new_delta_pct = round(((new_registrations - prev_registrations) / prev_registrations) * 100) if prev_registrations else None
        total_pets = Pet.search_count([('active', '=', True), ('partner_id', 'in', all_parents.ids)]) if all_parents else 0
        avg_pets = round(total_pets / total_parents, 2) if total_parents else 0.0
        cities = sorted({(p.city or '').strip() for p in all_parents if (p.city or '').strip()})

        domain = [('is_pet_parent', '=', True)]
        if filter_key == 'active':
            domain.append(('active', '=', True))
        elif filter_key == 'inactive':
            domain.append(('active', '=', False))
        elif filter_key == 'new_month':
            domain.append(('registration_date', '>=', month_start))

        city_clean = (city or '').strip()
        if city_clean:
            domain.append(('city', '=ilike', city_clean))
        if reg_date_from:
            try:
                domain.append(('registration_date', '>=', fields.Date.to_date(reg_date_from)))
            except (ValueError, TypeError):
                pass
        if reg_date_to:
            try:
                domain.append(('registration_date', '<=', fields.Date.to_date(reg_date_to)))
            except (ValueError, TypeError):
                pass

        q = (search or '').strip()
        if q:
            domain += [
                '|', '|', '|', '|',
                ('name', 'ilike', q),
                ('phone', 'ilike', q),
                ('email', 'ilike', q),
                ('city', 'ilike', q),
                ('pawcare_code', 'ilike', q),
            ]

        records = Partner.search(domain)
        if filter_key == 'outstanding' and can_bill:
            records = records.filtered(lambda p: (p.pawcare_outstanding_amount or 0.0) > 0)

        rows = [self._serialize_parent_summary(p, can_view_billing=can_bill) for p in records]

        # Sorting (supports computed fields too)
        sort_map = {
            'name': lambda r: (r['name'] or '').lower(),
            'code': lambda r: r['code'] or '',
            'registration_date': lambda r: r['registration_date'] or '',
            'pet_count': lambda r: r['pet_count'] or 0,
            'outstanding_amount': lambda r: r['outstanding_amount'] or 0.0,
            'city': lambda r: (r['city'] or '').lower(),
        }
        key_fn = sort_map.get(sort_by, sort_map['name'])
        rows.sort(key=key_fn, reverse=(sort_dir == 'desc'))

        total_filtered = len(rows)
        page = max(int(page or 1), 1)
        page_size = min(max(int(page_size or 10), 1), 100)
        total_pages = max((total_filtered + page_size - 1) // page_size, 1)
        page = min(page, total_pages)
        start = (page - 1) * page_size
        paged_rows = rows[start:start + page_size]

        # Batch enrich paged rows with pet previews, visit counts & last visit date (no N+1)
        paged_ids = [r['id'] for r in paged_rows]
        pet_map = {pid: [] for pid in paged_ids}
        visit_counts = {pid: 0 for pid in paged_ids}
        last_visits = {}
        if paged_ids:
            for pt in Pet.search([('partner_id', 'in', paged_ids), ('active', '=', True)], order='id asc'):
                lst = pet_map.setdefault(pt.partner_id.id, [])
                if len(lst) < 3:
                    lst.append({
                        'id': pt.id,
                        'name': pt.name,
                        'species': pt.species or 'dog',
                        'has_image': bool(pt.image_128),
                    })
            for partner_rec, cnt in Appt._read_group(
                [('partner_id', 'in', paged_ids), ('state', 'not in', ('cancelled', 'no_show'))],
                ['partner_id'], ['__count'],
            ):
                visit_counts[partner_rec.id] = cnt
            for ap in Appt.search(
                [('partner_id', 'in', paged_ids), ('state', 'not in', ('cancelled', 'no_show')), ('start_datetime', '!=', False)],
                order='start_datetime desc',
            ):
                pid = ap.partner_id.id
                if pid not in last_visits:
                    last_visits[pid] = ap.start_datetime.strftime('%d %b %Y')
        for r in paged_rows:
            r['pet_previews'] = pet_map.get(r['id'], [])
            r['visit_count'] = visit_counts.get(r['id'], 0)
            r['last_visit'] = last_visits.get(r['id'], '—')

        can_vac = user.has_group('pawcare_core.group_pawcare_admin') or user.has_group('pawcare_core.group_pawcare_manager') or user.has_group('pawcare_core.group_pawcare_front_desk') or user.has_group('pawcare_core.group_pawcare_vet')
        unread_alerts = self.env['pawcare.vaccination'].sudo().search_count([('state', 'in', ('overdue', 'due_today'))]) if can_vac else 0

        return {
            'can_write': (
                self.env.su
                or user.has_group('pawcare_core.group_pawcare_admin')
                or user.has_group('pawcare_core.group_pawcare_manager')
                or user.has_group('pawcare_core.group_pawcare_front_desk')
            ),
            'can_view_billing': can_bill,
            'cities': cities,
            'today_label': today.strftime('%a, %b %d, %Y'),
            'unread_alerts': unread_alerts,
            'user': {
                'id': user.id,
                'full_name': user.name or 'User',
                'role_label': self._get_role_label(user),
            },
            'kpis': {
                'total_parents': total_parents,
                'active_parents': active_parents,
                'active_pct': active_pct,
                'new_registrations': new_registrations,
                'new_delta_pct': new_delta_pct,
                'total_pets': total_pets,
                'avg_pets': avg_pets,
            },
            'rows': paged_rows,
            'pagination': {
                'page': page,
                'page_size': page_size,
                'total_records': total_filtered,
                'total_pages': total_pages,
            },
        }

    @api.model
    def check_duplicate(self, email='', phone='', exclude_id=False):
        self._check_internal_access()
        Partner = self.env['res.partner'].with_context(active_test=False)
        duplicates = []
        email_clean = (email or '').strip()
        phone_clean = (phone or '').strip()
        base_domain = [('is_pet_parent', '=', True)]
        if exclude_id:
            base_domain.append(('id', '!=', int(exclude_id)))

        if email_clean:
            match = Partner.search(base_domain + [('email', '=ilike', email_clean)], limit=1)
            if match:
                duplicates.append({
                    'field': 'email',
                    'message': _('Email "%(val)s" is already registered to %(name)s (%(code)s).',
                                 val=email_clean, name=match.name, code=match.pawcare_code or '—'),
                })
        if phone_clean:
            match = Partner.search(base_domain + [('phone', '=', phone_clean)], limit=1)
            if match:
                duplicates.append({
                    'field': 'phone',
                    'message': _('Phone "%(val)s" is already registered to %(name)s (%(code)s).',
                                 val=phone_clean, name=match.name, code=match.pawcare_code or '—'),
                })
        return duplicates

    @api.model
    def save_parent(self, vals, parent_id=False):
        self._check_write_access()
        name = (vals.get('name') or '').strip()
        email = (vals.get('email') or '').strip()
        phone = (vals.get('phone') or '').strip()
        alt_phone = (vals.get('parent_alt_phone') or '').strip()
        emg_phone = (vals.get('emergency_contact_phone') or '').strip()
        emg_alt_phone = (vals.get('emergency_contact_alt_phone') or '').strip()
        is_draft = bool(vals.get('is_draft'))

        if not name:
            raise ValidationError(_('Parent name is required.'))
        if email and not EMAIL_RE.match(email):
            raise ValidationError(_('Please enter a valid email address.'))
        for label, num in (
            ('Phone number', phone),
            ('Alternate phone number', alt_phone),
            ('Emergency contact phone', emg_phone),
            ('Emergency alternate phone', emg_alt_phone),
        ):
            if num:
                digits = re.sub(r'\D', '', num)
                if len(digits) < 7 or len(digits) > 15:
                    raise ValidationError(_('%(lbl)s must contain between 7 and 15 digits.', lbl=label))

        # Duplicate guard (unless user explicitly confirmed override)
        if not vals.get('allow_duplicate'):
            dups = self.check_duplicate(email=email, phone=phone, exclude_id=parent_id)
            if dups:
                return {'ok': False, 'duplicates': dups}

        dob_val = False
        if vals.get('parent_dob'):
            try:
                dob_val = fields.Date.to_date(vals.get('parent_dob'))
            except (ValueError, TypeError):
                raise ValidationError(_('Please enter a valid Date of Birth.'))

        state_id = int(vals['state_id']) if vals.get('state_id') else False
        country_id = int(vals['country_id']) if vals.get('country_id') else False
        staff_id = int(vals['assigned_staff_id']) if vals.get('assigned_staff_id') else False

        clean_vals = {
            'name': name,
            'email': email or False,
            'phone': phone or False,
            'parent_alt_phone': alt_phone or False,
            'parent_gender': vals.get('parent_gender') or False,
            'parent_dob': dob_val,
            'preferred_contact_method': vals.get('preferred_contact_method') or 'phone',
            'street': (vals.get('street') or '').strip() or False,
            'street2': (vals.get('street2') or '').strip() or False,
            'city': (vals.get('city') or '').strip() or False,
            'state_id': state_id,
            'zip': (vals.get('zip') or '').strip() or False,
            'country_id': country_id,
            'emergency_contact_name': (vals.get('emergency_contact_name') or '').strip() or False,
            'emergency_contact_relationship': vals.get('emergency_contact_relationship') or False,
            'emergency_contact_phone': emg_phone or False,
            'emergency_contact_alt_phone': emg_alt_phone or False,
            'customer_source': vals.get('customer_source') or False,
            'assigned_staff_id': staff_id,
            'pet_parent_notes': (vals.get('pet_parent_notes') or '').strip() or False,
            'is_pet_parent': True,
            'customer_rank': 1,
        }
        if is_draft:
            clean_vals['active'] = False
        elif 'active' in vals:
            clean_vals['active'] = bool(vals.get('active'))

        if vals.get('image_1920'):
            img_data = vals['image_1920']
            if ',' in img_data:
                img_data = img_data.split(',', 1)[1]
            clean_vals['image_1920'] = img_data
        elif vals.get('clear_image'):
            clean_vals['image_1920'] = False

        Partner = self.env['res.partner'].with_context(active_test=False)
        if parent_id:
            partner = Partner.browse(int(parent_id)).exists()
            if not partner:
                raise UserError(_('Pet parent record not found.'))
            partner.write(clean_vals)
        else:
            clean_vals['registration_date'] = date.today()
            partner = Partner.create(clean_vals)

        return {'ok': True, 'parent': self._serialize_parent_summary(partner, can_view_billing=self._can_view_billing())}

    @api.model
    def delete_parent(self, parent_id):
        user = self.env.user
        if not (
            self.env.su
            or user.has_group('pawcare_core.group_pawcare_admin')
            or user.has_group('pawcare_core.group_pawcare_manager')
        ):
            raise AccessError(_('Only Clinic Managers or Administrators can archive or delete pet parents.'))
        partner = self.env['res.partner'].with_context(active_test=False).browse(int(parent_id)).exists()
        if not partner or not partner.is_pet_parent:
            raise UserError(_('Pet parent record not found.'))
        has_history = (
            bool(partner.pet_ids)
            or bool(self.env['pawcare.appointment'].search_count([('partner_id', '=', partner.id)]))
            or bool(self.env['account.move'].sudo().search_count([('partner_id', '=', partner.id), ('move_type', 'in', ('out_invoice', 'out_refund'))]))
            or ('pawcare.membership' in self.env and bool(self.env['pawcare.membership'].search_count([('partner_id', '=', partner.id)])))
        )
        if has_history:
            partner.write({'active': False})
            return {'ok': True, 'archived': True, 'message': _('Parent has linked pets or historical records, so the profile was safely archived instead of deleted.')}
        partner.unlink()
        return {'ok': True, 'archived': False, 'message': _('Pet parent deleted successfully.')}

    @api.model
    def restore_parent(self, parent_id):
        user = self.env.user
        if not (
            self.env.su
            or user.has_group('pawcare_core.group_pawcare_admin')
            or user.has_group('pawcare_core.group_pawcare_manager')
        ):
            raise AccessError(_('Only Clinic Managers or Administrators can restore pet parents.'))
        partner = self.env['res.partner'].with_context(active_test=False).browse(int(parent_id)).exists()
        if not partner or not partner.is_pet_parent:
            raise UserError(_('Pet parent record not found.'))
        partner.write({'active': True})
        return {'ok': True, 'message': _('Pet parent profile restored.')}

    @api.model
    def get_parent_detail(self, parent_id):
        self._check_internal_access()
        can_bill = self._can_view_billing()
        can_med = self._can_view_medical()
        user = self.env.user
        today = date.today()
        Partner = self.env['res.partner'].with_context(active_test=False)
        partner = Partner.browse(int(parent_id)).exists()
        if not partner or not partner.is_pet_parent:
            raise UserError(_('Pet parent record not found.'))

        pets = []
        for pet in partner.pet_ids.filtered(lambda x: x.active):
            health_status = 'Healthy'
            if pet.allergies or getattr(pet, 'medical_conditions', False):
                health_status = 'Needs Attention'
            pets.append({
                'id': pet.id,
                'code': pet.code or '',
                'name': pet.name,
                'species': pet.species or 'dog',
                'species_label': dict(pet._fields['species'].selection).get(pet.species, pet.species or '') if 'species' in pet._fields else (pet.species or ''),
                'breed': pet.breed or '',
                'age_display': pet.age_display or 'Unknown',
                'gender': pet.gender or '',
                'gender_label': dict(pet._fields['gender'].selection).get(pet.gender, pet.gender or '') if 'gender' in pet._fields else (pet.gender or ''),
                'weight': pet.weight or 0.0,
                'temperament': pet.temperament or 'calm',
                'health_status': health_status,
                'allergies': pet.allergies or '',
                'microchip_number': pet.microchip_number or '',
                'has_image': bool(pet.image_128),
            })

        Appt = self.env['pawcare.appointment'].sudo()
        all_appts = Appt.search([('partner_id', '=', partner.id)], order='start_datetime desc')
        non_cancelled = all_appts.filtered(lambda a: a.state not in ('cancelled', 'no_show'))
        completed_appts = all_appts.filtered(lambda a: a.state == 'completed')
        pending_today = len(all_appts.filtered(
            lambda a: a.start_datetime and a.start_datetime.date() == today and a.state in ('draft', 'confirmed', 'checked_in', 'in_progress')
        ))
        last_visit_label = ''
        for ap in non_cancelled:
            if ap.start_datetime:
                last_visit_label = ap.start_datetime.strftime('%b %d, %Y')
                break

        service_labels = dict(Appt._fields['service_type'].selection) if 'service_type' in Appt._fields else {}
        state_labels = dict(Appt._fields['state'].selection) if 'state' in Appt._fields else {}
        appointments = []
        for a in all_appts[:20]:
            appointments.append({
                'id': a.id,
                'name': a.name,
                'pet_name': a.pet_id.name,
                'service_type': service_labels.get(a.service_type, a.service_type or ''),
                'staff_name': a.staff_id.name,
                'start_datetime': fields.Datetime.to_string(a.start_datetime) if a.start_datetime else '',
                'date_short': a.start_datetime.strftime('%b %d, %Y') if a.start_datetime else '—',
                'state': a.state,
                'state_label': state_labels.get(a.state, (a.state or '').replace('_', ' ').title()),
            })

        invoices = []
        total_spent = 0.0
        pending_invoice_ref = ''
        if can_bill:
            all_invs = self.env['account.move'].sudo().search([
                ('partner_id', '=', partner.id),
                ('move_type', '=', 'out_invoice'),
                ('state', '!=', 'cancel'),
            ], order='invoice_date desc, id desc')
            for inv in all_invs:
                if inv.state == 'posted':
                    total_spent += (inv.amount_total or 0.0) - (inv.amount_residual or 0.0)
                    if inv.amount_residual > 0 and not pending_invoice_ref:
                        pending_invoice_ref = inv.name
            for inv in all_invs[:20]:
                pay_state = inv.payment_state or inv.state
                if pay_state in ('paid', 'in_payment'):
                    pay_label = 'Paid'
                    pay_tone = 'success'
                elif pay_state == 'partial':
                    pay_label = 'Partial'
                    pay_tone = 'warn'
                elif inv.state == 'posted' and (inv.amount_residual or 0.0) > 0:
                    pay_label = 'Pending'
                    pay_tone = 'warn'
                else:
                    pay_label = inv.state.title() if inv.state else 'Draft'
                    pay_tone = 'muted'
                invoices.append({
                    'id': inv.id,
                    'name': inv.name,
                    'invoice_date': str(inv.invoice_date) if inv.invoice_date else '',
                    'date_short': inv.invoice_date.strftime('%b %d, %Y') if inv.invoice_date else '—',
                    'amount_total': round(inv.amount_total or 0.0, 2),
                    'amount_residual': round(inv.amount_residual or 0.0, 2),
                    'state': inv.state,
                    'payment_state': pay_state,
                    'status_label': pay_label,
                    'status_tone': pay_tone,
                })

        medical = []
        if can_med:
            for c in self.env['pawcare.consultation'].sudo().search([('partner_id', '=', partner.id)], order='consultation_date desc', limit=15):
                medical.append({
                    'id': c.id,
                    'type': 'Consultation',
                    'model': 'pawcare.consultation',
                    'ref': c.name,
                    'pet_name': c.pet_id.name,
                    'date': fields.Datetime.to_string(c.consultation_date) if c.consultation_date else '',
                    'date_short': c.consultation_date.strftime('%b %d, %Y') if c.consultation_date else '',
                    'summary': c.diagnosis or c.symptoms or '',
                    'actor': c.vet_id.name,
                    'state': c.state,
                })
            for v in self.env['pawcare.vaccination'].sudo().search([('partner_id', '=', partner.id)], order='date_administered desc', limit=15):
                medical.append({
                    'id': v.id,
                    'type': 'Vaccination',
                    'model': 'pawcare.vaccination',
                    'ref': v.name,
                    'pet_name': v.pet_id.name,
                    'date': str(v.date_administered) if v.date_administered else '',
                    'date_short': v.date_administered.strftime('%b %d, %Y') if v.date_administered else '',
                    'summary': f'{v.vaccine_name} (Next due: {v.next_due_date or "N/A"})',
                    'actor': v.vet_id.name if v.vet_id else '',
                    'state': v.state,
                })
            medical.sort(key=lambda x: x['date'] or '', reverse=True)

        messages = []
        for msg in self.env['mail.message'].sudo().search([
            ('model', '=', 'res.partner'),
            ('res_id', '=', partner.id),
            ('message_type', 'in', ('comment', 'email', 'notification')),
        ], order='date desc', limit=20):
            body_text = re.sub(r'<[^>]+>', ' ', msg.body or '').strip()
            if not body_text:
                continue
            messages.append({
                'id': msg.id,
                'author': msg.author_id.name or 'System',
                'date': fields.Datetime.to_string(msg.date) if msg.date else '',
                'date_short': msg.date.strftime('%b %d, %Y') if msg.date else '',
                'body': body_text,
                'type': msg.message_type,
            })

        # Build unified Activity Timeline (latest real events + registration)
        timeline = []
        for m in medical[:4]:
            detail_text = f"{m['pet_name']} — {m['summary']}" if m['summary'] else f"{m['pet_name']} ({m['ref']})"
            if m['actor']:
                detail_text += f" by {m['actor']}"
            timeline.append({
                'key': f"med-{m['model']}-{m['id']}",
                'date_sort': m['date'] or '',
                'date_short': m['date_short'] or '—',
                'text': f"{m['type']} Recorded — {detail_text}",
            })
        for a in appointments[:4]:
            timeline.append({
                'key': f"appt-{a['id']}",
                'date_sort': a['start_datetime'] or '',
                'date_short': a['date_short'],
                'text': f"{a['service_type']} ({a['state_label']}) — {a['pet_name']}",
            })
        for msg in messages[:3]:
            timeline.append({
                'key': f"msg-{msg['id']}",
                'date_sort': msg['date'] or '',
                'date_short': msg['date_short'] or '—',
                'text': f"{msg['author']}: {msg['body'][:110]}",
            })
        timeline.sort(key=lambda x: x['date_sort'], reverse=True)
        timeline = timeline[:5]
        if partner.registration_date:
            timeline.append({
                'key': 'reg',
                'date_sort': str(partner.registration_date),
                'date_short': partner.registration_date.strftime('%b %d, %Y'),
                'text': f"Parent Account Created — {partner.name} registered as a Pet Parent.",
            })

        summary_data = self._serialize_parent_summary(partner, can_view_billing=can_bill)
        summary_data['customer_since'] = partner.registration_date.strftime('%b %d, %Y') if partner.registration_date else '—'
        summary_data['source_label'] = dict(partner._fields['customer_source'].selection).get(partner.customer_source, '') if partner.customer_source and 'customer_source' in partner._fields else ''
        summary_data['emg_rel_label'] = dict(partner._fields['emergency_contact_relationship'].selection).get(partner.emergency_contact_relationship, '') if partner.emergency_contact_relationship and 'emergency_contact_relationship' in partner._fields else ''
        summary_data['contact_method_label'] = dict(partner._fields['preferred_contact_method'].selection).get(partner.preferred_contact_method, 'Phone') if 'preferred_contact_method' in partner._fields else 'Phone'

        can_vac = (
            user.has_group('pawcare_core.group_pawcare_admin')
            or user.has_group('pawcare_core.group_pawcare_manager')
            or user.has_group('pawcare_core.group_pawcare_front_desk')
            or user.has_group('pawcare_core.group_pawcare_vet')
        )
        unread_alerts = self.env['pawcare.vaccination'].sudo().search_count([('state', 'in', ('overdue', 'due_today'))]) if can_vac else 0

        pet_names = [x['name'] for x in pets]
        pets_subtitle = ' & '.join(pet_names[:2]) + (f" +{len(pet_names) - 2} more" if len(pet_names) > 2 else '') if pet_names else 'No pets yet'

        return {
            'can_view_billing': can_bill,
            'can_view_medical': can_med,
            'today_label': today.strftime('%a, %b %d, %Y'),
            'unread_alerts': unread_alerts,
            'user': {
                'id': user.id,
                'full_name': user.name or 'User',
                'role_label': self._get_role_label(user),
            },
            'stats': {
                'total_pets': len(pets),
                'pets_subtitle': pets_subtitle,
                'total_visits': len(non_cancelled),
                'total_appointments': len(all_appts),
                'completed_visits': len(completed_appts),
                'pending_today': pending_today,
                'total_spent': round(total_spent, 2) if can_bill else 0.0,
                'last_visit': last_visit_label or '—',
                'pending_invoice_ref': pending_invoice_ref,
            },
            'parent': summary_data,
            'pets': pets,
            'appointments': appointments,
            'invoices': invoices,
            'medical': medical[:20],
            'messages': messages,
            'timeline': timeline,
        }

    @api.model
    def post_parent_note(self, parent_id, body):
        self._check_write_access()
        text = (body or '').strip()
        if not text:
            raise ValidationError(_('Note cannot be empty.'))
        partner = self.env['res.partner'].browse(int(parent_id)).exists()
        if not partner or not partner.is_pet_parent:
            raise UserError(_('Pet parent record not found.'))
        partner.message_post(body=text, message_type='comment')
        return {'ok': True}
