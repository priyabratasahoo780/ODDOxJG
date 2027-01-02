# -*- coding: utf-8 -*-
from odoo import api, fields, models, _


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    is_pharmacy_product = fields.Boolean(string='PawCare Pharmacy Product', default=False, index=True)
    pharmacy_category = fields.Selection(
        [
            ('medicine', 'Medicine'),
            ('vaccine', 'Vaccine'),
            ('food', 'Pet Food'),
            ('supplement', 'Supplement'),
            ('grooming', 'Grooming Supply'),
            ('tick_flea', 'Tick & Flea'),
            ('equipment', 'Medical Equipment'),
            ('accessory', 'Other'),
        ],
        string='Pharmacy Category',
        index=True,
    )
    manufacturer = fields.Char(string='Manufacturer')
    composition = fields.Char(string='Composition / Active Ingredient')
    storage_instructions = fields.Char(string='Storage Instructions', help='e.g. Store between 2°C – 8°C')
    requires_prescription = fields.Boolean(string='Requires Prescription', default=False)
    low_stock_threshold = fields.Float(string='Low Stock Alert Threshold', default=5.0)
    is_low_stock = fields.Boolean(string='Low Stock', compute='_compute_is_low_stock')

    def _compute_is_low_stock(self):
        for tmpl in self:
            if tmpl.is_pharmacy_product and tmpl.is_storable:
                tmpl.is_low_stock = tmpl.qty_available <= tmpl.low_stock_threshold
            else:
                tmpl.is_low_stock = False

    @api.model
    def _cron_check_low_stock(self):
        products = self.search([
            ('is_pharmacy_product', '=', True),
            ('is_storable', '=', True),
        ])
        low_products = products.filtered(lambda p: p.qty_available <= p.low_stock_threshold)
        if not low_products:
            return
        admin_group = self.env.ref('pawcare_core.group_pawcare_manager', raise_if_not_found=False)
        recipients = admin_group.user_ids.mapped('partner_id') if admin_group else self.env['res.partner']
        if recipients:
            body = _('Low-stock pharmacy products detected:<br/>') + '<br/>'.join(
                f'- {p.name}: {p.qty_available} left (threshold: {p.low_stock_threshold})'
                for p in low_products
            )
            self.env['mail.message'].create({
                'model': 'product.template',
                'res_id': low_products[0].id,
                'body': body,
                'subject': _('PawCare Low Stock Alert'),
                'message_type': 'notification',
                'partner_ids': [(6, 0, recipients.ids)],
            })
