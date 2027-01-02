# -*- coding: utf-8 -*-
import base64
from datetime import timedelta
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import TransactionCase, tagged

_TINY_PNG_B64 = base64.b64encode(
    b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01'
    b'\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00'
    b'\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82'
).decode('ascii')


@tagged('post_install', '-at_install')
class TestPawcareBoardingService(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.api = cls.env['pawcare.boarding.service.api']
        cls.parent_a = cls.env['res.partner'].create({'name': 'Brd Parent A', 'is_pet_parent': True, 'phone': '9876511111'})
        cls.parent_b = cls.env['res.partner'].create({'name': 'Brd Parent B', 'is_pet_parent': True, 'phone': '9876522222'})
        cls.dog = cls.env['pawcare.pet'].create({'name': 'Brd Dog', 'species': 'dog', 'partner_id': cls.parent_a.id, 'allergies': 'Peanuts'})
        cls.cat = cls.env['pawcare.pet'].create({'name': 'Brd Cat', 'species': 'cat', 'partner_id': cls.parent_b.id})
        cls.caretaker_staff = cls.env['pawcare.staff'].create({'name': 'Test Caretaker', 'role': 'caretaker', 'is_available': True})
        cls.dog_kennel = cls.env['pawcare.kennel'].create({'name': 'Test DK-99', 'code': 'TDK-99', 'kennel_type': 'dog', 'status': 'available'})
        cls.dog_kennel_maint = cls.env['pawcare.kennel'].create({'name': 'Test DK-M', 'code': 'TDK-M', 'kennel_type': 'dog', 'status': 'maintenance'})
        cls.cat_kennel = cls.env['pawcare.kennel'].create({'name': 'Test CK-99', 'code': 'TCK-99', 'kennel_type': 'cat', 'status': 'available'})

        def _make_user(login, group_xmlids):
            return cls.env['res.users'].create({
                'name': login,
                'login': login,
                'email': f'{login}@example.com',
                'group_ids': [(6, 0, [cls.env.ref(x).id for x in group_xmlids])],
            })

        cls.manager_user = _make_user('brd_mgr_t', ['pawcare_core.group_pawcare_manager'])
        cls.fd_user = _make_user('brd_fd_t', ['pawcare_core.group_pawcare_front_desk'])
        cls.vet_user = _make_user('brd_vet_t', ['pawcare_core.group_pawcare_vet'])
        cls.groomer_user = _make_user('brd_grm_t', ['pawcare_core.group_pawcare_groomer'])
        cls.caretaker_user = _make_user('brd_brk_t', ['pawcare_core.group_pawcare_caretaker'])
        cls.pharmacy_user = _make_user('brd_phr_t', ['pawcare_core.group_pawcare_pharmacy'])
        cls.portal_user = cls.env['res.users'].create({
            'name': 'Brd Portal User',
            'login': 'brd_portal_t',
            'email': 'brd_portal@example.com',
            'partner_id': cls.parent_a.id,
            'group_ids': [(6, 0, [cls.env.ref('base.group_portal').id, cls.env.ref('pawcare_core.group_pawcare_pet_parent').id])],
        })

    def test_rbac_blocks_unauthorized_roles_and_portal_isolation(self):
        for user in (self.portal_user, self.groomer_user, self.pharmacy_user):
            with self.assertRaises(AccessError):
                self.api.with_user(user).get_kennel_board()
            with self.assertRaises(AccessError):
                self.api.with_user(user).get_bookings_list()

        today = self.api._local_today()
        b_a = self.env['pawcare.boarding.booking'].sudo().create({
            'pet_id': self.dog.id,
            'partner_id': self.parent_a.id,
            'kennel_id': self.dog_kennel.id,
            'check_in_date': today + timedelta(days=20),
            'check_out_date': today + timedelta(days=22),
            'state': 'reserved',
        })
        b_b = self.env['pawcare.boarding.booking'].sudo().create({
            'pet_id': self.cat.id,
            'partner_id': self.parent_b.id,
            'kennel_id': self.cat_kennel.id,
            'check_in_date': today + timedelta(days=20),
            'check_out_date': today + timedelta(days=22),
            'state': 'reserved',
        })
        visible = self.env['pawcare.boarding.booking'].with_user(self.portal_user).search([])
        self.assertIn(b_a, visible)
        self.assertNotIn(b_b, visible)

    def test_species_compatibility_maintenance_overlap_and_pricing(self):
        today = self.api._local_today()
        ci = str(today + timedelta(days=5))
        co = str(today + timedelta(days=8))  # 3 nights x 900 = 2700, 50% adv = 1350

        # Dog in Cat kennel blocked
        with self.assertRaises(ValidationError):
            self.api.with_user(self.fd_user).save_booking({
                'pet_id': self.dog.id,
                'kennel_id': self.cat_kennel.id,
                'check_in_date': ci,
                'check_out_date': co,
            })
        # Maintenance kennel blocked
        with self.assertRaises(ValidationError):
            self.api.with_user(self.fd_user).save_booking({
                'pet_id': self.dog.id,
                'kennel_id': self.dog_kennel_maint.id,
                'check_in_date': ci,
                'check_out_date': co,
            })
        # Valid reservation with ₹900 x 3 = ₹2700 & 50% advance = ₹1350
        res = self.api.with_user(self.fd_user).save_booking({
            'pet_id': self.dog.id,
            'kennel_id': self.dog_kennel.id,
            'caretaker_id': self.caretaker_staff.id,
            'check_in_date': ci,
            'check_out_date': co,
            'nightly_rate': 10.0,  # Front desk cannot override configured rate
        })['booking']
        self.assertEqual(res['nights'], 3)
        self.assertEqual(res['total_amount'], 2700.0)
        self.assertEqual(res['advance_required'], 1350.0)

        # Overlapping booking blocked
        with self.assertRaises(ValidationError):
            self.api.with_user(self.fd_user).save_booking({
                'pet_id': self.dog.id,
                'kennel_id': self.dog_kennel.id,
                'check_in_date': str(today + timedelta(days=6)),
                'check_out_date': str(today + timedelta(days=9)),
            })

        # Confirm requires 50% advance unless manager override
        with self.assertRaises(ValidationError):
            self.api.with_user(self.fd_user).transition_booking(res['id'], 'confirm')
        with self.assertRaises(AccessError):
            self.env['pawcare.boarding.booking'].browse(res['id']).with_user(self.fd_user).write({'advance_override': True})

    def test_care_workflow_photo_validation_medication_lock_and_invoice(self):
        today = self.api._local_today()
        bk = self.api.with_user(self.manager_user).save_booking({
            'pet_id': self.dog.id,
            'kennel_id': self.dog_kennel.id,
            'caretaker_id': self.caretaker_staff.id,
            'check_in_date': str(today),
            'check_out_date': str(today + timedelta(days=2)),
            'advance_override': True,
            'advance_override_reason': 'VIP regular customer',
        })['booking']
        rec = self.env['pawcare.boarding.booking'].browse(bk['id'])
        self.assertEqual(rec.advance_override_by_id, self.manager_user)

        self.api.with_user(self.fd_user).transition_booking(bk['id'], 'confirm')
        self.api.with_user(self.fd_user).transition_booking(bk['id'], 'check_in')
        self.assertEqual(self.dog_kennel.status, 'occupied')

        # Caretaker cannot alter medication instructions or finance fields
        with self.assertRaises(AccessError):
            rec.with_user(self.caretaker_user).write({'medication_instructions': 'Changed dose'})
        with self.assertRaises(AccessError):
            rec.with_user(self.caretaker_user).write({'nightly_rate': 100.0})

        # Caretaker can toggle daily checklist and upload valid PNG; HTML rejected
        detail = self.api.with_user(self.caretaker_user).get_detail_data(bk['id'])
        task_id = detail['tasks'][0]['id']
        self.api.with_user(self.caretaker_user).update_task_field(task_id, 'morning_feeding', True)
        bad_b64 = base64.b64encode(b'<html>evil</html>').decode('ascii')
        with self.assertRaises(ValidationError):
            self.api.with_user(self.caretaker_user).upload_daily_photo(bk['id'], 'Bad', f'data:image/png;base64,{bad_b64}')
        self.assertTrue(self.api.with_user(self.caretaker_user).upload_daily_photo(bk['id'], 'Happy walk', f'data:image/png;base64,{_TINY_PNG_B64}')['ok'])

        # Cannot manually release occupied kennel
        with self.assertRaises(ValidationError):
            self.api.with_user(self.caretaker_user).set_kennel_status(self.dog_kennel.id, 'available')

        # Checkout moves kennel to cleaning; invoice creation is idempotent
        self.api.with_user(self.fd_user).transition_booking(bk['id'], 'check_out')
        self.assertEqual(self.dog_kennel.status, 'cleaning')
        self.api.with_user(self.caretaker_user).set_kennel_status(self.dog_kennel.id, 'available')
        self.assertEqual(self.dog_kennel.status, 'available')

        inv_1 = self.api.with_user(self.fd_user).create_invoice(bk['id'])
        inv_2 = self.api.with_user(self.fd_user).create_invoice(bk['id'])
        self.assertEqual(inv_1['res_id'], inv_2['res_id'])
