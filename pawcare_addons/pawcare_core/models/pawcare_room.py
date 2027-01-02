# -*- coding: utf-8 -*-
from odoo import fields, models


class PawcareRoom(models.Model):
    _name = 'pawcare.room'
    _description = 'Clinic Room / Grooming Bay'
    _order = 'room_type, name'

    name = fields.Char(string='Room / Bay Name', required=True, index=True)
    code = fields.Char(string='Code', required=True, copy=False)
    room_type = fields.Selection(
        [
            ('consultation', 'Consultation Room'),
            ('grooming', 'Grooming Bay'),
            ('surgery', 'Surgery / Procedure Room'),
        ],
        string='Facility Type',
        required=True,
        default='consultation',
        index=True,
    )
    status = fields.Selection(
        [
            ('available', 'Available'),
            ('occupied', 'Occupied'),
            ('cleaning', 'Cleaning'),
            ('maintenance', 'Maintenance'),
        ],
        string='Status',
        default='available',
    )
    active = fields.Boolean(default=True)
    notes = fields.Text(string='Notes')
    company_id = fields.Many2one(
        'res.company',
        string='Company',
        default=lambda self: self.env.company,
    )

    _code_uniq = models.Constraint(
        'UNIQUE(code)',
        'Room / Bay code must be unique!',
    )
