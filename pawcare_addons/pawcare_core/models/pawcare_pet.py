# -*- coding: utf-8 -*-
from datetime import date
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class PawcarePet(models.Model):
    _name = 'pawcare.pet'
    _description = 'PawCare Pet Profile'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'name asc'

    name = fields.Char(string='Pet Name', required=True, tracking=True, index=True)
    code = fields.Char(string='Pet ID', readonly=True, copy=False, index=True)
    image_1920 = fields.Image(string='Pet Photo', max_width=1024, max_height=1024)
    image_128 = fields.Image(related='image_1920', max_width=128, max_height=128, store=True)

    partner_id = fields.Many2one(
        'res.partner',
        string='Pet Parent',
        required=True,
        tracking=True,
        index=True,
        ondelete='restrict',
    )
    partner_phone = fields.Char(related='partner_id.phone', string='Parent Phone', readonly=True)
    partner_email = fields.Char(related='partner_id.email', string='Parent Email', readonly=True)

    species = fields.Selection(
        [
            ('dog', 'Dog'),
            ('cat', 'Cat'),
            ('bird', 'Bird'),
            ('rabbit', 'Rabbit'),
            ('other', 'Other'),
        ],
        string='Species',
        required=True,
        default='dog',
        tracking=True,
        index=True,
    )
    breed = fields.Char(string='Breed', tracking=True, index=True)
    date_of_birth = fields.Date(string='Date of Birth', tracking=True)
    age_display = fields.Char(string='Age', compute='_compute_age_display')
    gender = fields.Selection(
        [
            ('male', 'Male'),
            ('female', 'Female'),
            ('unknown', 'Unknown'),
        ],
        string='Gender',
        default='unknown',
        tracking=True,
    )
    is_neutered = fields.Boolean(string='Neutered / Spayed', default=False)
    weight = fields.Float(string='Weight (kg)', digits=(6, 2), tracking=True)
    color = fields.Char(string='Coat / Color')
    microchip_number = fields.Char(string='Microchip Number', copy=False, index=True)

    temperament = fields.Selection(
        [
            ('calm', 'Calm / Friendly'),
            ('playful', 'Playful / Energetic'),
            ('shy', 'Shy / Nervous'),
            ('anxious', 'Anxious'),
            ('reactive', 'Reactive / Aggressive'),
        ],
        string='Temperament',
        default='calm',
        tracking=True,
    )
    allergies = fields.Text(string='Allergies', tracking=True)
    medical_conditions = fields.Text(string='Chronic / Medical Conditions', tracking=True)
    dietary_requirements = fields.Text(string='Special Dietary Requirements')
    notes = fields.Text(string='Additional Notes')
    active = fields.Boolean(default=True)
    company_id = fields.Many2one(
        'res.company',
        string='Company',
        default=lambda self: self.env.company,
    )
    document_ids = fields.Many2many(
        'ir.attachment',
        'pawcare_pet_attachment_rel',
        'pet_id',
        'attachment_id',
        string='Documents & Certificates',
    )
    document_count = fields.Integer(compute='_compute_document_count', string='Documents')
    billing_invoice_count = fields.Integer(compute='_compute_billing_invoice_count', string='Invoices')

    _microchip_uniq = models.Constraint(
        'UNIQUE(microchip_number)',
        'Microchip number must be unique across all pets!',
    )

    @api.depends('date_of_birth')
    def _compute_age_display(self):
        today = date.today()
        for pet in self:
            if not pet.date_of_birth:
                pet.age_display = 'Unknown'
                continue
            delta_days = (today - pet.date_of_birth).days
            if delta_days < 0:
                pet.age_display = 'Invalid DOB'
            elif delta_days < 30:
                pet.age_display = f'{delta_days} days'
            elif delta_days < 365:
                months = delta_days // 30
                pet.age_display = f'{months} month(s)'
            else:
                years = delta_days // 365
                months = (delta_days % 365) // 30
                pet.age_display = f'{years} yr {months} mo' if months else f'{years} yr'

    @api.depends('document_ids')
    def _compute_document_count(self):
        for pet in self:
            pet.document_count = len(pet.document_ids)

    def _compute_billing_invoice_count(self):
        Invoice = self.env['account.move']
        for pet in self:
            pet.billing_invoice_count = Invoice.search_count([
                ('partner_id', '=', pet.partner_id.id),
                ('move_type', '=', 'out_invoice'),
            ])

    @api.constrains('weight')
    def _check_weight(self):
        for pet in self:
            if pet.weight < 0:
                raise ValidationError(_('Pet weight cannot be negative.'))

    @api.constrains('date_of_birth')
    def _check_dob(self):
        today = date.today()
        for pet in self:
            if pet.date_of_birth and pet.date_of_birth > today:
                raise ValidationError(_('Date of birth cannot be in the future.'))

    @api.model_create_multi
    def create(self, vals_list):
        seq = self.env['ir.sequence']
        for vals in vals_list:
            if not vals.get('code'):
                vals['code'] = seq.next_by_code('pawcare.pet') or '/'
            if vals.get('partner_id'):
                partner = self.env['res.partner'].browse(vals['partner_id'])
                if not partner.is_pet_parent:
                    partner.sudo().write({'is_pet_parent': True})
        return super().create(vals_list)

    @api.depends('name', 'code', 'species')
    def _compute_display_name(self):
        for pet in self:
            label = f'[{pet.code}] {pet.name}' if pet.code else (pet.name or '')
            pet.display_name = label

    def action_view_documents(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Pet Documents'),
            'res_model': 'ir.attachment',
            'view_mode': 'kanban,list,form',
            'domain': [('id', 'in', self.document_ids.ids)],
            'context': {
                'default_res_model': self._name,
                'default_res_id': self.id,
            },
        }

    def action_view_partner_invoices(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Billing History'),
            'res_model': 'account.move',
            'view_mode': 'list,form',
            'domain': [
                ('partner_id', '=', self.partner_id.id),
                ('move_type', '=', 'out_invoice'),
            ],
            'context': {'default_partner_id': self.partner_id.id, 'default_move_type': 'out_invoice'},
        }
