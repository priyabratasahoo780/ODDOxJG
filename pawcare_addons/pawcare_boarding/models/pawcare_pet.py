# -*- coding: utf-8 -*-
from odoo import fields, models


class PawcarePet(models.Model):
    _inherit = 'pawcare.pet'

    boarding_ids = fields.One2many('pawcare.boarding.booking', 'pet_id', string='Boarding History')
