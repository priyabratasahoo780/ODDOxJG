# -*- coding: utf-8 -*-
from datetime import date, timedelta
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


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
        help='Days after administration until next booster is due.',
    )
    reminder_days_before = fields.Integer(
        string='Reminder Lead Time (Days)',
        default=7,
    )
    product_id = fields.Many2one('product.product', string='Vaccine Product')
    is_core = fields.Boolean(string='Core Vaccine', default=True)
    notes = fields.Text(string='Protocol Notes')


class PawcareVaccination(models.Model):
    _name = 'pawcare.vaccination'
    _description = 'Pet Vaccination Record'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'next_due_date asc, date_administered desc'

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

    @api.onchange('pet_id')
    def _onchange_pet_id(self):
        if self.pet_id:
            self.partner_id = self.pet_id.partner_id

    @api.onchange('schedule_id')
    def _onchange_schedule_id(self):
        if self.schedule_id:
            self.vaccine_name = self.schedule_id.name
            self.product_id = self.schedule_id.product_id
            if self.date_administered and self.schedule_id.booster_interval_days:
                self.next_due_date = self.date_administered + timedelta(days=self.schedule_id.booster_interval_days)

    @api.onchange('date_administered')
    def _onchange_date_administered(self):
        if self.date_administered and self.schedule_id and self.schedule_id.booster_interval_days:
            self.next_due_date = self.date_administered + timedelta(days=self.schedule_id.booster_interval_days)

    @api.onchange('lot_id')
    def _onchange_lot_id(self):
        if self.lot_id:
            self.batch_number = self.lot_id.name
            if self.lot_id.expiration_date:
                self.vaccine_expiry_date = self.lot_id.expiration_date.date()

    @api.depends('is_completed', 'is_cancelled', 'next_due_date')
    def _compute_state(self):
        today = date.today()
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

    @api.constrains('vaccine_expiry_date', 'date_administered', 'is_completed')
    def _check_vaccine_expiry(self):
        for rec in self:
            if rec.is_completed and rec.vaccine_expiry_date and rec.date_administered:
                if rec.vaccine_expiry_date < rec.date_administered:
                    raise ValidationError(_(
                        'Cannot administer expired vaccine batch %s (expired on %s).',
                        rec.batch_number or rec.vaccine_name,
                        rec.vaccine_expiry_date,
                    ))

    @api.model_create_multi
    def create(self, vals_list):
        seq = self.env['ir.sequence']
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = seq.next_by_code('pawcare.vaccination') or 'New'
            if vals.get('pet_id') and not vals.get('partner_id'):
                vals['partner_id'] = self.env['pawcare.pet'].browse(vals['pet_id']).partner_id.id
            if vals.get('schedule_id') and not vals.get('next_due_date'):
                sched = self.env['pawcare.vaccine.schedule'].browse(vals['schedule_id'])
                admin_dt = fields.Date.from_string(vals.get('date_administered')) if vals.get('date_administered') else date.today()
                vals['next_due_date'] = admin_dt + timedelta(days=sched.booster_interval_days)
        return super().create(vals_list)

    def action_mark_completed(self):
        self.write({'is_completed': True})

    @api.model
    def _cron_process_vaccination_reminders(self):
        today = date.today()
        records = self.search([('next_due_date', '!=', False)])
        records._compute_state()
        upcoming_cutoff = today + timedelta(days=7)
        to_notify = self.search([
            ('reminder_sent', '=', False),
            ('next_due_date', '<=', upcoming_cutoff),
        ])
        for rec in to_notify:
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
            rec.reminder_sent = True
