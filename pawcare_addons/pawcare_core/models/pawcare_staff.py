# -*- coding: utf-8 -*-
from odoo import fields, models


class PawcareStaff(models.Model):
    _name = 'pawcare.staff'
    _description = 'PawCare Clinic Staff Profile'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'role, name'

    name = fields.Char(string='Staff Name', required=True, tracking=True, index=True)
    user_id = fields.Many2one('res.users', string='Related User', tracking=True)
    image_128 = fields.Image(string='Photo', max_width=128, max_height=128)
    role = fields.Selection(
        [
            ('vet', 'Veterinarian'),
            ('groomer', 'Groomer'),
            ('caretaker', 'Boarding Caretaker'),
            ('front_desk', 'Front Desk'),
            ('pharmacy', 'Pharmacy Staff'),
            ('manager', 'Clinic Manager'),
        ],
        string='Role',
        required=True,
        tracking=True,
        index=True,
    )
    is_senior = fields.Boolean(
        string='Senior Specialist',
        default=False,
        help='Senior groomers can handle anxious or reactive pets.',
    )
    specialization = fields.Char(string='Specialization / License No.')
    phone = fields.Char(string='Phone')
    email = fields.Char(string='Email')
    work_start_hour = fields.Float(string='Shift Start (24h)', default=9.0)
    work_end_hour = fields.Float(string='Shift End (24h)', default=20.0)
    is_available = fields.Boolean(string='Currently Available', default=True, tracking=True)
    leave_ids = fields.One2many('pawcare.staff.leave', 'staff_id', string='Leaves & Unavailability')
    active = fields.Boolean(default=True)
    company_id = fields.Many2one(
        'res.company',
        string='Company',
        default=lambda self: self.env.company,
    )

    def is_available_for_slot(self, start_dt, end_dt):
        """Return True if the staff member is active, available, and not on leave."""
        self.ensure_one()
        if not self.active or not self.is_available:
            return False
        overlapping_leave = self.env['pawcare.staff.leave'].search_count([
            ('staff_id', '=', self.id),
            ('date_from', '<', end_dt),
            ('date_to', '>', start_dt),
        ])
        return overlapping_leave == 0


class PawcareStaffLeave(models.Model):
    _name = 'pawcare.staff.leave'
    _description = 'Staff Leave / Unavailability'
    _order = 'date_from desc'

    staff_id = fields.Many2one('pawcare.staff', string='Staff Member', required=True, ondelete='cascade')
    date_from = fields.Datetime(string='From', required=True)
    date_to = fields.Datetime(string='To', required=True)
    reason = fields.Char(string='Reason')
