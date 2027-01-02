# -*- coding: utf-8 -*-
from datetime import timedelta
from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestPawcarePharmacyRules(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env['res.partner'].create({
            'name': 'Test Pet Parent',
            'is_pet_parent': True,
        })
        cls.product = cls.env['product.product'].create({
            'name': 'Test Dewormer Tabs',
            'default_code': 'TST-DEW-001',
            'barcode': '8900000000011',
            'type': 'consu',
            'is_storable': True,
            'is_pharmacy_product': True,
            'pharmacy_category': 'medicine',
            'tracking': 'lot',
            'use_expiration_date': True,
            'requires_prescription': True,
            'low_stock_threshold': 10.0,
            'manufacturer': 'TestVet Pharma',
            'composition': 'Praziquantel 50mg',
            'storage_instructions': 'Store below 25°C',
            'list_price': 250.0,
            'standard_price': 120.0,
        })
        cls.expired_lot = cls.env['stock.lot'].create({
            'name': 'LOT-EXP-001',
            'product_id': cls.product.id,
            'company_id': cls.env.company.id,
            'expiration_date': fields.Datetime.now() - timedelta(days=5),
        })
        cls.valid_lot = cls.env['stock.lot'].create({
            'name': 'LOT-OK-001',
            'product_id': cls.product.id,
            'company_id': cls.env.company.id,
            'expiration_date': fields.Datetime.now() + timedelta(days=120),
        })
        cls.soon_lot = cls.env['stock.lot'].create({
            'name': 'LOT-SOON-001',
            'product_id': cls.product.id,
            'company_id': cls.env.company.id,
            'expiration_date': fields.Datetime.now() + timedelta(days=15),
        })

        def _make_user(login, group_xmlids):
            return cls.env['res.users'].create({
                'name': login,
                'login': login,
                'email': f'{login}@example.com',
                'group_ids': [(6, 0, [cls.env.ref(x).id for x in group_xmlids])],
            })

        cls.manager_user = _make_user('phr_mgr_t', ['pawcare_core.group_pawcare_manager'])
        cls.pharm_user = _make_user('phr_staff_t', ['pawcare_core.group_pawcare_pharmacy'])
        cls.vet_user = _make_user('phr_vet_t', ['pawcare_core.group_pawcare_vet'])
        cls.fd_user = _make_user('phr_fd_t', ['pawcare_core.group_pawcare_front_desk'])
        cls.groomer_user = _make_user('phr_grm_t', ['pawcare_core.group_pawcare_groomer'])
        cls.caretaker_user = _make_user('phr_brk_t', ['pawcare_core.group_pawcare_caretaker'])
        cls.portal_user = cls.env['res.users'].create({
            'name': 'Phr Portal User',
            'login': 'phr_portal_t',
            'email': 'phr_portal@example.com',
            'partner_id': cls.partner.id,
            'group_ids': [(6, 0, [cls.env.ref('base.group_portal').id, cls.env.ref('pawcare_core.group_pawcare_pet_parent').id])],
        })

    def test_expired_lot_sale_blocked(self):
        order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'order_line': [(0, 0, {
                'product_id': self.product.id,
                'product_uom_qty': 1.0,
                'pawcare_lot_id': self.expired_lot.id,
            })],
        })
        with self.assertRaises(UserError):
            order.action_confirm()

    def test_mismatched_lot_product_blocked(self):
        other = self.env['product.product'].create({
            'name': 'Other Med',
            'type': 'consu',
            'is_storable': True,
            'is_pharmacy_product': True,
        })
        order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'order_line': [(0, 0, {
                'product_id': other.id,
                'product_uom_qty': 1.0,
                'pawcare_lot_id': self.valid_lot.id,
            })],
        })
        with self.assertRaises(ValidationError):
            order.action_confirm()

    def test_valid_lot_sale_allowed(self):
        order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'order_line': [(0, 0, {
                'product_id': self.product.id,
                'product_uom_qty': 1.0,
                'pawcare_lot_id': self.valid_lot.id,
            })],
        })
        order.action_confirm()
        self.assertEqual(order.state, 'sale')

    def test_all_batches_expired_sale_blocked_without_lot(self):
        prod = self.env['product.product'].create({
            'name': 'Only Expired Vaccine',
            'default_code': 'TST-VAC-EXP',
            'type': 'consu',
            'is_storable': True,
            'is_pharmacy_product': True,
            'pharmacy_category': 'vaccine',
            'tracking': 'lot',
            'use_expiration_date': True,
            'list_price': 500.0,
        })
        self.env['stock.lot'].create({
            'name': 'LOT-ALL-EXP',
            'product_id': prod.id,
            'company_id': self.env.company.id,
            'expiration_date': fields.Datetime.now() - timedelta(days=1),
        })
        order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'order_line': [(0, 0, {
                'product_id': prod.id,
                'product_uom_qty': 1.0,
            })],
        })
        with self.assertRaises(UserError):
            order.action_confirm()

    def test_fefo_excludes_expired_and_sorts_earliest_first(self):
        loc = self.env.ref('stock.stock_location_stock')
        self.env['stock.quant'].create({'product_id': self.product.id, 'lot_id': self.expired_lot.id, 'location_id': loc.id, 'quantity': 20.0})
        self.env['stock.quant'].create({'product_id': self.product.id, 'lot_id': self.valid_lot.id, 'location_id': loc.id, 'quantity': 10.0})
        self.env['stock.quant'].create({'product_id': self.product.id, 'lot_id': self.soon_lot.id, 'location_id': loc.id, 'quantity': 5.0})

        fefo = self.env['stock.lot'].get_fefo_lots(self.product.id)
        names = [x['name'] for x in fefo]
        self.assertEqual(names, ['LOT-SOON-001', 'LOT-OK-001'])

    def test_pharmacy_service_rbac_duplicate_sku_and_stock_adjust(self):
        if 'pawcare.pharmacy.service.api' not in self.env:
            return
        api = self.env['pawcare.pharmacy.service.api']
        # Unauthorized roles blocked
        for user in (self.portal_user, self.fd_user, self.groomer_user, self.caretaker_user):
            with self.assertRaises(AccessError):
                api.with_user(user).get_dashboard_data()
            with self.assertRaises(AccessError):
                api.with_user(user).get_stock_and_po_data()

        # Vet gets read access without PO/cost exposure
        vet_stock = api.with_user(self.vet_user).get_stock_and_po_data()
        self.assertEqual(vet_stock['po_rows'], [])
        self.assertFalse(vet_stock['can_manage_stock'])
        with self.assertRaises(AccessError):
            api.with_user(self.vet_user).save_product({'name': 'Blocked Med'})

        # Duplicate SKU and barcode rejected
        with self.assertRaises(ValidationError):
            api.with_user(self.pharm_user).save_product({'name': 'Dup SKU', 'sku': 'TST-DEW-001'})
        with self.assertRaises(ValidationError):
            api.with_user(self.pharm_user).save_product({'name': 'Dup BC', 'barcode': '8900000000011'})

        # Negative stock blocked for non-manager; upsert works for valid qty
        with self.assertRaises(ValidationError):
            api.with_user(self.pharm_user).adjust_stock(self.product.id, -2, 'Audit', lot_name='LOT-OK-001')
        self.assertTrue(api.with_user(self.pharm_user).adjust_stock(self.product.id, 12, 'Count 1', lot_name='LOT-OK-001')['ok'])
        self.assertTrue(api.with_user(self.pharm_user).adjust_stock(self.product.id, 18, 'Count 2', lot_name='LOT-OK-001')['ok'])

    def test_low_stock_compute_and_metadata(self):
        tmpl = self.product.product_tmpl_id
        self.assertTrue(tmpl.is_low_stock)
        self.assertEqual(tmpl.manufacturer, 'TestVet Pharma')
        self.assertEqual(tmpl.composition, 'Praziquantel 50mg')
        self.assertEqual(tmpl.storage_instructions, 'Store below 25°C')

    def test_purchase_order_workflow(self):
        vendor = self.env['res.partner'].create({'name': 'Test Vet Supplier', 'supplier_rank': 1})
        po = self.env['purchase.order'].create({
            'partner_id': vendor.id,
            'order_line': [(0, 0, {
                'product_id': self.product.id,
                'name': self.product.name,
                'product_qty': 15.0,
                'price_unit': 120.0,
            })],
        })
        self.assertEqual(po.state, 'draft')
        po.button_confirm()
        self.assertEqual(po.state, 'purchase')
