# -*- coding: utf-8 -*-
from datetime import timedelta
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError, UserError

CHECKLIST_STEPS = [
    'Pre-grooming Health Check',
    'Coat Inspection',
    'Bathing',
    'Drying',
    'Brushing',
    'Haircut & Styling',
    'Nail Trimming',
    'Ear Cleaning',
    'Final Inspection',
    'Customer Handover',
]


class PawcareGroomingServiceItem(models.Model):
    _name = 'pawcare.grooming.service'
    _description = 'Grooming Service Catalogue'
    _order = 'name'

    name = fields.Char(string='Service Name', required=True)
    product_id = fields.Many2one('product.product', string='Linked Billing Product')
    price = fields.Float(string='Price (INR)', default=500.0, required=True)
    duration_minutes = fields.Integer(string='Duration (min)', default=20, required=True)
    description = fields.Char(string='Description')
    active = fields.Boolean(default=True)


class PawcareGroomingServiceLine(models.Model):
    _name = 'pawcare.grooming.service.line'
    _description = 'Selected Grooming Service Line'

    grooming_id = fields.Many2one('pawcare.grooming', required=True, ondelete='cascade')
    service_id = fields.Many2one('pawcare.grooming.service', string='Service', required=True)
    quantity = fields.Integer(string='Qty', default=1)
    unit_price = fields.Float(string='Price (INR)')
    duration_minutes = fields.Integer(string='Duration (min)')
    subtotal = fields.Float(string='Subtotal', compute='_compute_subtotal', store=True)

    @api.depends('quantity', 'unit_price')
    def _compute_subtotal(self):
        for rec in self:
            rec.subtotal = (rec.quantity or 1) * (rec.unit_price or 0.0)


class PawcareGroomingChecklistLine(models.Model):
    _name = 'pawcare.grooming.checklist.line'
    _description = 'Grooming Checklist Step'
    _order = 'sequence asc, id asc'

    grooming_id = fields.Many2one('pawcare.grooming', required=True, ondelete='cascade')
    sequence = fields.Integer(default=10)
    name = fields.Char(string='Checklist Step', required=True)
    is_done = fields.Boolean(string='Done', default=False)
    done_at = fields.Datetime(string='Completed At', readonly=True)
    done_by_id = fields.Many2one('res.users', string='Completed By', readonly=True)
    notes = fields.Char(string='Notes')


class PawcareGrooming(models.Model):
    _name = 'pawcare.grooming'
    _description = 'Pet Grooming Session'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'scheduled_datetime desc'

    name = fields.Char(string='Grooming Ref', readonly=True, copy=False, default='New', index=True)
    pet_id = fields.Many2one('pawcare.pet', string='Pet', required=True, tracking=True, index=True)
    partner_id = fields.Many2one('res.partner', string='Pet Parent', required=True, tracking=True)
    pet_temperament = fields.Selection(related='pet_id.temperament', string='Temperament', readonly=True)
    appointment_id = fields.Many2one('pawcare.appointment', string='Appointment')
    groomer_id = fields.Many2one(
        'pawcare.staff',
        string='Groomer',
        required=True,
        domain=[('role', '=', 'groomer')],
        tracking=True,
    )
    bay_id = fields.Many2one(
        'pawcare.room',
        string='Grooming Bay',
        required=True,
        domain=[('room_type', '=', 'grooming')],
        tracking=True,
    )
    scheduled_datetime = fields.Datetime(string='Scheduled At', required=True, default=fields.Datetime.now, tracking=True, index=True)
    duration_minutes = fields.Integer(string='Duration (min)', default=60)
    end_datetime = fields.Datetime(string='End Time', compute='_compute_end_datetime', store=True, index=True)
    priority = fields.Selection(
        [('normal', 'Normal'), ('special_care', 'Special Care'), ('urgent', 'Urgent')],
        string='Priority',
        default='normal',
        tracking=True,
    )
    booking_source = fields.Selection(
        [('phone', 'Phone'), ('walk_in', 'Walk-in'), ('whatsapp', 'WhatsApp'), ('website', 'Website')],
        string='Booking Source',
        default='phone',
    )
    price = fields.Float(string='Total Price (INR)', default=1500.0)
    service_line_ids = fields.One2many('pawcare.grooming.service.line', 'grooming_id', string='Selected Services')
    checklist_ids = fields.One2many('pawcare.grooming.checklist.line', 'grooming_id', string='Grooming Checklist')
    next_recommended_date = fields.Date(string='Next Recommended Grooming')
    special_instructions = fields.Text(string='Special Instructions')
    bath_done = fields.Boolean(string='Bath Completed')
    haircut_done = fields.Boolean(string='Haircut / Styling')
    nail_trim_done = fields.Boolean(string='Nail Trim')
    ear_clean_done = fields.Boolean(string='Ear Cleaning')
    before_photo = fields.Image(string='Before Photo', max_width=1024, max_height=1024)
    after_photo = fields.Image(string='After Photo', max_width=1024, max_height=1024)
    invoice_id = fields.Many2one('account.move', string='Invoice', readonly=True, copy=False)
    state = fields.Selection(
        [
            ('scheduled', 'Scheduled'),
            ('checked_in', 'Checked In'),
            ('in_progress', 'In Progress'),
            ('waiting_owner', 'Waiting for Owner'),
            ('completed', 'Completed'),
            ('cancelled', 'Cancelled'),
        ],
        string='Status',
        default='scheduled',
        required=True,
        tracking=True,
        index=True,
    )
    notes = fields.Text(string='Groomer Notes')
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company)

    @api.depends('scheduled_datetime', 'duration_minutes')
    def _compute_end_datetime(self):
        for rec in self:
            if rec.scheduled_datetime:
                rec.end_datetime = rec.scheduled_datetime + timedelta(minutes=max(rec.duration_minutes or 60, 10))
            else:
                rec.end_datetime = False

    @api.onchange('pet_id')
    def _onchange_pet_id(self):
        if self.pet_id:
            self.partner_id = self.pet_id.partner_id

    @api.constrains('pet_id', 'groomer_id', 'bay_id', 'scheduled_datetime', 'end_datetime', 'state')
    def _check_grooming_rules(self):
        for rec in self:
            if rec.state == 'cancelled':
                continue
            if rec.pet_id.temperament in ('anxious', 'reactive') and not rec.groomer_id.is_senior:
                raise ValidationError(_(
                    'Pet %s is %s and must be assigned to a Senior Groomer.',
                    rec.pet_id.name,
                    rec.pet_id.temperament,
                ))
            if not rec.scheduled_datetime or not rec.end_datetime:
                continue
            # Concurrency-safe overlap prevention for groomer and grooming bay
            self.env.cr.execute("SELECT pg_advisory_xact_lock(%s, %s)", (hash('pawcare_groomer') & 0x7FFFFFFF, rec.groomer_id.id or 0))
            self.env.cr.execute("SELECT pg_advisory_xact_lock(%s, %s)", (hash('pawcare_bay') & 0x7FFFFFFF, rec.bay_id.id or 0))
            groomer_conflict = self.search([
                ('id', '!=', rec.id),
                ('groomer_id', '=', rec.groomer_id.id),
                ('state', '!=', 'cancelled'),
                ('scheduled_datetime', '<', rec.end_datetime),
                ('end_datetime', '>', rec.scheduled_datetime),
            ], limit=1)
            if groomer_conflict:
                raise ValidationError(_(
                    'Groomer conflict: %s is already booked by %s during this time slot.',
                    rec.groomer_id.name,
                    groomer_conflict.name,
                ))
            bay_conflict = self.search([
                ('id', '!=', rec.id),
                ('bay_id', '=', rec.bay_id.id),
                ('state', '!=', 'cancelled'),
                ('scheduled_datetime', '<', rec.end_datetime),
                ('end_datetime', '>', rec.scheduled_datetime),
            ], limit=1)
            if bay_conflict:
                raise ValidationError(_(
                    'Grooming bay conflict: %s is already booked by %s during this time slot.',
                    rec.bay_id.name,
                    bay_conflict.name,
                ))

    def _ensure_checklist(self):
        Line = self.env['pawcare.grooming.checklist.line']
        for rec in self:
            if not rec.checklist_ids:
                for idx, step in enumerate(CHECKLIST_STEPS, start=1):
                    Line.create({'grooming_id': rec.id, 'sequence': idx * 10, 'name': step})

    @api.model_create_multi
    def create(self, vals_list):
        seq = self.env['ir.sequence']
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = seq.next_by_code('pawcare.grooming') or 'New'
            if vals.get('pet_id') and not vals.get('partner_id'):
                vals['partner_id'] = self.env['pawcare.pet'].browse(vals['pet_id']).partner_id.id
        records = super().create(vals_list)
        records._ensure_checklist()
        return records

    def action_start(self):
        self.write({'state': 'in_progress'})

    def action_complete(self):
        self.write({
            'state': 'completed',
            'bath_done': True,
            'haircut_done': True,
            'nail_trim_done': True,
            'ear_clean_done': True,
        })

    def action_cancel(self):
        self.write({'state': 'cancelled'})

    def action_create_invoice(self):
        self.ensure_one()
        if self.invoice_id:
            return {
                'type': 'ir.actions.act_window',
                'res_model': 'account.move',
                'res_id': self.invoice_id.id,
                'view_mode': 'form',
            }
        default_product = self.env.ref('pawcare_core.product_service_grooming', raise_if_not_found=False)
        if not default_product:
            raise UserError(_('Full Grooming Session product is not configured.'))
        inv_lines = []
        if self.service_line_ids:
            for sl in self.service_line_ids:
                prod = sl.service_id.product_id or default_product
                inv_lines.append((0, 0, {
                    'product_id': prod.id,
                    'name': f'{sl.service_id.name} - {self.pet_id.name} ({self.name})',
                    'quantity': float(sl.quantity or 1),
                    'price_unit': sl.unit_price or sl.service_id.price,
                }))
        else:
            inv_lines.append((0, 0, {
                'product_id': default_product.id,
                'name': f'Full Grooming Session - {self.pet_id.name} ({self.name})',
                'quantity': 1.0,
                'price_unit': self.price or default_product.list_price,
            }))
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner_id.id,
            'invoice_origin': self.name,
            'invoice_line_ids': inv_lines,
        })
        self.invoice_id = invoice.id
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'account.move',
            'res_id': invoice.id,
            'view_mode': 'form',
        }
