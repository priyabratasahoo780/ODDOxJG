# -*- coding: utf-8 -*-
from odoo.tests.common import TransactionCase, tagged
from odoo.exceptions import AccessError, UserError


@tagged('post_install', '-at_install', 'pawcare_rbac')
class TestPawcareRbacAllRoles(TransactionCase):
    """Comprehensive backend RBAC test matrix for all 7 PawCare roles."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Users = cls.env['res.users'].with_context(no_reset_password=True)

        def _mk(login, name, group_xmlid, is_portal=False):
            return Users.create({
                'name': name,
                'login': login,
                'email': login,
                'group_ids': [(6, 0, [cls.env.ref(group_xmlid).id])],
            })

        cls.u_admin = _mk('rbac_admin@test.local', 'RBAC Admin', 'pawcare_core.group_pawcare_admin')
        cls.u_mgr = _mk('rbac_mgr@test.local', 'RBAC Manager', 'pawcare_core.group_pawcare_manager')
        cls.u_fd = _mk('rbac_fd@test.local', 'RBAC FrontDesk', 'pawcare_core.group_pawcare_front_desk')
        cls.u_vet = _mk('rbac_vet@test.local', 'RBAC Vet', 'pawcare_core.group_pawcare_vet')
        cls.u_groom = _mk('rbac_groom@test.local', 'RBAC Groomer', 'pawcare_core.group_pawcare_groomer')
        cls.u_care = _mk('rbac_care@test.local', 'RBAC Caretaker', 'pawcare_core.group_pawcare_caretaker')
        cls.u_pharm = _mk('rbac_pharm@test.local', 'RBAC Pharmacist', 'pawcare_core.group_pawcare_pharmacy')
        cls.u_parent_a = _mk('rbac_pa@test.local', 'Parent A', 'pawcare_core.group_pawcare_pet_parent', True)
        cls.u_parent_b = _mk('rbac_pb@test.local', 'Parent B', 'pawcare_core.group_pawcare_pet_parent', True)

        cls.u_parent_a.partner_id.write({'is_pet_parent': True})
        cls.u_parent_b.partner_id.write({'is_pet_parent': True})

        cls.pet_a = cls.env['pawcare.pet'].create({
            'name': 'PetA', 'species': 'dog', 'partner_id': cls.u_parent_a.partner_id.id,
        })
        cls.pet_b = cls.env['pawcare.pet'].create({
            'name': 'PetB', 'species': 'cat', 'partner_id': cls.u_parent_b.partner_id.id,
        })

        cls.staff_vet = cls.env['pawcare.staff'].create({
            'name': 'Dr. RBAC', 'role': 'vet', 'user_id': cls.u_vet.id,
        })
        cls.room = cls.env['pawcare.room'].create({
            'name': 'RBAC Consult Room', 'code': 'R-RBAC-1', 'room_type': 'consultation',
        })
        cls.med = cls.env['product.product'].create({
            'name': 'RBAC Amox', 'type': 'consu', 'is_pharmacy_product': True,
        })

        cls.cons_draft = cls.env['pawcare.consultation'].create({
            'pet_id': cls.pet_a.id, 'partner_id': cls.u_parent_a.partner_id.id,
            'vet_id': cls.staff_vet.id, 'symptoms': 'Draft check', 'state': 'draft',
        })
        cls.cons_done = cls.env['pawcare.consultation'].create({
            'pet_id': cls.pet_a.id, 'partner_id': cls.u_parent_a.partner_id.id,
            'vet_id': cls.staff_vet.id, 'symptoms': 'Done check',
            'diagnosis': 'Healthy', 'state': 'done',
        })
        cls.obs_draft = cls.env['pawcare.medical.observation'].create({
            'consultation_id': cls.cons_draft.id, 'category': 'general', 'finding': 'Internal draft obs',
        })
        cls.obs_done = cls.env['pawcare.medical.observation'].create({
            'consultation_id': cls.cons_done.id, 'category': 'general', 'finding': 'Finalized obs',
        })
        cls.rx_draft = cls.env['pawcare.prescription'].create({
            'consultation_id': cls.cons_draft.id, 'pet_id': cls.pet_a.id,
            'partner_id': cls.u_parent_a.partner_id.id, 'vet_id': cls.staff_vet.id, 'state': 'draft',
        })
        cls.rx_active = cls.env['pawcare.prescription'].create({
            'consultation_id': cls.cons_done.id, 'pet_id': cls.pet_a.id,
            'partner_id': cls.u_parent_a.partner_id.id, 'vet_id': cls.staff_vet.id, 'state': 'active',
        })
        cls.rxl_draft = cls.env['pawcare.prescription.line'].create({
            'prescription_id': cls.rx_draft.id, 'product_id': cls.med.id,
            'dosage': '1 tab', 'frequency': 'OD', 'duration': '5d',
        })
        cls.rxl_active = cls.env['pawcare.prescription.line'].create({
            'prescription_id': cls.rx_active.id, 'product_id': cls.med.id,
            'dosage': '1 tab', 'frequency': 'BD', 'duration': '7d',
        })

    def test_01_admin_manager_staff_and_settings(self):
        # Manager/Admin allowed
        self.assertTrue(self.env['pawcare.admin.service'].with_user(self.u_mgr).get_staff_list()['can_manage'])
        self.assertTrue(self.env['pawcare.admin.service'].with_user(self.u_admin).get_settings()['is_admin'])
        # All other 5 internal roles + portal DENIED
        for u in (self.u_fd, self.u_vet, self.u_groom, self.u_care, self.u_pharm, self.u_parent_a):
            with self.assertRaises(AccessError):
                self.env['pawcare.admin.service'].with_user(u).get_staff_list()
            with self.assertRaises(AccessError):
                self.env['pawcare.admin.service'].with_user(u).get_settings()

    def test_02_privilege_escalation_and_session_rotation(self):
        # Vet cannot assign self Admin
        with self.assertRaises(AccessError):
            self.env['pawcare.admin.service'].with_user(self.u_vet).update_user_role(self.u_vet.id, 'admin')
        # Manager cannot promote anyone to Admin or modify Admin
        with self.assertRaises(AccessError):
            self.env['pawcare.admin.service'].with_user(self.u_mgr).update_user_role(self.u_fd.id, 'admin')
        with self.assertRaises(AccessError):
            self.env['pawcare.admin.service'].with_user(self.u_mgr).update_user_role(self.u_admin.id, 'vet')
        # Manager cannot change own role
        with self.assertRaises(AccessError):
            self.env['pawcare.admin.service'].with_user(self.u_mgr).update_user_role(self.u_mgr.id, 'admin')

        # Valid role change by Manager rotates session token version & logs audit event
        old_ver = self.u_fd.pawcare_session_version
        self.env['pawcare.admin.service'].with_user(self.u_mgr).update_user_role(self.u_fd.id, 'groomer', 'Cross-training')
        self.assertGreater(self.u_fd.pawcare_session_version, old_ver)
        self.assertTrue(self.u_fd.has_group('pawcare_core.group_pawcare_groomer'))
        log = self.env['pawcare.audit.log'].sudo().search([('event_type', '=', 'role_changed'), ('target_res_id', '=', self.u_fd.id)], limit=1)
        self.assertTrue(log)

    def test_03_audit_log_immutability(self):
        log = self.env['pawcare.audit.log'].log_event('settings_updated', summary='Test immutable log')
        with self.assertRaises(AccessError):
            log.with_user(self.u_admin).write({'summary': 'Tampered'})
        with self.assertRaises(AccessError):
            log.with_user(self.u_admin).unlink()
        with self.assertRaises(AccessError):
            self.env['pawcare.audit.log'].with_user(self.u_vet).search([])

    def test_04_clinical_and_prescription_restrictions(self):
        # Front Desk cannot read diagnosis lines or open workspace or start consultation
        with self.assertRaises(AccessError):
            self.env['pawcare.diagnosis.line'].with_user(self.u_fd).search([])
        with self.assertRaises(AccessError):
            self.env['pawcare.vet.service'].with_user(self.u_fd).get_workspace_data(self.cons_draft.id)
        # Groomer cannot open prescriptions or consultations
        with self.assertRaises(AccessError):
            self.env['pawcare.prescription'].with_user(self.u_groom).search([])
        with self.assertRaises(UserError):
            self.rx_active.with_user(self.u_vet).unlink()
        # Pharmacist sees ONLY finalized prescriptions/lines, cannot dispense drafts, cannot edit clinical fields
        pharm_rxs = self.env['pawcare.prescription'].with_user(self.u_pharm).search([])
        self.assertIn(self.rx_active, pharm_rxs)
        self.assertNotIn(self.rx_draft, pharm_rxs)
        with self.assertRaises(AccessError):
            self.rx_draft.with_user(self.u_pharm).write({'state': 'dispensed'})
        with self.assertRaises(UserError):
            self.rx_active.with_user(self.u_pharm).write({'notes': 'Tampered'})

    def test_05_portal_idor_and_draft_isolation(self):
        # Parent A sees ONLY own pet, NOT Parent B's pet
        pa_pets = self.env['pawcare.pet'].with_user(self.u_parent_a).search([])
        self.assertIn(self.pet_a, pa_pets)
        self.assertNotIn(self.pet_b, pa_pets)
        # Parent A sees ONLY completed consultation & finalized prescription/lines/observations
        pa_cons = self.env['pawcare.consultation'].with_user(self.u_parent_a).search([])
        self.assertIn(self.cons_done, pa_cons)
        self.assertNotIn(self.cons_draft, pa_cons)
        pa_obs = self.env['pawcare.medical.observation'].with_user(self.u_parent_a).search([])
        self.assertIn(self.obs_done, pa_obs)
        self.assertNotIn(self.obs_draft, pa_obs)
        pa_rx = self.env['pawcare.prescription'].with_user(self.u_parent_a).search([])
        self.assertIn(self.rx_active, pa_rx)
        self.assertNotIn(self.rx_draft, pa_rx)
        pa_rxl = self.env['pawcare.prescription.line'].with_user(self.u_parent_a).search([])
        self.assertIn(self.rxl_active, pa_rxl)
        self.assertNotIn(self.rxl_draft, pa_rxl)
        # Parent B sees ZERO of Parent A's records
        self.assertFalse(self.env['pawcare.medical.observation'].with_user(self.u_parent_b).search([]))
        self.assertFalse(self.env['pawcare.prescription.line'].with_user(self.u_parent_b).search([]))
        # Portal cannot write/create appointments directly via RPC
        with self.assertRaises(AccessError):
            self.env['pawcare.appointment'].with_user(self.u_parent_a).create({
                'pet_id': self.pet_a.id, 'partner_id': self.u_parent_a.partner_id.id,
                'staff_id': self.staff_vet.id, 'room_id': self.room.id,
                'service_type': 'consultation', 'start_datetime': '2027-02-01 05:00:00',
            })

    def test_06_module_boundaries_and_dashboard_kpis(self):
        # Pharmacist blocked from appointments
        with self.assertRaises(AccessError):
            self.env['pawcare.appointments.service'].with_user(self.u_pharm).get_resources()
        # Groomer blocked from pharmacy stock & billing
        with self.assertRaises(AccessError):
            self.env['pawcare.pharmacy.service.api'].with_user(self.u_groom).get_dashboard_data()
        with self.assertRaises(AccessError):
            self.env['pawcare.billing.service.api'].with_user(self.u_groom).get_dashboard_data()
        # Non-managers blocked from archiving parents/pets
        with self.assertRaises(AccessError):
            self.env['pawcare.parents.service'].with_user(self.u_fd).delete_parent(self.u_parent_a.partner_id.id)
        with self.assertRaises(AccessError):
            self.env['pawcare.pets.service'].with_user(self.u_fd).toggle_archive_pet(self.pet_a.id)
        # Dashboard role-specific KPI masking & nav permissions
        groom_dash = self.env['pawcare.dashboard.service'].with_user(self.u_groom).get_dashboard_data()
        self.assertFalse(groom_dash['can_view_financial'])
        self.assertEqual(groom_dash['kpis']['todays_revenue'], 0)
        self.assertEqual(groom_dash['kpis']['new_enquiries'], 0)
        self.assertNotIn('staff', groom_dash['allowed_nav'])
        self.assertNotIn('settings', groom_dash['allowed_nav'])
        self.assertNotIn('pharmacy', groom_dash['allowed_nav'])
        self.assertIn('grooming', groom_dash['allowed_nav'])

    def test_07_strict_role_sidebars_dashboards_and_search(self):
        expected_nav = {
            'admin': {'dashboard', 'parents', 'pets', 'appointments', 'consultations', 'vaccinations', 'grooming', 'boarding', 'pharmacy', 'memberships', 'billing', 'enquiries', 'reports', 'staff', 'settings', 'docs'},
            'manager': {'dashboard', 'parents', 'pets', 'appointments', 'consultations', 'vaccinations', 'grooming', 'boarding', 'pharmacy', 'memberships', 'billing', 'enquiries', 'reports', 'staff', 'settings', 'docs'},
            'front_desk': {'dashboard', 'parents', 'pets', 'appointments', 'consultations', 'enquiries', 'vaccinations', 'grooming', 'boarding', 'memberships', 'billing'},
            'vet': {'dashboard', 'pets', 'parents', 'appointments', 'consultations', 'vaccinations', 'boarding'},
            'groomer': {'dashboard', 'pets', 'appointments', 'grooming'},
            'caretaker': {'dashboard', 'pets', 'boarding'},
            'pharmacy': {'dashboard', 'pharmacy', 'reports'},
        }
        user_map = {
            'admin': self.u_admin, 'manager': self.u_mgr, 'front_desk': self.u_fd,
            'vet': self.u_vet, 'groomer': self.u_groom, 'caretaker': self.u_care, 'pharmacy': self.u_pharm,
        }
        for rk, u in user_map.items():
            d = self.env['pawcare.dashboard.service'].with_user(u).get_dashboard_data()
            self.assertEqual(d['role_key'], rk)
            self.assertEqual(set(d['allowed_nav']), expected_nav[rk], f'Nav mismatch for {rk}')
            if rk not in ('admin', 'manager'):
                self.assertTrue(len(d['role_dashboard']['kpis']) == 6, f'Missing 6 role KPIs for {rk}')
                self.assertEqual(d['kpis']['todays_revenue'], 0)
            # Global search isolation
            hits_med = self.env['pawcare.dashboard.service'].with_user(u).global_search('Amox')
            if rk in ('groomer', 'caretaker', 'front_desk', 'vet'):
                self.assertFalse(any(h['type'] == 'Pharmacy' for h in hits_med), f'{rk} leaked Pharmacy search hit')
            hits_par = self.env['pawcare.dashboard.service'].with_user(u).global_search('Parent A')
            if rk in ('groomer', 'caretaker', 'pharmacy'):
                self.assertFalse(any(h['type'] == 'Parent' for h in hits_par), f'{rk} leaked Parent search hit')
