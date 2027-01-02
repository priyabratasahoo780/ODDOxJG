# -*- coding: utf-8 -*-
from odoo import fields, models


class PawcarePet(models.Model):
    _inherit = 'pawcare.pet'

    consultation_ids = fields.One2many('pawcare.consultation', 'pet_id', string='Medical History')
    prescription_ids = fields.One2many('pawcare.prescription', 'pet_id', string='Prescriptions')
    consultation_count = fields.Integer(compute='_compute_medical_counts', string='Consultations')

    def _compute_medical_counts(self):
        for pet in self:
            pet.consultation_count = len(pet.consultation_ids)
