# -*- coding: utf-8 -*-
from datetime import datetime
import pytz
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


class PawcarePetRequest(models.Model):
    _name = 'pawcare.pet.request'
    _description = 'Customer-Submitted Pet Add / Update Request'
    _inherit = ['mail.thread']
    _order = 'create_date desc, id desc'

    name = fields.Char(string='Request Summary', compute='_compute_name', store=True)
    request_type = fields.Selection(
        [('new_pet', 'Add New Pet'), ('update_pet', 'Update Pet Info')],
        string='Request Type',
        required=True,
        default='new_pet',
        tracking=True,
    )
    partner_id = fields.Many2one('res.partner', string='Pet Parent', required=True, index=True, tracking=True)
    pet_id = fields.Many2one('pawcare.pet', string='Target Pet', index=True)
    pet_name = fields.Char(string='Pet Name', required=True)
    species = fields.Selection(
        [('dog', 'Dog'), ('cat', 'Cat'), ('bird', 'Bird'), ('rabbit', 'Rabbit'), ('other', 'Other')],
        string='Species',
        default='dog',
        required=True,
    )
    breed = fields.Char(string='Breed')
    gender = fields.Selection(
        [('male', 'Male'), ('female', 'Female'), ('unknown', 'Unknown')],
        string='Gender',
        default='unknown',
    )
    date_of_birth = fields.Date(string='Date of Birth')
    weight = fields.Float(string='Weight (kg)', digits=(6, 2))
    color = fields.Char(string='Coat / Color')
    notes = fields.Text(string='Customer Notes')
    state = fields.Selection(
        [('pending', 'Pending Approval'), ('approved', 'Approved'), ('rejected', 'Rejected')],
        string='Status',
        default='pending',
        required=True,
        tracking=True,
        index=True,
    )
    reviewed_by_id = fields.Many2one('res.users', string='Reviewed By', readonly=True)
    reviewed_at = fields.Datetime(string='Reviewed At', readonly=True)
    staff_notes = fields.Char(string='Staff Notes')

    def _local_today(self):
        tz_name = self.env.user.tz or self.env.context.get('tz') or 'Asia/Kolkata'
        try:
            tz = pytz.timezone(tz_name)
        except Exception:
            tz = pytz.timezone('Asia/Kolkata')
        return datetime.now(tz).date()

    def _is_clinic_reviewer(self):
        user = self.env.user
        return (
            self.env.su
            or user.has_group('pawcare_core.group_pawcare_admin')
            or user.has_group('pawcare_core.group_pawcare_manager')
            or user.has_group('pawcare_core.group_pawcare_front_desk')
        )

    @api.depends('request_type', 'pet_name')
    def _compute_name(self):
        for rec in self:
            prefix = 'New Pet' if rec.request_type == 'new_pet' else 'Update'
            rec.name = f'{prefix}: {rec.pet_name or "Pet"}'

    @api.constrains('weight', 'date_of_birth')
    def _check_pet_request_fields(self):
        today = self._local_today()
        for rec in self:
            if rec.weight and rec.weight < 0:
                raise ValidationError(_('Weight cannot be negative.'))
            if rec.date_of_birth and rec.date_of_birth > today:
                raise ValidationError(_('Date of birth cannot be in the future.'))

    @api.constrains('request_type', 'pet_id', 'partner_id')
    def _check_ownership(self):
        for rec in self:
            if rec.request_type == 'update_pet':
                if not rec.pet_id:
                    raise ValidationError(_('Please specify which pet you want to update.'))
                if rec.pet_id.partner_id.commercial_partner_id != rec.partner_id.commercial_partner_id:
                    raise ValidationError(_('You can only request updates for your own linked pets.'))

    @api.model_create_multi
    def create(self, vals_list):
        is_reviewer = self._is_clinic_reviewer()
        for vals in vals_list:
            if not is_reviewer:
                # Portal users cannot self-approve or submit requests for another customer
                vals['state'] = 'pending'
                vals['partner_id'] = self.env.user.partner_id.commercial_partner_id.id
                vals.pop('reviewed_by_id', None)
                vals.pop('reviewed_at', None)
        return super().create(vals_list)

    def action_approve(self):
        if not self._is_clinic_reviewer():
            raise AccessError(_('Only authorized clinic staff can approve pet requests.'))
        for rec in self:
            if rec.state != 'pending':
                raise UserError(_('Only pending requests can be approved.'))
            vals = {
                'name': rec.pet_name.strip(),
                'species': rec.species,
                'breed': (rec.breed or '').strip() or False,
                'gender': rec.gender,
                'color': (rec.color or '').strip() or False,
            }
            if rec.date_of_birth:
                vals['date_of_birth'] = rec.date_of_birth
            if rec.weight and rec.weight > 0:
                vals['weight'] = rec.weight
            if rec.request_type == 'new_pet':
                vals['partner_id'] = rec.partner_id.id
                pet = self.env['pawcare.pet'].create(vals)
                rec.pet_id = pet.id
                pet.message_post(body=_('Pet profile created from approved customer portal request %s.', rec.name))
            else:
                rec.pet_id.write(vals)
                rec.pet_id.message_post(body=_('Non-medical details updated from approved customer portal request %s.', rec.name))
            rec.write({
                'state': 'approved',
                'reviewed_by_id': self.env.user.id,
                'reviewed_at': fields.Datetime.now(),
            })

    def action_reject(self, reason=''):
        if not self._is_clinic_reviewer():
            raise AccessError(_('Only authorized clinic staff can reject pet requests.'))
        for rec in self:
            if rec.state != 'pending':
                raise UserError(_('Only pending requests can be rejected.'))
            rec.write({
                'state': 'rejected',
                'reviewed_by_id': self.env.user.id,
                'reviewed_at': fields.Datetime.now(),
                'staff_notes': (reason or rec.staff_notes or 'Rejected by clinic staff').strip(),
            })
