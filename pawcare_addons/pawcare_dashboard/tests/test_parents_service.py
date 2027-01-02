# -*- coding: utf-8 -*-
from odoo.exceptions import AccessError, ValidationError
from odoo.tests.common import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestPawcareParentsService(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.svc = cls.env['pawcare.parents.service']
        cls.portal_user = cls.env['res.users'].create({
            'name': 'Par Portal User',
            'login': 'par_portal_test',
            'email': 'par_portal@example.com',
            'group_ids': [(6, 0, [cls.env.ref('base.group_portal').id])],
        })
        cls.groomer_user = cls.env['res.users'].create({
            'name': 'Par Groomer User',
            'login': 'par_groomer_test',
            'email': 'par_groomer@example.com',
            'group_ids': [(6, 0, [cls.env.ref('pawcare_core.group_pawcare_groomer').id])],
        })
        cls.fd_user = cls.env['res.users'].create({
            'name': 'Par Front Desk User',
            'login': 'par_fd_test',
            'email': 'par_fd@example.com',
            'group_ids': [(6, 0, [cls.env.ref('pawcare_core.group_pawcare_front_desk').id])],
        })

    def test_portal_blocked_from_parents_service(self):
        with self.assertRaises(AccessError):
            self.svc.with_user(self.portal_user).get_parents_list()

    def test_groomer_cannot_create_or_delete_parent(self):
        with self.assertRaises(AccessError):
            self.svc.with_user(self.groomer_user).save_parent({'name': 'Unauthorized Parent'})

    def test_validation_and_duplicate_check(self):
        with self.assertRaises(ValidationError):
            self.svc.with_user(self.fd_user).save_parent({'name': ''})
        with self.assertRaises(ValidationError):
            self.svc.with_user(self.fd_user).save_parent({'name': 'Bad Email', 'email': 'not-an-email'})
        with self.assertRaises(ValidationError):
            self.svc.with_user(self.fd_user).save_parent({'name': 'Bad Phone', 'phone': '123'})

        created = self.svc.with_user(self.fd_user).save_parent({
            'name': 'Priya Patel Test',
            'email': 'priya.par.test@example.com',
            'phone': '+919876543210',
            'city': 'Ahmedabad',
        })
        self.assertTrue(created['ok'])

        dup = self.svc.with_user(self.fd_user).save_parent({
            'name': 'Priya Clone',
            'email': 'priya.par.test@example.com',
        })
        self.assertFalse(dup['ok'])
        self.assertTrue(dup['duplicates'])

    def test_archive_when_pet_linked_and_restore(self):
        res = self.svc.with_user(self.fd_user).save_parent({'name': 'Archive Test Parent', 'phone': '9876500001'})
        pid = res['parent']['id']
        self.env['pawcare.pet'].create({'name': 'Link Pup', 'species': 'dog', 'partner_id': pid})

        del_res = self.svc.with_user(self.fd_user).delete_parent(pid)
        self.assertTrue(del_res['archived'])
        partner = self.env['res.partner'].with_context(active_test=False).browse(pid)
        self.assertFalse(partner.active)

        self.svc.with_user(self.fd_user).restore_parent(pid)
        self.assertTrue(partner.active)
