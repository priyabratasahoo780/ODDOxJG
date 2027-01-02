# -*- coding: utf-8 -*-
import base64
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestPawcareVetService(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.svc = cls.env['pawcare.vet.service']
        cls.parent = cls.env['res.partner'].create({'name': 'Vet Test Parent', 'is_pet_parent': True})
        cls.pet = cls.env['pawcare.pet'].create({'name': 'Vet Pup', 'species': 'dog', 'partner_id': cls.parent.id})
        cls.vet_staff = cls.env['pawcare.staff'].create({'name': 'Dr. Test Vet', 'role': 'vet', 'is_available': True})
        cls.med = cls.env['product.product'].create({'name': 'Test Antibiotic', 'type': 'consu', 'list_price': 150.0})
        cls.portal_user = cls.env['res.users'].create({
            'name': 'Vet Portal User',
            'login': 'vet_portal_test',
            'email': 'vet_portal@example.com',
            'group_ids': [(6, 0, [cls.env.ref('base.group_portal').id])],
        })
        cls.groomer_user = cls.env['res.users'].create({
            'name': 'Vet Groomer User',
            'login': 'vet_groomer_test',
            'email': 'vet_groomer@example.com',
            'group_ids': [(6, 0, [cls.env.ref('pawcare_core.group_pawcare_groomer').id])],
        })
        cls.pharmacy_user = cls.env['res.users'].create({
            'name': 'Vet Pharmacy User',
            'login': 'vet_pharm_test',
            'email': 'vet_pharm@example.com',
            'group_ids': [(6, 0, [cls.env.ref('pawcare_core.group_pawcare_pharmacy').id])],
        })
        cls.vet_user = cls.env['res.users'].create({
            'name': 'Vet Doctor User',
            'login': 'vet_doc_test',
            'email': 'vet_doc@example.com',
            'group_ids': [(6, 0, [cls.env.ref('pawcare_core.group_pawcare_vet').id])],
        })
        cls.cons = cls.env['pawcare.consultation'].with_user(cls.vet_user).create({
            'pet_id': cls.pet.id,
            'partner_id': cls.parent.id,
            'vet_id': cls.vet_staff.id,
            'symptoms': 'Mild fever',
            'state': 'in_progress',
        })

    def test_unauthorized_roles_blocked_from_medical_records(self):
        with self.assertRaises(AccessError):
            self.svc.with_user(self.portal_user).get_queue_data()
        with self.assertRaises(AccessError):
            self.svc.with_user(self.groomer_user).get_workspace_data(self.cons.id)
        with self.assertRaises(AccessError):
            self.svc.with_user(self.groomer_user).get_history_and_rx(self.pet.id)

    def test_pharmacist_sees_rx_not_consultation_diagnoses(self):
        data = self.svc.with_user(self.pharmacy_user).get_history_and_rx(self.pet.id)
        self.assertFalse(data['can_edit_clinical'])
        self.assertEqual(data['consultations'], [])

    def test_vitals_attachment_and_finalized_lock(self):
        with self.assertRaises(ValidationError):
            self.svc.with_user(self.vet_user).save_consultation(self.cons.id, {'symptoms': 'Fever', 'temperature': 60.0})
        bad_file = base64.b64encode(b'<html>bad</html>').decode('ascii')
        with self.assertRaises(ValidationError):
            self.svc.with_user(self.vet_user).upload_attachment(self.cons.id, 'evil.html', bad_file)

        self.svc.with_user(self.vet_user).save_consultation(
            self.cons.id,
            {'symptoms': 'Mild fever', 'temperature': 39.2, 'diagnosis': 'Viral pyrexia'},
            finalize=True,
        )
        self.assertEqual(self.cons.state, 'done')
        with self.assertRaises(UserError):
            self.cons.with_user(self.vet_user).write({'diagnosis': 'Silent overwrite'})

    def test_prescription_creation_and_dispensed_lock(self):
        rx_res = self.svc.with_user(self.vet_user).save_prescription(self.pet.id, {
            'consultation_id': self.cons.id,
            'lines': [{'product_id': self.med.id, 'dosage': '1 tab', 'frequency': 'BD', 'duration': '5 days', 'route': 'oral'}],
        })
        rx = self.env['pawcare.prescription'].browse(rx_res['rx_id'])
        rx.with_user(self.pharmacy_user).write({'state': 'dispensed'})
        with self.assertRaises(UserError):
            self.svc.with_user(self.vet_user).save_prescription(self.pet.id, {
                'lines': [{'product_id': self.med.id, 'dosage': '2 tab', 'frequency': 'BD', 'duration': '5 days'}],
            }, rx_id=rx.id)
