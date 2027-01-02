# -*- coding: utf-8 -*-
from odoo import fields, models, _
from odoo.exceptions import UserError, ValidationError


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    pawcare_lot_id = fields.Many2one(
        'stock.lot',
        string='Batch / Lot',
        domain="[('product_id', '=', product_id)]",
    )


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def action_confirm(self):
        now = fields.Datetime.now()
        Quant = self.env['stock.quant'].sudo()
        for order in self:
            for line in order.order_line:
                if line.pawcare_lot_id:
                    if line.pawcare_lot_id.product_id != line.product_id:
                        raise ValidationError(_(
                            'Selected batch "%(lot)s" does not belong to product "%(prod)s".',
                            lot=line.pawcare_lot_id.name,
                            prod=line.product_id.display_name,
                        ))
                    if line.pawcare_lot_id.expiration_date and line.pawcare_lot_id.expiration_date <= now:
                        raise UserError(_(
                            'Cannot sell expired product batch "%(lot)s" for %(product)s (expired on %(date)s).',
                            lot=line.pawcare_lot_id.name,
                            product=line.product_id.display_name,
                            date=line.pawcare_lot_id.expiration_date.date(),
                        ))
                    # Block insufficient lot stock when internal quants are tracked
                    if getattr(line.product_id, 'is_storable', False):
                        quants = Quant.search([
                            ('lot_id', '=', line.pawcare_lot_id.id),
                            ('location_id.usage', '=', 'internal'),
                        ])
                        if quants:
                            avail = sum(q.quantity - q.reserved_quantity for q in quants)
                            if avail < line.product_uom_qty:
                                raise UserError(_(
                                    'Insufficient available stock for batch "%(lot)s" (available: %(avail).2f, requested: %(req).2f).',
                                    lot=line.pawcare_lot_id.name,
                                    avail=avail,
                                    req=line.product_uom_qty,
                                ))
                # If pharmacy product uses expiration tracking and has NO non-expired stock in lots
                if (
                    line.product_id.is_pharmacy_product
                    and line.product_id.use_expiration_date
                    and not line.pawcare_lot_id
                ):
                    lots = self.env['stock.lot'].search([
                        ('product_id', '=', line.product_id.id),
                        ('expiration_date', '!=', False),
                    ])
                    if lots and not lots.filtered(lambda l: l.expiration_date > now):
                        raise UserError(_(
                            'All available batches of pharmacy product "%s" are expired. Sale blocked.',
                            line.product_id.display_name,
                        ))
        return super().action_confirm()
