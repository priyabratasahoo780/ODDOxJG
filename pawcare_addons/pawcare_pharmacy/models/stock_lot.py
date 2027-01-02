# -*- coding: utf-8 -*-
from datetime import timedelta
from odoo import api, fields, models, _


class StockLot(models.Model):
    _inherit = 'stock.lot'

    is_expired_lot = fields.Boolean(string='Expired', compute='_compute_expiry_flags', store=False)
    is_expiring_soon = fields.Boolean(string='Expiring Soon', compute='_compute_expiry_flags', store=False)

    def _compute_expiry_flags(self):
        now = fields.Datetime.now()
        days = int(self.env['ir.config_parameter'].sudo().get_param('pawcare.expiry_alert_days', 30))
        cutoff = now + timedelta(days=days)
        for lot in self:
            if lot.expiration_date:
                lot.is_expired_lot = lot.expiration_date <= now
                lot.is_expiring_soon = now < lot.expiration_date <= cutoff
            else:
                lot.is_expired_lot = False
                lot.is_expiring_soon = False

    @api.model
    def _cron_check_expiring_lots(self):
        now = fields.Datetime.now()
        days = int(self.env['ir.config_parameter'].sudo().get_param('pawcare.expiry_alert_days', 30))
        cutoff = now + timedelta(days=days)
        lots = self.search([
            ('expiration_date', '!=', False),
            ('expiration_date', '<=', cutoff),
            ('product_id.is_pharmacy_product', '=', True),
        ])
        for lot in lots:
            status = 'EXPIRED' if lot.expiration_date <= now else 'EXPIRING SOON'
            lot.message_post(body=_(
                'Pharmacy lot alert (%(status)s): Batch %(lot)s of %(product)s expires on %(date)s.',
                status=status,
                lot=lot.name,
                product=lot.product_id.display_name,
                date=lot.expiration_date.date(),
            ))
