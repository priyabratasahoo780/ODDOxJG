# -*- coding: utf-8 -*-
from datetime import date, timedelta
from odoo.exceptions import UserError, ValidationError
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
        cls.pet = cls.env['pawcare.pet'].create({
            'name': 'Test Buddy',
            'species': 'dog',
            'partner_id': cls.parent.id,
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

    def test_redemption_limit_and_manager_override(self):
        mem = self.env['pawcare.membership'].create({
            'partner_id': self.parent.id,
            'pet_id': self.pet.id,
            'package_id': self.pkg.id,
            'state': 'active',
        })
        r1 = mem.action_redeem_service('consultation', staff_name='Dr. Test')
        self.assertEqual(mem.consultations_used, 1)
        self.assertEqual(r1.remaining_after, 0)
        self.assertFalse(r1.is_override)

        # Over-balance blocked without override
        with self.assertRaises(UserError):
            mem.action_redeem_service('consultation')

        # Override allowed with reason for manager/sudo
        r2 = mem.action_redeem_service('consultation', override=True, override_reason='VIP goodwill')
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

    def test_pause_resume_cancel_and_renew(self):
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

        mem.action_cancel(reason='Owner relocated')
        self.assertEqual(mem.state, 'cancelled')
        self.assertEqual(mem.cancel_reason, 'Owner relocated')

    def test_invoice_and_pharmacy_discount_no_duplicate(self):
        mem = self.env['pawcare.membership'].create({
            'partner_id': self.parent.id,
            'pet_id': self.pet.id,
            'package_id': self.pkg.id,
            'state': 'active',
        })
        mem.action_create_invoice()
        self.assertTrue(mem.invoice_id)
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
