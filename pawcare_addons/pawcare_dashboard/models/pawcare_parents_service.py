# -*- coding: utf-8 -*-
import re
from datetime import date
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError, UserError

EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')


class PawcareParentsService(models.AbstractModel):
    _name = 'pawcare.parents.service'
    _description = 'PawCare Pet Parents 3-Page ORM Service'

    def _serialize_parent_summary(self, p):
        return {
            'id': p.id,
            'code': p.pawcare_code or '',
            'name': p.name or '',
            'email': p.email or '',
            'phone': p.phone or '',
            'street': p.street or '',
            'city': p.city or '',
            'zip': p.zip or '',
            'emergency_contact_name': p.emergency_contact_name or '',
            'emergency_contact_phone': p.emergency_contact_phone or '',
            'pet_parent_notes': p.pet_parent_notes or '',
            'registration_date': str(p.registration_date) if p.registration_date else '',
            'active': bool(p.active),
            'pet_count': p.pet_count,
            'outstanding_amount': round(p.pawcare_outstanding_amount or 0.0, 2),
            'has_image': bool(p.image_128),
        }

    @api.model
    def get_parents_list(
        self,
        search='',
        filter_key='all',
        sort_by='name',
        sort_dir='asc',
        page=1,
        page_size=10,
    ):
        Partner = self.env['res.partner'].with_context(active_test=False)
        today = date.today()
        month_start = today.replace(day=1)

        # KPI counts (all pet parents)
        all_parents = Partner.search([('is_pet_parent', '=', True)])
        total_parents = len(all_parents)
        active_parents = len(all_parents.filtered(lambda p: p.active))
        new_registrations = len(all_parents.filtered(
            lambda p: p.registration_date and p.registration_date >= month_start
        ))

        domain = [('is_pet_parent', '=', True)]
        if filter_key == 'active':
            domain.append(('active', '=', True))
        elif filter_key == 'inactive':
            domain.append(('active', '=', False))
        elif filter_key == 'new_month':
            domain.append(('registration_date', '>=', month_start))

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
        if filter_key == 'outstanding':
            records = records.filtered(lambda p: (p.pawcare_outstanding_amount or 0.0) > 0)

        rows = [self._serialize_parent_summary(p) for p in records]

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
        page_size = max(int(page_size or 10), 1)
        total_pages = max((total_filtered + page_size - 1) // page_size, 1)
        page = min(page, total_pages)
        start = (page - 1) * page_size
        paged_rows = rows[start:start + page_size]

        return {
            'kpis': {
                'total_parents': total_parents,
                'active_parents': active_parents,
                'new_registrations': new_registrations,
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
        name = (vals.get('name') or '').strip()
        email = (vals.get('email') or '').strip()
        phone = (vals.get('phone') or '').strip()

        if not name:
            raise ValidationError(_('Parent name is required.'))
        if email and not EMAIL_RE.match(email):
            raise ValidationError(_('Please enter a valid email address.'))
        if phone:
            digits = re.sub(r'\D', '', phone)
            if len(digits) < 7 or len(digits) > 15:
                raise ValidationError(_('Phone number must contain between 7 and 15 digits.'))

        # Duplicate guard (unless user explicitly confirmed override)
        if not vals.get('allow_duplicate'):
            dups = self.check_duplicate(email=email, phone=phone, exclude_id=parent_id)
            if dups:
                return {'ok': False, 'duplicates': dups}

        clean_vals = {
            'name': name,
            'email': email or False,
            'phone': phone or False,
            'street': (vals.get('street') or '').strip() or False,
            'city': (vals.get('city') or '').strip() or False,
            'zip': (vals.get('zip') or '').strip() or False,
            'emergency_contact_name': (vals.get('emergency_contact_name') or '').strip() or False,
            'emergency_contact_phone': (vals.get('emergency_contact_phone') or '').strip() or False,
            'pet_parent_notes': (vals.get('pet_parent_notes') or '').strip() or False,
            'is_pet_parent': True,
            'customer_rank': 1,
        }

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

        return {'ok': True, 'parent': self._serialize_parent_summary(partner)}

    @api.model
    def delete_parent(self, parent_id):
        partner = self.env['res.partner'].with_context(active_test=False).browse(int(parent_id)).exists()
        if not partner:
            raise UserError(_('Pet parent record not found.'))
        if partner.pet_ids:
            # Archive instead of hard-deleting when pets are linked (data safety)
            partner.write({'active': False})
            return {'ok': True, 'archived': True, 'message': _('Parent has linked pets, so the profile was archived instead of deleted.')}
        partner.unlink()
        return {'ok': True, 'archived': False, 'message': _('Pet parent deleted successfully.')}

    @api.model
    def get_parent_detail(self, parent_id):
        Partner = self.env['res.partner'].with_context(active_test=False)
        partner = Partner.browse(int(parent_id)).exists()
        if not partner:
            raise UserError(_('Pet parent record not found.'))

        pets = [{
            'id': pet.id,
            'code': pet.code or '',
            'name': pet.name,
            'species': pet.species,
            'breed': pet.breed or '',
            'age_display': pet.age_display or 'Unknown',
            'gender': pet.gender or '',
            'weight': pet.weight or 0.0,
            'temperament': pet.temperament or 'calm',
            'allergies': pet.allergies or '',
            'microchip_number': pet.microchip_number or '',
            'has_image': bool(pet.image_128),
        } for pet in partner.pet_ids]

        appointments = []
        for a in self.env['pawcare.appointment'].search([('partner_id', '=', partner.id)], order='start_datetime desc', limit=20):
            appointments.append({
                'id': a.id,
                'name': a.name,
                'pet_name': a.pet_id.name,
                'service_type': a.service_type,
                'staff_name': a.staff_id.name,
                'start_datetime': fields.Datetime.to_string(a.start_datetime) if a.start_datetime else '',
                'state': a.state,
            })

        invoices = []
        for inv in self.env['account.move'].search([
            ('partner_id', '=', partner.id),
            ('move_type', '=', 'out_invoice'),
        ], order='invoice_date desc, id desc', limit=20):
            invoices.append({
                'id': inv.id,
                'name': inv.name,
                'invoice_date': str(inv.invoice_date) if inv.invoice_date else '',
                'amount_total': round(inv.amount_total or 0.0, 2),
                'amount_residual': round(inv.amount_residual or 0.0, 2),
                'state': inv.state,
                'payment_state': inv.payment_state or '',
            })

        medical = []
        for c in self.env['pawcare.consultation'].search([('partner_id', '=', partner.id)], order='consultation_date desc', limit=15):
            medical.append({
                'id': c.id,
                'type': 'Consultation',
                'model': 'pawcare.consultation',
                'ref': c.name,
                'pet_name': c.pet_id.name,
                'date': fields.Datetime.to_string(c.consultation_date) if c.consultation_date else '',
                'summary': c.diagnosis or c.symptoms or '',
                'actor': c.vet_id.name,
                'state': c.state,
            })
        for v in self.env['pawcare.vaccination'].search([('partner_id', '=', partner.id)], order='date_administered desc', limit=15):
            medical.append({
                'id': v.id,
                'type': 'Vaccination',
                'model': 'pawcare.vaccination',
                'ref': v.name,
                'pet_name': v.pet_id.name,
                'date': str(v.date_administered) if v.date_administered else '',
                'summary': f'{v.vaccine_name} (Next due: {v.next_due_date or "N/A"})',
                'actor': v.vet_id.name if v.vet_id else '',
                'state': v.state,
            })
        medical.sort(key=lambda x: x['date'] or '', reverse=True)

        messages = []
        for msg in self.env['mail.message'].search([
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
                'body': body_text,
                'type': msg.message_type,
            })

        return {
            'parent': self._serialize_parent_summary(partner),
            'pets': pets,
            'appointments': appointments,
            'invoices': invoices,
            'medical': medical[:20],
            'messages': messages,
        }

    @api.model
    def post_parent_note(self, parent_id, body):
        text = (body or '').strip()
        if not text:
            raise ValidationError(_('Note cannot be empty.'))
        partner = self.env['res.partner'].browse(int(parent_id)).exists()
        if not partner:
            raise UserError(_('Pet parent record not found.'))
        partner.message_post(body=text, message_type='comment')
        return {'ok': True}
