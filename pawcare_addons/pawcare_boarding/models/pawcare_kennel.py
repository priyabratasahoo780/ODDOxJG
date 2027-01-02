# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError

ALLOWED_KENNEL_TRANSITIONS = {
    'available': {'reserved', 'occupied', 'cleaning', 'maintenance'},
    'reserved': {'available', 'occupied', 'cleaning', 'maintenance'},
    'occupied': {'cleaning', 'available', 'maintenance'},
    'cleaning': {'available', 'maintenance'},
    'maintenance': {'available'},
}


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

    def _is_manager_or_admin(self):
        user = self.env.user
        return (
            self.env.su
            or user.has_group('pawcare_core.group_pawcare_admin')
            or user.has_group('pawcare_core.group_pawcare_manager')
        )

    def write(self, vals):
        if 'status' in vals and not self.env.su:
            target = vals['status']
            for rec in self:
                if rec.status == target:
                    continue
                if target not in ALLOWED_KENNEL_TRANSITIONS.get(rec.status, set()):
                    raise ValidationError(_(
                        'Invalid kennel status transition from %(src)s to %(dst)s on %(name)s.',
                        src=rec.status,
                        dst=target,
                        name=rec.name,
                    ))
                if rec.status == 'maintenance' and target == 'available' and not self._is_manager_or_admin():
                    raise AccessError(_('Only Clinic Managers or Admins can release a kennel from maintenance.'))
                if target == 'maintenance' and not self._is_manager_or_admin():
                    raise AccessError(_('Only Clinic Managers or Admins can put a kennel into maintenance.'))
        return super().write(vals)

    def get_available_kennels(self, check_in, check_out, species='dog'):
        """Return available kennels matching species and date range."""
        booked_ids = self.env['pawcare.boarding.booking'].search([
            ('state', 'in', ('reserved', 'confirmed', 'checked_in')),
            ('check_in_date', '<', check_out),
            ('check_out_date', '>', check_in),
        ]).mapped('kennel_id').ids
        domain = [
            ('active', '=', True),
            ('status', 'not in', ('cleaning', 'maintenance')),
            ('id', 'not in', booked_ids),
        ]
        if species in ('dog', 'cat'):
            domain.append(('kennel_type', '=', species))
        return self.search(domain)
