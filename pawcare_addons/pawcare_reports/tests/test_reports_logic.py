# -*- coding: utf-8 -*-
from datetime import date, timedelta
from odoo.tests.common import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestPawcareReportsLogic(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.parent = cls.env['res.partner'].create({'name': 'Report Test Parent', 'is_pet_parent': True})
        cls.pet = cls.env['pawcare.pet'].create({
            'name': 'Report Pup',
            'species': 'dog',
            'breed': 'Golden Retriever',
            'partner_id': cls.parent.id,
        })
        cls.kennel_ok = cls.env['pawcare.kennel'].create({'name': 'RPT-OK-1', 'kennel_type': 'dog', 'capacity': 1, 'status': 'occupied'})
        cls.kennel_maint = cls.env['pawcare.kennel'].create({'name': 'RPT-MNT-1', 'kennel_type': 'dog', 'capacity': 1, 'status': 'maintenance'})
        cls.prod = cls.env['product.product'].create({'name': 'Report Consult', 'type': 'service', 'list_price': 1000.0})

    def test_boarding_occupancy_excludes_maintenance(self):
        usable = self.env['pawcare.kennel'].search([('id', 'in', [self.kennel_ok.id, self.kennel_maint.id]), ('status', 'not in', ('maintenance', 'cleaning'))])
        self.assertEqual(len(usable), 1)
        self.assertEqual(usable[0].status, 'occupied')

    def test_financial_invoice_revenue_and_residual(self):
        inv = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.parent.id,
            'pawcare_pet_id': self.pet.id,
            'pawcare_service_type': 'consultation',
            'invoice_date': date.today(),
            'invoice_line_ids': [(0, 0, {'product_id': self.prod.id, 'name': 'Consult', 'quantity': 1.0, 'price_unit': 1000.0})],
        })
        inv.action_post()
        self.assertEqual(inv.amount_total, 1000.0)
        self.assertEqual(inv.amount_residual, 1000.0)
        self.assertEqual(inv.state, 'posted')

    def test_pets_species_grouping(self):
        dogs = self.env['pawcare.pet'].search_count([('species', '=', 'dog'), ('active', '=', True)])
        self.assertGreaterEqual(dogs, 1)
