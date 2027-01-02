# -*- coding: utf-8 -*-
from datetime import date, timedelta
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestPawcareMembershipRules(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.parent = cls.env['res.partner'].create({
            'name': 'Membership Test Parent',
            'is_pet_parent': True,
        })
        cls.other_parent = cls.env['res.partner'].create({
            'name': 'Other Membership Parent',
            'is_pet_parent': True,
        })
        cls.pet = cls.env['pawcare.pet'].create({
            'name': 'Test Buddy',
            'species': 'dog',
            'partner_id': cls.parent.id,
        })
        cls.other_pet = cls.env['pawcare.pet'].create({
            'name': 'Other Pet',
            'species': 'cat',
            'partner_id': cls.other_parent.id,
        })
        cls.prod_pkg = cls.env['product.product'].create({
            'name': 'Test Wellness Plan Product',
            'type': 'service',
            'list_price': 5000.0,
        })
        cls.pkg = cls.env['pawcare.service.package'].create({
            'name': 'Test Care Pack',
            'category': 'combined',
            'billing_type': 'fixed',
            'product_id': cls.prod_pkg.id,
            'price': 5000.0,
            'duration_days': 90,
            'included_consultations': 1,
            'included_vaccinations': 1,
            'included_deworming': 0,
            'included_grooming': 1,
            'pharmacy_discount_pct': 10.0,
            'allow_duplicate_active': False,
            'allow_pause': True,
        })
        cls.rx_prod = cls.env['product.product'].create({
            'name': 'Test Pharmacy Medicine',
            'type': 'consu',
            'is_storable': True,
            'is_pharmacy_product': True,
            'list_price': 1000.0,
        })

        def _make_user(login, group_xmlids):
            return cls.env['res.users'].create({
                'name': login,
                'login': login,
                'email': f'{login}@example.com',
                'group_ids': [(6, 0, [cls.env.ref(x).id for x in group_xmlids])],
            })

        cls.manager_user = _make_user('mem_mgr_t', ['pawcare_core.group_pawcare_manager'])
        cls.fd_user = _make_user('mem_fd_t', ['pawcare_core.group_pawcare_front_desk'])
        cls.pharm_user = _make_user('mem_phr_t', ['pawcare_core.group_pawcare_pharmacy'])
        cls.groomer_user = _make_user('mem_grm_t', ['pawcare_core.group_pawcare_groomer'])
        cls.portal_user = cls.env['res.users'].create({
            'name': 'Mem Portal User',
            'login': 'mem_portal_t',
            'email': 'mem_portal@example.com',
            'partner_id': cls.parent.id,
            'group_ids': [(6, 0, [cls.env.ref('base.group_portal').id, cls.env.ref('pawcare_core.group_pawcare_pet_parent').id])],
        })

    def test_duplicate_active_blocked(self):
        self.env['pawcare.membership'].create({
            'partner_id': self.parent.id,
            'pet_id': self.pet.id,
            'package_id': self.pkg.id,
            'state': 'active',
        })
        with self.assertRaises(ValidationError):
            self.env['pawcare.membership'].create({
                'partner_id': self.parent.id,
                'pet_id': self.pet.id,
                'package_id': self.pkg.id,
                'state': 'active',
            })

    def test_pet_parent_mismatch_blocked(self):
        with self.assertRaises(ValidationError):
            self.env['pawcare.membership'].create({
                'partner_id': self.parent.id,
                'pet_id': self.other_pet.id,
                'package_id': self.pkg.id,
                'state': 'draft',
            })

    def test_historical_terms_snapshot_preserved_after_package_edit(self):
        pkg_edit = self.env['pawcare.service.package'].create({
            'name': 'Snapshot Pack',
            'category': 'grooming',
            'billing_type': 'fixed',
            'product_id': self.prod_pkg.id,
            'price': 3000.0,
            'duration_days': 180,
            'included_grooming': 3,
            'pharmacy_discount_pct': 15.0,
        })
        mem = self.env['pawcare.membership'].create({
            'partner_id': self.parent.id,
            'pet_id': self.pet.id,
            'package_id': pkg_edit.id,
            'state': 'active',
        })
        orig_expiry = mem.expiry_date
        # Modify package terms afterwards
        pkg_edit.write({'duration_days': 30, 'included_grooming': 1, 'pharmacy_discount_pct': 5.0})
        # Already sold membership must retain its snapshotted terms
        self.assertEqual(mem.expiry_date, orig_expiry)
        self.assertEqual(mem.pharmacy_discount_pct, 15.0)
        self.assertEqual(mem.total_credits, 3)

    def test_redemption_limit_duplicate_ref_and_manager_override(self):
        mem = self.env['pawcare.membership'].create({
            'partner_id': self.parent.id,
            'pet_id': self.pet.id,
            'package_id': self.pkg.id,
            'state': 'active',
        })
        r1 = mem.action_redeem_service('consultation', staff_name='Dr. Test', reference='APT-1001')
        self.assertEqual(mem.consultations_used, 1)
        self.assertEqual(r1.remaining_after, 0)
        self.assertFalse(r1.is_override)

        # Duplicate service reference blocked
        with self.assertRaises(ValidationError):
            mem.action_redeem_service('consultation', reference='APT-1001', override=True, override_reason='Retry')

        # Over-balance blocked without override
        with self.assertRaises(UserError):
            mem.action_redeem_service('consultation')

        # Non-manager override blocked
        with self.assertRaises(AccessError):
            mem.with_user(self.fd_user).action_redeem_service('consultation', override=True, override_reason='No auth')

        # Override allowed with reason for manager/sudo
        r2 = mem.with_user(self.manager_user).action_redeem_service('consultation', override=True, override_reason='VIP goodwill')
        self.assertTrue(r2.is_override)
        self.assertEqual(mem.consultations_used, 2)

    def test_expiry_blocks_redemption(self):
        old_start = date.today() - timedelta(days=120)
        mem = self.env['pawcare.membership'].create({
            'partner_id': self.parent.id,
            'pet_id': self.pet.id,
            'package_id': self.pkg.id,
            'start_date': old_start,
            'state': 'active',
        })
        with self.assertRaises(UserError):
            mem.action_redeem_service('vaccination')

    def test_pause_resume_cancel_and_duplicate_renew_blocked(self):
        mem = self.env['pawcare.membership'].create({
            'partner_id': self.parent.id,
            'pet_id': self.pet.id,
            'package_id': self.pkg.id,
            'state': 'active',
        })
        mem.action_pause(reason='Travelling')
        self.assertEqual(mem.state, 'paused')
        mem.action_resume()
        self.assertEqual(mem.state, 'active')

        renewed = mem.action_renew()
        self.assertEqual(renewed.renewed_from_id, mem)
        self.assertEqual(renewed.renewal_count, 1)
        # Duplicate renewal blocked
        with self.assertRaises(UserError):
            mem.action_renew()

        mem.action_cancel(reason='Owner relocated')
        self.assertEqual(mem.state, 'cancelled')
        self.assertEqual(mem.cancel_reason, 'Owner relocated')
        # Cannot re-activate a cancelled membership
        with self.assertRaises(UserError):
            mem.action_activate()

    def test_invoice_and_pharmacy_discount_no_duplicate(self):
        mem = self.env['pawcare.membership'].create({
            'partner_id': self.parent.id,
            'pet_id': self.pet.id,
            'package_id': self.pkg.id,
            'state': 'active',
        })
        act1 = mem.action_create_invoice()
        act2 = mem.action_create_invoice()
        self.assertEqual(act1['res_id'], act2['res_id'])
        self.assertEqual(mem.invoice_id.amount_untaxed, 5000.0)

        order = self.env['sale.order'].create({
            'partner_id': self.parent.id,
            'order_line': [(0, 0, {
                'product_id': self.rx_prod.id,
                'product_uom_qty': 1.0,
                'price_unit': 1000.0,
            })],
        })
        order.action_apply_membership_discount()
        self.assertEqual(order.order_line.discount, 10.0)
        self.assertTrue(order.order_line.pawcare_membership_discount_applied)
        with self.assertRaises(UserError):
            order.action_apply_membership_discount()

    def test_membership_service_rbac(self):
        if 'pawcare.membership.service.api' not in self.env:
            return
        api = self.env['pawcare.membership.service.api']
        for user in (self.portal_user, self.groomer_user):
            with self.assertRaises(AccessError):
                api.with_user(user).get_dashboard_data()
            with self.assertRaises(AccessError):
                api.with_user(user).get_package_workspace()
        # Pharmacy gets read-only (revenue masked)
        p_dash = api.with_user(self.pharm_user).get_dashboard_data()
        self.assertEqual(p_dash['kpis']['total_revenue'], 0.0)
        with self.assertRaises(AccessError):
            api.with_user(self.pharm_user).assign_membership({'partner_id': self.parent.id, 'package_id': self.pkg.id})
        # Front desk cannot edit packages
        with self.assertRaises(AccessError):
            api.with_user(self.fd_user).save_package({'name': 'Unauthorized Pack'})
