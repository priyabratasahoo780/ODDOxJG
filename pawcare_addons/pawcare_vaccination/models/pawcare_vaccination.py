# -*- coding: utf-8 -*-
from datetime import date, datetime, timedelta
import pytz
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


class PawcareVaccineSchedule(models.Model):
    _name = 'pawcare.vaccine.schedule'
    _description = 'Vaccination Protocol / Schedule'
    _order = 'species, name'

    name = fields.Char(string='Vaccine Name', required=True)
    species = fields.Selection(
        [('dog', 'Dog'), ('cat', 'Cat'), ('bird', 'Bird'), ('rabbit', 'Rabbit'), ('all', 'All Species')],
        string='Target Species',
        default='dog',
        required=True,
    )
    booster_interval_days = fields.Integer(
        string='Next Due Interval (Days)',
        default=365,
        required=True,
        help='Days after administration until next booster is due (0 for single dose).',
    )
    reminder_days_before = fields.Integer(
        string='Reminder Lead Time (Days)',
        default=7,
    )
    product_id = fields.Many2one('product.product', string='Vaccine Product')
    is_core = fields.Boolean(string='Core Vaccine', default=True)
    notes = fields.Text(string='Protocol Notes')

    @api.constrains('booster_interval_days', 'reminder_days_before')
    def _check_intervals(self):
        for rec in self:
            if rec.booster_interval_days is not None and rec.booster_interval_days < 0:
                raise ValidationError(_('Booster interval days cannot be negative.'))
            if rec.reminder_days_before is not None and rec.reminder_days_before < 0:
                raise ValidationError(_('Reminder lead time cannot be negative.'))


class PawcareVaccination(models.Model):
    _name = 'pawcare.vaccination'
    _description = 'Pet Vaccination Record'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'next_due_date asc, date_administered desc'

    _LOCKED_CLINICAL_FIELDS = frozenset({
        'pet_id',
        'partner_id',
        'vaccine_name',
        'dose_number',
        'manufacturer',
        'dosage',
        'route',
        'administration_site',
        'vet_id',
        'product_id',
        'lot_id',
        'batch_number',
        'vaccine_expiry_date',
        'date_administered',
        'is_completed',
        'is_cancelled',
    })

    name = fields.Char(string='Vaccination Ref', readonly=True, copy=False, default='New', index=True)
    pet_id = fields.Many2one('pawcare.pet', string='Pet', required=True, tracking=True, index=True)
    partner_id = fields.Many2one('res.partner', string='Pet Parent', required=True, tracking=True, index=True)
    vet_id = fields.Many2one('pawcare.staff', string='Administered By', domain=[('role', '=', 'vet')], tracking=True)
    schedule_id = fields.Many2one('pawcare.vaccine.schedule', string='Vaccine Protocol', tracking=True)
    vaccine_name = fields.Char(string='Vaccine Name', required=True, tracking=True)
    dose_number = fields.Char(string='Dose Number', default='Dose 1', tracking=True)
    manufacturer = fields.Char(string='Manufacturer')
    dosage = fields.Char(string='Dose / Volume', help='e.g. 1 ml')
    route = fields.Selection(
        [
            ('subcutaneous', 'Subcutaneous (SC)'),
            ('intramuscular', 'Intramuscular (IM)'),
            ('intranasal', 'Intranasal (IN)'),
            ('oral', 'Oral'),
            ('other', 'Other'),
        ],
        string='Route',
        default='subcutaneous',
    )
    administration_site = fields.Char(string='Administration Site', help='e.g. Right Shoulder / Neck')
    appointment_id = fields.Many2one('pawcare.appointment', string='Linked Appointment')
    product_id = fields.Many2one('product.product', string='Vaccine Product')
    lot_id = fields.Many2one('stock.lot', string='Batch / Lot')
    batch_number = fields.Char(string='Batch Number', tracking=True)
    vaccine_expiry_date = fields.Date(string='Vaccine Expiry Date', tracking=True)
    date_administered = fields.Date(string='Administration Date', default=fields.Date.context_today, tracking=True)
    next_due_date = fields.Date(string='Next Due Date', tracking=True, index=True)
    state = fields.Selection(
        [
            ('upcoming', 'Upcoming'),
            ('due_today', 'Due Today'),
            ('overdue', 'Overdue'),
            ('completed', 'Completed'),
            ('cancelled', 'Cancelled'),
        ],
        string='Status',
        compute='_compute_state',
        store=True,
        tracking=True,
        index=True,
    )
    is_completed = fields.Boolean(string='Dose Administered', default=False, tracking=True)
    is_cancelled = fields.Boolean(string='Cancelled', default=False, tracking=True)
    administered_by_user_id = fields.Many2one('res.users', string='Recorded By', readonly=True, copy=False)
    reminder_sent = fields.Boolean(string='Reminder Sent', default=False)
    reminder_sent_date = fields.Date(string='Reminder Sent On', readonly=True)
    notes = fields.Text(string='Notes')
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company)

    def _local_today(self):
        tz_name = self.env.user.tz or self.env.context.get('tz') or 'Asia/Kolkata'
        try:
            tz = pytz.timezone(tz_name)
        except Exception:
            tz = pytz.timezone('Asia/Kolkata')
        return datetime.now(tz).date()

    def _is_manager_or_admin(self):
        return (
            self.env.su
            or self.env.user.has_group('pawcare_core.group_pawcare_admin')
            or self.env.user.has_group('pawcare_core.group_pawcare_manager')
        )

    def _is_vet_or_manager(self):
        return (
            self._is_manager_or_admin()
            or self.env.user.has_group('pawcare_core.group_pawcare_vet')
        )

    def _is_scheduler(self):
        return (
            self._is_vet_or_manager()
            or self.env.user.has_group('pawcare_core.group_pawcare_front_desk')
        )

    @api.onchange('pet_id')
    def _onchange_pet_id(self):
        if self.pet_id:
            self.partner_id = self.pet_id.partner_id

    @api.onchange('schedule_id')
    def _onchange_schedule_id(self):
        if self.schedule_id:
            self.vaccine_name = self.schedule_id.name
            self.product_id = self.schedule_id.product_id
            if self.date_administered and self.schedule_id.booster_interval_days > 0:
                self.next_due_date = self.date_administered + timedelta(days=self.schedule_id.booster_interval_days)

    @api.onchange('date_administered')
    def _onchange_date_administered(self):
        if self.date_administered and self.schedule_id and self.schedule_id.booster_interval_days > 0:
            self.next_due_date = self.date_administered + timedelta(days=self.schedule_id.booster_interval_days)

    @api.onchange('lot_id')
    def _onchange_lot_id(self):
        if self.lot_id:
            self.batch_number = self.lot_id.name
            if not self.product_id and self.lot_id.product_id:
                self.product_id = self.lot_id.product_id
            if self.lot_id.expiration_date:
                self.vaccine_expiry_date = self.lot_id.expiration_date.date()

    @api.depends('is_completed', 'is_cancelled', 'next_due_date')
    def _compute_state(self):
        today = self._local_today()
        for rec in self:
            if rec.is_cancelled:
                rec.state = 'cancelled'
            elif rec.is_completed and (not rec.next_due_date or rec.next_due_date > today + timedelta(days=30)):
                rec.state = 'completed'
            elif rec.next_due_date:
                if rec.next_due_date < today:
                    rec.state = 'overdue'
                elif rec.next_due_date == today:
                    rec.state = 'due_today'
                else:
                    rec.state = 'upcoming'
            else:
                rec.state = 'completed' if rec.is_completed else 'upcoming'

    @api.constrains('lot_id', 'product_id')
    def _check_lot_product_match(self):
        for rec in self:
            if rec.lot_id and rec.product_id and rec.lot_id.product_id != rec.product_id:
                raise ValidationError(_(
                    'Batch / Lot %(lot)s does not belong to vaccine product %(prod)s.',
                    lot=rec.lot_id.name,
                    prod=rec.product_id.display_name,
                ))

    @api.constrains('vaccine_expiry_date', 'lot_id', 'date_administered', 'is_completed')
    def _check_vaccine_expiry(self):
        now_dt = fields.Datetime.now()
        today = self._local_today()
        for rec in self:
            if not rec.is_completed:
                continue
            ref_date = rec.date_administered or today
            if rec.vaccine_expiry_date and rec.vaccine_expiry_date < ref_date:
                raise ValidationError(_(
                    'Cannot administer expired vaccine batch %s (expired on %s).',
                    rec.batch_number or rec.vaccine_name,
                    rec.vaccine_expiry_date,
                ))
            if rec.lot_id and rec.lot_id.expiration_date:
                lot_exp_date = rec.lot_id.expiration_date.date()
                if lot_exp_date < ref_date or (ref_date == today and rec.lot_id.expiration_date <= now_dt):
                    raise ValidationError(_(
                        'Cannot administer expired inventory batch %s (expired on %s).',
                        rec.lot_id.name,
                        lot_exp_date,
                    ))

    @api.constrains('lot_id', 'is_completed')
    def _check_lot_stock_available(self):
        Quant = self.env['stock.quant'].sudo()
        for rec in self:
            if not rec.is_completed or not rec.lot_id:
                continue
            product = rec.lot_id.product_id
            if not product or not getattr(product, 'is_storable', False):
                continue
            quants = Quant.search([
                ('lot_id', '=', rec.lot_id.id),
                ('location_id.usage', '=', 'internal'),
            ])
            if quants:
                available = sum(q.quantity - q.reserved_quantity for q in quants)
                if available <= 0:
                    raise ValidationError(_(
                        'Insufficient available stock for vaccine batch %s (available: %.2f).',
                        rec.lot_id.name,
                        available,
                    ))

    @api.constrains('date_administered', 'next_due_date', 'is_completed', 'is_cancelled')
    def _check_dates_and_flags(self):
        today = self._local_today()
        for rec in self:
            if rec.is_completed and rec.is_cancelled:
                raise ValidationError(_('A vaccination record cannot be both administered and cancelled.'))
            if rec.is_completed and rec.date_administered and rec.date_administered > today:
                raise ValidationError(_('Administration date cannot be in the future.'))
            if rec.date_administered and rec.next_due_date and rec.next_due_date < rec.date_administered:
                raise ValidationError(_('Next due date cannot be earlier than the administration date.'))

    @api.model_create_multi
    def create(self, vals_list):
        seq = self.env['ir.sequence']
        Lot = self.env['stock.lot']
        today = self._local_today()
        for vals in vals_list:
            if vals.get('is_completed') and not self._is_vet_or_manager():
                raise AccessError(_('Only authorized Veterinarians or Managers can record an administered vaccine dose.'))
            if vals.get('name', 'New') == 'New':
                vals['name'] = seq.next_by_code('pawcare.vaccination') or 'New'
            if vals.get('pet_id'):
                pet = self.env['pawcare.pet'].browse(vals['pet_id']).exists()
                if pet:
                    vals['partner_id'] = pet.partner_id.id
            if vals.get('lot_id'):
                lot = Lot.browse(vals['lot_id']).exists()
                if lot:
                    vals.setdefault('batch_number', lot.name)
                    if lot.product_id and not vals.get('product_id'):
                        vals['product_id'] = lot.product_id.id
                    if lot.expiration_date and not vals.get('vaccine_expiry_date'):
                        vals['vaccine_expiry_date'] = lot.expiration_date.date()
            if vals.get('schedule_id') and not vals.get('next_due_date'):
                sched = self.env['pawcare.vaccine.schedule'].browse(vals['schedule_id']).exists()
                if sched and sched.booster_interval_days > 0:
                    admin_raw = vals.get('date_administered')
                    admin_dt = fields.Date.from_string(admin_raw) if admin_raw else today
                    vals['next_due_date'] = admin_dt + timedelta(days=sched.booster_interval_days)
            if vals.get('is_completed') and not vals.get('administered_by_user_id'):
                vals['administered_by_user_id'] = self.env.user.id
        return super().create(vals_list)

    def write(self, vals):
        override = bool(self.env.context.get('manager_override')) and self._is_manager_or_admin()
        if vals.get('is_completed') and not self._is_vet_or_manager():
            raise AccessError(_('Only authorized Veterinarians or Managers can mark a vaccine dose as administered.'))

        if vals.get('lot_id'):
            lot = self.env['stock.lot'].browse(vals['lot_id']).exists()
            if lot:
                vals = dict(vals)
                vals.setdefault('batch_number', lot.name)
                if lot.product_id and 'product_id' not in vals:
                    vals['product_id'] = lot.product_id.id
                if lot.expiration_date and 'vaccine_expiry_date' not in vals:
                    vals['vaccine_expiry_date'] = lot.expiration_date.date()

        if not override and not self.env.su:
            locked_keys = self._LOCKED_CLINICAL_FIELDS.intersection(vals.keys())
            for rec in self:
                if rec.is_cancelled and vals:
                    raise UserError(_('Cancelled vaccination record %s is locked and cannot be modified.', rec.name))
                if rec.is_completed and locked_keys:
                    raise UserError(_(
                        'Administered vaccination record %s is immutable. Historical clinical fields cannot be overwritten.',
                        rec.name,
                    ))

        if vals.get('is_completed') and 'administered_by_user_id' not in vals:
            vals = dict(vals)
            vals['administered_by_user_id'] = self.env.user.id

        if 'next_due_date' in vals:
            new_due = fields.Date.from_string(vals['next_due_date']) if vals['next_due_date'] else False
            changed_recs = self.filtered(lambda r: r.next_due_date != new_due)
            if changed_recs and 'reminder_sent' not in vals:
                res = super().write(vals)
                super(PawcareVaccination, changed_recs).write({'reminder_sent': False, 'reminder_sent_date': False})
                return res

        res = super().write(vals)
        if override:
            for rec in self:
                rec.message_post(body=_('Manager override applied on vaccination record by %s.', self.env.user.name))
        return res

    def unlink(self):
        if not (self.env.su or self.env.user.has_group('pawcare_core.group_pawcare_admin')):
            for rec in self:
                if rec.is_completed:
                    raise UserError(_('Administered vaccination record %s cannot be deleted for audit compliance.', rec.name))
        return super().unlink()

    def action_mark_completed(self):
        if not self._is_vet_or_manager():
            raise AccessError(_('Only authorized Veterinarians or Managers can mark a vaccine dose as administered.'))
        for rec in self:
            if rec.is_cancelled:
                raise UserError(_('Cannot administer cancelled vaccination record %s.', rec.name))
        self.write({'is_completed': True, 'administered_by_user_id': self.env.user.id})

    def action_cancel(self, reason=''):
        if not self._is_scheduler():
            raise AccessError(_('You are not authorized to cancel vaccination schedules.'))
        clean_reason = (reason or '').strip()
        for rec in self:
            if rec.is_completed:
                raise UserError(_('Administered vaccination record %s cannot be cancelled.', rec.name))
            if rec.is_cancelled:
                continue
            super(PawcareVaccination, rec).write({'is_cancelled': True})
            msg = _('Vaccination schedule cancelled by %s.', self.env.user.name)
            if clean_reason:
                msg = _('Vaccination schedule cancelled by %(user)s. Reason: %(reason)s', user=self.env.user.name, reason=clean_reason)
            rec.message_post(body=msg)

    @api.model
    def _cron_process_vaccination_reminders(self):
        today = self._local_today()
        active_records = self.search([
            ('is_cancelled', '=', False),
            ('next_due_date', '!=', False),
        ])
        active_records._compute_state()
        candidates = active_records.filtered(lambda r: not r.reminder_sent and r.state in ('upcoming', 'due_today', 'overdue'))
        for rec in candidates:
            lead_days = rec.schedule_id.reminder_days_before if (rec.schedule_id and rec.schedule_id.reminder_days_before is not None) else 7
            cutoff = today + timedelta(days=lead_days)
            if rec.next_due_date > cutoff:
                continue
            status_label = 'OVERDUE' if rec.next_due_date < today else ('DUE TODAY' if rec.next_due_date == today else 'UPCOMING')
            rec.message_post(
                body=_(
                    'Vaccination reminder (%(status)s): %(vaccine)s for %(pet)s (Parent: %(parent)s) due on %(due)s.',
                    status=status_label,
                    vaccine=rec.vaccine_name,
                    pet=rec.pet_id.name,
                    parent=rec.partner_id.name,
                    due=rec.next_due_date,
                ),
            )
            super(PawcareVaccination, rec).write({'reminder_sent': True, 'reminder_sent_date': today})
