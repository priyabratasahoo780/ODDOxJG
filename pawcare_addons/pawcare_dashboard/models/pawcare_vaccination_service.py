# -*- coding: utf-8 -*-
from datetime import date, timedelta
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError, UserError


class PawcareVaccinationService(models.AbstractModel):
    _name = 'pawcare.vaccination.service'
    _description = 'PawCare Vaccination Management 2-Page ORM Service'

    def _can_administer(self):
        return (
            self.env.user.has_group('pawcare_core.group_pawcare_vet')
            or self.env.user.has_group('pawcare_core.group_pawcare_manager')
            or self.env.su
        )

    def _serialize(self, v):
        state_map = dict(v._fields['state'].selection)
        route_map = dict(v._fields['route'].selection)
        return {
            'id': v.id,
            'name': v.name,
            'pet_id': v.pet_id.id,
            'pet_name': v.pet_id.name,
            'pet_species': v.pet_id.species or 'dog',
            'pet_breed': v.pet_id.breed or '',
            'pet_has_image': bool(v.pet_id.image_128),
            'partner_id': v.partner_id.id,
            'partner_name': v.partner_id.name,
            'partner_phone': v.partner_id.phone or '',
            'schedule_id': v.schedule_id.id or False,
            'vaccine_name': v.vaccine_name or '',
            'dose_number': v.dose_number or 'Dose 1',
            'manufacturer': v.manufacturer or '',
            'dosage': v.dosage or '',
            'route': v.route or 'subcutaneous',
            'route_label': route_map.get(v.route or 'subcutaneous', 'SC'),
            'administration_site': v.administration_site or '',
            'vet_id': v.vet_id.id or False,
            'vet_name': v.vet_id.name if v.vet_id else 'Unassigned',
            'product_id': v.product_id.id or False,
            'lot_id': v.lot_id.id or False,
            'batch_number': v.batch_number or '',
            'expiry_date': str(v.vaccine_expiry_date) if v.vaccine_expiry_date else '',
            'date_administered': str(v.date_administered) if v.date_administered else '',
            'next_due_date': str(v.next_due_date) if v.next_due_date else '',
            'is_completed': bool(v.is_completed),
            'is_cancelled': bool(v.is_cancelled),
            'reminder_sent': bool(v.reminder_sent),
            'state': v.state,
            'state_label': state_map.get(v.state, v.state),
            'notes': v.notes or '',
        }

    @api.model
    def get_meta(self):
        pets = self.env['pawcare.pet'].search([('active', '=', True)], order='name')
        vets = self.env['pawcare.staff'].search([('role', '=', 'vet'), ('active', '=', True)], order='name')
        schedules = self.env['pawcare.vaccine.schedule'].search([], order='species, name')
        lots = self.env['stock.lot'].search([('product_id.is_pharmacy_product', '=', True)], order='name', limit=80)
        return {
            'can_administer': self._can_administer(),
            'pets': [{'id': p.id, 'name': p.name, 'species': p.species, 'breed': p.breed or '', 'partner_id': p.partner_id.id, 'partner_name': p.partner_id.name} for p in pets],
            'vets': [{'id': v.id, 'name': v.name} for v in vets],
            'schedules': [{'id': s.id, 'name': s.name, 'species': s.species, 'interval': s.booster_interval_days, 'product_id': s.product_id.id or False} for s in schedules],
            'lots': [{'id': l.id, 'name': l.name, 'product_id': l.product_id.id, 'expiry': str(l.expiration_date.date()) if l.expiration_date else ''} for l in lots],
        }

    def _filtered_records(self, search='', date_from='', date_to='', species='all', vaccine='all', vet_id='all', state='all'):
        domain = []
        if species and species != 'all':
            domain.append(('pet_id.species', '=', species))
        if vaccine and vaccine != 'all':
            domain.append(('vaccine_name', '=ilike', vaccine))
        if vet_id and vet_id != 'all':
            domain.append(('vet_id', '=', int(vet_id)))
        if state and state != 'all':
            domain.append(('state', '=', state))
        if date_from:
            domain.append(('next_due_date', '>=', date_from))
        if date_to:
            domain.append(('next_due_date', '<=', date_to))
        q = (search or '').strip()
        if q:
            domain += [
                '|', '|', '|',
                ('pet_id.name', 'ilike', q),
                ('partner_id.name', 'ilike', q),
                ('partner_id.phone', 'ilike', q),
                ('vaccine_name', 'ilike', q),
            ]
        return self.env['pawcare.vaccination'].search(domain)

    @api.model
    def get_schedule_data(self, search='', date_from='', date_to='', species='all', vaccine='all', vet_id='all', state='all'):
        Vac = self.env['pawcare.vaccination']
        today = date.today()
        month_start = today.replace(day=1)

        all_recs = Vac.search([])
        kpis = {
            'upcoming': len(all_recs.filtered(lambda v: v.state == 'upcoming')),
            'due_today': len(all_recs.filtered(lambda v: v.state == 'due_today')),
            'overdue': len(all_recs.filtered(lambda v: v.state == 'overdue')),
            'completed_month': len(all_recs.filtered(lambda v: v.is_completed and v.date_administered and v.date_administered >= month_start)),
        }
        vaccines = sorted({v.vaccine_name for v in all_recs if v.vaccine_name})
        recs = self._filtered_records(search, date_from, date_to, species, vaccine, vet_id, state)
        rows = [self._serialize(v) for v in recs.sorted(key=lambda r: (r.state != 'overdue', r.state != 'due_today', r.next_due_date or date.max))]

        return {
            'kpis': kpis,
            'vaccines': vaccines,
            'rows': rows,
            'meta': self.get_meta(),
        }

    @api.model
    def get_records_data(
        self,
        search='',
        date_from='',
        date_to='',
        species='all',
        vaccine='all',
        vet_id='all',
        state='all',
        sort_by='next_due_date',
        sort_dir='asc',
        page=1,
        page_size=10,
    ):
        Vac = self.env['pawcare.vaccination']
        all_recs = Vac.search([])
        kpis = {
            'total': len(all_recs),
            'completed': len(all_recs.filtered(lambda v: v.is_completed and not v.is_cancelled)),
            'pending': len(all_recs.filtered(lambda v: not v.is_completed and not v.is_cancelled)),
            'overdue': len(all_recs.filtered(lambda v: v.state == 'overdue')),
        }
        vaccines = sorted({v.vaccine_name for v in all_recs if v.vaccine_name})
        recs = self._filtered_records(search, date_from, date_to, species, vaccine, vet_id, state)
        rows = [self._serialize(v) for v in recs]

        sort_map = {
            'name': lambda r: r['name'],
            'pet_name': lambda r: (r['pet_name'] or '').lower(),
            'partner_name': lambda r: (r['partner_name'] or '').lower(),
            'vaccine_name': lambda r: (r['vaccine_name'] or '').lower(),
            'date_administered': lambda r: r['date_administered'] or '',
            'next_due_date': lambda r: r['next_due_date'] or '9999-12-31',
            'vet_name': lambda r: (r['vet_name'] or '').lower(),
            'state': lambda r: r['state'],
        }
        rows.sort(key=sort_map.get(sort_by, sort_map['next_due_date']), reverse=(sort_dir == 'desc'))

        total = len(rows)
        page = max(int(page or 1), 1)
        page_size = max(int(page_size or 10), 1)
        total_pages = max((total + page_size - 1) // page_size, 1)
        page = min(page, total_pages)
        start = (page - 1) * page_size

        return {
            'kpis': kpis,
            'vaccines': vaccines,
            'rows': rows[start:start + page_size],
            'export_rows': rows,
            'pagination': {'page': page, 'page_size': page_size, 'total_records': total, 'total_pages': total_pages},
            'meta': self.get_meta(),
        }

    @api.model
    def save_vaccination(self, vals, rec_id=False):
        pet_id = int(vals.get('pet_id') or 0)
        vaccine_name = (vals.get('vaccine_name') or '').strip()
        schedule_id = int(vals.get('schedule_id') or 0) or False
        if not pet_id:
            raise ValidationError(_('Please select a pet.'))
        if not vaccine_name and schedule_id:
            vaccine_name = self.env['pawcare.vaccine.schedule'].browse(schedule_id).name
        if not vaccine_name:
            raise ValidationError(_('Vaccine name is required.'))

        pet = self.env['pawcare.pet'].browse(pet_id).exists()
        if not pet:
            raise UserError(_('Pet not found.'))

        is_completed = bool(vals.get('is_completed'))
        if is_completed and not self._can_administer():
            raise UserError(_('Only authorized Veterinarians can mark a vaccine dose as administered.'))

        admin_date = fields.Date.from_string(vals['date_administered']) if vals.get('date_administered') else date.today()
        expiry_date = fields.Date.from_string(vals['expiry_date']) if vals.get('expiry_date') else False
        next_due = fields.Date.from_string(vals['next_due_date']) if vals.get('next_due_date') else False

        if schedule_id and not next_due:
            interval = self.env['pawcare.vaccine.schedule'].browse(schedule_id).booster_interval_days or 365
            next_due = admin_date + timedelta(days=interval)

        # Strict expired vaccine blocking
        if is_completed and expiry_date and expiry_date < admin_date:
            raise ValidationError(_('Cannot administer an expired vaccine batch (expired on %s).', expiry_date))

        # Prevent accidental exact duplicate administered dose
        dose_no = (vals.get('dose_number') or 'Dose 1').strip()
        if is_completed and not rec_id:
            dup = self.env['pawcare.vaccination'].search([
                ('pet_id', '=', pet.id),
                ('vaccine_name', '=ilike', vaccine_name),
                ('dose_number', '=ilike', dose_no),
                ('date_administered', '=', admin_date),
                ('is_completed', '=', True),
            ], limit=1)
            if dup:
                raise ValidationError(_('Duplicate vaccination record detected (%s on %s).', dup.name, admin_date))

        clean = {
            'pet_id': pet.id,
            'partner_id': pet.partner_id.id,
            'schedule_id': schedule_id,
            'vaccine_name': vaccine_name,
            'dose_number': dose_no,
            'manufacturer': (vals.get('manufacturer') or '').strip() or False,
            'dosage': (vals.get('dosage') or '').strip() or False,
            'route': vals.get('route') or 'subcutaneous',
            'administration_site': (vals.get('administration_site') or '').strip() or False,
            'vet_id': int(vals['vet_id']) if vals.get('vet_id') else False,
            'lot_id': int(vals['lot_id']) if vals.get('lot_id') else False,
            'batch_number': (vals.get('batch_number') or '').strip() or False,
            'vaccine_expiry_date': expiry_date,
            'date_administered': admin_date,
            'next_due_date': next_due,
            'is_completed': is_completed,
            'notes': (vals.get('notes') or '').strip() or False,
        }
        if is_completed:
            clean['administered_by_user_id'] = self.env.user.id

        Vac = self.env['pawcare.vaccination']
        if rec_id:
            rec = Vac.browse(int(rec_id)).exists()
            if not rec:
                raise UserError(_('Vaccination record not found.'))
            rec.write(clean)
        else:
            rec = Vac.create(clean)
        return {'ok': True, 'record': self._serialize(rec)}

    @api.model
    def reschedule_due_date(self, rec_id, new_date):
        rec = self.env['pawcare.vaccination'].browse(int(rec_id)).exists()
        if not rec:
            raise UserError(_('Vaccination record not found.'))
        d = fields.Date.from_string(new_date)
        rec.write({'next_due_date': d, 'reminder_sent': False})
        rec.message_post(body=_('Next due date rescheduled to %s by %s.', d, self.env.user.name))
        return {'ok': True}

    @api.model
    def send_reminder(self, rec_id):
        rec = self.env['pawcare.vaccination'].browse(int(rec_id)).exists()
        if not rec:
            raise UserError(_('Vaccination record not found.'))
        if rec.reminder_sent:
            return {'ok': False, 'message': _('Reminder was already sent for this due date.')}
        rec.message_post(body=_(
            'Vaccination reminder queued for %(parent)s (%(pet)s — %(vac)s due %(due)s).',
            parent=rec.partner_id.name,
            pet=rec.pet_id.name,
            vac=rec.vaccine_name,
            due=rec.next_due_date,
        ))
        rec.write({'reminder_sent': True, 'reminder_sent_date': date.today()})
        return {'ok': True, 'message': _('Reminder logged and marked as sent.')}
