# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class AccountMove(models.Model):
    _inherit = 'account.move'

    pawcare_pet_id = fields.Many2one('pawcare.pet', string='Linked Pet', index=True)
    pawcare_service_type = fields.Selection(
        [
            ('consultation', 'Veterinary Consultation'),
            ('vaccination', 'Vaccination'),
            ('grooming', 'Grooming'),
            ('boarding', 'Boarding'),
            ('pharmacy', 'Pharmacy'),
            ('package', 'Package'),
            ('membership', 'Membership'),
            ('other', 'Other'),
        ],
        string='PawCare Service Type',
        index=True,
    )
    pawcare_source_ref = fields.Char(
        string='PawCare Source Reference',
        index=True,
        copy=False,
        help='Reference of the linked appointment, booking, consultation, or membership to prevent duplicate invoicing.',
    )
    pawcare_notes = fields.Text(string='Clinic Billing Notes')

    @api.constrains('pawcare_source_ref', 'move_type', 'state')
    def _check_duplicate_source_invoice(self):
        for rec in self:
            if (
                rec.pawcare_source_ref
                and rec.move_type == 'out_invoice'
                and rec.state != 'cancel'
            ):
                dup = self.search([
                    ('id', '!=', rec.id),
                    ('pawcare_source_ref', '=', rec.pawcare_source_ref),
                    ('move_type', '=', 'out_invoice'),
                    ('state', '!=', 'cancel'),
                ], limit=1)
                if dup:
                    raise ValidationError(_(
                        'Duplicate invoicing blocked: source reference "%(ref)s" is already linked to invoice %(inv)s.',
                        ref=rec.pawcare_source_ref,
                        inv=dup.name or 'Draft',
                    ))


class AccountPayment(models.Model):
    _inherit = 'account.payment'

    pawcare_tx_ref = fields.Char(
        string='Transaction / UTR Reference',
        index=True,
        copy=False,
    )
    pawcare_method_label = fields.Selection(
        [
            ('cash', 'Cash'),
            ('upi', 'UPI'),
            ('card', 'Card'),
            ('bank', 'Bank Transfer'),
            ('other', 'Other'),
        ],
        string='Payment Method',
        default='cash',
        index=True,
    )
    pawcare_received_by_id = fields.Many2one(
        'res.users',
        string='Received By',
        default=lambda self: self.env.user,
        readonly=True,
    )
    pawcare_notes = fields.Char(string='Payment Notes')

    @api.constrains('pawcare_tx_ref', 'state')
    def _check_duplicate_tx_ref(self):
        for rec in self:
            ref = (rec.pawcare_tx_ref or '').strip()
            if ref and rec.state not in ('canceled', 'rejected'):
                dup = self.search([
                    ('id', '!=', rec.id),
                    ('pawcare_tx_ref', '=ilike', ref),
                    ('state', 'not in', ('canceled', 'rejected')),
                ], limit=1)
                if dup:
                    raise ValidationError(_(
                        'Duplicate payment reference blocked: "%(ref)s" is already recorded on payment %(pay)s.',
                        ref=ref,
                        pay=dup.name or dup.id,
                    ))
