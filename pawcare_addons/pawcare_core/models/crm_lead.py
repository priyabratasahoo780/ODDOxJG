# -*- coding: utf-8 -*-
from odoo import fields, models


class CrmLead(models.Model):
    _inherit = 'crm.lead'

    is_pawcare_enquiry = fields.Boolean(string='PawCare Enquiry', default=False)
    pawcare_enquiry_id = fields.Many2one('pawcare.enquiry', string='Linked PawCare Enquiry')
    pawcare_pet_name = fields.Char(string='Pet Name')
    pawcare_species = fields.Selection(
        [('dog', 'Dog'), ('cat', 'Cat'), ('bird', 'Bird'), ('rabbit', 'Rabbit'), ('other', 'Other')],
        string='Pet Species',
    )
    pawcare_service_interest = fields.Selection(
        [
            ('consultation', 'Veterinary Consultation'),
            ('vaccination', 'Vaccination'),
            ('grooming', 'Full Grooming Session'),
            ('boarding', 'Pet Boarding'),
            ('puppy_pack', 'Puppy Starter Pack'),
            ('wellness', 'Annual Wellness Plan'),
            ('pharmacy', 'Pharmacy / Food'),
        ],
        string='Service Interest',
    )
