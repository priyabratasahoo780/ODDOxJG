# -*- coding: utf-8 -*-
from datetime import date, timedelta
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError

_LOCK_STOCK_ADJ = 0x5053544B  # 'PSTK'
_ALLOWED_CATEGORIES = {'medicine', 'vaccine', 'food', 'supplement', 'grooming', 'tick_flea', 'equipment', 'accessory'}
_ALLOWED_TRACKING = {'none', 'lot', 'serial'}


class PawcarePharmacyServiceApi(models.AbstractModel):
    _name = 'pawcare.pharmacy.service.api'
    _description = 'PawCare Pharmacy & Inventory 3-Page ORM Service (native Odoo models)'

    def _is_manager(self):
        user = self.env.user
        return (
            self.env.su
            or user.has_group('pawcare_core.group_pawcare_admin')
            or user.has_group('pawcare_core.group_pawcare_manager')
        )

    def _can_manage_stock(self):
        return (
            self._is_manager()
            or self.env.user.has_group('pawcare_core.group_pawcare_pharmacy')
        )

    def _can_read(self):
        return (
            self._can_manage_stock()
            or self.env.user.has_group('pawcare_core.group_pawcare_vet')
        )

    def _check_read_access(self):
        if not self._can_read():
            raise AccessError(_('You are not authorized to access Pharmacy & Inventory records.'))

    def _check_manage_access(self):
        if not self._can_manage_stock():
            raise AccessError(_('Only Pharmacy Staff or Clinic Managers can modify products, stock, or purchase orders.'))

    def _safe_int(self, val, label='value'):
        if val in (None, False, '', 'all'):
            return 0
        try:
            return int(val)
        except (ValueError, TypeError):
            raise ValidationError(_('Invalid numeric %(label)s.', label=label))

    def _safe_float(self, val, label='amount'):
        try:
            return float(val)
        except (ValueError, TypeError):
            raise ValidationError(_('Invalid numeric %(label)s.', label=label))

    def _safe_date(self, val, label='date'):
        if not val:
            return False
        if isinstance(val, date):
            return val
        try:
            d = fields.Date.from_string(str(val).strip())
        except Exception:
            raise ValidationError(_('Invalid %(label)s format. Expected YYYY-MM-DD.', label=label))
        if not d:
            raise ValidationError(_('Invalid %(label)s format. Expected YYYY-MM-DD.', label=label))
        return d

    def _expiry_alert_days(self):
        raw = self.env['ir.config_parameter'].sudo().get_param('pawcare.expiry_alert_days', 30)
        try:
            return max(int(raw), 0)
        except (ValueError, TypeError):
            return 30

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
            'standard_price': round(p.standard_price or 0.0, 2) if self._can_manage_stock() else 0.0,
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
        self._check_read_access()
        Product = self.env['product.template']
        Lot = self.env['stock.lot']
        Move = self.env['stock.move']
        now = fields.Datetime.now()
        cutoff = now + timedelta(days=self._expiry_alert_days())

        domain = [('is_pharmacy_product', '=', True), ('active', '=', True)]
        if category and category != 'all':
            if category not in _ALLOWED_CATEGORIES:
                raise ValidationError(_('Invalid category filter.'))
            domain.append(('pharmacy_category', '=', category))

        all_p = Product.search(domain)
        total_stock = sum(all_p.mapped('qty_available'))
        inv_value = sum((p.qty_available or 0.0) * (p.standard_price or 0.0) for p in all_p) if self._can_manage_stock() else 0.0
        low_items = all_p.filtered(lambda p: 0 < (p.qty_available or 0.0) <= (p.low_stock_threshold or 0.0))
        out_items = all_p.filtered(lambda p: (p.qty_available or 0.0) <= 0)

        expiring_lots = Lot.search([
            ('product_id.is_pharmacy_product', '=', True),
            ('expiration_date', '!=', False),
            ('expiration_date', '<=', cutoff),
        ], order='expiration_date asc', limit=15)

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
        self._check_read_access()
        Product = self.env['product.template'].with_context(active_test=False)
        domain = [('is_pharmacy_product', '=', True)]
        if category and category != 'all':
            if category not in _ALLOWED_CATEGORIES:
                raise ValidationError(_('Invalid category filter.'))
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
        page_num = max(self._safe_int(page, 'page') or 1, 1)
        size_num = min(max(self._safe_int(page_size, 'page size') or 10, 1), 100)
        total_pages = max((total + size_num - 1) // size_num, 1)
        page_num = min(page_num, total_pages)
        start = (page_num - 1) * size_num
        return {
            'can_manage_stock': self._can_manage_stock(),
            'rows': rows[start:start + size_num],
            'pagination': {'page': page_num, 'page_size': size_num, 'total_records': total, 'total_pages': total_pages},
        }

    @api.model
    def save_product(self, vals, tmpl_id=False):
        self._check_manage_access()
        if not isinstance(vals, dict):
            raise ValidationError(_('Invalid product payload.'))
        name = (vals.get('name') or '').strip()
        sku = (vals.get('sku') or '').strip()
        barcode = (vals.get('barcode') or '').strip()
        if not name:
            raise ValidationError(_('Product name is required.'))

        category = vals.get('category') or 'medicine'
        if category not in _ALLOWED_CATEGORIES:
            raise ValidationError(_('Invalid pharmacy category.'))
        tracking = vals.get('tracking') or 'lot'
        if tracking not in _ALLOWED_TRACKING:
            raise ValidationError(_('Invalid tracking method.'))

        list_price = self._safe_float(vals.get('list_price') or 0.0, 'sale price')
        std_price = self._safe_float(vals.get('standard_price') or 0.0, 'purchase price')
        reorder = self._safe_float(vals.get('reorder_level') if vals.get('reorder_level') not in (None, '') else 5.0, 'reorder level')
        if list_price < 0 or std_price < 0 or reorder < 0:
            raise ValidationError(_('Prices and reorder level cannot be negative.'))

        Product = self.env['product.template'].with_context(active_test=False)
        existing = False
        excl = []
        if tmpl_id:
            tid = self._safe_int(tmpl_id, 'product ID')
            existing = Product.browse(tid).exists()
            if not existing or not existing.is_pharmacy_product:
                raise UserError(_('Pharmacy product not found.'))
            excl = [('id', '!=', existing.id)]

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
            'pharmacy_category': category,
            'list_price': list_price,
            'standard_price': std_price,
            'low_stock_threshold': reorder,
            'tracking': tracking,
            'use_expiration_date': bool(vals.get('use_expiry')) if tracking != 'none' else False,
            'requires_prescription': bool(vals.get('requires_prescription')),
            'manufacturer': (vals.get('manufacturer') or '').strip() or False,
            'composition': (vals.get('composition') or '').strip() or False,
            'storage_instructions': (vals.get('storage_instructions') or '').strip() or False,
            'description_sale': (vals.get('description') or '').strip() or False,
            'active': bool(vals.get('active', True)),
        }
        if existing:
            existing.write(clean)
            p = existing
        else:
            p = Product.create(clean)
        return {'ok': True, 'product': self._serialize_product(p)}

    @api.model
    def toggle_archive_product(self, tmpl_id):
        self._check_manage_access()
        tid = self._safe_int(tmpl_id, 'product ID')
        p = self.env['product.template'].with_context(active_test=False).browse(tid).exists()
        if not p or not p.is_pharmacy_product:
            raise UserError(_('Pharmacy product not found.'))
        p.write({'active': not p.active})
        return {'ok': True, 'active': bool(p.active)}

    @api.model
    def get_fefo_lots(self, product_id):
        self._check_read_access()
        pid = self._safe_int(product_id, 'product ID')
        return self.env['stock.lot'].get_fefo_lots(pid)

    @api.model
    def get_stock_and_po_data(self):
        self._check_read_access()
        can_manage = self._can_manage_stock()
        now = fields.Datetime.now()
        cutoff = now + timedelta(days=self._expiry_alert_days())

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

        po_rows = []
        suppliers = []
        if can_manage:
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
            sup_recs = self.env['res.partner'].search([('supplier_rank', '>', 0)], order='name', limit=40)
            if not sup_recs:
                sup_recs = self.env['res.partner'].search([('is_pet_parent', '=', False)], order='name', limit=20)
            suppliers = [{'id': s.id, 'name': s.name} for s in sup_recs]

        products = self.env['product.product'].search([('is_pharmacy_product', '=', True), ('active', '=', True)], order='name')
        return {
            'can_manage_stock': can_manage,
            'is_manager': self._is_manager(),
            'stock_rows': stock_rows,
            'move_rows': move_rows,
            'po_rows': po_rows,
            'suppliers': suppliers,
            'products': [{'id': p.id, 'name': p.name, 'cost': p.standard_price if can_manage else 0.0, 'tracking': p.tracking or 'none'} for p in products],
        }

    @api.model
    def adjust_stock(self, product_id, new_qty, reason='', lot_name='', expiry_date=''):
        self._check_manage_access()
        pid = self._safe_int(product_id, 'product ID')
        qty = self._safe_float(new_qty, 'quantity')
        clean_reason = (reason or '').strip()
        if not clean_reason:
            raise ValidationError(_('Please provide a reason for the stock adjustment.'))
        if qty < 0 and not self._is_manager():
            raise ValidationError(_('Negative stock is blocked. Manager authorization required.'))

        prod = self.env['product.product'].browse(pid).exists()
        if not prod or not prod.is_pharmacy_product:
            raise UserError(_('Pharmacy product not found.'))

        # Serialize concurrent stock adjustments for the same product
        self.env.cr.execute("SELECT pg_advisory_xact_lock(%s, %s)", (_LOCK_STOCK_ADJ, prod.id))

        warehouse = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)
        if not warehouse or not warehouse.lot_stock_id:
            raise UserError(_('No stock warehouse location configured.'))
        loc = warehouse.lot_stock_id

        lot_id = False
        clean_lot = (lot_name or '').strip()
        exp_dt = self._safe_date(expiry_date, 'expiry date')
        if prod.tracking != 'none' and not clean_lot:
            raise ValidationError(_('Batch / Lot number is required for tracked product "%s".', prod.name))
        if clean_lot and prod.tracking != 'none':
            lot = self.env['stock.lot'].search([
                ('product_id', '=', prod.id),
                ('name', '=', clean_lot),
                ('company_id', '=', self.env.company.id),
            ], limit=1)
            if not lot:
                lot_vals = {'name': clean_lot, 'product_id': prod.id, 'company_id': self.env.company.id}
                if exp_dt:
                    lot_vals['expiration_date'] = f'{exp_dt} 23:59:59'
                lot = self.env['stock.lot'].create(lot_vals)
            elif exp_dt and not lot.expiration_date:
                lot.write({'expiration_date': f'{exp_dt} 23:59:59'})
            lot_id = lot.id

        # Reuse existing quant if present (prevents duplicate quant errors in Odoo 19)
        Quant = self.env['stock.quant'].with_context(inventory_mode=True)
        existing_quant = Quant.search([
            ('product_id', '=', prod.id),
            ('location_id', '=', loc.id),
            ('lot_id', '=', lot_id or False),
        ], limit=1)
        if existing_quant:
            existing_quant.write({'inventory_quantity': qty})
            quant = existing_quant
        else:
            quant = Quant.create({
                'product_id': prod.id,
                'location_id': loc.id,
                'lot_id': lot_id or False,
                'inventory_quantity': qty,
            })

        inv_name = f'PawCare Adjustment ({clean_reason})'
        if qty < 0:
            inv_name = f'MANAGER OVERRIDE NEGATIVE STOCK: {clean_reason} by {self.env.user.name}'
            prod.product_tmpl_id.message_post(body=_(inv_name))
        quant.with_context(inventory_name=inv_name).action_apply_inventory()
        return {'ok': True}

    @api.model
    def create_purchase_order(self, vals):
        self._check_manage_access()
        if not isinstance(vals, dict):
            raise ValidationError(_('Invalid purchase order payload.'))
        supplier_id = self._safe_int(vals.get('supplier_id'), 'supplier ID')
        if not supplier_id:
            raise ValidationError(_('Please select a supplier.'))
        supplier = self.env['res.partner'].browse(supplier_id).exists()
        if not supplier:
            raise UserError(_('Supplier not found.'))

        raw_lines = vals.get('lines') or []
        po_lines = []
        for l in raw_lines:
            if not l.get('product_id'):
                continue
            pid = self._safe_int(l.get('product_id'), 'product ID')
            qty = self._safe_float(l.get('qty') or 0, 'quantity')
            if qty <= 0:
                raise ValidationError(_('Purchase quantity must be greater than zero.'))
            prod = self.env['product.product'].browse(pid).exists()
            if not prod or not prod.is_pharmacy_product:
                raise ValidationError(_('Invalid pharmacy product in purchase order line.'))
            price = self._safe_float(l.get('price') if l.get('price') not in (None, '') else (prod.standard_price or 0.0), 'unit price')
            if price < 0:
                raise ValidationError(_('Purchase unit price cannot be negative.'))
            po_lines.append((0, 0, {
                'product_id': prod.id,
                'name': prod.name,
                'product_qty': qty,
                'price_unit': price,
            }))
        if not po_lines:
            raise ValidationError(_('Add at least one valid product line with positive quantity.'))

        planned_dt = self._safe_date(vals.get('date_planned'), 'expected delivery date')
        po = self.env['purchase.order'].create({
            'partner_id': supplier.id,
            'date_planned': f'{planned_dt} 12:00:00' if planned_dt else fields.Datetime.now(),
            'order_line': po_lines,
        })
        return {'ok': True, 'po_id': po.id, 'po_name': po.name}

    @api.model
    def confirm_po(self, po_id):
        self._check_manage_access()
        pid = self._safe_int(po_id, 'purchase order ID')
        po = self.env['purchase.order'].browse(pid).exists()
        if not po:
            raise UserError(_('Purchase order not found.'))
        if po.state not in ('draft', 'sent'):
            raise UserError(_('Only draft or sent purchase orders can be confirmed (current: %s).', po.state))
        po.button_confirm()
        return {'ok': True}
