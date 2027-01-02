# -*- coding: utf-8 -*-
import base64
from datetime import date, timedelta
from odoo.exceptions import AccessError, ValidationError
from odoo.tests.common import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestPawcarePetsService(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.svc = cls.env['pawcare.pets.service']
        cls.parent = cls.env['res.partner'].create({'name': 'Pet Test Parent', 'is_pet_parent': True})
        cls.portal_user = cls.env['res.users'].create({
            'name': 'Pet Portal User',
            'login': 'pet_portal_test',
            'email': 'pet_portal@example.com',
            'group_ids': [(6, 0, [cls.env.ref('base.group_portal').id])],
        })
        cls.groomer_user = cls.env['res.users'].create({
            'name': 'Pet Groomer User',
            'login': 'pet_groomer_test',
            'email': 'pet_groomer@example.com',
            'group_ids': [(6, 0, [cls.env.ref('pawcare_core.group_pawcare_groomer').id])],
        })
        cls.vet_user = cls.env['res.users'].create({
            'name': 'Pet Vet User',
            'login': 'pet_vet_test',
            'email': 'pet_vet@example.com',
            'group_ids': [(6, 0, [cls.env.ref('pawcare_core.group_pawcare_vet').id])],
        })

    def test_portal_and_groomer_access(self):
        with self.assertRaises(AccessError):
            self.svc.with_user(self.portal_user).get_pets_list()
        with self.assertRaises(AccessError):
            self.svc.with_user(self.groomer_user).save_pet({'name': 'Sneaky', 'species': 'dog', 'partner_id': self.parent.id})

    def test_validation_microchip_and_bad_image(self):
        with self.assertRaises(ValidationError):
            self.svc.with_user(self.vet_user).save_pet({'name': '', 'species': 'dog', 'partner_id': self.parent.id})
        with self.assertRaises(ValidationError):
            self.svc.with_user(self.vet_user).save_pet({
                'name': 'Future Dog', 'species': 'dog', 'partner_id': self.parent.id,
                'date_of_birth': str(date.today() + timedelta(days=5)),
            })
        with self.assertRaises(ValidationError):
            self.svc.with_user(self.vet_user).save_pet({
                'name': 'Neg Weight', 'species': 'dog', 'partner_id': self.parent.id, 'weight': -3,
            })
        fake_svg = base64.b64encode(b'<svg><script>alert(1)</script></svg>').decode('ascii')
        with self.assertRaises(ValidationError):
            self.svc.with_user(self.vet_user).save_pet({
                'name': 'Bad Img', 'species': 'dog', 'partner_id': self.parent.id, 'image_1920': fake_svg,
            })

        res = self.svc.with_user(self.vet_user).save_pet({
            'name': 'Chip Buddy', 'species': 'dog', 'partner_id': self.parent.id,
            'weight': 14.5, 'microchip_number': 'in-test-999',
        })
        self.assertEqual(res['pet']['microchip_number'], 'IN-TEST-999')

        with self.assertRaises(ValidationError):
            self.svc.with_user(self.vet_user).save_pet({
                'name': 'Clone Buddy', 'species': 'dog', 'partner_id': self.parent.id,
                'microchip_number': 'IN-TEST-999',
            })

    def test_archive_restore_and_medical_masking(self):
        res = self.svc.with_user(self.vet_user).save_pet({
            'name': 'Priv Cat', 'species': 'cat', 'partner_id': self.parent.id, 'weight': 4.2,
        })
        pid = res['pet']['id']

        grm_detail = self.svc.with_user(self.groomer_user).get_pet_detail(pid)
        self.assertFalse(grm_detail['can_view_medical'])
        self.assertEqual(grm_detail['consultations'], [])

        vet_detail = self.svc.with_user(self.vet_user).get_pet_detail(pid)
        self.assertTrue(vet_detail['can_view_medical'])

        t1 = self.svc.with_user(self.vet_user).toggle_archive_pet(pid)
        self.assertFalse(t1['active'])
        t2 = self.svc.with_user(self.vet_user).toggle_archive_pet(pid)
        self.assertTrue(t2['active'])
