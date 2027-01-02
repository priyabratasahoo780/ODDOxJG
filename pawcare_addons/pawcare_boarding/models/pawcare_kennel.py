# -*- coding: utf-8 -*-
from odoo import fields, models


class PawcareKennel(models.Model):
    _name = 'pawcare.kennel'
    _description = 'PawCare Boarding Kennel'
    _order = 'kennel_type, code'

    name = fields.Char(string='Kennel Name', required=True)
    code = fields.Char(string='Code', required=True, copy=False)
    kennel_type = fields.Selection(
        [('dog', 'Dog Kennel'), ('cat', 'Cat Kennel')],
        string='Kennel Type',
        required=True,
        default='dog',
        index=True,
    )
    status = fields.Selection(
        [
            ('available', 'Available'),
            ('reserved', 'Reserved'),
            ('occupied', 'Occupied'),
            ('cleaning', 'Cleaning'),
            ('maintenance', 'Maintenance'),
        ],
        string='Status',
        default='available',
        required=True,
        index=True,
    )
    size = fields.Selection(
        [('standard', 'Standard'), ('large', 'Large'), ('deluxe', 'Deluxe')],
        string='Size',
        default='standard',
    )
    active = fields.Boolean(default=True)
    notes = fields.Text(string='Notes')
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company)

    _code_uniq = models.Constraint('UNIQUE(code)', 'Kennel code must be unique!')

    def get_available_kennels(self, check_in, check_out, species='dog'):
        """Return available kennels matching species and date range."""
        booked_ids = self.env['pawcare.boarding.booking'].search([
            ('state', 'in', ('reserved', 'checked_in')),
            ('check_in_date', '<', check_out),
            ('check_out_date', '>', check_in),
        ]).mapped('kennel_id').ids
        domain = [
            ('active', '=', True),
            ('status', '!=', 'maintenance'),
            ('id', 'not in', booked_ids),
        ]
        if species in ('dog', 'cat'):
            domain.append(('kennel_type', '=', species))
        return self.search(domain)
