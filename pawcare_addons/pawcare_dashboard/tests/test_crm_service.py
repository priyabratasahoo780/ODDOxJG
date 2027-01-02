# -*- coding: utf-8 -*-
from datetime import date, timedelta
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestPawcareCrmService(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.svc = cls.env['pawcare.crm.service']
        cls.portal_user = cls.env['res.users'].create({
            'name': 'CRM Portal User',
            'login': 'crm_portal_test',
            'email': 'crm_portal@example.com',
            'group_ids': [(6, 0, [cls.env.ref('base.group_portal').id])],
        })
        cls.groomer_user = cls.env['res.users'].create({
            'name': 'CRM Groomer User',
            'login': 'crm_groomer_test',
            'email': 'crm_groomer@example.com',
            'group_ids': [(6, 0, [cls.env.ref('pawcare_core.group_pawcare_groomer').id])],
        })
        cls.fd_user = cls.env['res.users'].create({
            'name': 'CRM Front Desk User',
            'login': 'crm_fd_test',
            'email': 'crm_fd@example.com',
            'group_ids': [(6, 0, [cls.env.ref('pawcare_core.group_pawcare_front_desk').id])],
        })
        cls.mgr_user = cls.env['res.users'].create({
            'name': 'CRM Manager User',
            'login': 'crm_mgr_test',
            'email': 'crm_mgr@example.com',
            'group_ids': [(6, 0, [cls.env.ref('pawcare_core.group_pawcare_manager').id])],
        })

    def test_portal_and_groomer_blocked(self):
        with self.assertRaises(AccessError):
            self.svc.with_user(self.portal_user).get_pipeline_data()
        with self.assertRaises(AccessError):
            self.svc.with_user(self.groomer_user).get_pipeline_data()

    def test_create_lost_reason_and_followup_validation(self):
        with self.assertRaises(ValidationError):
            self.svc.with_user(self.fd_user).save_enquiry({'contact_name': 'No Contact'})

        res = self.svc.with_user(self.fd_user).save_enquiry({
            'contact_name': 'Karan Test',
            'phone': '9876501122',
            'email': 'karan.crm.test@example.com',
            'pet_name': 'Bruno',
            'species': 'dog',
            'service': 'grooming',
            'source': 'whatsapp',
        })
        lid = res['lead']['id']

        # Lost without reason requests reason
        lost_req = self.svc.with_user(self.fd_user).update_stage(lid, 'lost', '')
        self.assertFalse(lost_req['ok'])
        self.assertTrue(lost_req['needs_lost_reason'])

        # Past follow-up blocked for new task
        with self.assertRaises(ValidationError):
            self.svc.with_user(self.fd_user).save_followup(lid, {
                'summary': 'Overdue test',
                'date_deadline': str(date.today() - timedelta(days=2)),
            })

    def test_idempotent_conversion_and_reopen_guard(self):
        res = self.svc.with_user(self.fd_user).save_enquiry({
            'contact_name': 'Neha Conv Test',
            'phone': '9876502233',
            'email': 'neha.conv@example.com',
            'pet_name': 'Bella',
            'species': 'dog',
            'service': 'wellness',
        })
        lid = res['lead']['id']
        conv1 = self.svc.with_user(self.fd_user).convert_to_pet_parent(lid, create_pet=True)
        self.assertTrue(conv1['ok'])
        self.assertTrue(conv1['created_pet'])

        # Repeated click returns existing partner/pet without duplicating
        conv2 = self.svc.with_user(self.fd_user).convert_to_pet_parent(lid, create_pet=True)
        self.assertTrue(conv2.get('already_converted'))
        self.assertEqual(conv1['partner_id'], conv2['partner_id'])
        self.assertEqual(conv1['pet_id'], conv2['pet_id'])

        # Front desk cannot reopen converted enquiry; manager can
        with self.assertRaises(UserError):
            self.svc.with_user(self.fd_user).update_stage(lid, 'new')
        reopen = self.svc.with_user(self.mgr_user).update_stage(lid, 'follow_up')
        self.assertTrue(reopen['ok'])
