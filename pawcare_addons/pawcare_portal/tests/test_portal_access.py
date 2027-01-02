# -*- coding: utf-8 -*-
from odoo.exceptions import ValidationError, AccessError
from odoo.tests.common import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestPawcarePortalAccess(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.parent_a = cls.env['res.partner'].create({'name': 'Portal Parent A', 'is_pet_parent': True})
        cls.parent_b = cls.env['res.partner'].create({'name': 'Portal Parent B', 'is_pet_parent': True})
        cls.pet_a = cls.env['pawcare.pet'].create({
            'name': 'Alpha Dog',
            'species': 'dog',
            'breed': 'Labrador',
            'weight': 22.0,
            'partner_id': cls.parent_a.id,
        })
        cls.pet_b = cls.env['pawcare.pet'].create({
            'name': 'Beta Cat',
            'species': 'cat',
            'breed': 'Persian',
            'weight': 4.5,
            'partner_id': cls.parent_b.id,
        })
        portal_grp = cls.env.ref('base.group_portal')
        cls.user_a = cls.env['res.users'].create({
            'name': 'Portal User A',
            'login': 'portal_a_test',
            'partner_id': cls.parent_a.id,
            'group_ids': [(6, 0, [portal_grp.id])],
        })

    def test_portal_user_sees_only_own_pets(self):
        pets_a = self.env['pawcare.pet'].with_user(self.user_a).search([])
        self.assertIn(self.pet_a, pets_a)
        self.assertNotIn(self.pet_b, pets_a)

    def test_portal_user_cannot_modify_verified_pet(self):
        with self.assertRaises(AccessError):
            self.pet_a.with_user(self.user_a).write({'allergies': 'Fake override'})

    def test_update_request_blocks_other_owners_pet(self):
        with self.assertRaises(ValidationError):
            self.env['pawcare.pet.request'].create({
                'request_type': 'update_pet',
                'partner_id': self.parent_a.id,
                'pet_id': self.pet_b.id,
                'pet_name': 'Hacked Cat',
                'species': 'cat',
            })

    def test_new_pet_request_approval_and_rejection(self):
        req = self.env['pawcare.pet.request'].create({
            'request_type': 'new_pet',
            'partner_id': self.parent_a.id,
            'pet_name': 'Requested Pup',
            'species': 'dog',
            'breed': 'Beagle',
            'weight': 8.5,
        })
        self.assertEqual(req.state, 'pending')
        self.assertFalse(req.pet_id)

        req.action_approve()
        self.assertEqual(req.state, 'approved')
        self.assertTrue(req.pet_id)
        self.assertEqual(req.pet_id.partner_id, self.parent_a)

        upd = self.env['pawcare.pet.request'].create({
            'request_type': 'update_pet',
            'partner_id': self.parent_a.id,
            'pet_id': self.pet_a.id,
            'pet_name': 'Alpha Renamed',
            'species': 'dog',
            'weight': 25.0,
        })
        upd.action_reject(reason='Mismatch with clinic scale')
        self.assertEqual(upd.state, 'rejected')
        self.assertEqual(self.pet_a.name, 'Alpha Dog')

    def test_appointment_change_requests_and_scoping(self):
        from datetime import datetime, timedelta
        vet = self.env['pawcare.staff'].create({'name': 'Dr. Portal Vet', 'role': 'vet', 'is_available': True})
        room = self.env['pawcare.room'].create({'name': 'Portal Consult Room', 'room_type': 'consultation'})
        future = datetime.utcnow() + timedelta(days=2)
        appt = self.env['pawcare.appointment'].create({
            'pet_id': self.pet_a.id,
            'partner_id': self.parent_a.id,
            'service_type': 'consultation',
            'staff_id': vet.id,
            'room_id': room.id,
            'start_datetime': future,
            'duration_minutes': 20,
            'booking_source': 'portal',
            'state': 'confirmed',
        })
        appt.action_request_cancel(reason='Out of town')
        self.assertEqual(appt.state, 'confirmed')
        self.assertEqual(appt.portal_request_status, 'cancel_requested')

        appt.action_request_reschedule(future + timedelta(days=1), reason='Prefer tomorrow')
        self.assertEqual(appt.portal_request_status, 'reschedule_requested')

        # Overlapping booking blocked by server-side validation
        with self.assertRaises(ValidationError):
            self.env['pawcare.appointment'].create({
                'pet_id': self.pet_b.id,
                'partner_id': self.parent_b.id,
                'service_type': 'consultation',
                'staff_id': vet.id,
                'room_id': room.id,
                'start_datetime': future,
                'duration_minutes': 20,
                'state': 'confirmed',
            })

    def test_invoice_and_membership_balance_accuracy(self):
        prod = self.env['product.product'].create({'name': 'Portal Care Pack', 'type': 'service', 'list_price': 4000.0})
        pkg = self.env['pawcare.service.package'].create({
            'name': 'Portal Test Bundle',
            'product_id': prod.id,
            'price': 4000.0,
            'duration_days': 90,
            'included_consultations': 2,
            'included_vaccinations': 1,
        })
        mem = self.env['pawcare.membership'].create({
            'partner_id': self.parent_a.id,
            'pet_id': self.pet_a.id,
            'package_id': pkg.id,
            'state': 'active',
        })
        self.assertEqual(mem.total_credits, 3)
        self.assertEqual(mem.remaining_credits, 3)
        mem.action_redeem_service('consultation')
        self.assertEqual(mem.remaining_credits, 2)

        inv_a = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.parent_a.id,
            'pawcare_pet_id': self.pet_a.id,
            'invoice_line_ids': [(0, 0, {'product_id': prod.id, 'name': 'Care Pack', 'quantity': 1.0, 'price_unit': 4000.0})],
        })
        inv_b = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.parent_b.id,
            'pawcare_pet_id': self.pet_b.id,
            'invoice_line_ids': [(0, 0, {'product_id': prod.id, 'name': 'Care Pack', 'quantity': 1.0, 'price_unit': 4000.0})],
        })
        scoped = self.env['account.move'].search([('partner_id', 'child_of', self.parent_a.id), ('move_type', '=', 'out_invoice')])
        self.assertIn(inv_a, scoped)
        self.assertNotIn(inv_b, scoped)

    def test_portal_user_cannot_self_approve_pet_request_or_past_reschedule(self):
        from datetime import datetime, timedelta
        # Portal user submitting state='approved' and partner_b gets forced to pending + own partner
        req = self.env['pawcare.pet.request'].with_user(self.user_a).create({
            'request_type': 'new_pet',
            'partner_id': self.parent_b.id,
            'pet_name': 'Spoofed Pup',
            'species': 'dog',
            'state': 'approved',
        })
        self.assertEqual(req.state, 'pending')
        self.assertEqual(req.partner_id, self.parent_a)
        with self.assertRaises(AccessError):
            req.with_user(self.user_a).action_approve()

        # Past reschedule datetime blocked
        vet = self.env['pawcare.staff'].create({'name': 'Dr. Past Test', 'role': 'vet', 'is_available': True})
        room = self.env['pawcare.room'].create({'name': 'Past Test Room', 'room_type': 'consultation'})
        future = datetime.utcnow() + timedelta(days=3)
        appt = self.env['pawcare.appointment'].create({
            'pet_id': self.pet_a.id,
            'partner_id': self.parent_a.id,
            'service_type': 'consultation',
            'staff_id': vet.id,
            'room_id': room.id,
            'start_datetime': future,
            'duration_minutes': 20,
            'state': 'confirmed',
        })
        with self.assertRaises(ValidationError):
            appt.action_request_reschedule(datetime.utcnow() - timedelta(days=1), reason='Invalid past')
