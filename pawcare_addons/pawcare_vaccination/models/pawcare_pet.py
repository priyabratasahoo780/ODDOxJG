# -*- coding: utf-8 -*-
from odoo import fields, models


class PawcarePet(models.Model):
    _inherit = 'pawcare.pet'

    vaccination_ids = fields.One2many('pawcare.vaccination', 'pet_id', string='Vaccinations')
    vaccination_count = fields.Integer(compute='_compute_vaccination_count', string='Vaccinations')

    def _compute_vaccination_count(self):
        can_read = self.env['pawcare.vaccination'].has_access('read')
        for pet in self:
            pet.vaccination_count = len(pet.vaccination_ids) if can_read else 0
