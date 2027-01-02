# -*- coding: utf-8 -*-
from datetime import date
from odoo import fields, models, _
from odoo.exceptions import UserError


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    pawcare_membership_discount_applied = fields.Boolean(
        string='Membership Discount Applied',
        default=False,
        copy=False,
    )


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    pawcare_membership_id = fields.Many2one(
        'pawcare.membership',
        string='Applied Membership',
        readonly=True,
        copy=False,
    )

    def action_apply_membership_discount(self):
        """Apply eligible wellness membership pharmacy discount once per line (BR-015, BR-016)."""
        today = date.today()
        for order in self:
            membership = self.env['pawcare.membership'].search([
                ('partner_id', '=', order.partner_id.id),
                ('state', '=', 'active'),
                ('start_date', '<=', today),
                ('expiry_date', '>=', today),
                ('package_id.pharmacy_discount_pct', '>', 0),
            ], order='start_date desc', limit=1)
            if not membership:
                raise UserError(_('No active wellness membership with pharmacy discount found for %s.', order.partner_id.name))
            applied_any = False
            pct = membership.package_id.pharmacy_discount_pct
            for line in order.order_line:
                if line.product_id.is_pharmacy_product and not line.pawcare_membership_discount_applied:
                    line.discount = max(line.discount, pct)
                    line.pawcare_membership_discount_applied = True
                    applied_any = True
            if not applied_any:
                raise UserError(_('Membership discount has already been applied to all eligible pharmacy lines (duplicate prevented).'))
            order.pawcare_membership_id = membership.id

    def action_confirm(self):
        today = date.today()
        for order in self:
            if not order.pawcare_membership_id:
                membership = self.env['pawcare.membership'].search([
                    ('partner_id', '=', order.partner_id.id),
                    ('state', '=', 'active'),
                    ('start_date', '<=', today),
                    ('expiry_date', '>=', today),
                    ('package_id.pharmacy_discount_pct', '>', 0),
                ], order='start_date desc', limit=1)
                if membership:
                    pct = membership.package_id.pharmacy_discount_pct
                    for line in order.order_line:
                        if line.product_id.is_pharmacy_product and not line.pawcare_membership_discount_applied:
                            line.discount = max(line.discount, pct)
                            line.pawcare_membership_discount_applied = True
                    order.pawcare_membership_id = membership.id
        return super().action_confirm()
