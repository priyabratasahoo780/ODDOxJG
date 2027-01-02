# -*- coding: utf-8 -*-
from datetime import timedelta
from odoo import fields
from odoo.tests.common import TransactionCase, tagged
from ..models.res_users import pawcare_safe_redirect_url, hash_auth_token


@tagged('post_install', '-at_install')
class TestPawcareAuthSecurity(TransactionCase):

    def _make_user(self, login, group_xml_ids):
        gids = [self.env.ref(x).id for x in group_xml_ids]
        return self.env['res.users'].create({
            'name': f'Test {login}',
            'login': login,
            'email': f'{login}@example.com',
            'group_ids': [(6, 0, gids)],
        })

    def test_role_based_landing_urls(self):
        mgr = self._make_user('t_mgr', ['pawcare_core.group_pawcare_manager'])
        fd = self._make_user('t_fd', ['pawcare_core.group_pawcare_front_desk'])
        vet = self._make_user('t_vet', ['pawcare_core.group_pawcare_vet'])
        grm = self._make_user('t_grm', ['pawcare_core.group_pawcare_groomer'])
        brk = self._make_user('t_brk', ['pawcare_core.group_pawcare_caretaker'])
        phr = self._make_user('t_phr', ['pawcare_core.group_pawcare_pharmacy'])
        pet_p = self._make_user('t_petp', ['base.group_portal', 'pawcare_core.group_pawcare_pet_parent'])

        self.assertIn('action_pawcare_main_dashboard', mgr.pawcare_get_landing_url())
        self.assertIn('action_pawcare_appointments_ui', fd.pawcare_get_landing_url())
        self.assertIn('action_pawcare_vet_ui', vet.pawcare_get_landing_url())
        self.assertIn('action_pawcare_grooming_ui', grm.pawcare_get_landing_url())
        self.assertIn('action_pawcare_boarding_ui', brk.pawcare_get_landing_url())
        self.assertIn('action_pawcare_pharmacy_ui', phr.pawcare_get_landing_url())
        self.assertEqual(pet_p.pawcare_get_landing_url(), '/my/pawcare')

    def test_open_redirect_blocked(self):
        self.assertEqual(pawcare_safe_redirect_url('https://evil.example/steal'), '')
        self.assertEqual(pawcare_safe_redirect_url('//evil.example/steal'), '')
        self.assertEqual(pawcare_safe_redirect_url('/pawcare/login'), '')
        self.assertEqual(pawcare_safe_redirect_url('/my/pawcare/pets'), '/my/pawcare/pets')

    def test_reset_token_hashed_single_use_and_expiry(self):
        u = self._make_user('t_tok', ['base.group_portal'])
        raw = self.env['pawcare.auth.token'].issue_reset_token(u, ttl_minutes=30)
        tok = self.env['pawcare.auth.token'].validate_reset_token(raw)
        self.assertTrue(tok)
        # Only hash is stored, never plaintext
        self.assertEqual(tok.token_hash, hash_auth_token(raw))
        self.assertNotEqual(tok.token_hash, raw)
        tok.mark_used()
        self.assertFalse(self.env['pawcare.auth.token'].validate_reset_token(raw))

        # Expired token blocked
        raw2 = self.env['pawcare.auth.token'].issue_reset_token(u, ttl_minutes=30)
        t2 = self.env['pawcare.auth.token'].validate_reset_token(raw2)
        t2.write({'expires_at': fields.Datetime.now() - timedelta(minutes=5)})
        self.assertFalse(self.env['pawcare.auth.token'].validate_reset_token(raw2))

    def test_email_verify_token_single_use(self):
        u = self._make_user('t_ver', ['base.group_portal'])
        raw = u.pawcare_issue_verify_token(ttl_hours=24)
        self.assertFalse(u.pawcare_email_verified)
        consumed = self.env['res.users'].pawcare_consume_verify_token(raw)
        self.assertEqual(consumed, u)
        self.assertTrue(u.pawcare_email_verified)
        self.assertFalse(self.env['res.users'].pawcare_consume_verify_token(raw))

    def test_rate_limit_blocks_after_five_failures(self):
        Log = self.env['pawcare.auth.log']
        for _ in range(5):
            Log.log_event('login_failed', 'victim@example.com', '1.2.3.4')
        self.assertTrue(Log.is_rate_limited('victim@example.com', '1.2.3.4'))
        self.assertFalse(Log.is_rate_limited('other@example.com', '9.9.9.9'))
