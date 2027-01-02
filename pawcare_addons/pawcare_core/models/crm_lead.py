# -*- coding: utf-8 -*-
from odoo import api, fields, models


class CrmLead(models.Model):
    _inherit = 'crm.lead'

    is_pawcare_enquiry = fields.Boolean(string='PawCare Enquiry', default=False, index=True)
    pawcare_code = fields.Char(string='Enquiry ID', copy=False, readonly=True, index=True)
    pawcare_enquiry_id = fields.Many2one('pawcare.enquiry', string='Linked Legacy Enquiry')
    pawcare_stage = fields.Selection(
        [
            ('new', 'New'),
            ('contacted', 'Contacted'),
            ('interested', 'Interested'),
            ('follow_up', 'Follow-up'),
            ('converted', 'Converted'),
            ('lost', 'Lost'),
        ],
        string='Enquiry Status',
        default='new',
        tracking=True,
        index=True,
    )
    pawcare_source = fields.Selection(
        [
            ('whatsapp', 'WhatsApp'),
            ('phone', 'Phone'),
            ('website', 'Website'),
            ('walk_in', 'Walk-in'),
            ('instagram', 'Instagram'),
            ('referral', 'Referral'),
            ('email', 'Email'),
        ],
        string='Enquiry Source',
        default='whatsapp',
        tracking=True,
        index=True,
    )
    pawcare_preferred_contact = fields.Selection(
        [
            ('phone', 'Phone Call'),
            ('whatsapp', 'WhatsApp'),
            ('email', 'Email'),
            ('walk_in', 'In-Person'),
        ],
        string='Preferred Contact Method',
        default='whatsapp',
    )
    pawcare_pet_id = fields.Many2one('pawcare.pet', string='Linked Pet Profile', tracking=True)
    pawcare_pet_name = fields.Char(string='Pet Name', tracking=True)
    pawcare_species = fields.Selection(
        [('dog', 'Dog'), ('cat', 'Cat'), ('bird', 'Bird'), ('rabbit', 'Rabbit'), ('other', 'Other')],
        string='Pet Species',
    )
    pawcare_pet_breed = fields.Char(string='Pet Breed')
    pawcare_pet_age = fields.Char(string='Pet Age')
    pawcare_service_interest = fields.Selection(
        [
            ('consultation', 'Veterinary Consultation'),
            ('vaccination', 'Vaccination'),
            ('grooming', 'Grooming'),
            ('boarding', 'Boarding'),
            ('puppy_pack', 'Puppy Starter Pack'),
            ('wellness', 'Annual Wellness'),
            ('pharmacy', 'Pharmacy / Food'),
        ],
        string='Requested Service',
        tracking=True,
        index=True,
    )
    pawcare_package_name = fields.Char(string='Package / Plan')
    pawcare_expected_date = fields.Date(string='Expected Service Date')
    pawcare_budget = fields.Float(string='Estimated Budget (INR)')
    pawcare_preferences = fields.Text(string='Customer Preferences')
    pawcare_next_followup = fields.Date(string='Next Follow-up Date', tracking=True, index=True)
    pawcare_lost_reason_text = fields.Text(string='Lost Reason Details')

    @api.model_create_multi
    def create(self, vals_list):
        seq = self.env['ir.sequence']
        for vals in vals_list:
            if vals.get('is_pawcare_enquiry') and not vals.get('pawcare_code'):
                vals['pawcare_code'] = seq.next_by_code('pawcare.enquiry') or '/'
        return super().create(vals_list)
