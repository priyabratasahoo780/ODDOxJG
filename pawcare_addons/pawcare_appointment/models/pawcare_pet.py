# -*- coding: utf-8 -*-
from odoo import fields, models


class PawcarePet(models.Model):
    _inherit = 'pawcare.pet'

    appointment_ids = fields.One2many('pawcare.appointment', 'pet_id', string='Appointments')
    appointment_count = fields.Integer(compute='_compute_appointment_count', string='Appointments')

    def _compute_appointment_count(self):
        for pet in self:
            pet.appointment_count = len(pet.appointment_ids)
