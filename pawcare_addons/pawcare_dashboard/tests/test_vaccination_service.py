# -*- coding: utf-8 -*-
from datetime import timedelta
from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestPawcareVaccinationService(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.svc = cls.env['pawcare.vaccination.service']
        cls.parent_a = cls.env['res.partner'].create({'name': 'Vac Parent A', 'is_pet_parent': True, 'phone': '9876543210'})
        cls.parent_b = cls.env['res.partner'].create({'name': 'Vac Parent B', 'is_pet_parent': True, 'phone': '9876543211'})
        cls.pet_a = cls.env['pawcare.pet'].create({'name': 'Vac Pup A', 'species': 'dog', 'partner_id': cls.parent_a.id})
        cls.pet_b = cls.env['pawcare.pet'].create({'name': 'Vac Cat B', 'species': 'cat', 'partner_id': cls.parent_b.id})
        cls.vet_staff = cls.env['pawcare.staff'].create({'name': 'Dr. Vac Vet', 'role': 'vet', 'is_available': True})
        cls.schedule = cls.env['pawcare.vaccine.schedule'].create({
            'name': 'Test Core Vaccine',
            'species': 'dog',
            'booster_interval_days': 180,
            'reminder_days_before': 5,
        })
        cls.product = cls.env['product.product'].create({
            'name': 'Test Vaccine Vial',
            'type': 'consu',
            'is_storable': True,
            'is_pharmacy_product': True,
            'tracking': 'lot',
            'use_expiration_date': True,
        })
        cls.valid_lot = cls.env['stock.lot'].create({
            'name': 'LOT-VALID-01',
            'product_id': cls.product.id,
            'company_id': cls.env.company.id,
            'expiration_date': fields.Datetime.now() + timedelta(days=90),
        })
        cls.expired_lot = cls.env['stock.lot'].create({
            'name': 'LOT-EXPIRED-01',
            'product_id': cls.product.id,
            'company_id': cls.env.company.id,
            'expiration_date': fields.Datetime.now() - timedelta(days=3),
        })
        cls.empty_lot = cls.env['stock.lot'].create({
            'name': 'LOT-EMPTY-01',
            'product_id': cls.product.id,
            'company_id': cls.env.company.id,
            'expiration_date': fields.Datetime.now() + timedelta(days=90),
        })
        internal_loc = cls.env.ref('stock.stock_location_stock')
        cls.env['stock.quant'].create({
            'product_id': cls.product.id,
            'lot_id': cls.empty_lot.id,
            'location_id': internal_loc.id,
            'quantity': 0.0,
        })
        cls.env['stock.quant'].create({
            'product_id': cls.product.id,
            'lot_id': cls.valid_lot.id,
            'location_id': internal_loc.id,
            'quantity': 5.0,
        })

        def _make_user(login, group_xmlids):
            return cls.env['res.users'].create({
                'name': login,
                'login': login,
                'email': f'{login}@example.com',
                'group_ids': [(6, 0, [cls.env.ref(x).id for x in group_xmlids])],
            })

        cls.admin_user = _make_user('vac_admin_t', ['pawcare_core.group_pawcare_admin'])
        cls.manager_user = _make_user('vac_mgr_t', ['pawcare_core.group_pawcare_manager'])
        cls.vet_user = _make_user('vac_vet_t', ['pawcare_core.group_pawcare_vet'])
        cls.fd_user = _make_user('vac_fd_t', ['pawcare_core.group_pawcare_front_desk'])
        cls.groomer_user = _make_user('vac_grm_t', ['pawcare_core.group_pawcare_groomer'])
        cls.caretaker_user = _make_user('vac_brk_t', ['pawcare_core.group_pawcare_caretaker'])
        cls.pharmacy_user = _make_user('vac_phr_t', ['pawcare_core.group_pawcare_pharmacy'])
        cls.portal_user = cls.env['res.users'].create({
            'name': 'Vac Portal User',
            'login': 'vac_portal_t',
            'email': 'vac_portal@example.com',
            'partner_id': cls.parent_a.id,
            'group_ids': [(6, 0, [cls.env.ref('base.group_portal').id, cls.env.ref('pawcare_core.group_pawcare_pet_parent').id])],
        })

    def test_rbac_blocks_unauthorized_roles(self):
        for user in (self.portal_user, self.groomer_user, self.caretaker_user, self.pharmacy_user):
            with self.assertRaises(AccessError):
                self.svc.with_user(user).get_schedule_data()
            with self.assertRaises(AccessError):
                self.svc.with_user(user).get_records_data()
            with self.assertRaises(AccessError):
                self.svc.with_user(user).save_vaccination({'pet_id': self.pet_a.id, 'vaccine_name': 'Blocked'})

    def test_front_desk_can_schedule_but_cannot_administer(self):
        res = self.svc.with_user(self.fd_user).save_vaccination({
            'pet_id': self.pet_a.id,
            'schedule_id': self.schedule.id,
            'vaccine_name': 'Test Core Vaccine',
            'dose_number': 'Dose 1',
            'is_completed': False,
        })
        self.assertTrue(res['ok'])
        rec_id = res['record']['id']
        with self.assertRaises(AccessError):
            self.svc.with_user(self.fd_user).save_vaccination({
                'pet_id': self.pet_a.id,
                'vaccine_name': 'Test Core Vaccine',
                'is_completed': True,
            }, rec_id=rec_id)
        with self.assertRaises(AccessError):
            self.env['pawcare.vaccination'].browse(rec_id).with_user(self.fd_user).action_mark_completed()

    def test_expired_and_empty_lot_blocked_and_expiry_bypass_prevented(self):
        today = str(self.svc._local_today())
        # Expired lot blocked even when expiry_date is omitted in payload
        with self.assertRaises(ValidationError):
            self.svc.with_user(self.vet_user).save_vaccination({
                'pet_id': self.pet_a.id,
                'vaccine_name': 'Test Core Vaccine',
                'lot_id': self.expired_lot.id,
                'date_administered': today,
                'is_completed': True,
            })
        # Zero-stock lot blocked
        with self.assertRaises(ValidationError):
            self.svc.with_user(self.vet_user).save_vaccination({
                'pet_id': self.pet_a.id,
                'vaccine_name': 'Test Core Vaccine',
                'lot_id': self.empty_lot.id,
                'date_administered': today,
                'is_completed': True,
            })

    def test_administer_duplicate_prevention_and_immutability(self):
        today = str(self.svc._local_today())
        res = self.svc.with_user(self.vet_user).save_vaccination({
            'pet_id': self.pet_a.id,
            'schedule_id': self.schedule.id,
            'lot_id': self.valid_lot.id,
            'vet_id': self.vet_staff.id,
            'dose_number': 'Dose 1',
            'date_administered': today,
            'is_completed': True,
        })
        rec = self.env['pawcare.vaccination'].browse(res['record']['id'])
        self.assertEqual(rec.administered_by_user_id, self.vet_user)
        # Duplicate dose same pet/vaccine/dose/date blocked
        with self.assertRaises(ValidationError):
            self.svc.with_user(self.vet_user).save_vaccination({
                'pet_id': self.pet_a.id,
                'vaccine_name': 'Test Core Vaccine',
                'dose_number': 'Dose 1',
                'date_administered': today,
                'is_completed': True,
            })
        # Historical clinical overwrite blocked
        with self.assertRaises(UserError):
            rec.with_user(self.vet_user).write({'vaccine_name': 'Tampered Vaccine'})
        with self.assertRaises(UserError):
            self.svc.with_user(self.vet_user).save_vaccination({
                'pet_id': self.pet_a.id,
                'vaccine_name': 'Tampered',
                'is_completed': True,
            }, rec_id=rec.id)
        # Administered dose cannot be cancelled
        with self.assertRaises(UserError):
            self.svc.with_user(self.manager_user).cancel_vaccination(rec.id, 'Mistake')

    def test_reminder_lifecycle_cancel_and_reschedule(self):
        today_dt = self.svc._local_today()
        soon_dt = str(today_dt + timedelta(days=3))
        later_dt = str(today_dt + timedelta(days=15))

        vac_due = self.svc.with_user(self.fd_user).save_vaccination({
            'pet_id': self.pet_a.id,
            'schedule_id': self.schedule.id,
            'next_due_date': soon_dt,
            'is_completed': False,
        })['record']
        vac_cancel = self.svc.with_user(self.fd_user).save_vaccination({
            'pet_id': self.pet_b.id,
            'schedule_id': self.schedule.id,
            'next_due_date': soon_dt,
            'is_completed': False,
        })['record']

        self.svc.with_user(self.fd_user).cancel_vaccination(vac_cancel['id'], 'Parent moved')
        self.assertTrue(self.env['pawcare.vaccination'].browse(vac_cancel['id']).is_cancelled)

        # Reminder blocked on cancelled record
        c_res = self.svc.with_user(self.fd_user).send_reminder(vac_cancel['id'])
        self.assertFalse(c_res['ok'])

        # Cron notifies due record once and skips cancelled
        self.env['pawcare.vaccination']._cron_process_vaccination_reminders()
        r_due = self.env['pawcare.vaccination'].browse(vac_due['id'])
        r_cancel = self.env['pawcare.vaccination'].browse(vac_cancel['id'])
        self.assertTrue(r_due.reminder_sent)
        self.assertEqual(r_due.reminder_sent_date, today_dt)
        self.assertFalse(r_cancel.reminder_sent)

        # Manual duplicate reminder blocked
        dup_res = self.svc.with_user(self.fd_user).send_reminder(vac_due['id'])
        self.assertFalse(dup_res['ok'])

        # Rescheduling resets reminder_sent
        self.svc.with_user(self.fd_user).reschedule_due_date(vac_due['id'], later_dt)
        self.assertFalse(r_due.reminder_sent)
        self.assertFalse(r_due.reminder_sent_date)

    def test_invalid_inputs_raise_validation_error_and_portal_isolation(self):
        with self.assertRaises(ValidationError):
            self.svc.with_user(self.vet_user).get_schedule_data(vet_id='not-an-int')
        with self.assertRaises(ValidationError):
            self.svc.with_user(self.vet_user).get_records_data(date_from='bad-date')
        with self.assertRaises(ValidationError):
            self.svc.with_user(self.vet_user).save_vaccination({
                'pet_id': self.pet_a.id,
                'vaccine_name': 'Future Dose',
                'date_administered': str(self.svc._local_today() + timedelta(days=5)),
                'is_completed': True,
            })

        # Portal record rule scopes strictly to own parent
        self.env['pawcare.vaccination'].sudo().create({
            'pet_id': self.pet_a.id,
            'partner_id': self.parent_a.id,
            'vaccine_name': 'Parent A Vaccine',
        })
        self.env['pawcare.vaccination'].sudo().create({
            'pet_id': self.pet_b.id,
            'partner_id': self.parent_b.id,
            'vaccine_name': 'Parent B Vaccine',
        })
        visible = self.env['pawcare.vaccination'].with_user(self.portal_user).search([])
        self.assertTrue(all(v.partner_id == self.parent_a for v in visible))
        self.assertFalse(any(v.partner_id == self.parent_b for v in visible))
