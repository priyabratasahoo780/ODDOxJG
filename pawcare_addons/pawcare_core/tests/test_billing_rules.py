# -*- coding: utf-8 -*-
from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestPawcareBillingRules(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env['res.partner'].create({
            'name': 'Billing Test Parent',
            'is_pet_parent': True,
        })
        cls.other_partner = cls.env['res.partner'].create({
            'name': 'Other Billing Parent',
            'is_pet_parent': True,
        })
        cls.pet = cls.env['pawcare.pet'].create({
            'name': 'Billing Buddy',
            'species': 'dog',
            'partner_id': cls.partner.id,
        })
        cls.tax_18 = cls.env['account.tax'].create({
            'name': 'Test GST 18%',
            'amount': 18.0,
            'amount_type': 'percent',
            'type_tax_use': 'sale',
        })
        cls.service = cls.env['product.product'].create({
            'name': 'Test Vet Consultation',
            'type': 'service',
            'list_price': 1000.0,
            'taxes_id': [(6, 0, [cls.tax_18.id])],
        })
        cls.bank_journal = cls.env['account.journal'].search([
            ('type', 'in', ('bank', 'cash')),
            ('company_id', '=', cls.env.company.id),
        ], limit=1)

        def _make_user(login, group_xmlids):
            return cls.env['res.users'].create({
                'name': login,
                'login': login,
                'email': f'{login}@example.com',
                'group_ids': [(6, 0, [cls.env.ref(x).id for x in group_xmlids])],
            })

        cls.manager_user = _make_user('bil_mgr_t', ['pawcare_core.group_pawcare_manager'])
        cls.fd_user = _make_user('bil_fd_t', ['pawcare_core.group_pawcare_front_desk'])
        cls.vet_user = _make_user('bil_vet_t', ['pawcare_core.group_pawcare_vet'])
        cls.groomer_user = _make_user('bil_grm_t', ['pawcare_core.group_pawcare_groomer'])
        cls.caretaker_user = _make_user('bil_brk_t', ['pawcare_core.group_pawcare_caretaker'])
        cls.pharmacy_user = _make_user('bil_phr_t', ['pawcare_core.group_pawcare_pharmacy'])
        cls.portal_user = cls.env['res.users'].create({
            'name': 'Bil Portal User',
            'login': 'bil_portal_t',
            'email': 'bil_portal@example.com',
            'partner_id': cls.partner.id,
            'group_ids': [(6, 0, [cls.env.ref('base.group_portal').id, cls.env.ref('pawcare_core.group_pawcare_pet_parent').id])],
        })

    def _make_invoice(self, source_ref=False, discount=0.0):
        return self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner.id,
            'pawcare_pet_id': self.pet.id,
            'pawcare_service_type': 'consultation',
            'pawcare_source_ref': source_ref or False,
            'invoice_date': fields.Date.context_today(self),
            'invoice_line_ids': [(0, 0, {
                'product_id': self.service.id,
                'name': 'General Consultation',
                'quantity': 1.0,
                'price_unit': 1000.0,
                'discount': discount,
                'tax_ids': [(6, 0, [self.tax_18.id])],
            })],
        })

    def test_invoice_gst_and_discount_calculation(self):
        inv = self._make_invoice(source_ref='APT-TEST-001', discount=10.0)
        inv.action_post()
        self.assertEqual(inv.state, 'posted')
        self.assertAlmostEqual(inv.amount_untaxed, 900.0, places=2)
        self.assertAlmostEqual(inv.amount_tax, 162.0, places=2)
        self.assertAlmostEqual(inv.amount_total, 1062.0, places=2)

    def test_duplicate_source_invoice_blocked(self):
        self._make_invoice(source_ref='APT-DUP-001')
        with self.assertRaises(ValidationError):
            self._make_invoice(source_ref='APT-DUP-001')

    def test_pet_parent_mismatch_blocked_on_invoice(self):
        with self.assertRaises(ValidationError):
            self.env['account.move'].create({
                'move_type': 'out_invoice',
                'partner_id': self.other_partner.id,
                'pawcare_pet_id': self.pet.id,
                'invoice_line_ids': [(0, 0, {
                    'product_id': self.service.id,
                    'name': 'Mismatch Test',
                    'quantity': 1.0,
                    'price_unit': 100.0,
                })],
            })

    def test_partial_payment_and_reconciliation(self):
        inv = self._make_invoice(source_ref='APT-PAY-001')
        inv.action_post()
        wiz = self.env['account.payment.register'].with_context(
            active_model='account.move',
            active_ids=inv.ids,
        ).create({
            'amount': 500.0,
            'journal_id': self.bank_journal.id,
            'payment_date': fields.Date.context_today(self),
        })
        wiz.action_create_payments()
        self.assertAlmostEqual(inv.amount_residual, 680.0, places=2)
        self.assertEqual(inv.payment_state, 'partial')

    def test_duplicate_payment_tx_ref_blocked(self):
        self.env['account.payment'].create({
            'payment_type': 'inbound',
            'partner_type': 'customer',
            'partner_id': self.partner.id,
            'amount': 250.0,
            'journal_id': self.bank_journal.id,
            'pawcare_method_label': 'upi',
            'pawcare_tx_ref': 'UTR-99887766',
        })
        with self.assertRaises(ValidationError):
            self.env['account.payment'].create({
                'payment_type': 'inbound',
                'partner_type': 'customer',
                'partner_id': self.partner.id,
                'amount': 250.0,
                'journal_id': self.bank_journal.id,
                'pawcare_method_label': 'upi',
                'pawcare_tx_ref': 'UTR-99887766',
            })

    def test_credit_note_reversal_preserves_original(self):
        inv = self._make_invoice(source_ref='APT-REF-001')
        inv.action_post()
        refunds = inv._reverse_moves(default_values_list=[{'ref': 'Test refund'}])
        self.assertEqual(len(refunds), 1)
        self.assertEqual(refunds.move_type, 'out_refund')
        self.assertEqual(refunds.reversed_entry_id, inv)
        self.assertEqual(inv.state, 'posted')

    def test_billing_service_rbac_and_duplicate_credit_note(self):
        if 'pawcare.billing.service.api' not in self.env:
            return
        api = self.env['pawcare.billing.service.api']
        for user in (self.portal_user, self.vet_user, self.groomer_user, self.caretaker_user, self.pharmacy_user):
            with self.assertRaises(AccessError):
                api.with_user(user).get_dashboard_data()
            with self.assertRaises(AccessError):
                api.with_user(user).export_report_csv()

        # Front desk can draft invoice, but cannot post or issue credit notes
        inv_res = api.with_user(self.fd_user).save_invoice({
            'partner_id': self.partner.id,
            'pet_id': self.pet.id,
            'service_type': 'consultation',
            'lines': [{'product_id': self.service.id, 'description': 'Consult', 'quantity': 1, 'price_unit': 1000, 'tax_id': self.tax_18.id}],
        })
        mid = inv_res['move_id']
        with self.assertRaises(AccessError):
            api.with_user(self.fd_user).post_invoice(mid)

        # Manager posts, issues credit note once, second attempt blocked
        api.with_user(self.manager_user).post_invoice(mid)
        with self.assertRaises(UserError):
            api.with_user(self.manager_user).cancel_invoice(mid)
        api.with_user(self.manager_user).create_credit_note(mid, 'Duplicate charge')
        with self.assertRaises(UserError):
            api.with_user(self.manager_user).create_credit_note(mid, 'Second attempt')
