# -*- coding: utf-8 -*-
from datetime import datetime, timedelta
import pytz
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError

# Deterministic multi-worker safe advisory lock namespaces
_LOCK_MEM_REDEEM = 0x504D5244  # 'PMRD'
_LOCK_MEM_RENEW = 0x504D524E   # 'PMRN'
_LOCK_MEM_INV = 0x504D494E     # 'PMIN'


def _local_today_for_env(env):
    tz_name = env.user.tz or env.context.get('tz') or 'Asia/Kolkata'
    try:
        tz = pytz.timezone(tz_name)
    except Exception:
        tz = pytz.timezone('Asia/Kolkata')
    return datetime.now(tz).date()


class PawcareServicePackage(models.Model):
    _name = 'pawcare.service.package'
    _description = 'PawCare Service Package / Membership Plan'
    _inherit = ['mail.thread']
    _order = 'price asc'

    name = fields.Char(string='Package Name', required=True, tracking=True)
    category = fields.Selection(
        [
            ('veterinary', 'Veterinary'),
            ('vaccination', 'Vaccination'),
            ('grooming', 'Grooming'),
            ('wellness', 'Wellness'),
            ('combined', 'Combined Care'),
        ],
        string='Category',
        default='combined',
        required=True,
        tracking=True,
        index=True,
    )
    billing_type = fields.Selection(
        [
            ('fixed', 'Fixed-Duration Package'),
            ('recurring', 'Recurring Membership'),
        ],
        string='Package Type',
        default='fixed',
        required=True,
        tracking=True,
    )
    product_id = fields.Many2one('product.product', string='Linked Service Product', required=True)
    price = fields.Float(string='Package Price (INR)', required=True, tracking=True)
    duration_days = fields.Integer(string='Validity (Days)', default=365, required=True, tracking=True)
    included_consultations = fields.Integer(string='Included Consultations', default=0, help='-1 for unlimited', tracking=True)
    included_vaccinations = fields.Integer(string='Included Vaccinations', default=0, tracking=True)
    included_deworming = fields.Integer(string='Included Deworming', default=0, tracking=True)
    included_grooming = fields.Integer(string='Included Baths / Grooming', default=0, tracking=True)
    included_boarding_nights = fields.Integer(string='Included Boarding Nights', default=0, tracking=True)
    pharmacy_discount_pct = fields.Float(string='Pharmacy Discount (%)', default=0.0, tracking=True)
    allow_duplicate_active = fields.Boolean(string='Allow Duplicate Active Memberships', default=False)
    allow_pause = fields.Boolean(string='Allow Pause', default=True)
    max_pause_days = fields.Integer(string='Max Pause Days', default=30)
    usage_limits_note = fields.Char(string='Usage Rules / Limits')
    terms_conditions = fields.Text(string='Terms & Conditions')
    description = fields.Text(string='Included Benefits', tracking=True)
    active = fields.Boolean(default=True, tracking=True)

    @api.constrains(
        'price', 'duration_days', 'pharmacy_discount_pct', 'max_pause_days',
        'included_consultations', 'included_vaccinations', 'included_deworming',
        'included_grooming', 'included_boarding_nights',
    )
    def _check_positive_rules(self):
        for rec in self:
            if rec.price < 0:
                raise ValidationError(_('Package price cannot be negative.'))
            if rec.duration_days <= 0:
                raise ValidationError(_('Package validity duration must be greater than zero days.'))
            if rec.pharmacy_discount_pct < 0 or rec.pharmacy_discount_pct > 100:
                raise ValidationError(_('Pharmacy discount percentage must be between 0 and 100.'))
            if (rec.max_pause_days or 0) < 0:
                raise ValidationError(_('Max pause days cannot be negative.'))
            if rec.included_consultations < -1:
                raise ValidationError(_('Included consultations must be 0 or greater (or -1 for unlimited).'))
            for fname, label in (
                ('included_vaccinations', 'vaccinations'),
                ('included_deworming', 'deworming'),
                ('included_grooming', 'grooming'),
                ('included_boarding_nights', 'boarding nights'),
            ):
                if (getattr(rec, fname) or 0) < 0:
                    raise ValidationError(_('Included %s cannot be negative.', label))


class PawcareMembershipRedemption(models.Model):
    _name = 'pawcare.membership.redemption'
    _description = 'PawCare Membership Service Redemption History'
    _order = 'service_date desc, id desc'

    membership_id = fields.Many2one('pawcare.membership', string='Membership', required=True, ondelete='cascade', index=True)
    partner_id = fields.Many2one(related='membership_id.partner_id', store=True, readonly=True)
    pet_id = fields.Many2one('pawcare.pet', string='Pet')
    service_type = fields.Selection(
        [
            ('consultation', 'Consultation'),
            ('vaccination', 'Vaccination'),
            ('deworming', 'Deworming'),
            ('grooming', 'Grooming'),
            ('boarding', 'Boarding'),
        ],
        string='Service Type',
        required=True,
        index=True,
    )
    service_date = fields.Date(string='Service Date', default=fields.Date.context_today, required=True)
    staff_name = fields.Char(string='Staff Member')
    staff_user_id = fields.Many2one('res.users', string='Recorded By', default=lambda self: self.env.user, readonly=True)
    remaining_after = fields.Integer(string='Remaining Balance After', readonly=True)
    is_override = fields.Boolean(string='Manager Override', default=False, readonly=True)
    override_reason = fields.Char(string='Override Reason')
    reference = fields.Char(string='Linked Service Ref')
    notes = fields.Char(string='Notes')


class PawcareMembership(models.Model):
    _name = 'pawcare.membership'
    _description = 'Customer Wellness Membership / Package'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'start_date desc, id desc'

    name = fields.Char(string='Membership Ref', readonly=True, copy=False, default='New', index=True)
    partner_id = fields.Many2one('res.partner', string='Pet Parent', required=True, tracking=True, index=True)
    pet_id = fields.Many2one('pawcare.pet', string='Linked Pet', tracking=True)
    package_id = fields.Many2one('pawcare.service.package', string='Package / Plan', required=True, tracking=True)
    purchase_date = fields.Date(string='Purchase Date', default=fields.Date.context_today, required=True)
    start_date = fields.Date(string='Start Date', default=fields.Date.context_today, required=True, tracking=True)
    expiry_date = fields.Date(string='Expiry Date', compute='_compute_expiry_date', store=True, tracking=True)
    total_price = fields.Float(string='Total Price (INR)', tracking=True)

    # Historical package term snapshots — edits to package do NOT silently alter sold memberships
    terms_locked = fields.Boolean(string='Terms Snapshotted', default=False, readonly=True, copy=False)
    snapshot_duration_days = fields.Integer(string='Snapshotted Validity (Days)', readonly=True, copy=False)
    snapshot_included_consultations = fields.Integer(string='Snapshotted Consultations', readonly=True, copy=False)
    snapshot_included_vaccinations = fields.Integer(string='Snapshotted Vaccinations', readonly=True, copy=False)
    snapshot_included_deworming = fields.Integer(string='Snapshotted Deworming', readonly=True, copy=False)
    snapshot_included_grooming = fields.Integer(string='Snapshotted Grooming', readonly=True, copy=False)
    snapshot_included_boarding_nights = fields.Integer(string='Snapshotted Boarding Nights', readonly=True, copy=False)
    snapshot_pharmacy_discount_pct = fields.Float(string='Snapshotted Rx Discount (%)', readonly=True, copy=False)
    snapshot_allow_pause = fields.Boolean(string='Snapshotted Allow Pause', default=True, readonly=True, copy=False)

    consultations_used = fields.Integer(string='Consultations Used', default=0)
    vaccinations_used = fields.Integer(string='Vaccinations Used', default=0)
    deworming_used = fields.Integer(string='Deworming Used', default=0)
    grooming_used = fields.Integer(string='Baths / Grooming Used', default=0)
    boarding_used = fields.Integer(string='Boarding Nights Used', default=0)
    pharmacy_discount_pct = fields.Float(string='Pharmacy Discount (%)', compute='_compute_effective_discount', store=False)
    invoice_id = fields.Many2one('account.move', string='Invoice', readonly=True, copy=False)
    payment_status = fields.Selection(
        [
            ('no_invoice', 'Not Invoiced'),
            ('unpaid', 'Unpaid'),
            ('partial', 'Partially Paid'),
            ('paid', 'Paid'),
        ],
        string='Payment Status',
        compute='_compute_payment_status',
        store=False,
    )
    redemption_ids = fields.One2many('pawcare.membership.redemption', 'membership_id', string='Redemption History')
    renewed_from_id = fields.Many2one('pawcare.membership', string='Renewed From', readonly=True, copy=False)
    renewal_count = fields.Integer(string='Renewal Count', default=0, readonly=True)
    pause_date = fields.Date(string='Paused On', readonly=True)
    pause_reason = fields.Char(string='Pause Reason', tracking=True)
    cancel_reason = fields.Char(string='Cancellation Reason', tracking=True)
    is_renewal_due = fields.Boolean(string='Renewal Due', compute='_compute_is_renewal_due')
    total_credits = fields.Integer(string='Total Fixed Credits', compute='_compute_credits_summary')
    remaining_credits = fields.Integer(string='Remaining Fixed Credits', compute='_compute_credits_summary')
    has_unlimited_consults = fields.Boolean(compute='_compute_credits_summary')
    state = fields.Selection(
        [
            ('draft', 'Pending'),
            ('active', 'Active'),
            ('paused', 'Paused'),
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

    def _is_manager_user(self):
        user = self.env.user
        return (
            self.env.su
            or user.has_group('pawcare_core.group_pawcare_admin')
            or user.has_group('pawcare_core.group_pawcare_manager')
        )

    def _can_operate_user(self):
        return (
            self._is_manager_user()
            or self.env.user.has_group('pawcare_core.group_pawcare_front_desk')
        )

    def _eff_term(self, field_name):
        """Read snapshotted historical entitlement if locked, otherwise fallback to package_id."""
        self.ensure_one()
        snap_name = f'snapshot_{field_name}'
        if self.terms_locked:
            return getattr(self, snap_name)
        return getattr(self.package_id, field_name) if self.package_id else 0

    def _compute_effective_discount(self):
        for rec in self:
            rec.pharmacy_discount_pct = float(rec._eff_term('pharmacy_discount_pct') or 0.0)

    @api.depends('start_date', 'package_id.duration_days', 'terms_locked', 'snapshot_duration_days')
    def _compute_expiry_date(self):
        for rec in self:
            if rec.start_date and (rec.terms_locked or rec.package_id):
                days = rec._eff_term('duration_days') or 365
                rec.expiry_date = rec.start_date + timedelta(days=days)
            else:
                rec.expiry_date = False

    def _compute_payment_status(self):
        for rec in self:
            inv = rec.invoice_id
            if not inv or inv.state == 'cancel':
                rec.payment_status = 'no_invoice'
            elif inv.payment_state in ('paid', 'in_payment'):
                rec.payment_status = 'paid'
            elif inv.payment_state == 'partial':
                rec.payment_status = 'partial'
            else:
                rec.payment_status = 'unpaid'

    def _compute_is_renewal_due(self):
        raw_days = self.env['ir.config_parameter'].sudo().get_param('pawcare.membership_reminder_days', 30)
        try:
            days = max(int(raw_days), 0)
        except (ValueError, TypeError):
            days = 30
        today = _local_today_for_env(self.env)
        cutoff = today + timedelta(days=days)
        for rec in self:
            rec.is_renewal_due = bool(
                rec.state == 'active' and rec.expiry_date and today <= rec.expiry_date <= cutoff
            )

    def _compute_credits_summary(self):
        for rec in self:
            if not rec.package_id and not rec.terms_locked:
                rec.total_credits = 0
                rec.remaining_credits = 0
                rec.has_unlimited_consults = False
                continue
            inc_c = rec._eff_term('included_consultations') or 0
            inc_v = rec._eff_term('included_vaccinations') or 0
            inc_d = rec._eff_term('included_deworming') or 0
            inc_g = rec._eff_term('included_grooming') or 0
            inc_b = rec._eff_term('included_boarding_nights') or 0

            unlim = inc_c == -1
            rec.has_unlimited_consults = unlim
            tot_c = 0 if unlim else max(inc_c, 0)
            rem_c = 0 if unlim else max(tot_c - rec.consultations_used, 0)
            tot = tot_c + max(inc_v, 0) + max(inc_d, 0) + max(inc_g, 0) + max(inc_b, 0)
            rem = (
                rem_c
                + max(inc_v - rec.vaccinations_used, 0)
                + max(inc_d - rec.deworming_used, 0)
                + max(inc_g - rec.grooming_used, 0)
                + max(inc_b - rec.boarding_used, 0)
            )
            rec.total_credits = tot
            rec.remaining_credits = rem

    @api.constrains('partner_id', 'pet_id')
    def _check_pet_parent_match(self):
        for rec in self:
            if rec.pet_id and rec.pet_id.partner_id != rec.partner_id:
                raise ValidationError(_(
                    'Selected pet %(pet)s belongs to %(owner)s, not %(parent)s.',
                    pet=rec.pet_id.name,
                    owner=rec.pet_id.partner_id.name,
                    parent=rec.partner_id.name,
                ))

    @api.constrains('partner_id', 'pet_id', 'package_id', 'state')
    def _check_duplicate_active(self):
        for rec in self:
            if rec.state == 'active' and rec.package_id and not rec.package_id.allow_duplicate_active:
                domain = [
                    ('id', '!=', rec.id),
                    ('partner_id', '=', rec.partner_id.id),
                    ('package_id', '=', rec.package_id.id),
                    ('state', '=', 'active'),
                ]
                if rec.pet_id:
                    domain.append(('pet_id', '=', rec.pet_id.id))
                dup = self.search(domain, limit=1)
                if dup:
                    raise ValidationError(_(
                        'Duplicate active membership blocked: %(ref)s is already active for %(parent)s on %(pkg)s.',
                        ref=dup.name,
                        parent=rec.partner_id.name,
                        pkg=rec.package_id.name,
                    ))

    @api.model_create_multi
    def create(self, vals_list):
        seq = self.env['ir.sequence']
        Package = self.env['pawcare.service.package']
        for vals in vals_list:
            if not self.env.su and not self._can_operate_user():
                raise AccessError(_('Only Front Desk or Clinic Managers can create memberships.'))
            if vals.get('name', 'New') == 'New':
                vals['name'] = seq.next_by_code('pawcare.membership') or 'New'
            if vals.get('package_id'):
                pkg = Package.browse(vals['package_id']).exists()
                if pkg:
                    if 'total_price' not in vals or (not self._is_manager_user() and vals.get('total_price') != pkg.price):
                        vals['total_price'] = pkg.price or 0.0
                    # Snapshot historical package terms on sale
                    vals.setdefault('terms_locked', True)
                    vals.setdefault('snapshot_duration_days', pkg.duration_days or 365)
                    vals.setdefault('snapshot_included_consultations', pkg.included_consultations)
                    vals.setdefault('snapshot_included_vaccinations', pkg.included_vaccinations)
                    vals.setdefault('snapshot_included_deworming', pkg.included_deworming)
                    vals.setdefault('snapshot_included_grooming', pkg.included_grooming)
                    vals.setdefault('snapshot_included_boarding_nights', pkg.included_boarding_nights)
                    vals.setdefault('snapshot_pharmacy_discount_pct', pkg.pharmacy_discount_pct)
                    vals.setdefault('snapshot_allow_pause', bool(pkg.allow_pause))
        records = super().create(vals_list)
        for rec in records:
            rec.message_post(body=_(
                'Membership %(ref)s created for %(parent)s (Package: %(pkg)s).',
                ref=rec.name, parent=rec.partner_id.name, pkg=rec.package_id.name,
            ))
        return records

    def unlink(self):
        if not (self.env.su or self.env.user.has_group('pawcare_core.group_pawcare_admin')):
            for rec in self:
                if rec.state in ('active', 'paused', 'expired') or rec.invoice_id:
                    raise UserError(_('Active, expired, or invoiced membership %s cannot be deleted.', rec.name))
        return super().unlink()

    def action_activate(self):
        if not self._can_operate_user():
            raise AccessError(_('Only Front Desk or Clinic Managers can activate memberships.'))
        for rec in self:
            if rec.state != 'draft':
                raise UserError(_('Only pending (draft) memberships can be activated (current: %s).', rec.state))
            rec.write({'state': 'active', 'pause_date': False})
            rec.message_post(body=_('Membership activated by %s.', self.env.user.name))

    def action_pause(self, reason=''):
        if not self._can_operate_user():
            raise AccessError(_('Only Front Desk or Clinic Managers can pause memberships.'))
        for rec in self:
            if rec.state != 'active':
                raise UserError(_('Only active memberships can be paused.'))
            allow_pause = rec._eff_term('allow_pause')
            if not allow_pause:
                raise UserError(_('Package "%s" does not allow pausing under its policy.', rec.package_id.name))
            rec.write({
                'state': 'paused',
                'pause_date': _local_today_for_env(self.env),
                'pause_reason': (reason or '').strip() or 'Paused by staff',
            })
            rec.message_post(body=_('Membership paused by %(user)s. Reason: %(reason)s', user=self.env.user.name, reason=rec.pause_reason))

    def action_resume(self):
        if not self._can_operate_user():
            raise AccessError(_('Only Front Desk or Clinic Managers can resume memberships.'))
        for rec in self:
            if rec.state != 'paused':
                raise UserError(_('Only paused memberships can be resumed.'))
            rec.write({'state': 'active', 'pause_date': False})
            rec.message_post(body=_('Membership resumed by %s.', self.env.user.name))

    def action_cancel(self, reason=''):
        if not self._can_operate_user():
            raise AccessError(_('Only Front Desk or Clinic Managers can cancel memberships.'))
        for rec in self:
            if rec.state in ('expired', 'cancelled'):
                raise UserError(_('Cannot cancel a membership that is already %s.', rec.state))
            clean_reason = (reason or '').strip()
            rec.write({
                'state': 'cancelled',
                'cancel_reason': clean_reason or 'Cancelled by staff',
            })
            rec.message_post(body=_('Membership cancelled by %(user)s. Reason: %(reason)s', user=self.env.user.name, reason=rec.cancel_reason))

    def action_renew(self, start_date=None):
        self.ensure_one()
        if not self._can_operate_user():
            raise AccessError(_('Only Front Desk or Clinic Managers can renew memberships.'))
        if self.state == 'cancelled':
            raise UserError(_('Cancelled memberships cannot be renewed. Create a new assignment instead.'))

        # Serialize concurrent renewal clicks
        self.env.cr.execute("SELECT pg_advisory_xact_lock(%s, %s)", (_LOCK_MEM_RENEW, self.id))
        existing_renewal = self.search([
            ('renewed_from_id', '=', self.id),
            ('state', '!=', 'cancelled'),
        ], limit=1)
        if existing_renewal:
            raise UserError(_('Membership %(ref)s has already been renewed into %(new_ref)s.', ref=self.name, new_ref=existing_renewal.name))

        today = _local_today_for_env(self.env)
        new_start = fields.Date.to_date(start_date) if start_date else max(
            today,
            (self.expiry_date + timedelta(days=1)) if self.expiry_date else today,
        )
        new_mem = self.create({
            'partner_id': self.partner_id.id,
            'pet_id': self.pet_id.id if self.pet_id else False,
            'package_id': self.package_id.id,
            'purchase_date': today,
            'start_date': new_start,
            'total_price': self.package_id.price,
            'renewed_from_id': self.id,
            'renewal_count': self.renewal_count + 1,
            'state': 'draft' if (self.state == 'active' and self.expiry_date and new_start > today) else 'active',
        })
        self.message_post(body=_(
            'Renewed into new membership %(new_ref)s starting %(date)s by %(user)s.',
            new_ref=new_mem.name, date=new_start, user=self.env.user.name,
        ))
        return new_mem

    def action_redeem_service(self, service_type, pet_id=False, staff_name='', notes='', reference='', override=False, override_reason='', service_date=None):
        self.ensure_one()
        if not self._can_operate_user():
            raise AccessError(_('Only authorized clinic staff can redeem membership credits.'))
        map_fields = {
            'consultation': ('included_consultations', 'consultations_used', 'consultations'),
            'vaccination': ('included_vaccinations', 'vaccinations_used', 'vaccinations'),
            'deworming': ('included_deworming', 'deworming_used', 'deworming doses'),
            'grooming': ('included_grooming', 'grooming_used', 'grooming sessions'),
            'boarding': ('included_boarding_nights', 'boarding_used', 'boarding nights'),
        }
        if service_type not in map_fields:
            raise ValidationError(_('Unsupported service type: %s', service_type))

        # Concurrency-safe credit redemption lock
        self.env.cr.execute("SELECT pg_advisory_xact_lock(%s, %s)", (_LOCK_MEM_REDEEM, self.id))
        self.invalidate_recordset(['consultations_used', 'vaccinations_used', 'deworming_used', 'grooming_used', 'boarding_used', 'state'])

        clean_ref = (reference or '').strip()
        if clean_ref:
            dup_ref = self.env['pawcare.membership.redemption'].search([
                ('membership_id', '=', self.id),
                ('service_type', '=', service_type),
                ('reference', '=', clean_ref),
            ], limit=1)
            if dup_ref:
                raise ValidationError(_('Duplicate redemption blocked: reference "%s" was already redeemed.', clean_ref))

        inc_f, used_f, label = map_fields[service_type]
        sdate = fields.Date.to_date(service_date) if service_date else _local_today_for_env(self.env)

        outside_validity = (
            self.state != 'active'
            or (self.start_date and sdate < self.start_date)
            or (self.expiry_date and sdate > self.expiry_date)
        )
        # Use snapshotted historical entitlement (never altered by later package edits)
        limit = self._eff_term(inc_f) or 0
        used = getattr(self, used_f)
        over_balance = (limit != -1 and used >= limit)

        if outside_validity or over_balance:
            if not override:
                if outside_validity:
                    raise UserError(_('Membership %s is not active or service date is outside validity period.', self.name))
                raise UserError(_('All included %(label)s in %(ref)s have already been used.', label=label, ref=self.name))
            if not self._is_manager_user():
                raise AccessError(_('Manager authorization is required to override membership validity or credit limits.'))
            if not (override_reason or '').strip():
                raise ValidationError(_('Override reason is required for manager override.'))

        new_used = used + 1
        setattr(self, used_f, new_used)
        remaining_after = -1 if limit == -1 else max(limit - new_used, 0)
        redemption = self.env['pawcare.membership.redemption'].create({
            'membership_id': self.id,
            'pet_id': int(pet_id) if pet_id else (self.pet_id.id if self.pet_id else False),
            'service_type': service_type,
            'service_date': sdate,
            'staff_name': (staff_name or self.env.user.name).strip(),
            'remaining_after': remaining_after,
            'is_override': bool(override and (outside_validity or over_balance)),
            'override_reason': (override_reason or '').strip() if override else False,
            'reference': clean_ref or False,
            'notes': (notes or '').strip() or False,
        })
        msg = _('Redeemed 1 %(label)s on %(date)s (remaining: %(rem)s).', label=label, date=sdate, rem='Unlimited' if remaining_after == -1 else remaining_after)
        if redemption.is_override:
            msg += _(' [MANAGER OVERRIDE: %s]', redemption.override_reason)
        self.message_post(body=msg)
        return redemption

    def action_use_consultation(self):
        for rec in self:
            rec.action_redeem_service('consultation')

    def action_use_vaccination(self):
        for rec in self:
            rec.action_redeem_service('vaccination')

    def action_use_deworming(self):
        for rec in self:
            rec.action_redeem_service('deworming')

    def action_use_grooming(self):
        for rec in self:
            rec.action_redeem_service('grooming')

    def action_create_invoice(self):
        self.ensure_one()
        if not self._can_operate_user():
            raise AccessError(_('Only Front Desk or Clinic Managers can generate membership invoices.'))
        if self.state == 'cancelled':
            raise UserError(_('Cannot generate an invoice for a cancelled membership.'))

        # Prevent duplicate invoices under concurrent clicks
        self.env.cr.execute("SELECT pg_advisory_xact_lock(%s, %s)", (_LOCK_MEM_INV, self.id))
        self.invalidate_recordset(['invoice_id'])
        if self.invoice_id:
            return {
                'type': 'ir.actions.act_window',
                'res_model': 'account.move',
                'res_id': self.invoice_id.id,
                'view_mode': 'form',
            }

        unit_price = self.total_price if self.total_price is not None and self.total_price > 0 else self.package_id.price
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner_id.id,
            'invoice_origin': self.name,
            'invoice_line_ids': [(0, 0, {
                'product_id': self.package_id.product_id.id,
                'name': f'{self.package_id.name} ({self.name})',
                'quantity': 1.0,
                'price_unit': unit_price,
            })],
        })
        self.invoice_id = invoice.id
        self.message_post(body=_('Invoice %(inv)s created for membership %(ref)s.', inv=invoice.name or 'Draft', ref=self.name))
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'account.move',
            'res_id': invoice.id,
            'view_mode': 'form',
        }

    @api.model
    def _cron_check_membership_renewals(self):
        today = _local_today_for_env(self.env)
        expired = self.search([('state', '=', 'active'), ('expiry_date', '<', today)])
        expired.write({'state': 'expired'})

        raw_days = self.env['ir.config_parameter'].sudo().get_param('pawcare.membership_reminder_days', 30)
        try:
            days = max(int(raw_days), 0)
        except (ValueError, TypeError):
            days = 30
        cutoff = today + timedelta(days=days)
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
