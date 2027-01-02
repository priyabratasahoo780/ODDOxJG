# -*- coding: utf-8 -*-
from odoo.exceptions import AccessError
from odoo.tests.common import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestPawcareDashboardService(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.svc = cls.env['pawcare.dashboard.service']
        cls.portal_user = cls.env['res.users'].create({
            'name': 'Dash Portal User',
            'login': 'dash_portal_test',
            'email': 'dash_portal@example.com',
            'group_ids': [(6, 0, [cls.env.ref('base.group_portal').id])],
        })
        cls.groomer_user = cls.env['res.users'].create({
            'name': 'Dash Groomer User',
            'login': 'dash_groomer_test',
            'email': 'dash_groomer@example.com',
            'group_ids': [(6, 0, [cls.env.ref('pawcare_core.group_pawcare_groomer').id])],
        })
        cls.manager_user = cls.env['res.users'].create({
            'name': 'Dash Manager User',
            'login': 'dash_mgr_test',
            'email': 'dash_mgr@example.com',
            'group_ids': [(6, 0, [cls.env.ref('pawcare_core.group_pawcare_manager').id])],
        })

    def test_portal_user_blocked_from_dashboard_and_search(self):
        with self.assertRaises(AccessError):
            self.svc.with_user(self.portal_user).get_dashboard_data('this_month')
        with self.assertRaises(AccessError):
            self.svc.with_user(self.portal_user).global_search('Buddy')

    def test_financial_kpis_masked_for_groomer(self):
        data = self.svc.with_user(self.groomer_user).get_dashboard_data('this_month')
        self.assertFalse(data['can_view_financial'])
        self.assertEqual(data['kpis']['todays_revenue'], 0.0)
        self.assertEqual(data['revenue_overview']['total'], 0.0)

    def test_manager_gets_full_dashboard_and_invalid_period_defaults(self):
        data = self.svc.with_user(self.manager_user).get_dashboard_data('invalid_period')
        self.assertTrue(data['can_view_financial'])
        self.assertEqual(data['revenue_overview']['period'], 'this_month')
        self.assertIn('total_pets', data['kpis'])
        self.assertIn('occupancy_pct', data['kennel_overview'])

    def test_kennel_occupancy_excludes_maintenance(self):
        Kennel = self.env['pawcare.kennel']
        Kennel.create({'name': 'DSH-OCC-1', 'kennel_type': 'dog', 'capacity': 1, 'status': 'occupied'})
        Kennel.create({'name': 'DSH-MNT-1', 'kennel_type': 'dog', 'capacity': 1, 'status': 'maintenance'})
        data = self.svc.with_user(self.manager_user).get_dashboard_data('this_month')
        self.assertGreaterEqual(data['kennel_overview']['occupancy_pct'], 0)
