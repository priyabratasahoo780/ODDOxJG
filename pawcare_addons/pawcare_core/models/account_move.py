# -*- coding: utf-8 -*-
import zlib
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError

_LOCK_SRC_INV = 0x50494E56  # 'PINV'
_LOCK_PAY_REF = 0x50504159  # 'PPAY'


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

    @api.constrains('pawcare_pet_id', 'partner_id')
    def _check_pet_parent_match(self):
        for rec in self:
            if rec.pawcare_pet_id and rec.partner_id and rec.move_type in ('out_invoice', 'out_refund'):
                if rec.pawcare_pet_id.partner_id and rec.pawcare_pet_id.partner_id != rec.partner_id:
                    raise ValidationError(_(
                        'Linked pet %(pet)s belongs to %(owner)s, not %(customer)s.',
                        pet=rec.pawcare_pet_id.name,
                        owner=rec.pawcare_pet_id.partner_id.name,
                        customer=rec.partner_id.name,
                    ))

    @api.constrains('pawcare_source_ref', 'move_type', 'state')
    def _check_duplicate_source_invoice(self):
        for rec in self:
            ref = (rec.pawcare_source_ref or '').strip()
            if ref and rec.move_type == 'out_invoice' and rec.state != 'cancel':
                key = zlib.crc32(ref.lower().encode('utf-8')) & 0x7FFFFFFF
                self.env.cr.execute("SELECT pg_advisory_xact_lock(%s, %s)", (_LOCK_SRC_INV, key))
                dup = self.search([
                    ('id', '!=', rec.id),
                    ('pawcare_source_ref', '=', ref),
                    ('move_type', '=', 'out_invoice'),
                    ('state', '!=', 'cancel'),
                ], limit=1)
                if dup:
                    raise ValidationError(_(
                        'Duplicate invoicing blocked: source reference "%(ref)s" is already linked to invoice %(inv)s.',
                        ref=ref,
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
                key = zlib.crc32(ref.lower().encode('utf-8')) & 0x7FFFFFFF
                self.env.cr.execute("SELECT pg_advisory_xact_lock(%s, %s)", (_LOCK_PAY_REF, key))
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
