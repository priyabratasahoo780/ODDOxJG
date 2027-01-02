# -*- coding: utf-8 -*-
from datetime import date, timedelta
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError, UserError


class PawcarePet(models.Model):
    _name = 'pawcare.pet'
    _description = 'PawCare Pet Profile'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'name asc'

    name = fields.Char(string='Pet Name', required=True, tracking=True, index=True)
    code = fields.Char(string='Pet ID', readonly=True, copy=False, index=True)
    image_1920 = fields.Image(string='Pet Photo', max_width=1024, max_height=1024)
    image_128 = fields.Image(related='image_1920', max_width=128, max_height=128, store=True)

    partner_id = fields.Many2one(
        'res.partner',
        string='Pet Parent',
        required=True,
        tracking=True,
        index=True,
        ondelete='restrict',
    )
    partner_phone = fields.Char(related='partner_id.phone', string='Parent Phone', readonly=True)
    partner_email = fields.Char(related='partner_id.email', string='Parent Email', readonly=True)

    species = fields.Selection(
        [
            ('dog', 'Dog'),
            ('cat', 'Cat'),
            ('bird', 'Bird'),
            ('rabbit', 'Rabbit'),
            ('other', 'Other'),
        ],
        string='Species',
        required=True,
        default='dog',
        tracking=True,
        index=True,
    )
    breed = fields.Char(string='Breed', tracking=True, index=True)
    date_of_birth = fields.Date(string='Date of Birth', tracking=True)
    age_display = fields.Char(string='Age', compute='_compute_age_display')
    age_years = fields.Float(string='Age (Years)', compute='_compute_age_display')
    gender = fields.Selection(
        [
            ('male', 'Male'),
            ('female', 'Female'),
            ('unknown', 'Unknown'),
        ],
        string='Gender',
        default='unknown',
        tracking=True,
        index=True,
    )
    is_neutered = fields.Boolean(string='Sterilized / Neutered', default=False, tracking=True)
    weight = fields.Float(string='Weight (kg)', digits=(6, 2), tracking=True)
    color = fields.Char(string='Coat / Color')
    microchip_number = fields.Char(string='Microchip Number', copy=False, index=True)
    blood_group = fields.Char(string='Blood Group', help='e.g. DEA 1.1+, Type A, N/A')

    health_status = fields.Selection(
        [
            ('healthy', 'Healthy'),
            ('follow_up', 'Needs Follow-up'),
            ('under_treatment', 'Under Treatment'),
            ('critical', 'Critical'),
        ],
        string='Health Status',
        default='healthy',
        required=True,
        tracking=True,
        index=True,
    )
    temperament = fields.Selection(
        [
            ('calm', 'Calm / Friendly'),
            ('playful', 'Playful / Energetic'),
            ('shy', 'Shy / Nervous'),
            ('anxious', 'Anxious'),
            ('reactive', 'Reactive / Aggressive'),
        ],
        string='Temperament',
        default='calm',
        tracking=True,
    )
    allergies = fields.Text(string='Allergies', tracking=True)
    medical_conditions = fields.Text(string='Existing Medical Conditions', tracking=True)
    special_care_instructions = fields.Text(string='Special Care Instructions')
    dietary_requirements = fields.Text(string='Special Dietary Requirements')

    # Vaccination summary fields (auto-populated from pawcare.vaccination when available or manually set)
    last_vaccination_date = fields.Date(string='Last Vaccination Date', tracking=True)
    next_vaccination_due_date = fields.Date(string='Next Vaccination Due Date', tracking=True)
    vaccination_status = fields.Selection(
        [
            ('up_to_date', 'Up to Date'),
            ('due_soon', 'Due Soon'),
            ('overdue', 'Overdue'),
            ('not_recorded', 'Not Recorded'),
        ],
        string='Vaccination Status',
        compute='_compute_vaccination_status',
        store=False,
    )
    last_visit_date = fields.Date(string='Last Visit Date', compute='_compute_last_visit_date')
    registration_date = fields.Date(
        string='Registration Date',
        default=fields.Date.context_today,
        tracking=True,
    )
    notes = fields.Text(string='Additional Notes')
    active = fields.Boolean(default=True, tracking=True)
    company_id = fields.Many2one(
        'res.company',
        string='Company',
        default=lambda self: self.env.company,
    )
    document_ids = fields.Many2many(
        'ir.attachment',
        'pawcare_pet_attachment_rel',
        'pet_id',
        'attachment_id',
        string='Documents & Certificates',
    )
    document_count = fields.Integer(compute='_compute_document_count', string='Documents')
    billing_invoice_count = fields.Integer(compute='_compute_billing_invoice_count', string='Invoices')

    _microchip_uniq = models.Constraint(
        'UNIQUE(microchip_number)',
        'Microchip number must be unique across all pets!',
    )

    @api.depends('date_of_birth')
    def _compute_age_display(self):
        today = date.today()
        for pet in self:
            if not pet.date_of_birth:
                pet.age_display = 'Unknown'
                pet.age_years = -1.0
                continue
            delta_days = (today - pet.date_of_birth).days
            if delta_days < 0:
                pet.age_display = 'Invalid DOB'
                pet.age_years = -1.0
            elif delta_days < 30:
                pet.age_display = f'{delta_days} days'
                pet.age_years = round(delta_days / 365.0, 2)
            elif delta_days < 365:
                months = delta_days // 30
                pet.age_display = f'{months} mo'
                pet.age_years = round(delta_days / 365.0, 2)
            else:
                years = delta_days // 365
                months = (delta_days % 365) // 30
                pet.age_display = f'{years} yr {months} mo' if months else f'{years} yr'
                pet.age_years = round(delta_days / 365.0, 2)

    @api.depends('next_vaccination_due_date', 'last_vaccination_date')
    def _compute_vaccination_status(self):
        today = date.today()
        soon = today + timedelta(days=30)
        Vac = self.env['pawcare.vaccination'] if 'pawcare.vaccination' in self.env else None
        can_read_vac = Vac is not None and Vac.has_access('read')
        for pet in self:
            due = pet.next_vaccination_due_date
            last = pet.last_vaccination_date
            if can_read_vac and pet.id:
                vacs = Vac.search([('pet_id', '=', pet.id)], order='next_due_date asc')
                if vacs:
                    overdue = vacs.filtered(lambda v: v.state == 'overdue')
                    due_today = vacs.filtered(lambda v: v.state == 'due_today')
                    upcoming_soon = vacs.filtered(lambda v: v.next_due_date and today < v.next_due_date <= soon)
                    if overdue:
                        pet.vaccination_status = 'overdue'
                        continue
                    if due_today or upcoming_soon:
                        pet.vaccination_status = 'due_soon'
                        continue
                    pet.vaccination_status = 'up_to_date'
                    continue
            if due:
                if due < today:
                    pet.vaccination_status = 'overdue'
                elif due <= soon:
                    pet.vaccination_status = 'due_soon'
                else:
                    pet.vaccination_status = 'up_to_date'
            elif last:
                pet.vaccination_status = 'up_to_date'
            else:
                pet.vaccination_status = 'not_recorded'

    def _compute_last_visit_date(self):
        Cons = self.env['pawcare.consultation'] if 'pawcare.consultation' in self.env else None
        Appt = self.env['pawcare.appointment'] if 'pawcare.appointment' in self.env else None
        can_read_cons = Cons is not None and Cons.has_access('read')
        can_read_appt = Appt is not None and Appt.has_access('read')
        for pet in self:
            latest = False
            if can_read_cons and pet.id:
                c = Cons.search([('pet_id', '=', pet.id)], order='consultation_date desc', limit=1)
                if c and c.consultation_date:
                    latest = c.consultation_date.date()
            if can_read_appt and pet.id:
                a = Appt.search([
                    ('pet_id', '=', pet.id),
                    ('state', '=', 'completed'),
                ], order='start_datetime desc', limit=1)
                if a and a.start_datetime:
                    a_dt = a.start_datetime.date()
                    if not latest or a_dt > latest:
                        latest = a_dt
            pet.last_visit_date = latest

    @api.depends('document_ids')
    def _compute_document_count(self):
        for pet in self:
            pet.document_count = len(pet.document_ids)

    def _compute_billing_invoice_count(self):
        Invoice = self.env['account.move']
        partner_ids = list({pet.partner_id.id for pet in self if pet.partner_id})
        counts = {pid: 0 for pid in partner_ids}
        if partner_ids and Invoice.has_access('read'):
            for inv in Invoice.search([
                ('partner_id', 'in', partner_ids),
                ('move_type', '=', 'out_invoice'),
            ]):
                pid = inv.partner_id.id
                counts[pid] = counts.get(pid, 0) + 1
        for pet in self:
            pet.billing_invoice_count = counts.get(pet.partner_id.id, 0) if pet.partner_id else 0

    @api.constrains('weight')
    def _check_weight(self):
        for pet in self:
            if pet.weight < 0:
                raise ValidationError(_('Pet weight cannot be negative.'))

    @api.constrains('date_of_birth', 'last_vaccination_date', 'next_vaccination_due_date')
    def _check_dates(self):
        today = date.today()
        for pet in self:
            if pet.date_of_birth and pet.date_of_birth > today:
                raise ValidationError(_('Date of birth cannot be in the future.'))
            if pet.last_vaccination_date and pet.last_vaccination_date > today:
                raise ValidationError(_('Last vaccination date cannot be in the future.'))
            if (
                pet.last_vaccination_date
                and pet.next_vaccination_due_date
                and pet.next_vaccination_due_date < pet.last_vaccination_date
            ):
                raise ValidationError(_('Next vaccination due date cannot be earlier than the last vaccination date.'))

    @api.model_create_multi
    def create(self, vals_list):
        seq = self.env['ir.sequence']
        for vals in vals_list:
            if not vals.get('code'):
                vals['code'] = seq.next_by_code('pawcare.pet') or '/'
            if vals.get('microchip_number'):
                chip = str(vals['microchip_number']).strip().upper()
                vals['microchip_number'] = chip or False
            elif vals.get('microchip_number') == '':
                vals['microchip_number'] = False
            if vals.get('partner_id'):
                partner = self.env['res.partner'].browse(vals['partner_id'])
                if not partner.is_pet_parent:
                    partner.sudo().write({'is_pet_parent': True})
        return super().create(vals_list)

    def write(self, vals):
        if 'microchip_number' in vals:
            chip = str(vals['microchip_number'] or '').strip().upper()
            vals['microchip_number'] = chip or False
        return super().write(vals)

    def unlink(self):
        """Prevent deletion from orphaning linked clinical, vaccination, or appointment records."""
        for pet in self:
            has_links = False
            for model_name in ('pawcare.appointment', 'pawcare.consultation', 'pawcare.vaccination', 'pawcare.boarding.booking', 'pawcare.grooming'):
                if model_name in self.env and self.env[model_name].search_count([('pet_id', '=', pet.id)]):
                    has_links = True
                    break
            if has_links:
                raise UserError(_(
                    'Cannot delete "%s" because it has linked medical, vaccination, appointment, grooming, or boarding records. Please archive the pet instead.',
                    pet.name,
                ))
        return super().unlink()

    @api.depends('name', 'code', 'species')
    def _compute_display_name(self):
        for pet in self:
            label = f'[{pet.code}] {pet.name}' if pet.code else (pet.name or '')
            pet.display_name = label

    def action_view_documents(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Pet Documents'),
            'res_model': 'ir.attachment',
            'view_mode': 'kanban,list,form',
            'domain': [('id', 'in', self.document_ids.ids)],
            'context': {
                'default_res_model': self._name,
                'default_res_id': self.id,
            },
        }

    def action_view_partner_invoices(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Billing History'),
            'res_model': 'account.move',
            'view_mode': 'list,form',
            'domain': [
                ('partner_id', '=', self.partner_id.id),
                ('move_type', '=', 'out_invoice'),
            ],
            'context': {'default_partner_id': self.partner_id.id, 'default_move_type': 'out_invoice'},
        }
