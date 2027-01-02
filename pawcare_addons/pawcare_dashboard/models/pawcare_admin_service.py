# -*- coding: utf-8 -*-
from datetime import datetime
import pytz
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError

_ALLOWED_ROLES = ('vet', 'groomer', 'caretaker', 'front_desk', 'pharmacy', 'manager')


class PawcareAdminService(models.AbstractModel):
    _name = 'pawcare.admin.service'
    _description = 'PawCare Staff Management & Settings ORM Service'

    def _is_manager(self):
        u = self.env.user
        return (
            self.env.su
            or u.has_group('pawcare_core.group_pawcare_admin')
            or u.has_group('pawcare_core.group_pawcare_manager')
        )

    def _check_internal(self):
        u = self.env.user
        if u._is_public() or (u.has_group('base.group_portal') and not u.has_group('base.group_user')):
            raise AccessError(_('Portal or public users cannot access PawCare Staff Management or Settings.'))
        if not u.has_group('base.group_user') and not self.env.su:
            raise AccessError(_('Authorized internal PawCare staff access required.'))

    def _check_manager(self):
        self._check_internal()
        if not self._is_manager():
            raise AccessError(_('Only Clinic Managers or Administrators can modify staff or clinic settings.'))

    def _get_role_label(self, user):
        if user.has_group('pawcare_core.group_pawcare_admin'):
            return 'System Administrator'
        if user.has_group('pawcare_core.group_pawcare_manager'):
            return 'Clinic Manager'
        if user.has_group('pawcare_core.group_pawcare_vet'):
            return 'Veterinarian'
        if user.has_group('pawcare_core.group_pawcare_groomer'):
            return 'Groomer'
        if user.has_group('pawcare_core.group_pawcare_caretaker'):
            return 'Boarding Caretaker'
        if user.has_group('pawcare_core.group_pawcare_pharmacy'):
            return 'Pharmacy Staff'
        return 'Front Desk Staff'

    def _topbar_meta(self):
        u = self.env.user
        tz = pytz.timezone(u.tz or 'Asia/Kolkata')
        today = datetime.now(tz).date()
        can_vac = (
            u.has_group('pawcare_core.group_pawcare_admin')
            or u.has_group('pawcare_core.group_pawcare_manager')
            or u.has_group('pawcare_core.group_pawcare_front_desk')
            or u.has_group('pawcare_core.group_pawcare_vet')
        )
        alerts = self.env['pawcare.vaccination'].sudo().search_count([('state', 'in', ('overdue', 'due_today'))]) if can_vac else 0
        return {
            'today_label': today.strftime('%a, %b %d, %Y'),
            'unread_alerts': alerts,
            'user': {
                'id': u.id,
                'full_name': u.name or 'User',
                'role_label': self._get_role_label(u),
            },
        }

    # ==================== STAFF MANAGEMENT ====================
    def _serialize_staff(self, s):
        role_map = dict(s._fields['role'].selection)
        return {
            'id': s.id,
            'name': s.name or '',
            'role': s.role or 'vet',
            'role_label': role_map.get(s.role, s.role or ''),
            'is_senior': bool(s.is_senior),
            'specialization': s.specialization or '',
            'phone': s.phone or '',
            'email': s.email or '',
            'work_start_hour': s.work_start_hour if s.work_start_hour is not None else 9.0,
            'work_end_hour': s.work_end_hour if s.work_end_hour is not None else 20.0,
            'is_available': bool(s.is_available),
            'active': bool(s.active),
            'user_id': s.user_id.id or False,
            'user_login': s.user_id.login or '',
        }

    @api.model
    def get_staff_list(self, search='', role_filter='all', status_filter='active'):
        self._check_internal()
        Staff = self.env['pawcare.staff'].sudo().with_context(active_test=False)
        all_staff = Staff.search([])
        active_staff = all_staff.filtered(lambda s: s.active)

        kpis = {
            'total_staff': len(active_staff),
            'vets': len(active_staff.filtered(lambda s: s.role == 'vet')),
            'groomers': len(active_staff.filtered(lambda s: s.role == 'groomer')),
            'available_now': len(active_staff.filtered(lambda s: s.is_available)),
        }

        domain = []
        if status_filter == 'active':
            domain.append(('active', '=', True))
        elif status_filter == 'archived':
            domain.append(('active', '=', False))
        elif status_filter == 'available':
            domain += [('active', '=', True), ('is_available', '=', True)]
        if role_filter and role_filter != 'all':
            domain.append(('role', '=', role_filter))

        recs = Staff.search(domain, order='role, name')
        q = (search or '').strip().lower()
        if q:
            recs = recs.filtered(lambda s: (
                q in (s.name or '').lower()
                or q in (s.email or '').lower()
                or q in (s.phone or '').lower()
                or q in (s.specialization or '').lower()
            ))

        internal_users = []
        if self._is_manager():
            for u in self.env['res.users'].sudo().search([('share', '=', False), ('active', '=', True)], order='name'):
                internal_users.append({'id': u.id, 'name': f'{u.name} ({u.login})'})

        res = {
            'can_manage': self._is_manager(),
            'kpis': kpis,
            'rows': [self._serialize_staff(s) for s in recs],
            'users': internal_users,
        }
        res.update(self._topbar_meta())
        return res

    @api.model
    def save_staff(self, vals, staff_id=False):
        self._check_manager()
        name = (vals.get('name') or '').strip()
        role = (vals.get('role') or '').strip()
        if not name:
            raise ValidationError(_('Staff name is required.'))
        if role not in _ALLOWED_ROLES:
            raise ValidationError(_('Please select a valid clinic role.'))
        sh = float(vals.get('work_start_hour') if vals.get('work_start_hour') not in (None, '') else 9.0)
        eh = float(vals.get('work_end_hour') if vals.get('work_end_hour') not in (None, '') else 20.0)
        if not (0.0 <= sh < eh <= 24.0):
            raise ValidationError(_('Shift end hour must be after start hour (0–24).'))

        clean = {
            'name': name,
            'role': role,
            'is_senior': bool(vals.get('is_senior')),
            'specialization': (vals.get('specialization') or '').strip() or False,
            'phone': (vals.get('phone') or '').strip() or False,
            'email': (vals.get('email') or '').strip() or False,
            'work_start_hour': sh,
            'work_end_hour': eh,
            'is_available': bool(vals.get('is_available', True)),
            'user_id': int(vals['user_id']) if vals.get('user_id') else False,
        }
        Staff = self.env['pawcare.staff'].sudo().with_context(active_test=False)
        if staff_id:
            rec = Staff.browse(int(staff_id)).exists()
            if not rec:
                raise UserError(_('Staff record not found.'))
            rec.write(clean)
        else:
            rec = Staff.create(clean)
        return {'ok': True, 'staff': self._serialize_staff(rec)}

    @api.model
    def toggle_staff_available(self, staff_id):
        self._check_manager()
        rec = self.env['pawcare.staff'].sudo().with_context(active_test=False).browse(int(staff_id)).exists()
        if not rec:
            raise UserError(_('Staff record not found.'))
        rec.write({'is_available': not rec.is_available})
        return {'ok': True, 'is_available': rec.is_available}

    @api.model
    def archive_or_restore_staff(self, staff_id):
        self._check_manager()
        rec = self.env['pawcare.staff'].sudo().with_context(active_test=False).browse(int(staff_id)).exists()
        if not rec:
            raise UserError(_('Staff record not found.'))
        rec.write({'active': not rec.active})
        return {'ok': True, 'active': rec.active}

    # ==================== CLINIC SETTINGS ====================
    @api.model
    def get_settings(self):
        self._check_internal()
        ICP = self.env['ir.config_parameter'].sudo()
        company = self.env.company.sudo()
        res = {
            'can_manage': self._is_manager(),
            'is_admin': self.env.user.has_group('pawcare_core.group_pawcare_admin') or self.env.su,
            'clinic': {
                'name': company.name or 'PashuMitra Pet Care',
                'phone': company.phone or '',
                'email': company.email or '',
                'street': company.street or '',
                'city': company.city or '',
                'zip': company.zip or '',
            },
            'params': {
                'open_hour': float(ICP.get_param('pawcare.open_hour', 9.0)),
                'close_hour': float(ICP.get_param('pawcare.close_hour', 20.0)),
                'consultation_duration': int(ICP.get_param('pawcare.consultation_duration', 20)),
                'grooming_duration': int(ICP.get_param('pawcare.grooming_duration', 60)),
                'boarding_nightly_rate': float(ICP.get_param('pawcare.boarding_nightly_rate', 900.0)),
                'boarding_advance_pct': float(ICP.get_param('pawcare.boarding_advance_pct', 50.0)),
                'expiry_alert_days': int(ICP.get_param('pawcare.expiry_alert_days', 30)),
                'portal_cancel_cutoff_hours': int(ICP.get_param('pawcare.portal_cancel_cutoff_hours', 2)),
                'clinic_working_hours': ICP.get_param(
                    'pawcare.clinic_working_hours',
                    'Mon – Sat: 9:00 AM – 8:00 PM · Sun: 10:00 AM – 2:00 PM',
                ),
            },
            'summary': {
                'rooms': self.env['pawcare.room'].sudo().search_count([('active', '=', True)]),
                'kennels': self.env['pawcare.kennel'].sudo().search_count([('active', '=', True)]),
                'staff': self.env['pawcare.staff'].sudo().search_count([('active', '=', True)]),
                'users': self.env['res.users'].sudo().search_count([('share', '=', False), ('active', '=', True)]),
            },
        }
        res.update(self._topbar_meta())
        return res

    @api.model
    def save_settings(self, clinic_vals, param_vals):
        self._check_manager()
        clinic_vals = clinic_vals or {}
        param_vals = param_vals or {}

        open_hr = float(param_vals.get('open_hour') if param_vals.get('open_hour') not in (None, '') else 9.0)
        close_hr = float(param_vals.get('close_hour') if param_vals.get('close_hour') not in (None, '') else 20.0)
        if not (0.0 <= open_hr < close_hr <= 24.0):
            raise ValidationError(_('Clinic closing hour must be after opening hour (0–24).'))
        consult_dur = int(float(param_vals.get('consultation_duration') if param_vals.get('consultation_duration') not in (None, '') else 20))
        groom_dur = int(float(param_vals.get('grooming_duration') if param_vals.get('grooming_duration') not in (None, '') else 60))
        if consult_dur < 5 or groom_dur < 10:
            raise ValidationError(_('Slot durations must be at least 5 min (consult) and 10 min (grooming).'))
        rate = float(param_vals.get('boarding_nightly_rate') if param_vals.get('boarding_nightly_rate') not in (None, '') else 0.0)
        adv = float(param_vals.get('boarding_advance_pct') if param_vals.get('boarding_advance_pct') not in (None, '') else 0.0)
        if rate < 0 or not (0 <= adv <= 100):
            raise ValidationError(_('Boarding rate must be positive and advance percentage between 0 and 100.'))
        exp_days = max(int(float(param_vals.get('expiry_alert_days') if param_vals.get('expiry_alert_days') not in (None, '') else 30)), 1)
        cutoff = max(int(float(param_vals.get('portal_cancel_cutoff_hours') if param_vals.get('portal_cancel_cutoff_hours') not in (None, '') else 2)), 0)

        company = self.env.company.sudo()
        cname = (clinic_vals.get('name') or '').strip()
        if not cname:
            raise ValidationError(_('Clinic name is required.'))
        company.write({
            'name': cname,
            'phone': (clinic_vals.get('phone') or '').strip() or False,
            'email': (clinic_vals.get('email') or '').strip() or False,
            'street': (clinic_vals.get('street') or '').strip() or False,
            'city': (clinic_vals.get('city') or '').strip() or False,
            'zip': (clinic_vals.get('zip') or '').strip() or False,
        })

        ICP = self.env['ir.config_parameter'].sudo()
        ICP.set_param('pawcare.open_hour', str(open_hr))
        ICP.set_param('pawcare.close_hour', str(close_hr))
        ICP.set_param('pawcare.consultation_duration', str(consult_dur))
        ICP.set_param('pawcare.grooming_duration', str(groom_dur))
        ICP.set_param('pawcare.boarding_nightly_rate', str(rate))
        ICP.set_param('pawcare.boarding_advance_pct', str(adv))
        ICP.set_param('pawcare.expiry_alert_days', str(exp_days))
        ICP.set_param('pawcare.portal_cancel_cutoff_hours', str(cutoff))
        ICP.set_param('pawcare.clinic_working_hours', (param_vals.get('clinic_working_hours') or '').strip())
        return {'ok': True}
