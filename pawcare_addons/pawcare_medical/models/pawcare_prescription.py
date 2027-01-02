# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class PawcarePrescription(models.Model):
    _name = 'pawcare.prescription'
    _description = 'Veterinary Prescription'
    _inherit = ['mail.thread']
    _order = 'prescription_date desc'

    name = fields.Char(string='Prescription Ref', readonly=True, copy=False, default='New')
    consultation_id = fields.Many2one('pawcare.consultation', string='Consultation', ondelete='set null')
    pet_id = fields.Many2one('pawcare.pet', string='Pet', required=True, index=True)
    partner_id = fields.Many2one('res.partner', string='Pet Parent', required=True, index=True)
    vet_id = fields.Many2one('pawcare.staff', string='Prescribing Vet', required=True, domain=[('role', '=', 'vet')])
    prescription_date = fields.Date(string='Date', default=fields.Date.context_today, required=True)
    state = fields.Selection(
        [
            ('draft', 'Draft'),
            ('active', 'Active'),
            ('dispensed', 'Dispensed'),
            ('cancelled', 'Cancelled'),
        ],
        string='Status',
        default='active',
        required=True,
        tracking=True,
    )
    line_ids = fields.One2many('pawcare.prescription.line', 'prescription_id', string='Medicines')
    notes = fields.Text(string='Instructions / Notes')

    @api.model_create_multi
    def create(self, vals_list):
        seq = self.env['ir.sequence']
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = seq.next_by_code('pawcare.prescription') or 'New'
        return super().create(vals_list)

    def write(self, vals):
        user = self.env.user
        is_clinical = (
            self.env.su
            or user.has_group('pawcare_core.group_pawcare_vet')
            or user.has_group('pawcare_core.group_pawcare_manager')
        )
        is_pharmacy_dispense_only = (
            user.has_group('pawcare_core.group_pawcare_pharmacy')
            and set(vals.keys()) <= {'state'}
            and vals.get('state') == 'dispensed'
        )
        if not (is_clinical or is_pharmacy_dispense_only):
            raise UserError(_('Only authorized Veterinarians or Clinic Managers can modify prescriptions.'))
        return super().write(vals)


class PawcarePrescriptionLine(models.Model):
    _name = 'pawcare.prescription.line'
    _description = 'Prescription Medicine Line'

    prescription_id = fields.Many2one('pawcare.prescription', string='Prescription', ondelete='cascade')
    consultation_id = fields.Many2one('pawcare.consultation', string='Consultation', ondelete='cascade')
    product_id = fields.Many2one('product.product', string='Medicine / Product', required=True)
    dosage = fields.Char(string='Dosage', required=True, help='e.g. 1 tablet, 5 ml')
    frequency = fields.Char(string='Frequency', required=True, help='e.g. Twice daily (BD)')
    duration = fields.Char(string='Duration', required=True, help='e.g. 7 days')
    route = fields.Selection(
        [
            ('oral', 'Oral'),
            ('topical', 'Topical'),
            ('injection', 'Injection'),
            ('eye_drops', 'Eye Drops'),
            ('ear_drops', 'Ear Drops'),
            ('inhalation', 'Inhalation'),
            ('other', 'Other'),
        ],
        string='Route',
        default='oral',
        required=True,
    )
    instructions = fields.Char(string='Notes', help='e.g. After meals')
