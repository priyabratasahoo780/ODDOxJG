# -*- coding: utf-8 -*-
from datetime import timedelta
from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests.common import TransactionCase, tagged
from ..controllers.auth import _password_strength_ok, _phone_digits_ok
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

    def test_role_based_landing_urls_and_precedence(self):
        adm = self._make_user('t_adm', ['pawcare_core.group_pawcare_admin'])
        mgr = self._make_user('t_mgr', ['pawcare_core.group_pawcare_manager', 'pawcare_core.group_pawcare_vet'])
        fd = self._make_user('t_fd', ['pawcare_core.group_pawcare_front_desk'])
        vet = self._make_user('t_vet', ['pawcare_core.group_pawcare_vet'])
        grm = self._make_user('t_grm', ['pawcare_core.group_pawcare_groomer'])
        brk = self._make_user('t_brk', ['pawcare_core.group_pawcare_caretaker'])
        phr = self._make_user('t_phr', ['pawcare_core.group_pawcare_pharmacy'])
        pet_p = self._make_user('t_petp', ['base.group_portal', 'pawcare_core.group_pawcare_pet_parent'])

        self.assertEqual(adm.pawcare_get_primary_role(), 'admin')
        self.assertEqual(mgr.pawcare_get_primary_role(), 'manager')
        self.assertIn('action_pawcare_main_dashboard', adm.pawcare_get_landing_url())
        self.assertIn('action_pawcare_main_dashboard', mgr.pawcare_get_landing_url())
        self.assertIn('action_pawcare_appointments_ui', fd.pawcare_get_landing_url())
        self.assertIn('action_pawcare_vet_ui', vet.pawcare_get_landing_url())
        self.assertIn('action_pawcare_grooming_ui', grm.pawcare_get_landing_url())
        self.assertIn('action_pawcare_boarding_ui', brk.pawcare_get_landing_url())
        self.assertIn('action_pawcare_pharmacy_ui', phr.pawcare_get_landing_url())
        self.assertEqual(pet_p.pawcare_get_landing_url(), '/my/pawcare')

    def test_open_redirect_and_portal_backend_blocked(self):
        pet_p = self._make_user('t_redir_p', ['base.group_portal', 'pawcare_core.group_pawcare_pet_parent'])
        mgr = self._make_user('t_redir_m', ['pawcare_core.group_pawcare_manager'])
        self.assertEqual(pawcare_safe_redirect_url('https://evil.example/steal'), '')
        self.assertEqual(pawcare_safe_redirect_url('//evil.example/steal'), '')
        self.assertEqual(pawcare_safe_redirect_url('/%2f%2fevil.example/steal'), '')
        self.assertEqual(pawcare_safe_redirect_url('/my/pawcare\r\nSet-Cookie: x=1'), '')
        self.assertEqual(pawcare_safe_redirect_url('/pawcare/login'), '')
        self.assertEqual(pawcare_safe_redirect_url('/pawcare/logout'), '')
        self.assertEqual(pawcare_safe_redirect_url('/web/signup'), '')
        self.assertEqual(pawcare_safe_redirect_url('/odoo/action-1', user=pet_p), '')
        self.assertEqual(pawcare_safe_redirect_url('/odoo/action-1', user=mgr), '/odoo/action-1')
        self.assertEqual(pawcare_safe_redirect_url('/my/pawcare/pets', user=pet_p), '/my/pawcare/pets')

    def test_staff_provisioning_and_verify_field_guards(self):
        pet_p = self._make_user('t_sec_p', ['base.group_portal', 'pawcare_core.group_pawcare_pet_parent'])
        grm = self._make_user('t_sec_g', ['pawcare_core.group_pawcare_groomer'])
        adm = self._make_user('t_sec_a', ['pawcare_core.group_pawcare_admin'])
        # Non-admins cannot provision staff or flip verification flags
        with self.assertRaises(AccessError):
            self.env['res.users'].with_user(pet_p).pawcare_provision_staff_user('Fake', 'fake@example.com', 'manager', send_invite=False)
        with self.assertRaises(AccessError):
            self.env['res.users'].with_user(grm).pawcare_provision_staff_user('Fake2', 'fake2@example.com', 'vet', send_invite=False)
        with self.assertRaises(AccessError):
            pet_p.with_user(pet_p).write({'pawcare_email_verified': True})
        # Admin rejects invalid role key
        with self.assertRaises(ValidationError):
            self.env['res.users'].with_user(adm).pawcare_provision_staff_user('Bad Role', 'badrole@example.com', 'superuser', send_invite=False)
        # Admin provisions valid groomer without granting admin/manager
        new_u, _ = self.env['res.users'].with_user(adm).pawcare_provision_staff_user('Valid Groomer', 'vgroom@example.com', 'groomer', send_invite=False)
        self.assertEqual(new_u.pawcare_get_primary_role(), 'groomer')
        self.assertFalse(new_u.has_group('pawcare_core.group_pawcare_admin'))

    def test_reset_token_hashed_single_use_expiry_and_invalidate(self):
        u = self._make_user('t_tok', ['base.group_portal'])
        raw = self.env['pawcare.auth.token'].issue_reset_token(u, ttl_minutes=30)
        tok = self.env['pawcare.auth.token'].validate_reset_token(raw)
        self.assertTrue(tok)
        self.assertEqual(tok.token_hash, hash_auth_token(raw))
        self.assertNotEqual(tok.token_hash, raw)
        self.env['pawcare.auth.token'].invalidate_user_tokens(u)
        self.assertFalse(self.env['pawcare.auth.token'].validate_reset_token(raw))

        raw2 = self.env['pawcare.auth.token'].issue_reset_token(u, ttl_minutes=30)
        t2 = self.env['pawcare.auth.token'].validate_reset_token(raw2)
        t2.write({'expires_at': fields.Datetime.now() - timedelta(minutes=5)})
        self.assertFalse(self.env['pawcare.auth.token'].validate_reset_token(raw2))

    def test_email_verify_token_single_use_and_expiry(self):
        u = self._make_user('t_ver', ['base.group_portal'])
        raw = u.pawcare_issue_verify_token(ttl_hours=24)
        self.assertFalse(u.pawcare_email_verified)
        consumed = self.env['res.users'].pawcare_consume_verify_token(raw)
        self.assertEqual(consumed, u)
        self.assertTrue(u.pawcare_email_verified)
        self.assertFalse(self.env['res.users'].pawcare_consume_verify_token(raw))

        raw_exp = u.pawcare_issue_verify_token(ttl_hours=24)
        u.sudo().write({'pawcare_verify_token_expiry': fields.Datetime.now() - timedelta(minutes=1)})
        self.assertFalse(self.env['res.users'].pawcare_consume_verify_token(raw_exp))

    def test_rate_limiting_and_input_validators(self):
        Log = self.env['pawcare.auth.log']
        for _ in range(5):
            Log.log_event('login_failed', 'victim@example.com', '1.2.3.4')
        self.assertTrue(Log.is_rate_limited('victim@example.com', '1.2.3.4'))
        self.assertFalse(Log.is_rate_limited('other@example.com', '9.9.9.9'))

        for _ in range(3):
            Log.log_event('resend_verify', 'v@example.com', '5.6.7.8')
        self.assertTrue(Log.is_event_rate_limited('resend_verify', 'v@example.com', '5.6.7.8', max_attempts=3, window_minutes=30))

        self.assertTrue(_phone_digits_ok('+91 9876543210'))
        self.assertFalse(_phone_digits_ok('----------'))
        self.assertFalse(_phone_digits_ok('12345'))
        self.assertTrue(_password_strength_ok('StrongPet#2027', email='alice@example.com'))
        self.assertFalse(_password_strength_ok('Password123', email='alice@example.com'))
        self.assertFalse(_password_strength_ok('AlicePass9', email='alice@example.com'))
        self.assertFalse(_password_strength_ok('A' * 129 + 'a1', email='alice@example.com'))
