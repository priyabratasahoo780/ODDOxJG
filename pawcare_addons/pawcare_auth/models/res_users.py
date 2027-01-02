# -*- coding: utf-8 -*-
import hashlib
import secrets
from datetime import timedelta
from urllib.parse import unquote, urlparse
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, ValidationError

_PROTECTED_VERIFY_FIELDS = {
    'pawcare_email_verified',
    'pawcare_verify_token_hash',
    'pawcare_verify_token_expiry',
}

_STAFF_ROLE_GROUPS = {
    'manager': 'pawcare_core.group_pawcare_manager',
    'front_desk': 'pawcare_core.group_pawcare_front_desk',
    'vet': 'pawcare_core.group_pawcare_vet',
    'groomer': 'pawcare_core.group_pawcare_groomer',
    'caretaker': 'pawcare_core.group_pawcare_caretaker',
    'pharmacy': 'pawcare_core.group_pawcare_pharmacy',
}


def hash_auth_token(raw_token):
    return hashlib.sha256((raw_token or '').encode('utf-8')).hexdigest()


def pawcare_safe_redirect_url(raw_url, user=None):
    """Allow only safe internal relative redirects and block portal redirects into /odoo."""
    if not raw_url:
        return ''
    url = str(raw_url).strip()
    if any(ch in url for ch in ('\r', '\n', '\t', '\x00', '\\')):
        return ''
    decoded = unquote(url)
    if any(ch in decoded for ch in ('\r', '\n', '\t', '\x00', '\\')):
        return ''
    if not url.startswith('/') or url.startswith('//') or decoded.startswith('//'):
        return ''
    parsed = urlparse(url)
    if parsed.scheme or parsed.netloc:
        return ''
    blocked_prefixes = (
        '/pawcare/login',
        '/pawcare/signup',
        '/pawcare/logout',
        '/pawcare/forgot-password',
        '/pawcare/reset-password',
        '/pawcare/verify-email',
        '/pawcare/resend-verification',
        '/web/login',
        '/web/signup',
        '/web/session/logout',
    )
    if any(parsed.path.startswith(p) for p in blocked_prefixes):
        return ''
    if user and not user.has_group('base.group_user'):
        if parsed.path == '/odoo' or parsed.path.startswith('/odoo/') or parsed.path == '/web' or parsed.path.startswith('/web/'):
            return ''
    return url


class ResUsers(models.Model):
    _inherit = 'res.users'

    pawcare_email_verified = fields.Boolean(string='Email Verified', default=True)
    pawcare_verify_token_hash = fields.Char(
        string='Verify Token Hash',
        readonly=True,
        copy=False,
        groups='base.group_system',
    )
    pawcare_verify_token_expiry = fields.Datetime(
        string='Verify Token Expiry',
        readonly=True,
        copy=False,
        groups='base.group_system',
    )

    def write(self, vals):
        if _PROTECTED_VERIFY_FIELDS.intersection(vals) and not (
            self.env.su or self.env.user.has_group('base.group_system')
        ):
            raise AccessError(_('Only system administrators may modify email verification fields.'))
        return super().write(vals)

    def pawcare_get_primary_role(self):
        """Explicit deterministic role precedence from trusted server-side Odoo groups."""
        self.ensure_one()
        if self.has_group('pawcare_core.group_pawcare_admin'):
            return 'admin'
        if self.has_group('pawcare_core.group_pawcare_manager'):
            return 'manager'
        if self.has_group('pawcare_core.group_pawcare_front_desk'):
            return 'front_desk'
        if self.has_group('pawcare_core.group_pawcare_vet'):
            return 'vet'
        if self.has_group('pawcare_core.group_pawcare_groomer'):
            return 'groomer'
        if self.has_group('pawcare_core.group_pawcare_caretaker'):
            return 'caretaker'
        if self.has_group('pawcare_core.group_pawcare_pharmacy'):
            return 'pharmacy'
        if self.has_group('base.group_portal') or self.has_group('pawcare_core.group_pawcare_pet_parent'):
            return 'pet_parent'
        if self.has_group('base.group_user'):
            return 'user'
        return 'pet_parent'

    def pawcare_get_landing_url(self):
        """Resolve role-based dashboard strictly from trusted server-side Odoo groups."""
        self.ensure_one()
        role_map = {
            'admin': '/odoo/action-pawcare_dashboard.action_pawcare_main_dashboard',
            'manager': '/odoo/action-pawcare_dashboard.action_pawcare_main_dashboard',
            'front_desk': '/odoo/action-pawcare_dashboard.action_pawcare_appointments_ui',
            'vet': '/odoo/action-pawcare_dashboard.action_pawcare_vet_ui',
            'groomer': '/odoo/action-pawcare_dashboard.action_pawcare_grooming_ui',
            'caretaker': '/odoo/action-pawcare_dashboard.action_pawcare_boarding_ui',
            'pharmacy': '/odoo/action-pawcare_dashboard.action_pawcare_pharmacy_ui',
            'pet_parent': '/my/pawcare',
            'user': '/odoo/action-pawcare_dashboard.action_pawcare_main_dashboard',
        }
        return role_map.get(self.pawcare_get_primary_role(), '/my/pawcare')

    @api.model
    def pawcare_provision_staff_user(self, name, email, role_key, send_invite=True):
        """Admin-only helper to provision an internal staff user and send Odoo invitation."""
        if not (self.env.su or self.env.user.has_group('pawcare_core.group_pawcare_admin') or self.env.user.has_group('base.group_system')):
            raise AccessError(_('Only clinic administrators can create or invite staff accounts.'))
        if role_key not in _STAFF_ROLE_GROUPS:
            raise ValidationError(_('Invalid staff role selected.'))
        clean_email = (email or '').strip().lower()
        clean_name = (name or '').strip()
        if not clean_name or '@' not in clean_email:
            raise ValidationError(_('Valid staff name and email address are required.'))
        if self.sudo().search_count([('login', '=ilike', clean_email)]):
            raise ValidationError(_('A user account with this email already exists.'))

        role_grp = self.env.ref(_STAFF_ROLE_GROUPS[role_key])
        internal_grp = self.env.ref('base.group_user')
        user = self.sudo().create({
            'name': clean_name,
            'login': clean_email,
            'email': clean_email,
            'group_ids': [(6, 0, [internal_grp.id, role_grp.id])],
        })
        invited = False
        if send_invite:
            try:
                user.sudo().action_reset_password()
                invited = True
            except Exception:
                invited = False
        self.env['pawcare.auth.log'].log_event(
            'staff_invite',
            clean_email,
            '',
            user_id=user.id,
            notes=f'Staff role={role_key}; invited={invited}',
        )
        return user, invited

    def pawcare_issue_verify_token(self, ttl_hours=24):
        """Generate a single-use verification token; store only its SHA-256 hash."""
        self.ensure_one()
        raw_token = secrets.token_urlsafe(32)
        self.sudo().write({
            'pawcare_email_verified': False,
            'pawcare_verify_token_hash': hash_auth_token(raw_token),
            'pawcare_verify_token_expiry': fields.Datetime.now() + timedelta(hours=ttl_hours),
        })
        return raw_token

    @api.model
    def pawcare_consume_verify_token(self, raw_token):
        if not raw_token:
            return False
        th = hash_auth_token(raw_token)
        now = fields.Datetime.now()
        user = self.sudo().search([
            ('active', '=', True),
            ('pawcare_verify_token_hash', '=', th),
            ('pawcare_verify_token_expiry', '>=', now),
        ], limit=1)
        if not user:
            return False
        user.sudo().write({
            'pawcare_email_verified': True,
            'pawcare_verify_token_hash': False,
            'pawcare_verify_token_expiry': False,
        })
        return user
