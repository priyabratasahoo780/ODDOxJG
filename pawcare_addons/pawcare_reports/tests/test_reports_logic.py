# -*- coding: utf-8 -*-
from datetime import date, timedelta
from odoo.exceptions import AccessError, ValidationError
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
        cls.kennel_ok = cls.env['pawcare.kennel'].create({'name': 'RPT-OK-1', 'code': 'RPT-OK-1', 'kennel_type': 'dog', 'size': 'standard', 'status': 'occupied'})
        cls.kennel_maint = cls.env['pawcare.kennel'].create({'name': 'RPT-MNT-1', 'code': 'RPT-MNT-1', 'kennel_type': 'dog', 'size': 'large', 'status': 'maintenance'})
        cls.prod = cls.env['product.product'].create({'name': 'Report Consult', 'type': 'service', 'list_price': 1000.0})

        def _make_user(login, group_xmlids):
            return cls.env['res.users'].create({
                'name': login,
                'login': login,
                'email': f'{login}@example.com',
                'group_ids': [(6, 0, [cls.env.ref(x).id for x in group_xmlids])],
            })

        cls.manager_user = _make_user('rpt_mgr_t', ['pawcare_core.group_pawcare_manager'])
        cls.groomer_user = _make_user('rpt_grm_t', ['pawcare_core.group_pawcare_groomer'])
        cls.portal_user = cls.env['res.users'].create({
            'name': 'Rpt Portal User',
            'login': 'rpt_portal_t',
            'email': 'rpt_portal@example.com',
            'partner_id': cls.parent.id,
            'group_ids': [(6, 0, [cls.env.ref('base.group_portal').id, cls.env.ref('pawcare_core.group_pawcare_pet_parent').id])],
        })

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

    def test_reports_service_rbac_kennel_report_and_date_validation(self):
        if 'pawcare.reports.service.api' not in self.env:
            return
        api = self.env['pawcare.reports.service.api']
        # Portal blocked completely
        with self.assertRaises(AccessError):
            api.with_user(self.portal_user).get_catalog()
        with self.assertRaises(AccessError):
            api.with_user(self.portal_user).get_analytics_dashboard()
        # Groomer blocked from financial & medical reports
        with self.assertRaises(AccessError):
            api.with_user(self.groomer_user).get_detailed_report('revenue_summary')
        with self.assertRaises(AccessError):
            api.with_user(self.groomer_user).get_detailed_report('consultation_summary')
        with self.assertRaises(AccessError):
            api.with_user(self.groomer_user).export_report('revenue_summary', 'csv')
        # Kennel occupancy report works with real size/code fields (no missing capacity field)
        ko = api.with_user(self.manager_user).get_detailed_report('kennel_occupancy')
        self.assertEqual(ko['columns'], ['Code', 'Kennel', 'Type', 'Size', 'Status'])
        # Invalid date range rejected
        with self.assertRaises(ValidationError):
            api.with_user(self.manager_user).get_analytics_dashboard(preset='custom', date_from='2027-02-01', date_to='2027-01-01')
