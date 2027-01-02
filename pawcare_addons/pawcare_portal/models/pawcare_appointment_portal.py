# -*- coding: utf-8 -*-
from datetime import datetime, timedelta
import pytz
from odoo import fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


class PawcareAppointmentPortalExt(models.Model):
    _inherit = 'pawcare.appointment'

    portal_request_status = fields.Selection(
        [
            ('none', 'None'),
            ('reschedule_requested', 'Reschedule Requested'),
            ('cancel_requested', 'Cancellation Requested'),
        ],
        string='Portal Request Status',
        default='none',
        tracking=True,
    )
    portal_request_note = fields.Char(string='Portal Request Note', tracking=True)
    portal_requested_datetime = fields.Datetime(string='Requested New Slot')

    def _check_portal_cutoff(self):
        raw_hrs = self.env['ir.config_parameter'].sudo().get_param('pawcare.portal_cancel_cutoff_hours', 2)
        try:
            cutoff_hrs = max(int(raw_hrs), 0)
        except (ValueError, TypeError):
            cutoff_hrs = 2
        now = fields.Datetime.now()
        if self.start_datetime and self.start_datetime < now + timedelta(hours=cutoff_hrs):
            raise UserError(_(
                'Online change requests require at least %s hours notice before the appointment. Please call the clinic.',
                cutoff_hrs,
            ))

    def action_request_cancel(self, reason=''):
        self.ensure_one()
        if self.state not in ('pending', 'confirmed'):
            raise UserError(_('Only pending or confirmed appointments can request cancellation.'))
        self._check_portal_cutoff()
        clean = (reason or '').strip() or 'Customer requested cancellation via portal'
        self.write({
            'portal_request_status': 'cancel_requested',
            'portal_request_note': clean,
        })
        self.message_post(body=_('Portal cancellation request submitted by customer. Reason: %s', clean))

    def action_request_reschedule(self, new_dt, reason=''):
        self.ensure_one()
        if self.state not in ('pending', 'confirmed'):
            raise UserError(_('Only pending or confirmed appointments can request rescheduling.'))
        if not new_dt:
            raise ValidationError(_('Please select a preferred new date and time.'))
        if new_dt <= fields.Datetime.now():
            raise ValidationError(_('Requested reschedule time must be in the future.'))
        self._check_portal_cutoff()
        clean = (reason or '').strip() or 'Customer requested reschedule via portal'
        self.write({
            'portal_request_status': 'reschedule_requested',
            'portal_requested_datetime': new_dt,
            'portal_request_note': clean,
        })
        self.message_post(body=_(
            'Portal reschedule request submitted for %(dt)s. Note: %(note)s',
            dt=new_dt, note=clean,
        ))
