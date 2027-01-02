# -*- coding: utf-8 -*-
from datetime import datetime
import pytz
from odoo import fields, models, _
from odoo.exceptions import UserError


def _local_today(env):
    tz_name = env.user.tz or env.context.get('tz') or 'Asia/Kolkata'
    try:
        tz = pytz.timezone(tz_name)
    except Exception:
        tz = pytz.timezone('Asia/Kolkata')
    return datetime.now(tz).date()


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

    def _find_discount_membership(self, partner, today):
        memberships = self.env['pawcare.membership'].search([
            ('partner_id', '=', partner.id),
            ('state', '=', 'active'),
            ('start_date', '<=', today),
            ('expiry_date', '>=', today),
        ], order='start_date desc')
        for m in memberships:
            if (m.pharmacy_discount_pct or 0.0) > 0:
                return m
        return False

    def action_apply_membership_discount(self):
        """Apply eligible wellness membership pharmacy discount once per line using locked historical terms."""
        today = _local_today(self.env)
        for order in self:
            membership = self._find_discount_membership(order.partner_id, today)
            if not membership:
                raise UserError(_('No active wellness membership with pharmacy discount found for %s.', order.partner_id.name))
            applied_any = False
            pct = membership.pharmacy_discount_pct
            for line in order.order_line:
                if line.product_id.is_pharmacy_product and not line.pawcare_membership_discount_applied:
                    line.discount = max(line.discount, pct)
                    line.pawcare_membership_discount_applied = True
                    applied_any = True
            if not applied_any:
                raise UserError(_('Membership discount has already been applied to all eligible pharmacy lines (duplicate prevented).'))
            order.pawcare_membership_id = membership.id

    def action_confirm(self):
        today = _local_today(self.env)
        for order in self:
            if not order.pawcare_membership_id:
                membership = self._find_discount_membership(order.partner_id, today)
                if membership:
                    pct = membership.pharmacy_discount_pct
                    for line in order.order_line:
                        if line.product_id.is_pharmacy_product and not line.pawcare_membership_discount_applied:
                            line.discount = max(line.discount, pct)
                            line.pawcare_membership_discount_applied = True
                    order.pawcare_membership_id = membership.id
        return super().action_confirm()
