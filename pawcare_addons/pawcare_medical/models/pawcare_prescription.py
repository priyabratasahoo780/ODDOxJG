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
        recs = super().create(vals_list)
        if 'pawcare.audit.log' in self.env:
            for r in recs:
                self.env['pawcare.audit.log'].log_event(
                    'prescription_created',
                    summary=f'Prescription {r.name} created for {r.pet_id.name or "pet"}',
                    target_model='pawcare.prescription',
                    target_res_id=r.id,
                    target_name=r.name,
                    new_value=r.state,
                )
        return recs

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
            and all(r.state == 'active' for r in self)
        )
        if not (is_clinical or is_pharmacy_dispense_only):
            raise UserError(_('Only authorized Veterinarians or Clinic Managers can modify prescriptions (Pharmacy may only dispense active prescriptions).'))
        old_states = {r.id: r.state for r in self}
        res = super().write(vals)
        if 'pawcare.audit.log' in self.env:
            for r in self:
                ev = 'prescription_dispensed' if vals.get('state') == 'dispensed' and old_states.get(r.id) != 'dispensed' else 'prescription_updated'
                self.env['pawcare.audit.log'].log_event(
                    ev,
                    summary=f'Prescription {r.name} updated ({", ".join(sorted(vals.keys()))})',
                    target_model='pawcare.prescription',
                    target_res_id=r.id,
                    target_name=r.name,
                    old_value=old_states.get(r.id, ''),
                    new_value=r.state,
                )
        return res

    def unlink(self):
        if not self.env.su and any(r.state in ('active', 'dispensed') for r in self):
            raise UserError(_('Finalized or dispensed prescriptions cannot be permanently deleted. Cancel them through the authorized clinical workflow instead.'))
        return super().unlink()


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
