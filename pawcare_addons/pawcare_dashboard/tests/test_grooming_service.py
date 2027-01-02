# -*- coding: utf-8 -*-
import base64
from datetime import timedelta
from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import TransactionCase, tagged

# Minimal valid 1x1 PNG bytes for magic-byte upload tests
_TINY_PNG_B64 = base64.b64encode(
    b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01'
    b'\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00'
    b'\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82'
).decode('ascii')


@tagged('post_install', '-at_install')
class TestPawcareGroomingService(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.api = cls.env['pawcare.grooming.service.api']
        cls.parent = cls.env['res.partner'].create({'name': 'Grm Parent', 'is_pet_parent': True, 'phone': '9876500001'})
        cls.calm_pet = cls.env['pawcare.pet'].create({
            'name': 'Calm Pup',
            'species': 'dog',
            'temperament': 'calm',
            'allergies': 'Chicken shampoo',
            'partner_id': cls.parent.id,
        })
        cls.anxious_pet = cls.env['pawcare.pet'].create({
            'name': 'Anxious Cat',
            'species': 'cat',
            'temperament': 'anxious',
            'partner_id': cls.parent.id,
        })
        cls.junior_groomer = cls.env['pawcare.staff'].create({
            'name': 'Junior Groomer',
            'role': 'groomer',
            'is_senior': False,
            'work_start_hour': 9.0,
            'work_end_hour': 20.0,
            'is_available': True,
        })
        cls.senior_groomer = cls.env['pawcare.staff'].create({
            'name': 'Senior Groomer',
            'role': 'groomer',
            'is_senior': True,
            'work_start_hour': 9.0,
            'work_end_hour': 20.0,
            'is_available': True,
        })
        cls.bay_open = cls.env['pawcare.room'].create({
            'name': 'Test Bay Open',
            'code': 'TB-OPEN-1',
            'room_type': 'grooming',
            'status': 'available',
        })
        cls.bay_maint = cls.env['pawcare.room'].create({
            'name': 'Test Bay Maint',
            'code': 'TB-MAINT-1',
            'room_type': 'grooming',
            'status': 'maintenance',
        })
        cls.srv_bath = cls.env['pawcare.grooming.service'].create({
            'name': 'Test Bath',
            'price': 600.0,
            'duration_minutes': 30,
        })

        def _make_user(login, group_xmlids):
            return cls.env['res.users'].create({
                'name': login,
                'login': login,
                'email': f'{login}@example.com',
                'group_ids': [(6, 0, [cls.env.ref(x).id for x in group_xmlids])],
            })

        cls.manager_user = _make_user('grm_mgr_t', ['pawcare_core.group_pawcare_manager'])
        cls.fd_user = _make_user('grm_fd_t', ['pawcare_core.group_pawcare_front_desk'])
        cls.vet_user = _make_user('grm_vet_t', ['pawcare_core.group_pawcare_vet'])
        cls.groomer_user = _make_user('grm_grm_t', ['pawcare_core.group_pawcare_groomer'])
        cls.caretaker_user = _make_user('grm_brk_t', ['pawcare_core.group_pawcare_caretaker'])
        cls.pharmacy_user = _make_user('grm_phr_t', ['pawcare_core.group_pawcare_pharmacy'])
        cls.portal_user = cls.env['res.users'].create({
            'name': 'Grm Portal User',
            'login': 'grm_portal_t',
            'email': 'grm_portal@example.com',
            'partner_id': cls.parent.id,
            'group_ids': [(6, 0, [cls.env.ref('base.group_portal').id, cls.env.ref('pawcare_core.group_pawcare_pet_parent').id])],
        })

    def test_rbac_blocks_unauthorized_roles(self):
        for user in (self.portal_user, self.caretaker_user, self.pharmacy_user):
            with self.assertRaises(AccessError):
                self.api.with_user(user).get_schedule_data()
            with self.assertRaises(AccessError):
                self.api.with_user(user).save_booking({
                    'pet_id': self.calm_pet.id,
                    'groomer_id': self.junior_groomer.id,
                    'bay_id': self.bay_open.id,
                    'date_str': str(self.api._local_today() + timedelta(days=2)),
                    'start_time': '11:00',
                })
        # Vet has read-only access
        data = self.api.with_user(self.vet_user).get_schedule_data()
        self.assertFalse(data['meta']['can_write'])
        with self.assertRaises(AccessError):
            self.api.with_user(self.vet_user).save_booking({
                'pet_id': self.calm_pet.id,
                'groomer_id': self.junior_groomer.id,
                'bay_id': self.bay_open.id,
                'date_str': str(self.api._local_today() + timedelta(days=2)),
                'start_time': '11:00',
            })

    def test_senior_groomer_maintenance_bay_leave_and_overlaps(self):
        day = str(self.api._local_today() + timedelta(days=3))
        # Anxious pet rejected for junior groomer
        with self.assertRaises(ValidationError):
            self.api.with_user(self.fd_user).save_booking({
                'pet_id': self.anxious_pet.id,
                'groomer_id': self.junior_groomer.id,
                'bay_id': self.bay_open.id,
                'date_str': day,
                'start_time': '11:00',
                'service_ids': [self.srv_bath.id],
            })
        # Maintenance bay rejected
        with self.assertRaises(ValidationError):
            self.api.with_user(self.fd_user).save_booking({
                'pet_id': self.calm_pet.id,
                'groomer_id': self.junior_groomer.id,
                'bay_id': self.bay_maint.id,
                'date_str': day,
                'start_time': '11:00',
                'service_ids': [self.srv_bath.id],
            })
        # Valid booking succeeds
        bk = self.api.with_user(self.fd_user).save_booking({
            'pet_id': self.calm_pet.id,
            'groomer_id': self.senior_groomer.id,
            'bay_id': self.bay_open.id,
            'date_str': day,
            'start_time': '11:00',
            'service_ids': [self.srv_bath.id],
        })['booking']
        # Price comes from catalog, not tampered client value
        self.assertEqual(bk['price'], 600.0)
        # Overlapping booking for same bay blocked
        with self.assertRaises(ValidationError):
            self.api.with_user(self.fd_user).save_booking({
                'pet_id': self.anxious_pet.id,
                'groomer_id': self.senior_groomer.id,
                'bay_id': self.bay_open.id,
                'date_str': day,
                'start_time': '11:15',
                'service_ids': [self.srv_bath.id],
            })
        # Groomer on leave blocked
        leave_start = self.api._to_utc(day, '14:00')
        leave_end = self.api._to_utc(day, '16:00')
        self.env['pawcare.staff.leave'].create({
            'staff_id': self.junior_groomer.id,
            'date_from': leave_start,
            'date_to': leave_end,
            'reason': 'Medical leave',
        })
        with self.assertRaises(ValidationError):
            self.api.with_user(self.fd_user).save_booking({
                'pet_id': self.calm_pet.id,
                'groomer_id': self.junior_groomer.id,
                'bay_id': self.bay_open.id,
                'date_str': day,
                'start_time': '14:30',
                'service_ids': [self.srv_bath.id],
            })

    def test_full_checklist_photo_validation_and_invoice_idempotency(self):
        day = str(self.api._local_today() + timedelta(days=4))
        bk_id = self.api.with_user(self.fd_user).save_booking({
            'pet_id': self.calm_pet.id,
            'groomer_id': self.junior_groomer.id,
            'bay_id': self.bay_open.id,
            'date_str': day,
            'start_time': '10:00',
            'service_ids': [self.srv_bath.id],
        })['booking']['id']

        self.api.with_user(self.groomer_user).transition_state(bk_id, 'in_progress')

        # Reject invalid photo (HTML masquerading as upload)
        bad_b64 = base64.b64encode(b'<html><script>alert(1)</script></html>').decode('ascii')
        with self.assertRaises(ValidationError):
            self.api.with_user(self.groomer_user).upload_photo(bk_id, 'before', f'data:image/png;base64,{bad_b64}')
        # Reject invalid slot
        with self.assertRaises(ValidationError):
            self.api.with_user(self.groomer_user).upload_photo(bk_id, 'other', f'data:image/png;base64,{_TINY_PNG_B64}')
        # Accept valid PNG
        self.assertTrue(self.api.with_user(self.groomer_user).upload_photo(bk_id, 'before', f'data:image/png;base64,{_TINY_PNG_B64}')['ok'])

        # Cannot complete until ALL 10 mandatory checklist steps are done
        with self.assertRaises(ValidationError):
            self.api.with_user(self.groomer_user).transition_state(bk_id, 'completed')

        # Front Desk cannot toggle checklist or mark completed
        detail = self.api.with_user(self.groomer_user).get_detail_data(bk_id)
        with self.assertRaises(AccessError):
            self.api.with_user(self.fd_user).toggle_checklist_item(detail['checklist'][0]['id'], True)

        for step in detail['checklist']:
            self.api.with_user(self.groomer_user).toggle_checklist_item(step['id'], True, 'OK')

        # Now completion succeeds
        self.api.with_user(self.groomer_user).transition_state(bk_id, 'completed')
        rec = self.env['pawcare.grooming'].browse(bk_id)
        self.assertEqual(rec.state, 'completed')
        self.assertTrue(rec.bath_done)

        # Groomer cannot generate invoice directly; Front Desk can & double call returns same invoice
        with self.assertRaises(AccessError):
            self.api.with_user(self.groomer_user).create_invoice(bk_id)
        inv_act_1 = self.api.with_user(self.fd_user).create_invoice(bk_id)
        inv_act_2 = self.api.with_user(self.fd_user).create_invoice(bk_id)
        self.assertEqual(inv_act_1['res_id'], inv_act_2['res_id'])

        # Completed booking cannot be edited or cancelled
        with self.assertRaises(UserError):
            self.api.with_user(self.fd_user).transition_state(bk_id, 'cancelled')
        with self.assertRaises(UserError):
            self.api.with_user(self.manager_user).save_booking({
                'pet_id': self.calm_pet.id,
                'groomer_id': self.junior_groomer.id,
                'bay_id': self.bay_open.id,
                'date_str': day,
                'start_time': '12:00',
            }, grooming_id=bk_id)
