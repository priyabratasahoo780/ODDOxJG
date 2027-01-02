# -*- coding: utf-8 -*-
from datetime import date, timedelta
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError, UserError


class PawcarePharmacyServiceApi(models.AbstractModel):
    _name = 'pawcare.pharmacy.service.api'
    _description = 'PawCare Pharmacy & Inventory 3-Page ORM Service (native Odoo models)'

    def _can_manage_stock(self):
        return (
            self.env.user.has_group('pawcare_core.group_pawcare_pharmacy')
            or self.env.user.has_group('pawcare_core.group_pawcare_manager')
            or self.env.su
        )

    def _is_manager(self):
        return self.env.user.has_group('pawcare_core.group_pawcare_manager') or self.env.su

    def _serialize_product(self, p):
        cat_map = dict(p._fields['pharmacy_category'].selection)
        qty = p.qty_available or 0.0
        reorder = p.low_stock_threshold or 0.0
        if not p.active:
            status = 'archived'
        elif qty <= 0:
            status = 'out_of_stock'
        elif qty <= reorder:
            status = 'low_stock'
        else:
            status = 'in_stock'
        return {
            'id': p.id,
            'product_id': p.product_variant_id.id if p.product_variant_id else False,
            'name': p.name,
            'sku': p.default_code or '',
            'barcode': p.barcode or '',
            'category': p.pharmacy_category or 'medicine',
            'category_label': cat_map.get(p.pharmacy_category or '', 'Other'),
            'qty_available': round(qty, 2),
            'uom': p.uom_id.name if p.uom_id else 'Units',
            'list_price': round(p.list_price or 0.0, 2),
            'standard_price': round(p.standard_price or 0.0, 2),
            'reorder_level': round(reorder, 2),
            'tracking': p.tracking or 'none',
            'use_expiry': bool(p.use_expiration_date),
            'requires_prescription': bool(p.requires_prescription),
            'manufacturer': p.manufacturer or '',
            'composition': p.composition or '',
            'storage_instructions': p.storage_instructions or '',
            'description': p.description_sale or '',
            'has_image': bool(p.image_128),
            'active': bool(p.active),
            'status': status,
        }

    @api.model
    def get_dashboard_data(self, category='all', stock_status='all'):
        Product = self.env['product.template']
        Lot = self.env['stock.lot']
        Move = self.env['stock.move']
        now = fields.Datetime.now()
        exp_days = int(self.env['ir.config_parameter'].sudo().get_param('pawcare.expiry_alert_days', 30))
        cutoff = now + timedelta(days=exp_days)

        all_p = Product.search([('is_pharmacy_product', '=', True), ('active', '=', True)])
        total_stock = sum(all_p.mapped('qty_available'))
        inv_value = sum((p.qty_available or 0.0) * (p.standard_price or 0.0) for p in all_p)
        low_items = all_p.filtered(lambda p: 0 < (p.qty_available or 0.0) <= (p.low_stock_threshold or 0.0))
        out_items = all_p.filtered(lambda p: (p.qty_available or 0.0) <= 0)

        expiring_lots = Lot.search([
            ('product_id.is_pharmacy_product', '=', True),
            ('expiration_date', '!=', False),
            ('expiration_date', '<=', cutoff),
        ], order='expiration_date asc', limit=15)

        # Category-wise inventory chart
        cat_map = dict(Product._fields['pharmacy_category'].selection)
        cat_buckets = {}
        for p in all_p:
            ck = cat_map.get(p.pharmacy_category or 'accessory', 'Other')
            cat_buckets[ck] = cat_buckets.get(ck, 0) + 1
        max_cat = max(cat_buckets.values()) if cat_buckets else 1
        category_chart = [
            {'label': k, 'count': v, 'pct': round((v / max_cat) * 100)}
            for k, v in sorted(cat_buckets.items(), key=lambda x: x[1], reverse=True)
        ]

        # Recent stock moves
        moves = Move.search([
            ('product_id.is_pharmacy_product', '=', True),
            ('state', '=', 'done'),
        ], order='date desc', limit=8)
        recent_moves = [{
            'id': m.id,
            'date': fields.Datetime.to_string(m.date)[:16] if m.date else '',
            'product': m.product_id.name,
            'qty': m.product_uom_qty,
            'source': m.location_id.display_name,
            'dest': m.location_dest_id.display_name,
            'ref': m.reference or m.origin or '',
        } for m in moves]

        return {
            'can_manage_stock': self._can_manage_stock(),
            'kpis': {
                'total_products': len(all_p),
                'available_stock': round(total_stock, 1),
                'low_stock': len(low_items),
                'expiring_soon': len(expiring_lots),
                'out_of_stock': len(out_items),
                'inventory_value': round(inv_value, 2),
            },
            'category_chart': category_chart,
            'low_stock_alerts': [self._serialize_product(p) for p in low_items[:6]],
            'expiring_alerts': [{
                'id': l.id,
                'lot': l.name,
                'product': l.product_id.name,
                'expiry': str(l.expiration_date.date()),
                'expired': l.expiration_date <= now,
            } for l in expiring_lots[:6]],
            'recent_moves': recent_moves,
        }

    @api.model
    def get_products_list(self, search='', category='all', status='all', sort_by='name', sort_dir='asc', page=1, page_size=10):
        Product = self.env['product.template'].with_context(active_test=False)
        domain = [('is_pharmacy_product', '=', True)]
        if category and category != 'all':
            domain.append(('pharmacy_category', '=', category))
        q = (search or '').strip()
        if q:
            domain += ['|', '|', ('name', 'ilike', q), ('default_code', 'ilike', q), ('barcode', 'ilike', q)]
        rows = [self._serialize_product(p) for p in Product.search(domain)]
        if status == 'active':
            rows = [r for r in rows if r['active']]
        elif status != 'all':
            rows = [r for r in rows if r['status'] == status]

        sort_map = {
            'name': lambda r: (r['name'] or '').lower(),
            'sku': lambda r: r['sku'],
            'qty_available': lambda r: r['qty_available'],
            'list_price': lambda r: r['list_price'],
            'standard_price': lambda r: r['standard_price'],
        }
        rows.sort(key=sort_map.get(sort_by, sort_map['name']), reverse=(sort_dir == 'desc'))

        total = len(rows)
        page = max(int(page or 1), 1)
        page_size = max(int(page_size or 10), 1)
        total_pages = max((total + page_size - 1) // page_size, 1)
        page = min(page, total_pages)
        start = (page - 1) * page_size
        return {
            'rows': rows[start:start + page_size],
            'pagination': {'page': page, 'page_size': page_size, 'total_records': total, 'total_pages': total_pages},
        }

    @api.model
    def save_product(self, vals, tmpl_id=False):
        if not self._can_manage_stock():
            raise UserError(_('Only Pharmacy Staff or Clinic Managers can modify products.'))
        name = (vals.get('name') or '').strip()
        sku = (vals.get('sku') or '').strip()
        barcode = (vals.get('barcode') or '').strip()
        if not name:
            raise ValidationError(_('Product name is required.'))
        Product = self.env['product.template'].with_context(active_test=False)
        excl = [('id', '!=', int(tmpl_id))] if tmpl_id else []
        if sku and Product.search([('default_code', '=ilike', sku)] + excl, limit=1):
            raise ValidationError(_('Duplicate SKU "%s" already exists.', sku))
        if barcode and Product.search([('barcode', '=', barcode)] + excl, limit=1):
            raise ValidationError(_('Duplicate barcode "%s" already exists.', barcode))

        clean = {
            'name': name,
            'default_code': sku or False,
            'barcode': barcode or False,
            'type': 'consu',
            'is_storable': True,
            'is_pharmacy_product': True,
            'pharmacy_category': vals.get('category') or 'medicine',
            'list_price': max(float(vals.get('list_price') or 0.0), 0.0),
            'standard_price': max(float(vals.get('standard_price') or 0.0), 0.0),
            'low_stock_threshold': max(float(vals.get('reorder_level') or 5.0), 0.0),
            'tracking': vals.get('tracking') or 'lot',
            'use_expiration_date': bool(vals.get('use_expiry')),
            'requires_prescription': bool(vals.get('requires_prescription')),
            'manufacturer': (vals.get('manufacturer') or '').strip() or False,
            'composition': (vals.get('composition') or '').strip() or False,
            'storage_instructions': (vals.get('storage_instructions') or '').strip() or False,
            'description_sale': (vals.get('description') or '').strip() or False,
            'active': bool(vals.get('active', True)),
        }
        if tmpl_id:
            p = Product.browse(int(tmpl_id)).exists()
            p.write(clean)
        else:
            p = Product.create(clean)
        return {'ok': True, 'product': self._serialize_product(p)}

    @api.model
    def toggle_archive_product(self, tmpl_id):
        if not self._can_manage_stock():
            raise UserError(_('Only Pharmacy Staff or Clinic Managers can archive or restore products.'))
        p = self.env['product.template'].with_context(active_test=False).browse(int(tmpl_id)).exists()
        if not p:
            raise UserError(_('Product not found.'))
        p.write({'active': not p.active})
        return {'ok': True, 'active': bool(p.active)}

    @api.model
    def get_stock_and_po_data(self):
        now = fields.Datetime.now()
        exp_days = int(self.env['ir.config_parameter'].sudo().get_param('pawcare.expiry_alert_days', 30))
        cutoff = now + timedelta(days=exp_days)

        quants = self.env['stock.quant'].search([
            ('product_id.is_pharmacy_product', '=', True),
            ('location_id.usage', '=', 'internal'),
        ], order='lot_id asc')
        stock_rows = []
        for q in quants:
            exp = q.lot_id.expiration_date if q.lot_id else False
            exp_status = 'ok'
            if exp:
                if exp <= now:
                    exp_status = 'expired'
                elif exp <= cutoff:
                    exp_status = 'expiring'
            stock_rows.append({
                'id': q.id,
                'product_id': q.product_id.id,
                'product_name': q.product_id.name,
                'location': q.location_id.display_name,
                'lot_name': q.lot_id.name if q.lot_id else '—',
                'quantity': round(q.quantity, 2),
                'reserved': round(q.reserved_quantity, 2),
                'available': round(q.quantity - q.reserved_quantity, 2),
                'expiry_date': str(exp.date()) if exp else '',
                'exp_status': exp_status,
            })
        # FEFO sort (earliest expiry first)
        stock_rows.sort(key=lambda r: r['expiry_date'] or '9999-12-31')

        moves = self.env['stock.move'].search([('product_id.is_pharmacy_product', '=', True)], order='date desc', limit=30)
        move_rows = [{
            'id': m.id,
            'date': fields.Datetime.to_string(m.date)[:16] if m.date else '',
            'product': m.product_id.name,
            'qty': m.product_uom_qty,
            'source': m.location_id.display_name,
            'dest': m.location_dest_id.display_name,
            'state': m.state,
            'ref': m.reference or m.origin or '',
        } for m in moves]

        pos = self.env['purchase.order'].search([], order='date_order desc', limit=25)
        po_rows = [{
            'id': po.id,
            'name': po.name,
            'supplier': po.partner_id.name,
            'date_order': fields.Datetime.to_string(po.date_order)[:10] if po.date_order else '',
            'date_planned': fields.Datetime.to_string(po.date_planned)[:10] if po.date_planned else '',
            'amount_total': round(po.amount_total or 0.0, 2),
            'state': po.state,
        } for po in pos]

        suppliers = self.env['res.partner'].search([('supplier_rank', '>', 0)], order='name', limit=40)
        if not suppliers:
            suppliers = self.env['res.partner'].search([('is_pet_parent', '=', False)], order='name', limit=20)
        products = self.env['product.product'].search([('is_pharmacy_product', '=', True), ('active', '=', True)], order='name')
        return {
            'can_manage_stock': self._can_manage_stock(),
            'is_manager': self._is_manager(),
            'stock_rows': stock_rows,
            'move_rows': move_rows,
            'po_rows': po_rows,
            'suppliers': [{'id': s.id, 'name': s.name} for s in suppliers],
            'products': [{'id': p.id, 'name': p.name, 'cost': p.standard_price or 100.0} for p in products],
        }

    @api.model
    def adjust_stock(self, product_id, new_qty, reason='', lot_name='', expiry_date=''):
        if not self._can_manage_stock():
            raise UserError(_('Only authorized staff can perform stock adjustments.'))
        qty = float(new_qty)
        if qty < 0 and not self._is_manager():
            raise ValidationError(_('Negative stock is blocked. Manager authorization required.'))
        prod = self.env['product.product'].browse(int(product_id)).exists()
        if not prod:
            raise UserError(_('Product not found.'))
        warehouse = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)
        loc = warehouse.lot_stock_id
        lot_id = False
        if (lot_name or '').strip() and prod.tracking != 'none':
            lot = self.env['stock.lot'].search([('product_id', '=', prod.id), ('name', '=', lot_name.strip())], limit=1)
            if not lot:
                lot_vals = {'name': lot_name.strip(), 'product_id': prod.id, 'company_id': self.env.company.id}
                if expiry_date:
                    lot_vals['expiration_date'] = f'{expiry_date} 23:59:59'
                lot = self.env['stock.lot'].create(lot_vals)
            lot_id = lot.id
        quant = self.env['stock.quant'].with_context(inventory_mode=True).create({
            'product_id': prod.id,
            'location_id': loc.id,
            'lot_id': lot_id,
            'inventory_quantity': qty,
        })
        quant.with_context(inventory_name=reason or 'PawCare Stock Adjustment').action_apply_inventory()
        return {'ok': True}

    @api.model
    def create_purchase_order(self, vals):
        if not self._can_manage_stock():
            raise UserError(_('Only authorized staff can create purchase orders.'))
        supplier_id = int(vals.get('supplier_id') or 0)
        lines = [l for l in (vals.get('lines') or []) if l.get('product_id') and float(l.get('qty') or 0) > 0]
        if not supplier_id or not lines:
            raise ValidationError(_('Select a supplier and at least one product line with positive quantity.'))
        po_lines = []
        for l in lines:
            prod = self.env['product.product'].browse(int(l['product_id']))
            po_lines.append((0, 0, {
                'product_id': prod.id,
                'name': prod.name,
                'product_qty': float(l['qty']),
                'price_unit': float(l.get('price') or prod.standard_price or 100.0),
            }))
        po = self.env['purchase.order'].create({
            'partner_id': supplier_id,
            'date_planned': f"{vals.get('date_planned')} 12:00:00" if vals.get('date_planned') else fields.Datetime.now(),
            'order_line': po_lines,
        })
        return {'ok': True, 'po_id': po.id, 'po_name': po.name}

    @api.model
    def confirm_po(self, po_id):
        if not self._can_manage_stock():
            raise UserError(_('Only Pharmacy Staff or Clinic Managers can confirm purchase orders.'))
        po = self.env['purchase.order'].browse(int(po_id)).exists()
        if not po:
            raise UserError(_('Purchase order not found.'))
        po.button_confirm()
        return {'ok': True}
