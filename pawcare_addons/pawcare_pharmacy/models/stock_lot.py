# -*- coding: utf-8 -*-
from datetime import timedelta
from odoo import api, fields, models, _


class StockLot(models.Model):
    _inherit = 'stock.lot'

    is_expired_lot = fields.Boolean(string='Expired', compute='_compute_expiry_flags', store=False)
    is_expiring_soon = fields.Boolean(string='Expiring Soon', compute='_compute_expiry_flags', store=False)

    def _get_expiry_alert_days(self):
        raw = self.env['ir.config_parameter'].sudo().get_param('pawcare.expiry_alert_days', 30)
        try:
            return max(int(raw), 0)
        except (ValueError, TypeError):
            return 30

    def _compute_expiry_flags(self):
        now = fields.Datetime.now()
        cutoff = now + timedelta(days=self._get_expiry_alert_days())
        for lot in self:
            if lot.expiration_date:
                lot.is_expired_lot = lot.expiration_date <= now
                lot.is_expiring_soon = now < lot.expiration_date <= cutoff
            else:
                lot.is_expired_lot = False
                lot.is_expiring_soon = False

    @api.model
    def get_fefo_lots(self, product_id):
        """Return non-expired lots for product_id with available internal stock, sorted earliest expiry first (FEFO)."""
        now = fields.Datetime.now()
        quants = self.env['stock.quant'].search([
            ('product_id', '=', int(product_id)),
            ('location_id.usage', '=', 'internal'),
            ('lot_id', '!=', False),
        ])
        by_lot = {}
        for q in quants:
            lot = q.lot_id
            if lot.expiration_date and lot.expiration_date <= now:
                continue  # Strictly exclude expired batches
            avail = q.quantity - q.reserved_quantity
            if avail <= 0:
                continue
            cur = by_lot.get(lot.id)
            if cur:
                cur['available'] = round(cur['available'] + avail, 2)
            else:
                by_lot[lot.id] = {
                    'lot_id': lot.id,
                    'name': lot.name,
                    'expiry_date': str(lot.expiration_date.date()) if lot.expiration_date else '',
                    'sort_key': str(lot.expiration_date) if lot.expiration_date else '9999-12-31 23:59:59',
                    'available': round(avail, 2),
                }
        result = sorted(by_lot.values(), key=lambda x: (x['sort_key'], x['name']))
        for item in result:
            item.pop('sort_key', None)
        return result

    @api.model
    def _cron_check_expiring_lots(self):
        now = fields.Datetime.now()
        cutoff = now + timedelta(days=self._get_expiry_alert_days())
        day_start = fields.Datetime.to_string(now.replace(hour=0, minute=0, second=0, microsecond=0))
        lots = self.search([
            ('expiration_date', '!=', False),
            ('expiration_date', '<=', cutoff),
            ('product_id.is_pharmacy_product', '=', True),
        ])
        Message = self.env['mail.message']
        for lot in lots:
            status = 'EXPIRED' if lot.expiration_date <= now else 'EXPIRING SOON'
            # Avoid duplicate alerts on the same day for the same lot/status
            already_logged = Message.search_count([
                ('model', '=', 'stock.lot'),
                ('res_id', '=', lot.id),
                ('date', '>=', day_start),
                ('body', 'ilike', f'({status})'),
            ])
            if already_logged:
                continue
            lot.message_post(body=_(
                'Pharmacy lot alert (%(status)s): Batch %(lot)s of %(product)s expires on %(date)s.',
                status=status,
                lot=lot.name,
                product=lot.product_id.display_name,
                date=lot.expiration_date.date(),
            ))
