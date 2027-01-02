# -*- coding: utf-8 -*-
from datetime import timedelta
from odoo import fields
from odoo.exceptions import UserError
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
