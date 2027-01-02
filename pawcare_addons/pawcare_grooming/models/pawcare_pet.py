# -*- coding: utf-8 -*-
from odoo import fields, models


class PawcarePet(models.Model):
    _inherit = 'pawcare.pet'

    grooming_ids = fields.One2many('pawcare.grooming', 'pet_id', string='Grooming History')
