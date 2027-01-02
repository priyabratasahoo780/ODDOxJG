# -*- coding: utf-8 -*-
from odoo import api, fields, models


class ResPartner(models.Model):
    _inherit = 'res.partner'

    is_pet_parent = fields.Boolean(
        string='Is Pet Parent',
        default=False,
        index=True,
        help='Check if this contact is a registered PawCare pet parent.',
    )
    pawcare_code = fields.Char(
        string='Parent ID',
        copy=False,
        readonly=True,
        index=True,
    )
    emergency_contact_name = fields.Char(string='Emergency Contact Name')
    emergency_contact_phone = fields.Char(string='Emergency Contact Phone')
    registration_date = fields.Date(
        string='Registration Date',
        default=fields.Date.context_today,
    )
    pet_parent_notes = fields.Text(string='Family / Care Notes')
    pet_ids = fields.One2many(
        'pawcare.pet',
        'partner_id',
        string='Pets',
    )
    pet_count = fields.Integer(
        string='Pet Count',
        compute='_compute_pawcare_counts',
    )
    enquiry_ids = fields.One2many(
        'pawcare.enquiry',
        'partner_id',
        string='Enquiries',
    )
    enquiry_count = fields.Integer(
        string='Enquiry Count',
        compute='_compute_pawcare_counts',
    )
    pawcare_invoice_count = fields.Integer(
        string='Invoice Count',
        compute='_compute_pawcare_invoice_count',
    )
    pawcare_outstanding_amount = fields.Monetary(
        string='Outstanding Balance',
        compute='_compute_pawcare_invoice_count',
        search='_search_pawcare_outstanding_amount',
        currency_field='currency_id',
    )

    _pawcare_code_uniq = models.Constraint(
        'UNIQUE(pawcare_code)',
        'The Pet Parent ID must be unique!',
    )

    @api.depends('pet_ids', 'enquiry_ids')
    def _compute_pawcare_counts(self):
        for partner in self:
            partner.pet_count = len(partner.pet_ids)
            partner.enquiry_count = len(partner.enquiry_ids)

    def _compute_pawcare_invoice_count(self):
        Invoice = self.env['account.move']
        partner_ids = self.ids
        counts = {pid: 0 for pid in partner_ids}
        residuals = {pid: 0.0 for pid in partner_ids}
        if partner_ids:
            invoices = Invoice.search([
                ('partner_id', 'in', partner_ids),
                ('move_type', '=', 'out_invoice'),
                ('state', '=', 'posted'),
            ])
            for inv in invoices:
                pid = inv.partner_id.id
                counts[pid] = counts.get(pid, 0) + 1
                residuals[pid] = residuals.get(pid, 0.0) + (inv.amount_residual or 0.0)
        for partner in self:
            partner.pawcare_invoice_count = counts.get(partner.id, 0)
            partner.pawcare_outstanding_amount = residuals.get(partner.id, 0.0)

    def _search_pawcare_outstanding_amount(self, operator, value):
        groups = self.env['account.move']._read_group(
            [
                ('move_type', '=', 'out_invoice'),
                ('state', '=', 'posted'),
                ('amount_residual', '>', 0),
                ('partner_id', '!=', False),
            ],
            ['partner_id'],
            ['amount_residual:sum'],
        )
        matched_ids = []
        if operator == '>':
            matched_ids = [p.id for p, amt in groups if (amt or 0.0) > value]
        elif operator == '>=':
            matched_ids = [p.id for p, amt in groups if (amt or 0.0) >= value]
        elif operator == '<':
            pos_ids = {p.id for p, amt in groups if (amt or 0.0) >= value}
            return [('id', 'not in', list(pos_ids))]
        elif operator == '=':
            if value == 0:
                pos_ids = [p.id for p, amt in groups if (amt or 0.0) > 0]
                return [('id', 'not in', pos_ids)]
            matched_ids = [p.id for p, amt in groups if (amt or 0.0) == value]
        elif operator == '!=':
            if value == 0:
                matched_ids = [p.id for p, amt in groups if (amt or 0.0) > 0]
            else:
                bad_ids = [p.id for p, amt in groups if (amt or 0.0) == value]
                return [('id', 'not in', bad_ids)]
        return [('id', 'in', matched_ids)]

    @api.model_create_multi
    def create(self, vals_list):
        seq = self.env['ir.sequence']
        for vals in vals_list:
            if vals.get('is_pet_parent') and not vals.get('pawcare_code'):
                vals['pawcare_code'] = seq.next_by_code('pawcare.parent') or '/'
        return super().create(vals_list)

    def write(self, vals):
        res = super().write(vals)
        if vals.get('is_pet_parent'):
            seq = self.env['ir.sequence']
            for partner in self:
                if not partner.pawcare_code:
                    partner.pawcare_code = seq.next_by_code('pawcare.parent') or '/'
        return res

    def action_view_pets(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Pets',
            'res_model': 'pawcare.pet',
            'view_mode': 'list,kanban,form',
            'domain': [('partner_id', '=', self.id)],
            'context': {'default_partner_id': self.id},
        }

    def action_view_enquiries(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Enquiries',
            'res_model': 'pawcare.enquiry',
            'view_mode': 'list,form',
            'domain': [('partner_id', '=', self.id)],
            'context': {'default_partner_id': self.id},
        }

    def action_view_pawcare_invoices(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Invoices',
            'res_model': 'account.move',
            'view_mode': 'list,form',
            'domain': [
                ('partner_id', '=', self.id),
                ('move_type', '=', 'out_invoice'),
            ],
            'context': {
                'default_partner_id': self.id,
                'default_move_type': 'out_invoice',
            },
        }
