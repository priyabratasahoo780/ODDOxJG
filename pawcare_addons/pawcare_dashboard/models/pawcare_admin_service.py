# -*- coding: utf-8 -*-
from datetime import datetime
import pytz
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError

_ALLOWED_ROLES = ('vet', 'groomer', 'caretaker', 'front_desk', 'pharmacy', 'manager')

_USER_ROLE_GROUPS = {
    'admin': 'pawcare_core.group_pawcare_admin',
    'manager': 'pawcare_core.group_pawcare_manager',
    'front_desk': 'pawcare_core.group_pawcare_front_desk',
    'vet': 'pawcare_core.group_pawcare_vet',
    'groomer': 'pawcare_core.group_pawcare_groomer',
    'caretaker': 'pawcare_core.group_pawcare_caretaker',
    'pharmacy': 'pawcare_core.group_pawcare_pharmacy',
}

_ROLE_LABELS = {
    'admin': 'System Administrator',
    'manager': 'Clinic Manager',
    'front_desk': 'Front Desk Staff',
    'vet': 'Veterinarian',
    'groomer': 'Groomer',
    'caretaker': 'Boarding Caretaker',
    'pharmacy': 'Pharmacy Staff',
}


class PawcareAdminService(models.AbstractModel):
    _name = 'pawcare.admin.service'
    _description = 'PawCare Staff Management, RBAC & Clinic Settings ORM Service'

    def _is_admin(self):
        return self.env.su or self.env.user.has_group('pawcare_core.group_pawcare_admin')

    def _is_manager(self):
        u = self.env.user
        return (
            self.env.su
            or u.has_group('pawcare_core.group_pawcare_admin')
            or u.has_group('pawcare_core.group_pawcare_manager')
        )

    def _check_manager(self):
        u = self.env.user
        if u._is_public() or (u.has_group('base.group_portal') and not u.has_group('base.group_user')):
            raise AccessError(_('Portal or public users cannot access PawCare Staff Management or Settings.'))
        if not self._is_manager():
            raise AccessError(_('Access denied. Only Administrators or Clinic Managers can access Staff Management or Settings.'))

    def _detect_role_key(self, user):
        for key in ('admin', 'manager', 'vet', 'groomer', 'caretaker', 'pharmacy', 'front_desk'):
            if user.has_group(_USER_ROLE_GROUPS[key]):
                return key
        return 'front_desk'

    def _get_role_label(self, user):
        return _ROLE_LABELS.get(self._detect_role_key(user), 'Front Desk Staff')

    def _audit(self, event_type, summary, target_model='', target_res_id=0, target_name='', old_value='', new_value='', reason=''):
        if 'pawcare.audit.log' in self.env:
            self.env['pawcare.audit.log'].log_event(
                event_type,
                summary=summary,
                target_model=target_model,
                target_res_id=target_res_id,
                target_name=target_name,
                old_value=old_value,
                new_value=new_value,
                reason=reason,
            )

    def _topbar_meta(self):
        u = self.env.user
        tz = pytz.timezone(u.tz or 'Asia/Kolkata')
        today = datetime.now(tz).date()
        alerts = self.env['pawcare.vaccination'].sudo().search_count([('state', 'in', ('overdue', 'due_today'))])
        return {
            'today_label': today.strftime('%a, %b %d, %Y'),
            'unread_alerts': alerts,
            'user': {
                'id': u.id,
                'full_name': u.name or 'User',
                'role_label': self._get_role_label(u),
            },
        }

    # ==================== STAFF MANAGEMENT (ADMIN / MANAGER ONLY) ====================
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
        self._check_manager()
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
        for u in self.env['res.users'].sudo().with_context(active_test=False).search([('share', '=', False)], order='name'):
            rk = self._detect_role_key(u)
            internal_users.append({
                'id': u.id,
                'name': f'{u.name} ({u.login})',
                'full_name': u.name,
                'login': u.login,
                'role_key': rk,
                'role_label': _ROLE_LABELS.get(rk, rk),
                'active': bool(u.active),
                'is_self': u.id == self.env.user.id,
            })

        res = {
            'can_manage': True,
            'is_admin': self._is_admin(),
            'kpis': kpis,
            'rows': [self._serialize_staff(s) for s in recs],
            'users': internal_users,
            'role_options': [
                {'key': k, 'label': _ROLE_LABELS[k]}
                for k in ('front_desk', 'vet', 'groomer', 'caretaker', 'pharmacy', 'manager', 'admin')
                if k != 'admin' or self._is_admin()
            ],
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
            old_role = rec.role
            rec.write(clean)
            self._audit(
                'staff_updated',
                summary=f'Updated staff profile {rec.name}',
                target_model='pawcare.staff',
                target_res_id=rec.id,
                target_name=rec.name,
                old_value=old_role or '',
                new_value=role,
            )
        else:
            rec = Staff.create(clean)
            self._audit(
                'staff_created',
                summary=f'Created staff profile {rec.name} ({role})',
                target_model='pawcare.staff',
                target_res_id=rec.id,
                target_name=rec.name,
                new_value=role,
            )
        return {'ok': True, 'staff': self._serialize_staff(rec)}

    @api.model
    def toggle_staff_available(self, staff_id):
        self._check_manager()
        rec = self.env['pawcare.staff'].sudo().with_context(active_test=False).browse(int(staff_id)).exists()
        if not rec:
            raise UserError(_('Staff record not found.'))
        old_val = str(rec.is_available)
        rec.write({'is_available': not rec.is_available})
        self._audit(
            'staff_updated',
            summary=f'Toggled availability for {rec.name}',
            target_model='pawcare.staff',
            target_res_id=rec.id,
            target_name=rec.name,
            old_value=old_val,
            new_value=str(rec.is_available),
        )
        return {'ok': True, 'is_available': rec.is_available}

    @api.model
    def archive_or_restore_staff(self, staff_id):
        self._check_manager()
        rec = self.env['pawcare.staff'].sudo().with_context(active_test=False).browse(int(staff_id)).exists()
        if not rec:
            raise UserError(_('Staff record not found.'))
        rec.write({'active': not rec.active})
        self._audit(
            'staff_restored' if rec.active else 'staff_archived',
            summary=f'{"Restored" if rec.active else "Archived"} staff member {rec.name}',
            target_model='pawcare.staff',
            target_res_id=rec.id,
            target_name=rec.name,
            old_value=str(not rec.active),
            new_value=str(rec.active),
        )
        return {'ok': True, 'active': rec.active}

    # ==================== SECURE ROLE ASSIGNMENT & SESSION INVALIDATION ====================
    @api.model
    def update_user_role(self, user_id, new_role, reason=''):
        self._check_manager()
        if new_role not in _USER_ROLE_GROUPS:
            raise ValidationError(_('Invalid PawCare role specified.'))
        target = self.env['res.users'].sudo().with_context(active_test=False).browse(int(user_id)).exists()
        if not target or target.share:
            raise UserError(_('Internal staff user not found.'))
        if target.id == self.env.user.id:
            raise AccessError(_('You cannot change your own role or grant yourself higher privileges.'))
        if not self._is_admin() and (new_role == 'admin' or target.has_group('pawcare_core.group_pawcare_admin')):
            raise AccessError(_('Only a System Administrator can grant, revoke, or modify Administrator accounts.'))

        old_role = self._detect_role_key(target)
        role_group_ids = [self.env.ref(xid).id for xid in _USER_ROLE_GROUPS.values()]
        target_gid = self.env.ref(_USER_ROLE_GROUPS[new_role]).id
        cmds = [(3, gid) for gid in role_group_ids if gid != target_gid] + [(4, target_gid)]
        target.write({'group_ids': cmds})
        target.pawcare_invalidate_sessions()

        self._audit(
            'role_changed',
            summary=f'Role changed for {target.login}: {_ROLE_LABELS.get(old_role, old_role)} -> {_ROLE_LABELS[new_role]}',
            target_model='res.users',
            target_res_id=target.id,
            target_name=target.login,
            old_value=old_role,
            new_value=new_role,
            reason=reason or 'Updated via Staff Management',
        )
        return {'ok': True, 'old_role': old_role, 'new_role': new_role}

    @api.model
    def toggle_user_active(self, user_id, reason=''):
        self._check_manager()
        target = self.env['res.users'].sudo().with_context(active_test=False).browse(int(user_id)).exists()
        if not target or target.share:
            raise UserError(_('Internal staff user not found.'))
        if target.id == self.env.user.id:
            raise AccessError(_('You cannot deactivate your own account.'))
        if not self._is_admin() and target.has_group('pawcare_core.group_pawcare_admin'):
            raise AccessError(_('Only a System Administrator can deactivate an Administrator account.'))

        new_active = not target.active
        target.write({'active': new_active})
        target.pawcare_invalidate_sessions()
        self._audit(
            'user_activated' if new_active else 'user_deactivated',
            summary=f'{"Activated" if new_active else "Deactivated"} login account {target.login}',
            target_model='res.users',
            target_res_id=target.id,
            target_name=target.login,
            old_value=str(not new_active),
            new_value=str(new_active),
            reason=reason or 'Updated via Staff Management',
        )
        return {'ok': True, 'active': new_active}

    @api.model
    def get_audit_logs(self, limit=80, event_filter='all'):
        self._check_manager()
        domain = []
        if event_filter and event_filter != 'all':
            domain.append(('event_type', '=', event_filter))
        logs = self.env['pawcare.audit.log'].sudo().search(domain, limit=min(int(limit or 80), 250))
        sel = dict(self.env['pawcare.audit.log']._fields['event_type'].selection)
        return [
            {
                'id': l.id,
                'event_type': l.event_type,
                'event_label': sel.get(l.event_type, l.event_type),
                'actor': l.actor_id.name if l.actor_id else 'System',
                'target_name': l.target_name or '',
                'summary': l.summary or '',
                'old_value': l.old_value or '',
                'new_value': l.new_value or '',
                'reason': l.reason or '',
                'created_at': fields.Datetime.to_string(l.create_date) if l.create_date else '',
            }
            for l in logs
        ]

    # ==================== CLINIC SETTINGS (ADMIN / MANAGER ONLY) ====================
    @api.model
    def get_settings(self):
        self._check_manager()
        ICP = self.env['ir.config_parameter'].sudo()
        company = self.env.company.sudo()
        res = {
            'can_manage': True,
            'is_admin': self._is_admin(),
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
        old_name = company.name or ''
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
        self._audit(
            'settings_updated',
            summary=f'Updated clinic settings ({cname})',
            target_model='res.company',
            target_res_id=company.id,
            target_name=cname,
            old_value=old_name,
            new_value=f'{open_hr}-{close_hr}h, ₹{rate}/night, cutoff {cutoff}h',
        )
        return {'ok': True}
