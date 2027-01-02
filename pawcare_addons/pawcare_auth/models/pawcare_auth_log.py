# -*- coding: utf-8 -*-
import secrets
from datetime import timedelta
from odoo import api, fields, models
from .res_users import hash_auth_token


class PawcareAuthLog(models.Model):
    _name = 'pawcare.auth.log'
    _description = 'PawCare Authentication Audit Log'
    _order = 'create_date desc, id desc'

    event = fields.Selection(
        [
            ('login_success', 'Login Success'),
            ('login_failed', 'Login Failed'),
            ('login_blocked', 'Rate Limit Blocked'),
            ('logout', 'Logout'),
            ('signup', 'Customer Signup'),
            ('password_reset_req', 'Password Reset Requested'),
            ('password_reset_done', 'Password Reset Completed'),
            ('email_verified', 'Email Verified'),
        ],
        required=True,
        index=True,
    )
    login_identifier = fields.Char(string='Login / Email', index=True)
    ip_address = fields.Char(string='IP Address', index=True)
    user_id = fields.Many2one('res.users', string='User', ondelete='set null')
    notes = fields.Char(string='Details')

    @api.model
    def log_event(self, event, login_identifier='', ip_address='', user_id=False, notes=''):
        return self.sudo().create({
            'event': event,
            'login_identifier': (login_identifier or '')[:120],
            'ip_address': (ip_address or '')[:64],
            'user_id': user_id or False,
            'notes': (notes or '')[:240],
        })

    @api.model
    def is_rate_limited(self, login_identifier='', ip_address='', max_attempts=5, window_minutes=15):
        cutoff = fields.Datetime.now() - timedelta(minutes=window_minutes)
        domain = [('event', '=', 'login_failed'), ('create_date', '>=', cutoff)]
        if login_identifier:
            cnt = self.sudo().search_count(domain + [('login_identifier', '=ilike', login_identifier)])
            if cnt >= max_attempts:
                return True
        if ip_address:
            cnt_ip = self.sudo().search_count(domain + [('ip_address', '=', ip_address)])
            if cnt_ip >= max_attempts * 2:
                return True
        return False


class PawcareAuthToken(models.Model):
    _name = 'pawcare.auth.token'
    _description = 'PawCare Single-Use Password Reset Token (Hashed)'
    _order = 'create_date desc'

    user_id = fields.Many2one('res.users', required=True, ondelete='cascade', index=True)
    token_hash = fields.Char(required=True, index=True)
    expires_at = fields.Datetime(required=True)
    used = fields.Boolean(default=False, index=True)

    @api.model
    def issue_reset_token(self, user, ttl_minutes=30):
        # Invalidate previous unused tokens for this user
        self.sudo().search([('user_id', '=', user.id), ('used', '=', False)]).write({'used': True})
        raw = secrets.token_urlsafe(32)
        self.sudo().create({
            'user_id': user.id,
            'token_hash': hash_auth_token(raw),
            'expires_at': fields.Datetime.now() + timedelta(minutes=ttl_minutes),
            'used': False,
        })
        return raw

    @api.model
    def validate_reset_token(self, raw_token):
        if not raw_token:
            return False
        now = fields.Datetime.now()
        return self.sudo().search([
            ('token_hash', '=', hash_auth_token(raw_token)),
            ('used', '=', False),
            ('expires_at', '>=', now),
        ], limit=1)

    def mark_used(self):
        self.sudo().write({'used': True})
