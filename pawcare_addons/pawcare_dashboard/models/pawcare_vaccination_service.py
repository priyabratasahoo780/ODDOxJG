# -*- coding: utf-8 -*-
from datetime import date, datetime, timedelta
import pytz
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


class PawcareVaccinationService(models.AbstractModel):
    _name = 'pawcare.vaccination.service'
    _description = 'PawCare Vaccination Management 2-Page ORM Service'

    def _local_today(self):
        tz_name = self.env.user.tz or self.env.context.get('tz') or 'Asia/Kolkata'
        try:
            tz = pytz.timezone(tz_name)
        except Exception:
            tz = pytz.timezone('Asia/Kolkata')
        return datetime.now(tz).date()

    def _is_manager_or_admin(self):
        user = self.env.user
        return (
            self.env.su
            or user.has_group('pawcare_core.group_pawcare_admin')
            or user.has_group('pawcare_core.group_pawcare_manager')
        )

    def _can_administer(self):
        return (
            self._is_manager_or_admin()
            or self.env.user.has_group('pawcare_core.group_pawcare_vet')
        )

    def _can_schedule(self):
        return (
            self._can_administer()
            or self.env.user.has_group('pawcare_core.group_pawcare_front_desk')
        )

    def _check_read_access(self):
        if not self._can_schedule():
            raise AccessError(_('You are not authorized to access Vaccination Management records.'))

    def _check_schedule_access(self):
        if not self._can_schedule():
            raise AccessError(_('You are not authorized to schedule or modify vaccination records.'))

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

    def _lot_available_qty(self, lot):
        if not lot or not lot.product_id or not getattr(lot.product_id, 'is_storable', False):
            return None
        quants = self.env['stock.quant'].sudo().search([
            ('lot_id', '=', lot.id),
            ('location_id.usage', '=', 'internal'),
        ])
        if not quants:
            return None
        return round(sum(q.quantity - q.reserved_quantity for q in quants), 2)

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
            'reminder_sent_date': str(v.reminder_sent_date) if v.reminder_sent_date else '',
            'state': v.state,
            'state_label': state_map.get(v.state, v.state),
            'notes': v.notes or '',
        }

    @api.model
    def get_meta(self):
        self._check_read_access()
        now_dt = fields.Datetime.now()
        today = self._local_today()
        pets = self.env['pawcare.pet'].search([('active', '=', True)], order='name')
        vets = self.env['pawcare.staff'].search([('role', '=', 'vet'), ('active', '=', True)], order='name')
        schedules = self.env['pawcare.vaccine.schedule'].search([], order='species, name')
        lots = self.env['stock.lot'].sudo().search([('product_id.is_pharmacy_product', '=', True)], order='name', limit=80)
        return {
            'today': str(today),
            'can_administer': self._can_administer(),
            'can_schedule': self._can_schedule(),
            'pets': [{
                'id': p.id,
                'name': p.name,
                'species': p.species,
                'breed': p.breed or '',
                'partner_id': p.partner_id.id,
                'partner_name': p.partner_id.name,
            } for p in pets],
            'vets': [{'id': v.id, 'name': v.name} for v in vets],
            'schedules': [{
                'id': s.id,
                'name': s.name,
                'species': s.species,
                'interval': s.booster_interval_days,
                'product_id': s.product_id.id or False,
            } for s in schedules],
            'lots': [{
                'id': l.id,
                'name': l.name,
                'product_id': l.product_id.id,
                'expiry': str(l.expiration_date.date()) if l.expiration_date else '',
                'is_expired': bool(l.expiration_date and l.expiration_date <= now_dt),
                'available_qty': self._lot_available_qty(l),
            } for l in lots],
        }

    def _filtered_records(self, search='', date_from='', date_to='', species='all', vaccine='all', vet_id='all', state='all'):
        domain = []
        if species and species != 'all':
            domain.append(('pet_id.species', '=', species))
        if vaccine and vaccine != 'all':
            domain.append(('vaccine_name', '=ilike', vaccine))
        vid = self._safe_int(vet_id, 'veterinarian ID')
        if vid:
            domain.append(('vet_id', '=', vid))
        if state and state != 'all':
            domain.append(('state', '=', state))
        dt_from = self._safe_date(date_from, 'start date')
        dt_to = self._safe_date(date_to, 'end date')
        if dt_from and dt_to and dt_to < dt_from:
            raise ValidationError(_('End date cannot be earlier than start date.'))
        if dt_from:
            domain.append(('next_due_date', '>=', dt_from))
        if dt_to:
            domain.append(('next_due_date', '<=', dt_to))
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
        self._check_read_access()
        Vac = self.env['pawcare.vaccination']
        today = self._local_today()
        month_start = today.replace(day=1)

        all_recs = Vac.search([])
        kpis = {
            'upcoming': len(all_recs.filtered(lambda v: v.state == 'upcoming')),
            'due_today': len(all_recs.filtered(lambda v: v.state == 'due_today')),
            'overdue': len(all_recs.filtered(lambda v: v.state == 'overdue')),
            'completed_month': len(all_recs.filtered(
                lambda v: v.is_completed and not v.is_cancelled and v.date_administered and v.date_administered >= month_start
            )),
        }
        vaccines = sorted({v.vaccine_name for v in all_recs if v.vaccine_name})
        recs = self._filtered_records(search, date_from, date_to, species, vaccine, vet_id, state)
        rows = [
            self._serialize(v)
            for v in recs.sorted(key=lambda r: (r.state != 'overdue', r.state != 'due_today', r.state == 'cancelled', r.next_due_date or date.max))
        ]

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
        self._check_read_access()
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
        page_num = max(self._safe_int(page, 'page') or 1, 1)
        size_num = min(max(self._safe_int(page_size, 'page size') or 10, 1), 100)
        total_pages = max((total + size_num - 1) // size_num, 1)
        page_num = min(page_num, total_pages)
        start = (page_num - 1) * size_num

        return {
            'kpis': kpis,
            'vaccines': vaccines,
            'rows': rows[start:start + size_num],
            'export_rows': rows,
            'pagination': {
                'page': page_num,
                'page_size': size_num,
                'total_records': total,
                'total_pages': total_pages,
            },
            'meta': self.get_meta(),
        }

    @api.model
    def save_vaccination(self, vals, rec_id=False):
        self._check_schedule_access()
        if not isinstance(vals, dict):
            raise ValidationError(_('Invalid vaccination payload.'))

        Vac = self.env['pawcare.vaccination']
        existing = False
        if rec_id:
            existing_id = self._safe_int(rec_id, 'vaccination ID')
            existing = Vac.browse(existing_id).exists()
            if not existing:
                raise UserError(_('Vaccination record not found.'))
            if existing.is_cancelled:
                raise UserError(_('Cancelled vaccination records cannot be edited.'))
            if existing.is_completed:
                raise UserError(_('Administered vaccination record %s is immutable. Use Reschedule to update the next due date.', existing.name))

        pet_id = self._safe_int(vals.get('pet_id'), 'pet ID')
        schedule_id = self._safe_int(vals.get('schedule_id'), 'schedule ID') or False
        vet_id = self._safe_int(vals.get('vet_id'), 'veterinarian ID') or False
        lot_id = self._safe_int(vals.get('lot_id'), 'batch/lot ID') or False
        vaccine_name = (vals.get('vaccine_name') or '').strip()

        if not pet_id:
            raise ValidationError(_('Please select a pet.'))
        pet = self.env['pawcare.pet'].browse(pet_id).exists()
        if not pet:
            raise UserError(_('Pet not found.'))

        sched = False
        if schedule_id:
            sched = self.env['pawcare.vaccine.schedule'].browse(schedule_id).exists()
            if not sched:
                raise ValidationError(_('Selected vaccine protocol was not found.'))
            if not vaccine_name:
                vaccine_name = sched.name

        if not vaccine_name:
            raise ValidationError(_('Vaccine name is required.'))

        if vet_id and not self.env['pawcare.staff'].browse(vet_id).exists():
            raise ValidationError(_('Selected veterinarian was not found.'))

        lot = False
        if lot_id:
            lot = self.env['stock.lot'].sudo().browse(lot_id).exists()
            if not lot:
                raise ValidationError(_('Selected inventory batch/lot was not found.'))

        is_completed = bool(vals.get('is_completed'))
        if is_completed and not self._can_administer():
            raise AccessError(_('Only authorized Veterinarians or Managers can mark a vaccine dose as administered.'))

        today = self._local_today()
        admin_date = self._safe_date(vals.get('date_administered'), 'administration date') or today
        expiry_date = self._safe_date(vals.get('expiry_date'), 'expiry date')
        next_due = self._safe_date(vals.get('next_due_date'), 'next due date')

        if is_completed and admin_date > today:
            raise ValidationError(_('Administration date cannot be in the future.'))

        if sched and not next_due and sched.booster_interval_days > 0:
            next_due = admin_date + timedelta(days=sched.booster_interval_days)

        if next_due and next_due < admin_date:
            raise ValidationError(_('Next due date cannot be earlier than the administration date.'))

        # Enforce lot metadata & strict expired/stock validation server-side
        batch_number = (vals.get('batch_number') or '').strip() or False
        product_id = sched.product_id.id if (sched and sched.product_id) else False
        if lot:
            batch_number = batch_number or lot.name
            if lot.product_id:
                product_id = lot.product_id.id
            if lot.expiration_date:
                lot_exp = lot.expiration_date.date()
                if is_completed and (lot_exp < admin_date or (admin_date == today and lot.expiration_date <= fields.Datetime.now())):
                    raise ValidationError(_('Cannot administer an expired inventory batch (%s, expired on %s).', lot.name, lot_exp))
                expiry_date = expiry_date or lot_exp
            if is_completed:
                avail = self._lot_available_qty(lot)
                if avail is not None and avail <= 0:
                    raise ValidationError(_('Insufficient available stock for batch %s (available: %.2f).', lot.name, avail))

        if is_completed and expiry_date and expiry_date < admin_date:
            raise ValidationError(_('Cannot administer an expired vaccine batch (expired on %s).', expiry_date))

        allowed_routes = {'subcutaneous', 'intramuscular', 'intranasal', 'oral', 'other'}
        route = vals.get('route') or 'subcutaneous'
        if route not in allowed_routes:
            raise ValidationError(_('Invalid administration route selected.'))

        # Prevent accidental duplicate administered dose (both create and mark-completed update)
        dose_no = (vals.get('dose_number') or 'Dose 1').strip()
        if is_completed:
            dup_domain = [
                ('pet_id', '=', pet.id),
                ('vaccine_name', '=ilike', vaccine_name),
                ('dose_number', '=ilike', dose_no),
                ('date_administered', '=', admin_date),
                ('is_completed', '=', True),
                ('is_cancelled', '=', False),
            ]
            if existing:
                dup_domain.append(('id', '!=', existing.id))
            dup = Vac.search(dup_domain, limit=1)
            if dup:
                raise ValidationError(_('Duplicate vaccination record detected (%s on %s).', dup.name, admin_date))

        clean = {
            'pet_id': pet.id,
            'partner_id': pet.partner_id.id,
            'schedule_id': sched.id if sched else False,
            'vaccine_name': vaccine_name,
            'dose_number': dose_no,
            'manufacturer': (vals.get('manufacturer') or '').strip() or False,
            'dosage': (vals.get('dosage') or '').strip() or False,
            'route': route,
            'administration_site': (vals.get('administration_site') or '').strip() or False,
            'vet_id': vet_id,
            'product_id': product_id,
            'lot_id': lot.id if lot else False,
            'batch_number': batch_number,
            'vaccine_expiry_date': expiry_date,
            'date_administered': admin_date,
            'next_due_date': next_due,
            'is_completed': is_completed,
            'notes': (vals.get('notes') or '').strip() or False,
        }
        if is_completed:
            clean['administered_by_user_id'] = self.env.user.id

        if existing:
            existing.write(clean)
            rec = existing
            rec.message_post(body=_(
                'Vaccination record %(action)s by %(user)s.',
                action=_('marked administered') if is_completed else _('updated'),
                user=self.env.user.name,
            ))
        else:
            rec = Vac.create(clean)
        return {'ok': True, 'record': self._serialize(rec)}

    @api.model
    def reschedule_due_date(self, rec_id, new_date):
        self._check_schedule_access()
        rid = self._safe_int(rec_id, 'vaccination ID')
        rec = self.env['pawcare.vaccination'].browse(rid).exists()
        if not rec:
            raise UserError(_('Vaccination record not found.'))
        if rec.is_cancelled:
            raise UserError(_('Cannot reschedule a cancelled vaccination record.'))
        d = self._safe_date(new_date, 'due date')
        if not d:
            raise ValidationError(_('Please provide a valid due date.'))
        if rec.date_administered and d < rec.date_administered:
            raise ValidationError(_('Next due date cannot be earlier than the administration date.'))
        rec.write({'next_due_date': d, 'reminder_sent': False, 'reminder_sent_date': False})
        rec.message_post(body=_('Next due date rescheduled to %s by %s.', d, self.env.user.name))
        return {'ok': True}

    @api.model
    def cancel_vaccination(self, rec_id, reason=''):
        self._check_schedule_access()
        rid = self._safe_int(rec_id, 'vaccination ID')
        rec = self.env['pawcare.vaccination'].browse(rid).exists()
        if not rec:
            raise UserError(_('Vaccination record not found.'))
        rec.action_cancel(reason=reason)
        return {'ok': True}

    @api.model
    def send_reminder(self, rec_id):
        self._check_schedule_access()
        rid = self._safe_int(rec_id, 'vaccination ID')
        rec = self.env['pawcare.vaccination'].browse(rid).exists()
        if not rec:
            raise UserError(_('Vaccination record not found.'))
        if rec.is_cancelled:
            return {'ok': False, 'message': _('Cannot send a reminder for a cancelled vaccination.')}
        if not rec.next_due_date:
            return {'ok': False, 'message': _('No next due date configured for this record.')}
        if rec.state == 'completed':
            return {'ok': False, 'message': _('No reminder needed — this dose is already completed with no imminent booster due.')}
        if rec.reminder_sent:
            return {'ok': False, 'message': _('Reminder was already sent for this due date.')}
        rec.message_post(body=_(
            'Vaccination reminder logged for %(parent)s (%(pet)s — %(vac)s due %(due)s).',
            parent=rec.partner_id.name,
            pet=rec.pet_id.name,
            vac=rec.vaccine_name,
            due=rec.next_due_date,
        ))
        rec.write({'reminder_sent': True, 'reminder_sent_date': self._local_today()})
        return {'ok': True, 'message': _('Reminder logged and marked as sent.')}
