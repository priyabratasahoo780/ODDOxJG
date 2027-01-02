# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class PawcareEnquiry(models.Model):
    _name = 'pawcare.enquiry'
    _description = 'Pet-Care Enquiry'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'create_date desc'

    name = fields.Char(string='Enquiry Ref', readonly=True, copy=False, default='New')
    contact_name = fields.Char(string='Enquirer Name', required=True, tracking=True)
    phone = fields.Char(string='Phone', tracking=True)
    email = fields.Char(string='Email', tracking=True)
    partner_id = fields.Many2one('res.partner', string='Pet Parent', tracking=True)
    pet_name = fields.Char(string='Pet Name')
    pet_species = fields.Selection(
        [('dog', 'Dog'), ('cat', 'Cat'), ('bird', 'Bird'), ('rabbit', 'Rabbit'), ('other', 'Other')],
        string='Species',
        default='dog',
    )
    pet_breed = fields.Char(string='Breed')
    pet_id = fields.Many2one('pawcare.pet', string='Converted Pet')
    source = fields.Selection(
        [
            ('phone', 'Phone Call'),
            ('walk_in', 'Walk-In'),
            ('whatsapp', 'WhatsApp'),
            ('website', 'Website'),
            ('referral', 'Referral'),
        ],
        string='Source',
        default='phone',
        required=True,
        tracking=True,
    )
    interested_service = fields.Selection(
        [
            ('consultation', 'Veterinary Consultation'),
            ('vaccination', 'Vaccination'),
            ('grooming', 'Full Grooming Session'),
            ('boarding', 'Pet Boarding'),
            ('puppy_pack', 'Puppy Starter Pack'),
            ('wellness', 'Annual Wellness Plan'),
            ('pharmacy', 'Pharmacy / Food'),
        ],
        string='Interested Service',
        required=True,
        default='consultation',
        tracking=True,
    )
    assigned_user_id = fields.Many2one(
        'res.users',
        string='Assigned To',
        default=lambda self: self.env.user,
        tracking=True,
    )
    follow_up_date = fields.Date(string='Next Follow-up', tracking=True)
    state = fields.Selection(
        [
            ('new', 'New'),
            ('contacted', 'Contacted'),
            ('interested', 'Interested'),
            ('converted', 'Converted'),
            ('lost', 'Lost'),
        ],
        string='Status',
        default='new',
        required=True,
        tracking=True,
        index=True,
    )
    crm_lead_id = fields.Many2one('crm.lead', string='CRM Opportunity', readonly=True)
    notes = fields.Text(string='Enquiry Notes')
    company_id = fields.Many2one(
        'res.company',
        string='Company',
        default=lambda self: self.env.company,
    )

    @api.model_create_multi
    def create(self, vals_list):
        seq = self.env['ir.sequence']
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = seq.next_by_code('pawcare.enquiry') or 'New'
        return super().create(vals_list)

    def action_mark_contacted(self):
        self.write({'state': 'contacted'})

    def action_mark_interested(self):
        self.write({'state': 'interested'})

    def action_mark_lost(self):
        self.write({'state': 'lost'})

    def action_convert_to_customer(self):
        self.ensure_one()
        if self.state == 'converted' and self.partner_id:
            raise UserError(_('This enquiry is already converted.'))
        partner = self.partner_id
        if not partner:
            partner = self.env['res.partner'].create({
                'name': self.contact_name,
                'phone': self.phone,
                'email': self.email,
                'is_pet_parent': True,
            })
        pet = self.pet_id
        if not pet and self.pet_name:
            pet = self.env['pawcare.pet'].create({
                'name': self.pet_name,
                'partner_id': partner.id,
                'species': self.pet_species or 'dog',
                'breed': self.pet_breed,
            })
        self.write({
            'partner_id': partner.id,
            'pet_id': pet.id if pet else False,
            'state': 'converted',
        })
        if self.crm_lead_id:
            self.crm_lead_id.write({'partner_id': partner.id})
        return {
            'type': 'ir.actions.act_window',
            'name': _('Pet Parent'),
            'res_model': 'res.partner',
            'res_id': partner.id,
            'view_mode': 'form',
        }

    def action_create_crm_lead(self):
        self.ensure_one()
        if self.crm_lead_id:
            return {
                'type': 'ir.actions.act_window',
                'res_model': 'crm.lead',
                'res_id': self.crm_lead_id.id,
                'view_mode': 'form',
            }
        lead = self.env['crm.lead'].create({
            'name': f'{self.name} - {self.contact_name} ({dict(self._fields["interested_service"].selection).get(self.interested_service, "")})',
            'contact_name': self.contact_name,
            'phone': self.phone,
            'email_from': self.email,
            'partner_id': self.partner_id.id or False,
            'user_id': self.assigned_user_id.id or self.env.user.id,
            'is_pawcare_enquiry': True,
            'pawcare_pet_name': self.pet_name,
            'pawcare_species': self.pet_species,
            'pawcare_service_interest': self.interested_service,
            'pawcare_enquiry_id': self.id,
            'description': self.notes or '',
        })
        self.crm_lead_id = lead.id
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'crm.lead',
            'res_id': lead.id,
            'view_mode': 'form',
        }
