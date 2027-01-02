# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import AccessError
from odoo.http import request


class ResUsersPawcareSession(models.Model):
    _inherit = 'res.users'

    pawcare_session_version = fields.Integer(
        string='PawCare Session Version',
        default=1,
        help='Incremented on role/privilege changes to immediately invalidate existing sessions.',
    )

    def _get_session_token_fields(self):
        return super()._get_session_token_fields() | {'pawcare_session_version'}

    def pawcare_invalidate_sessions(self):
        """Force session-token rotation so active sessions cannot keep revoked roles."""
        for u in self.sudo():
            u.write({'pawcare_session_version': (u.pawcare_session_version or 1) + 1})


class PawcareAuditLog(models.Model):
    _name = 'pawcare.audit.log'
    _description = 'PawCare Operational & RBAC Audit Log (Immutable)'
    _order = 'create_date desc, id desc'

    event_type = fields.Selection(
        [
            ('user_created', 'User Created'),
            ('role_changed', 'Role Changed'),
            ('user_activated', 'User Activated'),
            ('user_deactivated', 'User Deactivated'),
            ('staff_created', 'Staff Created'),
            ('staff_updated', 'Staff Updated'),
            ('staff_archived', 'Staff Archived'),
            ('staff_restored', 'Staff Restored'),
            ('settings_updated', 'Clinic Settings Updated'),
            ('diagnosis_updated', 'Diagnosis Updated'),
            ('prescription_created', 'Prescription Created'),
            ('prescription_updated', 'Prescription Updated'),
            ('prescription_dispensed', 'Prescription Dispensed'),
            ('vaccination_administered', 'Vaccination Administered'),
            ('stock_adjusted', 'Stock Adjusted'),
            ('medicine_dispensed', 'Medicine Dispensed'),
            ('invoice_posted', 'Invoice Posted'),
            ('payment_recorded', 'Payment Recorded'),
            ('refund_issued', 'Refund / Credit Note Issued'),
            ('boarding_checkin', 'Boarding Check-In'),
            ('boarding_checkout', 'Boarding Check-Out'),
        ],
        string='Event',
        required=True,
        index=True,
    )
    actor_id = fields.Many2one('res.users', string='Actor', ondelete='set null', index=True)
    target_model = fields.Char(string='Model', index=True)
    target_res_id = fields.Integer(string='Record ID', index=True)
    target_name = fields.Char(string='Target')
    summary = fields.Char(string='Action Summary', required=True)
    old_value = fields.Char(string='Old Value')
    new_value = fields.Char(string='New Value')
    reason = fields.Char(string='Reason')
    ip_address = fields.Char(string='IP Address')

    @api.model
    def log_event(
        self,
        event_type,
        summary,
        target_model='',
        target_res_id=0,
        target_name='',
        old_value='',
        new_value='',
        reason='',
    ):
        ip = ''
        try:
            if request and request.httprequest:
                ip = (
                    request.httprequest.environ.get('HTTP_X_FORWARDED_FOR', request.httprequest.remote_addr or '')
                    .split(',')[0]
                    .strip()
                )
        except RuntimeError:
            ip = ''
        return self.sudo().create({
            'event_type': event_type,
            'actor_id': self.env.user.id if self.env.user else False,
            'target_model': (target_model or '')[:64],
            'target_res_id': int(target_res_id or 0),
            'target_name': (target_name or '')[:160],
            'summary': (summary or '')[:240],
            'old_value': (old_value or '')[:240],
            'new_value': (new_value or '')[:240],
            'reason': (reason or '')[:240],
            'ip_address': ip[:64],
        })

    def write(self, vals):
        raise AccessError(_('PawCare audit logs are immutable and cannot be modified.'))

    def unlink(self):
        raise AccessError(_('PawCare audit logs are immutable and cannot be deleted.'))
