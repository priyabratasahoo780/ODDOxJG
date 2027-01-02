# -*- coding: utf-8 -*-
import hashlib
import secrets
from datetime import timedelta
from urllib.parse import urlparse
from odoo import api, fields, models


def hash_auth_token(raw_token):
    return hashlib.sha256((raw_token or '').encode('utf-8')).hexdigest()


def pawcare_safe_redirect_url(raw_url):
    """Allow only safe internal relative redirects to prevent open redirects."""
    if not raw_url:
        return ''
    url = str(raw_url).strip()
    if not url.startswith('/') or url.startswith('//') or '\\' in url:
        return ''
    parsed = urlparse(url)
    if parsed.scheme or parsed.netloc:
        return ''
    blocked_prefixes = ('/pawcare/login', '/pawcare/signup', '/pawcare/logout', '/web/login')
    if any(parsed.path.startswith(p) for p in blocked_prefixes):
        return ''
    return url


class ResUsers(models.Model):
    _inherit = 'res.users'

    pawcare_email_verified = fields.Boolean(string='Email Verified', default=True)
    pawcare_verify_token_hash = fields.Char(string='Verify Token Hash', readonly=True, copy=False)
    pawcare_verify_token_expiry = fields.Datetime(string='Verify Token Expiry', readonly=True, copy=False)

    def pawcare_get_landing_url(self):
        """Resolve role-based dashboard strictly from trusted server-side Odoo groups."""
        self.ensure_one()
        if self.has_group('pawcare_core.group_pawcare_admin') or self.has_group('pawcare_core.group_pawcare_manager'):
            return '/odoo/action-pawcare_dashboard.action_pawcare_main_dashboard'
        if self.has_group('pawcare_core.group_pawcare_front_desk'):
            return '/odoo/action-pawcare_dashboard.action_pawcare_appointments_ui'
        if self.has_group('pawcare_core.group_pawcare_vet'):
            return '/odoo/action-pawcare_dashboard.action_pawcare_vet_ui'
        if self.has_group('pawcare_core.group_pawcare_groomer'):
            return '/odoo/action-pawcare_dashboard.action_pawcare_grooming_ui'
        if self.has_group('pawcare_core.group_pawcare_caretaker'):
            return '/odoo/action-pawcare_dashboard.action_pawcare_boarding_ui'
        if self.has_group('pawcare_core.group_pawcare_pharmacy'):
            return '/odoo/action-pawcare_dashboard.action_pawcare_pharmacy_ui'
        if self.has_group('base.group_portal') or self.has_group('pawcare_core.group_pawcare_pet_parent'):
            return '/my/pawcare'
        if self.has_group('base.group_user'):
            return '/odoo/action-pawcare_dashboard.action_pawcare_main_dashboard'
        return '/my/pawcare'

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
            ('pawcare_verify_token_hash', '=', th),
            ('pawcare_verify_token_expiry', '>=', now),
        ], limit=1)
        if not user:
            return False
        user.write({
            'pawcare_email_verified': True,
            'pawcare_verify_token_hash': False,
            'pawcare_verify_token_expiry': False,
        })
        return user
