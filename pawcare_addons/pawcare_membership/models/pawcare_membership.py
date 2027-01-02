# -*- coding: utf-8 -*-
from datetime import date, timedelta
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class PawcareServicePackage(models.Model):
    _name = 'pawcare.service.package'
    _description = 'PawCare Service Package / Membership Plan'
    _order = 'price asc'

    name = fields.Char(string='Package Name', required=True)
    product_id = fields.Many2one('product.product', string='Linked Service Product', required=True)
    price = fields.Float(string='Package Price (INR)', required=True)
    duration_days = fields.Integer(string='Validity (Days)', default=365)
    included_consultations = fields.Integer(string='Included Consultations', default=0, help='-1 for unlimited')
    included_vaccinations = fields.Integer(string='Included Vaccinations', default=0)
    included_deworming = fields.Integer(string='Included Deworming', default=0)
    included_grooming = fields.Integer(string='Included Baths / Grooming', default=0)
    pharmacy_discount_pct = fields.Float(string='Pharmacy Discount (%)', default=0.0)
    description = fields.Text(string='Included Benefits')
    active = fields.Boolean(default=True)


class PawcareMembership(models.Model):
    _name = 'pawcare.membership'
    _description = 'Customer Wellness Membership / Package'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'start_date desc'

    name = fields.Char(string='Membership Ref', readonly=True, copy=False, default='New', index=True)
    partner_id = fields.Many2one('res.partner', string='Pet Parent', required=True, tracking=True, index=True)
    pet_id = fields.Many2one('pawcare.pet', string='Primary Pet', tracking=True)
    package_id = fields.Many2one('pawcare.service.package', string='Package / Plan', required=True, tracking=True)
    start_date = fields.Date(string='Start Date', default=fields.Date.context_today, required=True, tracking=True)
    expiry_date = fields.Date(string='Expiry Date', compute='_compute_expiry_date', store=True, tracking=True)
    consultations_used = fields.Integer(string='Consultations Used', default=0)
    vaccinations_used = fields.Integer(string='Vaccinations Used', default=0)
    deworming_used = fields.Integer(string='Deworming Used', default=0)
    grooming_used = fields.Integer(string='Baths / Grooming Used', default=0)
    pharmacy_discount_pct = fields.Float(related='package_id.pharmacy_discount_pct', string='Pharmacy Discount (%)', readonly=True)
    invoice_id = fields.Many2one('account.move', string='Invoice', readonly=True, copy=False)
    state = fields.Selection(
        [
            ('draft', 'Draft'),
            ('active', 'Active'),
            ('expired', 'Expired'),
            ('cancelled', 'Cancelled'),
        ],
        string='Status',
        default='draft',
        required=True,
        tracking=True,
        index=True,
    )
    renewal_reminder_sent = fields.Boolean(default=False)
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company)

    @api.depends('start_date', 'package_id.duration_days')
    def _compute_expiry_date(self):
        for rec in self:
            if rec.start_date and rec.package_id:
                rec.expiry_date = rec.start_date + timedelta(days=rec.package_id.duration_days or 365)
            else:
                rec.expiry_date = False

    @api.model_create_multi
    def create(self, vals_list):
        seq = self.env['ir.sequence']
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = seq.next_by_code('pawcare.membership') or 'New'
        return super().create(vals_list)

    def action_activate(self):
        self.write({'state': 'active'})

    def action_cancel(self):
        self.write({'state': 'cancelled'})

    def action_use_consultation(self):
        for rec in self:
            limit = rec.package_id.included_consultations
            if limit != -1 and rec.consultations_used >= limit:
                raise UserError(_('All included consultations in %s have already been used.', rec.name))
            rec.consultations_used += 1

    def action_use_vaccination(self):
        for rec in self:
            if rec.vaccinations_used >= rec.package_id.included_vaccinations:
                raise UserError(_('All included vaccinations in %s have already been used.', rec.name))
            rec.vaccinations_used += 1

    def action_use_deworming(self):
        for rec in self:
            if rec.deworming_used >= rec.package_id.included_deworming:
                raise UserError(_('All included deworming doses in %s have already been used.', rec.name))
            rec.deworming_used += 1

    def action_use_grooming(self):
        for rec in self:
            if rec.grooming_used >= rec.package_id.included_grooming:
                raise UserError(_('All included grooming/bath sessions in %s have already been used.', rec.name))
            rec.grooming_used += 1

    def action_create_invoice(self):
        self.ensure_one()
        if self.invoice_id:
            return {
                'type': 'ir.actions.act_window',
                'res_model': 'account.move',
                'res_id': self.invoice_id.id,
                'view_mode': 'form',
            }
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner_id.id,
            'invoice_origin': self.name,
            'invoice_line_ids': [(0, 0, {
                'product_id': self.package_id.product_id.id,
                'name': f'{self.package_id.name} ({self.name})',
                'quantity': 1.0,
                'price_unit': self.package_id.price,
            })],
        })
        self.invoice_id = invoice.id
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'account.move',
            'res_id': invoice.id,
            'view_mode': 'form',
        }

    @api.model
    def _cron_check_membership_renewals(self):
        today = date.today()
        # Expire overdue memberships
        expired = self.search([('state', '=', 'active'), ('expiry_date', '<', today)])
        expired.write({'state': 'expired'})

        # Notify upcoming renewals (30 days before expiry)
        cutoff = today + timedelta(days=30)
        renewals = self.search([
            ('state', '=', 'active'),
            ('expiry_date', '<=', cutoff),
            ('renewal_reminder_sent', '=', False),
        ])
        for rec in renewals:
            rec.message_post(body=_(
                'Membership renewal reminder: %(plan)s for %(parent)s expires on %(date)s.',
                plan=rec.package_id.name,
                parent=rec.partner_id.name,
                date=rec.expiry_date,
            ))
            rec.renewal_reminder_sent = True
