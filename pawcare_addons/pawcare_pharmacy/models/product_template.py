# -*- coding: utf-8 -*-
from datetime import datetime
import pytz
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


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

    @api.constrains('low_stock_threshold', 'list_price', 'standard_price')
    def _check_pharmacy_non_negative(self):
        for tmpl in self:
            if not tmpl.is_pharmacy_product:
                continue
            if (tmpl.low_stock_threshold or 0.0) < 0:
                raise ValidationError(_('Low stock alert threshold cannot be negative.'))
            if (tmpl.list_price or 0.0) < 0 or (tmpl.standard_price or 0.0) < 0:
                raise ValidationError(_('Product prices cannot be negative.'))

    def _compute_is_low_stock(self):
        for tmpl in self:
            if tmpl.is_pharmacy_product and tmpl.is_storable:
                tmpl.is_low_stock = tmpl.qty_available <= tmpl.low_stock_threshold
            else:
                tmpl.is_low_stock = False

    def _local_today(self):
        tz_name = self.env.user.tz or self.env.context.get('tz') or 'Asia/Kolkata'
        try:
            tz = pytz.timezone(tz_name)
        except Exception:
            tz = pytz.timezone('Asia/Kolkata')
        return datetime.now(tz).date()

    @api.model
    def _cron_check_low_stock(self):
        products = self.search([
            ('is_pharmacy_product', '=', True),
            ('is_storable', '=', True),
            ('active', '=', True),
        ])
        low_products = products.filtered(lambda p: p.qty_available <= p.low_stock_threshold)
        if not low_products:
            return
        # Deduplicate: avoid posting repeated low-stock summary alerts on the same day
        day_start = fields.Datetime.to_string(fields.Datetime.now().replace(hour=0, minute=0, second=0, microsecond=0))
        existing_today = self.env['mail.message'].search_count([
            ('model', '=', 'product.template'),
            ('subject', '=', _('PawCare Low Stock Alert')),
            ('date', '>=', day_start),
        ])
        if existing_today:
            return
        admin_group = self.env.ref('pawcare_core.group_pawcare_manager', raise_if_not_found=False)
        pharm_group = self.env.ref('pawcare_core.group_pawcare_pharmacy', raise_if_not_found=False)
        recipients = self.env['res.partner']
        if admin_group:
            recipients |= admin_group.user_ids.mapped('partner_id')
        if pharm_group:
            recipients |= pharm_group.user_ids.mapped('partner_id')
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
