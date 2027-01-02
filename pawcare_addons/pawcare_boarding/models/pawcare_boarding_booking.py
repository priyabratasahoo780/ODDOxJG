# -*- coding: utf-8 -*-
from datetime import datetime, timedelta
import pytz
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError

# Deterministic multi-worker safe PostgreSQL advisory lock namespaces
_LOCK_KENNEL = 0x504B454E     # 'PKEN'
_LOCK_BOARD_INV = 0x5042494E  # 'PBIN'

ALLOWED_BOOKING_TRANSITIONS = {
    'draft': {'reserved', 'confirmed', 'cancelled'},
    'reserved': {'confirmed', 'checked_in', 'cancelled'},
    'confirmed': {'checked_in', 'cancelled'},
    'checked_in': {'checked_out'},
    'checked_out': set(),
    'cancelled': set(),
}


class PawcareBoardingBooking(models.Model):
    _name = 'pawcare.boarding.booking'
    _description = 'Pet Boarding Reservation'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'check_in_date desc'

    _FINANCE_FIELDS = frozenset({'nightly_rate', 'advance_override', 'advance_override_reason', 'partner_id', 'pet_id'})
    _LOCKED_AFTER_FINAL = frozenset({
        'pet_id',
        'partner_id',
        'kennel_id',
        'caretaker_id',
        'check_in_date',
        'check_out_date',
        'nightly_rate',
        'medication_instructions',
    })

    name = fields.Char(string='Boarding Ref', readonly=True, copy=False, default='New', index=True)
    pet_id = fields.Many2one('pawcare.pet', string='Pet', required=True, tracking=True, index=True)
    pet_species = fields.Selection(related='pet_id.species', string='Species', readonly=True)
    partner_id = fields.Many2one('res.partner', string='Pet Parent', required=True, tracking=True, index=True)
    kennel_id = fields.Many2one('pawcare.kennel', string='Kennel', required=True, tracking=True, index=True)
    caretaker_id = fields.Many2one('pawcare.staff', string='Assigned Caretaker', domain=[('role', '=', 'caretaker')], tracking=True)
    check_in_date = fields.Date(string='Check-In Date', required=True, default=fields.Date.context_today, tracking=True, index=True)
    check_out_date = fields.Date(string='Check-Out Date', required=True, tracking=True, index=True)
    actual_check_out_at = fields.Datetime(string='Actual Check-Out At', readonly=True, copy=False)
    nights = fields.Integer(string='Billable Nights', compute='_compute_charges', store=True)
    nightly_rate = fields.Float(
        string='Nightly Rate (INR)',
        default=lambda self: float(self.env['ir.config_parameter'].sudo().get_param('pawcare.boarding_nightly_rate', 900.0)),
    )
    total_amount = fields.Float(string='Total Boarding Charge', compute='_compute_charges', store=True)
    advance_required = fields.Float(string='50% Advance Required', compute='_compute_charges', store=True)
    paid_amount = fields.Float(string='Paid Amount', compute='_compute_payment_status')
    outstanding_amount = fields.Float(string='Outstanding Balance', compute='_compute_payment_status')
    special_diet = fields.Text(string='Special Diet Instructions')
    medication_instructions = fields.Text(string='Medication Instructions', tracking=True)
    invoice_id = fields.Many2one('account.move', string='Invoice', readonly=True, copy=False)
    task_ids = fields.One2many('pawcare.boarding.task', 'booking_id', string='Daily Care Checklist')
    state = fields.Selection(
        [
            ('draft', 'Enquiry'),
            ('reserved', 'Reserved'),
            ('confirmed', 'Confirmed'),
            ('checked_in', 'Checked In'),
            ('checked_out', 'Checked Out'),
            ('cancelled', 'Cancelled'),
        ],
        string='Status',
        default='draft',
        required=True,
        tracking=True,
        index=True,
    )
    emergency_contact = fields.Char(string='Emergency Contact')
    advance_override = fields.Boolean(string='Manager Advance Override', default=False, tracking=True)
    advance_override_reason = fields.Char(string='Advance Override Reason', tracking=True)
    advance_override_by_id = fields.Many2one('res.users', string='Override Approved By', readonly=True, copy=False)
    health_log_ids = fields.One2many('pawcare.boarding.health.log', 'booking_id', string='Health Updates')
    photo_ids = fields.One2many('pawcare.boarding.photo', 'booking_id', string='Daily Photos')
    reminder_sent = fields.Boolean(string='Check-In Reminder Sent', default=False)
    checkout_reminder_sent = fields.Boolean(string='Check-Out Reminder Sent', default=False)
    notes = fields.Text(string='Notes')
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company)

    def _local_today(self):
        tz_name = self.env.user.tz or self.env.context.get('tz') or 'Asia/Kolkata'
        try:
            tz = pytz.timezone(tz_name)
        except Exception:
            tz = pytz.timezone('Asia/Kolkata')
        return datetime.now(tz).date()

    def _is_manager_or_admin(self):
        user = self.env.user
        return (
            self.env.su
            or user.has_group('pawcare_core.group_pawcare_admin')
            or user.has_group('pawcare_core.group_pawcare_manager')
        )

    def _can_manage_bookings(self):
        return (
            self._is_manager_or_admin()
            or self.env.user.has_group('pawcare_core.group_pawcare_front_desk')
        )

    def _can_modify_meds(self):
        return (
            self._is_manager_or_admin()
            or self.env.user.has_group('pawcare_core.group_pawcare_vet')
        )

    @api.onchange('pet_id')
    def _onchange_pet_id(self):
        if self.pet_id:
            self.partner_id = self.pet_id.partner_id
            if not self.special_diet and self.pet_id.dietary_requirements:
                self.special_diet = self.pet_id.dietary_requirements

    @api.depends('check_in_date', 'check_out_date', 'nightly_rate')
    def _compute_charges(self):
        pct = float(self.env['ir.config_parameter'].sudo().get_param('pawcare.boarding_advance_pct', 50.0))
        for rec in self:
            if rec.check_in_date and rec.check_out_date:
                diff = (rec.check_out_date - rec.check_in_date).days
                rec.nights = max(diff, 0)
            else:
                rec.nights = 0
            rec.total_amount = round(rec.nights * max(rec.nightly_rate or 0.0, 0.0), 2)
            rec.advance_required = round(rec.total_amount * (pct / 100.0), 2)

    def _compute_payment_status(self):
        for rec in self:
            if rec.invoice_id and rec.invoice_id.state == 'posted':
                rec.outstanding_amount = rec.invoice_id.amount_residual
                rec.paid_amount = rec.invoice_id.amount_total - rec.invoice_id.amount_residual
            else:
                rec.paid_amount = 0.0
                rec.outstanding_amount = rec.total_amount

    def _sync_kennel_release(self, kennel):
        """Release kennel to available ONLY when no other active booking holds it."""
        if not kennel or kennel.status not in ('reserved', 'occupied'):
            return
        active_other = self.search_count([
            ('kennel_id', '=', kennel.id),
            ('state', 'in', ('checked_in', 'confirmed', 'reserved')),
        ])
        if active_other:
            has_checked_in = self.search_count([
                ('kennel_id', '=', kennel.id),
                ('state', '=', 'checked_in'),
            ])
            kennel.sudo().write({'status': 'occupied' if has_checked_in else 'reserved'})
        else:
            kennel.sudo().write({'status': 'available'})

    @api.constrains('pet_id', 'kennel_id', 'check_in_date', 'check_out_date', 'nightly_rate', 'state')
    def _check_boarding_rules(self):
        for rec in self:
            if rec.state == 'cancelled':
                continue
            if (rec.nightly_rate or 0.0) <= 0:
                raise ValidationError(_('Nightly boarding rate must be greater than zero.'))
            if rec.check_in_date and rec.check_out_date and rec.check_out_date <= rec.check_in_date:
                raise ValidationError(_('Check-out date must be after check-in date.'))
            if not rec.kennel_id.active:
                raise ValidationError(_('Kennel %s is archived and cannot be booked.', rec.kennel_id.name))
            # Species-to-kennel compatibility
            if rec.pet_id.species == 'dog' and rec.kennel_id.kennel_type != 'dog':
                raise ValidationError(_('Dogs must be assigned to a Dog Kennel (not %s).', rec.kennel_id.name))
            if rec.pet_id.species == 'cat' and rec.kennel_id.kennel_type != 'cat':
                raise ValidationError(_('Cats must be assigned to a Cat Kennel (not %s).', rec.kennel_id.name))
            if rec.kennel_id.status == 'maintenance':
                raise ValidationError(_('Kennel %s is currently under maintenance.', rec.kennel_id.name))
            if rec.state in ('reserved', 'confirmed') and rec.kennel_id.status == 'cleaning':
                raise ValidationError(_('Kennel %s is currently being cleaned and cannot accept reservations yet.', rec.kennel_id.name))
            if rec.caretaker_id and (rec.caretaker_id.role != 'caretaker' or not rec.caretaker_id.active):
                raise ValidationError(_('Assigned staff member %s must be an active boarding caretaker.', rec.caretaker_id.name))

            # Deterministic multi-worker concurrency-safe overlap check
            self.env.cr.execute(
                "SELECT pg_advisory_xact_lock(%s, %s)",
                (_LOCK_KENNEL, rec.kennel_id.id or 0),
            )
            overlap = self.search([
                ('id', '!=', rec.id),
                ('kennel_id', '=', rec.kennel_id.id),
                ('state', 'in', ('reserved', 'confirmed', 'checked_in')),
                ('check_in_date', '<', rec.check_out_date),
                ('check_out_date', '>', rec.check_in_date),
            ], limit=1)
            if overlap:
                raise ValidationError(_(
                    'Kennel conflict: %s is already booked by %s (%s to %s).',
                    rec.kennel_id.name,
                    overlap.name,
                    overlap.check_in_date,
                    overlap.check_out_date,
                ))

    @api.model_create_multi
    def create(self, vals_list):
        seq = self.env['ir.sequence']
        for vals in vals_list:
            if not self.env.su and not self._can_manage_bookings():
                raise AccessError(_('Only Front Desk or Clinic Managers can create boarding bookings.'))
            if vals.get('advance_override') and not self._is_manager_or_admin():
                raise AccessError(_('Only Clinic Managers or Admins can approve an advance payment override.'))
            if vals.get('advance_override'):
                vals['advance_override_by_id'] = self.env.user.id
            if vals.get('name', 'New') == 'New':
                vals['name'] = seq.next_by_code('pawcare.boarding.booking') or 'New'
            if vals.get('pet_id'):
                pet = self.env['pawcare.pet'].browse(vals['pet_id']).exists()
                if pet:
                    vals['partner_id'] = pet.partner_id.id
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su:
            if vals.get('advance_override') and not self._is_manager_or_admin():
                raise AccessError(_('Only Clinic Managers or Admins can approve an advance payment override.'))
            if 'nightly_rate' in vals and not self._is_manager_or_admin():
                configured = float(self.env['ir.config_parameter'].sudo().get_param('pawcare.boarding_nightly_rate', 900.0))
                if abs(float(vals['nightly_rate'] or 0.0) - configured) > 0.01:
                    raise AccessError(_('Only Clinic Managers or Admins can override the configured boarding nightly rate.'))
            if not self._can_manage_bookings():
                forbidden_for_caretaker = self._FINANCE_FIELDS.union({'kennel_id', 'check_in_date', 'check_out_date', 'state', 'caretaker_id'})
                if forbidden_for_caretaker.intersection(vals.keys()):
                    raise AccessError(_('You are not authorized to modify boarding reservation, kennel, or financial fields.'))
            if 'medication_instructions' in vals:
                for rec in self:
                    if rec.state in ('checked_in', 'checked_out', 'cancelled') and not self._can_modify_meds():
                        raise AccessError(_('Medication instructions on active/closed stays can only be updated by Veterinarians or Managers.'))

            if 'state' in vals:
                target = vals['state']
                for rec in self:
                    if rec.state != target and target not in ALLOWED_BOOKING_TRANSITIONS.get(rec.state, set()):
                        raise UserError(_(
                            'Invalid boarding status transition from %(src)s to %(dst)s on %(ref)s.',
                            src=rec.state,
                            dst=target,
                            ref=rec.name,
                        ))

            locked_hit = self._LOCKED_AFTER_FINAL.intersection(vals.keys())
            for rec in self:
                if rec.state in ('checked_out', 'cancelled') and locked_hit:
                    raise UserError(_('Boarding booking %s is %s and locked against edits.', rec.name, rec.state))

        if vals.get('pet_id'):
            pet = self.env['pawcare.pet'].browse(vals['pet_id']).exists()
            if pet:
                vals = dict(vals)
                vals['partner_id'] = pet.partner_id.id
        if vals.get('advance_override') and 'advance_override_by_id' not in vals:
            vals = dict(vals)
            vals['advance_override_by_id'] = self.env.user.id

        res = super().write(vals)
        if vals.get('advance_override'):
            for rec in self:
                reason = rec.advance_override_reason or 'Approved by manager'
                rec.message_post(body=_('Manager advance override approved by %(user)s. Reason: %(reason)s', user=self.env.user.name, reason=reason))
        return res

    def unlink(self):
        if not (self.env.su or self.env.user.has_group('pawcare_core.group_pawcare_admin')):
            for rec in self:
                if rec.state in ('checked_in', 'checked_out') or rec.invoice_id:
                    raise UserError(_('Active, completed, or invoiced boarding booking %s cannot be deleted.', rec.name))
        return super().unlink()

    def action_reserve(self):
        if not self._can_manage_bookings():
            raise AccessError(_('Only Front Desk or Clinic Managers can reserve kennels.'))
        for rec in self:
            if rec.state not in ('draft', 'reserved'):
                raise UserError(_('Only enquiries can be moved to reserved.'))
            rec.state = 'reserved'
            if rec.kennel_id.status == 'available':
                rec.kennel_id.sudo().write({'status': 'reserved'})
            rec._generate_daily_tasks()

    def action_confirm(self):
        if not self._can_manage_bookings():
            raise AccessError(_('Only Front Desk or Clinic Managers can confirm boarding bookings.'))
        for rec in self:
            if rec.state not in ('draft', 'reserved'):
                raise UserError(_('Only draft or reserved bookings can be confirmed.'))
            if rec.paid_amount < rec.advance_required and not rec.advance_override:
                raise ValidationError(_(
                    '50%% advance payment (INR %.2f) is required before confirming. Record payment on invoice or request Manager Override.',
                    rec.advance_required,
                ))
            rec.state = 'confirmed'
            if rec.kennel_id.status == 'available':
                rec.kennel_id.sudo().write({'status': 'reserved'})
            rec._generate_daily_tasks()
            rec.message_post(body=_('Boarding booking confirmed by %s.', self.env.user.name))

    def action_check_in(self):
        if not self._can_manage_bookings():
            raise AccessError(_('Only Front Desk or Clinic Managers can check in pets.'))
        for rec in self:
            if rec.state not in ('reserved', 'confirmed'):
                raise UserError(_('Only reserved or confirmed bookings can be checked in.'))
            rec.state = 'checked_in'
            rec.kennel_id.sudo().write({'status': 'occupied'})
            if not rec.task_ids:
                rec._generate_daily_tasks()
            rec.message_post(body=_('Pet checked in to %(kennel)s by %(user)s.', kennel=rec.kennel_id.name, user=self.env.user.name))

    def action_check_out(self):
        if not self._can_manage_bookings():
            raise AccessError(_('Only Front Desk or Clinic Managers can check out pets.'))
        for rec in self:
            if rec.state != 'checked_in':
                raise UserError(_('Only checked-in pets can be checked out.'))
            rec.write({
                'state': 'checked_out',
                'actual_check_out_at': fields.Datetime.now(),
            })
            rec.kennel_id.sudo().write({'status': 'cleaning'})
            rec.message_post(body=_('Pet checked out from %(kennel)s by %(user)s. Kennel moved to cleaning.', kennel=rec.kennel_id.name, user=self.env.user.name))

    def action_cancel(self):
        if not self._can_manage_bookings():
            raise AccessError(_('Only Front Desk or Clinic Managers can cancel boarding bookings.'))
        for rec in self:
            if rec.state == 'checked_out':
                raise UserError(_('Checked-out booking %s cannot be cancelled.', rec.name))
            old_kennel = rec.kennel_id
            rec.state = 'cancelled'
            rec._sync_kennel_release(old_kennel)
            rec.message_post(body=_('Boarding booking cancelled by %s.', self.env.user.name))

    def _generate_daily_tasks(self):
        Task = self.env['pawcare.boarding.task'].sudo()
        for rec in self:
            if rec.task_ids or not rec.check_in_date or not rec.check_out_date:
                continue
            current = rec.check_in_date
            while current < rec.check_out_date:
                vals = {
                    'booking_id': rec.id,
                    'task_date': current,
                    'caretaker_id': rec.caretaker_id.id or False,
                }
                if rec.pet_id.species != 'dog':
                    vals['morning_walk'] = True  # Walk checklist applies specifically to dogs
                Task.create(vals)
                current += timedelta(days=1)

    def action_create_invoice(self):
        self.ensure_one()
        if not self._can_manage_bookings():
            raise AccessError(_('Only Front Desk or Clinic Managers can generate boarding invoices.'))
        if self.state == 'cancelled':
            raise UserError(_('Cannot generate an invoice for a cancelled boarding booking.'))

        # Prevent duplicate invoice creation under concurrent clicks/requests
        self.env.cr.execute("SELECT pg_advisory_xact_lock(%s, %s)", (_LOCK_BOARD_INV, self.id))
        self.invalidate_recordset(['invoice_id'])
        if self.invoice_id:
            return {
                'type': 'ir.actions.act_window',
                'res_model': 'account.move',
                'res_id': self.invoice_id.id,
                'view_mode': 'form',
            }

        product = self.env.ref('pawcare_core.product_service_boarding', raise_if_not_found=False)
        if not product:
            raise UserError(_('Pet Boarding service product is not configured.'))
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner_id.id,
            'invoice_origin': self.name,
            'narration': _('50%% advance required at confirmation: INR %.2f', self.advance_required),
            'invoice_line_ids': [(0, 0, {
                'product_id': product.id,
                'name': f'Pet Boarding ({self.pet_id.name} - {self.kennel_id.name}, {self.check_in_date} to {self.check_out_date})',
                'quantity': float(self.nights or 1),
                'price_unit': self.nightly_rate or product.list_price,
            })],
        })
        super(PawcareBoardingBooking, self).write({'invoice_id': invoice.id})
        self.message_post(body=_('Boarding invoice %(inv)s generated by %(user)s.', inv=invoice.name or invoice.id, user=self.env.user.name))
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'account.move',
            'res_id': invoice.id,
            'view_mode': 'form',
        }

    @api.model
    def _cron_send_boarding_reminders(self):
        tomorrow = self._local_today() + timedelta(days=1)
        checkins = self.search([
            ('state', 'in', ('reserved', 'confirmed')),
            ('check_in_date', '=', tomorrow),
            ('reminder_sent', '=', False),
        ])
        for rec in checkins:
            rec.message_post(body=_('Boarding check-in reminder: %s arrives tomorrow (%s) for %s.', rec.pet_id.name, rec.check_in_date, rec.kennel_id.name))
            super(PawcareBoardingBooking, rec).write({'reminder_sent': True})

        checkouts = self.search([
            ('state', '=', 'checked_in'),
            ('check_out_date', '=', tomorrow),
            ('checkout_reminder_sent', '=', False),
        ])
        for rec in checkouts:
            rec.message_post(body=_('Boarding check-out reminder: %s checks out tomorrow (%s). Outstanding balance: INR %.2f.', rec.pet_id.name, rec.check_out_date, rec.outstanding_amount))
            super(PawcareBoardingBooking, rec).write({'checkout_reminder_sent': True})


class PawcareBoardingTask(models.Model):
    _name = 'pawcare.boarding.task'
    _description = 'Daily Boarding Care Checklist'
    _order = 'task_date asc'

    booking_id = fields.Many2one('pawcare.boarding.booking', string='Boarding Booking', required=True, ondelete='cascade')
    pet_id = fields.Many2one(related='booking_id.pet_id', string='Pet', store=True, readonly=True)
    partner_id = fields.Many2one(related='booking_id.partner_id', string='Pet Parent', store=True, readonly=True)
    task_date = fields.Date(string='Date', required=True)
    caretaker_id = fields.Many2one('pawcare.staff', string='Caretaker', domain=[('role', '=', 'caretaker')])
    morning_feeding = fields.Boolean(string='Morning Feeding')
    afternoon_feeding = fields.Boolean(string='Afternoon Feeding')
    evening_feeding = fields.Boolean(string='Evening Feeding')
    morning_walk = fields.Boolean(string='Exercise / Playtime / Walk')
    kennel_cleaned = fields.Boolean(string='Kennel Cleaned')
    toilet_checked = fields.Boolean(string='Toilet Routine Checked')
    medication_given = fields.Boolean(string='Medication Given')
    water_check = fields.Boolean(string='Fresh Water Check')
    health_observation = fields.Text(string='Health / Behaviour Observation')
    daily_photo = fields.Image(string='Daily Photo Update', max_width=1024, max_height=1024)
    updated_by_id = fields.Many2one('res.users', string='Last Updated By', readonly=True)
    updated_at = fields.Datetime(string='Last Updated At', readonly=True)
    is_completed = fields.Boolean(string='Day Completed', compute='_compute_is_completed', store=True)

    @api.depends('morning_feeding', 'evening_feeding', 'morning_walk', 'water_check')
    def _compute_is_completed(self):
        for rec in self:
            rec.is_completed = bool(rec.morning_feeding and rec.evening_feeding and rec.morning_walk and rec.water_check)

    def _is_care_staff(self):
        user = self.env.user
        return (
            self.env.su
            or user.has_group('pawcare_core.group_pawcare_admin')
            or user.has_group('pawcare_core.group_pawcare_manager')
            or user.has_group('pawcare_core.group_pawcare_caretaker')
        )

    def write(self, vals):
        if not self._is_care_staff():
            raise AccessError(_('Only Boarding Caretakers or Managers can update daily care checklists.'))
        if not self.env.su:
            for rec in self:
                if rec.booking_id.state in ('checked_out', 'cancelled'):
                    raise UserError(_('Care checklist for %s booking %s is locked.', rec.booking_id.state, rec.booking_id.name))
        vals = dict(vals)
        vals.setdefault('updated_by_id', self.env.user.id)
        vals.setdefault('updated_at', fields.Datetime.now())
        return super().write(vals)


class PawcareBoardingHealthLog(models.Model):
    _name = 'pawcare.boarding.health.log'
    _description = 'Boarding Daily Health Update'
    _order = 'log_datetime desc'

    booking_id = fields.Many2one('pawcare.boarding.booking', required=True, ondelete='cascade')
    log_datetime = fields.Datetime(default=fields.Datetime.now, required=True)
    appetite = fields.Selection([('normal', 'Normal'), ('reduced', 'Reduced'), ('none', 'Not Eating')], default='normal')
    activity_level = fields.Selection([('active', 'Active'), ('calm', 'Calm'), ('lethargic', 'Lethargic')], default='active')
    behaviour = fields.Char(string='Behaviour')
    symptoms = fields.Text(string='Symptoms / Concerns')
    escalated_to_vet = fields.Boolean(string='Escalated to Vet', default=False)
    logged_by_id = fields.Many2one('res.users', default=lambda self: self.env.user, readonly=True)


class PawcareBoardingPhoto(models.Model):
    _name = 'pawcare.boarding.photo'
    _description = 'Boarding Daily Photo Update'
    _order = 'uploaded_at desc'

    booking_id = fields.Many2one('pawcare.boarding.booking', required=True, ondelete='cascade')
    image = fields.Image(string='Photo', max_width=1024, max_height=1024, required=True)
    caption = fields.Char(string='Caption')
    uploaded_at = fields.Datetime(default=fields.Datetime.now, readonly=True)
    uploaded_by_id = fields.Many2one('res.users', default=lambda self: self.env.user, readonly=True)
