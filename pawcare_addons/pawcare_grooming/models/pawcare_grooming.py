# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError, UserError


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
    scheduled_datetime = fields.Datetime(string='Scheduled At', required=True, default=fields.Datetime.now, tracking=True)
    duration_minutes = fields.Integer(string='Duration (min)', default=60)
    price = fields.Float(string='Session Price (INR)', default=1500.0)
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
            ('in_progress', 'In Progress'),
            ('completed', 'Completed'),
            ('cancelled', 'Cancelled'),
        ],
        string='Status',
        default='scheduled',
        required=True,
        tracking=True,
    )
    notes = fields.Text(string='Groomer Notes')
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company)

    @api.onchange('pet_id')
    def _onchange_pet_id(self):
        if self.pet_id:
            self.partner_id = self.pet_id.partner_id

    @api.constrains('pet_id', 'groomer_id', 'state')
    def _check_senior_groomer_for_reactive(self):
        for rec in self:
            if rec.state == 'cancelled':
                continue
            if rec.pet_id.temperament in ('anxious', 'reactive') and not rec.groomer_id.is_senior:
                raise ValidationError(_(
                    'Pet %s is %s and must be assigned to a Senior Groomer.',
                    rec.pet_id.name,
                    rec.pet_id.temperament,
                ))

    @api.model_create_multi
    def create(self, vals_list):
        seq = self.env['ir.sequence']
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = seq.next_by_code('pawcare.grooming') or 'New'
            if vals.get('pet_id') and not vals.get('partner_id'):
                vals['partner_id'] = self.env['pawcare.pet'].browse(vals['pet_id']).partner_id.id
        return super().create(vals_list)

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
        product = self.env.ref('pawcare_core.product_service_grooming', raise_if_not_found=False)
        if not product:
            raise UserError(_('Full Grooming Session product is not configured.'))
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner_id.id,
            'invoice_origin': self.name,
            'invoice_line_ids': [(0, 0, {
                'product_id': product.id,
                'name': f'Full Grooming Session - {self.pet_id.name} ({self.name})',
                'quantity': 1.0,
                'price_unit': self.price or product.list_price,
            })],
        })
        self.invoice_id = invoice.id
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'account.move',
            'res_id': invoice.id,
            'view_mode': 'form',
        }
