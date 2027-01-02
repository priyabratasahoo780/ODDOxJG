# -*- coding: utf-8 -*-
from datetime import date, timedelta
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestPawcareAppointmentsService(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.svc = cls.env['pawcare.appointments.service']
        cls.parent = cls.env['res.partner'].create({'name': 'Appt Test Parent', 'is_pet_parent': True})
        cls.pet = cls.env['pawcare.pet'].create({'name': 'Appt Pup', 'species': 'dog', 'partner_id': cls.parent.id})
        cls.pet2 = cls.env['pawcare.pet'].create({'name': 'Appt Cat', 'species': 'cat', 'partner_id': cls.parent.id})
        cls.vet = cls.env['pawcare.staff'].create({'name': 'Dr. Appt Vet', 'role': 'vet', 'is_available': True})
        cls.groomer = cls.env['pawcare.staff'].create({'name': 'Appt Groomer', 'role': 'groomer', 'is_available': True})
        cls.consult_room = cls.env['pawcare.room'].create({'name': 'Appt Room 1', 'room_type': 'consultation'})
        cls.consult_room2 = cls.env['pawcare.room'].create({'name': 'Appt Room 2', 'room_type': 'consultation'})
        cls.groom_bay = cls.env['pawcare.room'].create({'name': 'Appt Bay 1', 'room_type': 'grooming'})
        cls.portal_user = cls.env['res.users'].create({
            'name': 'Appt Portal User',
            'login': 'appt_portal_test',
            'email': 'appt_portal@example.com',
            'group_ids': [(6, 0, [cls.env.ref('base.group_portal').id])],
        })
        cls.caretaker_user = cls.env['res.users'].create({
            'name': 'Appt Caretaker User',
            'login': 'appt_care_test',
            'email': 'appt_care@example.com',
            'group_ids': [(6, 0, [cls.env.ref('pawcare_core.group_pawcare_caretaker').id])],
        })
        cls.fd_user = cls.env['res.users'].create({
            'name': 'Appt FD User',
            'login': 'appt_fd_test',
            'email': 'appt_fd@example.com',
            'group_ids': [(6, 0, [cls.env.ref('pawcare_core.group_pawcare_front_desk').id])],
        })
        cls.tomorrow = str(date.today() + timedelta(days=1))

    def test_portal_and_caretaker_rbac(self):
        with self.assertRaises(AccessError):
            self.svc.with_user(self.portal_user).get_appointments_list()
        with self.assertRaises(AccessError):
            self.svc.with_user(self.caretaker_user).save_appointment({
                'pet_id': self.pet.id, 'staff_id': self.vet.id, 'room_id': self.consult_room.id,
                'date_str': self.tomorrow, 'start_time': '10:00', 'duration_minutes': 20,
            })

    def test_vet_and_room_conflicts_and_cancel_releases_slot(self):
        res1 = self.svc.with_user(self.fd_user).save_appointment({
            'pet_id': self.pet.id, 'staff_id': self.vet.id, 'room_id': self.consult_room.id,
            'service_type': 'consultation', 'date_str': self.tomorrow, 'start_time': '10:00', 'duration_minutes': 20,
        })
        aid = res1['appt']['id']

        # Same vet overlapping blocked
        with self.assertRaises(ValidationError):
            self.svc.with_user(self.fd_user).save_appointment({
                'pet_id': self.pet2.id, 'staff_id': self.vet.id, 'room_id': self.consult_room2.id,
                'service_type': 'consultation', 'date_str': self.tomorrow, 'start_time': '10:10', 'duration_minutes': 20,
            })

        # Grooming in consultation room blocked
        with self.assertRaises(ValidationError):
            self.svc.with_user(self.fd_user).save_appointment({
                'pet_id': self.pet2.id, 'staff_id': self.groomer.id, 'room_id': self.consult_room.id,
                'service_type': 'grooming', 'date_str': self.tomorrow, 'start_time': '12:00', 'duration_minutes': 60,
            })

        # Cancel releases slot
        self.svc.with_user(self.fd_user).transition_state(aid, 'cancelled')
        res2 = self.svc.with_user(self.fd_user).save_appointment({
            'pet_id': self.pet2.id, 'staff_id': self.vet.id, 'room_id': self.consult_room.id,
            'service_type': 'consultation', 'date_str': self.tomorrow, 'start_time': '10:00', 'duration_minutes': 20,
        })
        self.assertTrue(res2['ok'])

    def test_unauthorized_manager_override_blocked(self):
        with self.assertRaises(UserError):
            self.env['pawcare.appointment'].with_user(self.fd_user).create({
                'pet_id': self.pet.id, 'partner_id': self.parent.id, 'service_type': 'emergency',
                'staff_id': self.vet.id, 'room_id': self.consult_room.id,
                'start_datetime': f'{self.tomorrow} 11:00:00', 'duration_minutes': 20,
                'manager_override': True,
            })
