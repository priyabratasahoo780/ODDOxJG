# -*- coding: utf-8 -*-
from datetime import timedelta
import pytz
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError

# Deterministic PostgreSQL advisory lock namespaces (safe across multi-worker Odoo)
_LOCK_GROOMER = 0x5047524D  # 'PGRM'
_LOCK_BAY = 0x50474241      # 'PGBA'
_LOCK_INVOICE = 0x5047494E  # 'PGIN'

CHECKLIST_STEPS = [
    'Pre-grooming Health Check',
    'Coat Inspection',
    'Bathing',
    'Drying',
    'Brushing',
    'Haircut & Styling',
    'Nail Trimming',
    'Ear Cleaning',
    'Final Inspection',
    'Customer Handover',
]

ALLOWED_TRANSITIONS = {
    'scheduled': {'checked_in', 'in_progress', 'cancelled'},
    'checked_in': {'scheduled', 'in_progress', 'waiting_owner', 'cancelled'},
    'in_progress': {'checked_in', 'waiting_owner', 'completed', 'cancelled'},
    'waiting_owner': {'in_progress', 'completed', 'cancelled'},
    'completed': set(),
    'cancelled': set(),
}


class PawcareGroomingServiceItem(models.Model):
    _name = 'pawcare.grooming.service'
    _description = 'Grooming Service Catalogue'
    _order = 'name'

    name = fields.Char(string='Service Name', required=True)
    product_id = fields.Many2one('product.product', string='Linked Billing Product')
    price = fields.Float(string='Price (INR)', default=500.0, required=True)
    duration_minutes = fields.Integer(string='Duration (min)', default=20, required=True)
    description = fields.Char(string='Description')
    active = fields.Boolean(default=True)

    @api.constrains('price', 'duration_minutes')
    def _check_positive_values(self):
        for rec in self:
            if rec.price < 0:
                raise ValidationError(_('Grooming service price cannot be negative.'))
            if rec.duration_minutes <= 0:
                raise ValidationError(_('Grooming service duration must be greater than zero minutes.'))


class PawcareGroomingServiceLine(models.Model):
    _name = 'pawcare.grooming.service.line'
    _description = 'Selected Grooming Service Line'

    grooming_id = fields.Many2one('pawcare.grooming', required=True, ondelete='cascade')
    service_id = fields.Many2one('pawcare.grooming.service', string='Service', required=True)
    quantity = fields.Integer(string='Qty', default=1)
    unit_price = fields.Float(string='Price (INR)')
    duration_minutes = fields.Integer(string='Duration (min)')
    subtotal = fields.Float(string='Subtotal', compute='_compute_subtotal', store=True)

    @api.depends('quantity', 'unit_price')
    def _compute_subtotal(self):
        for rec in self:
            rec.subtotal = (rec.quantity or 1) * (rec.unit_price or 0.0)

    @api.constrains('quantity', 'unit_price')
    def _check_line_values(self):
        for rec in self:
            if (rec.quantity or 0) <= 0:
                raise ValidationError(_('Service line quantity must be positive.'))
            if (rec.unit_price or 0.0) < 0:
                raise ValidationError(_('Service line price cannot be negative.'))


class PawcareGroomingChecklistLine(models.Model):
    _name = 'pawcare.grooming.checklist.line'
    _description = 'Grooming Checklist Step'
    _order = 'sequence asc, id asc'

    grooming_id = fields.Many2one('pawcare.grooming', required=True, ondelete='cascade')
    sequence = fields.Integer(default=10)
    name = fields.Char(string='Checklist Step', required=True)
    is_done = fields.Boolean(string='Done', default=False)
    done_at = fields.Datetime(string='Completed At', readonly=True)
    done_by_id = fields.Many2one('res.users', string='Completed By', readonly=True)
    notes = fields.Char(string='Notes')

    def _is_groomer_or_manager(self):
        user = self.env.user
        return (
            self.env.su
            or user.has_group('pawcare_core.group_pawcare_admin')
            or user.has_group('pawcare_core.group_pawcare_manager')
            or user.has_group('pawcare_core.group_pawcare_groomer')
        )

    def write(self, vals):
        if not self._is_groomer_or_manager():
            raise AccessError(_('Only authorized Groomers or Clinic Managers can update checklist steps.'))
        if not self.env.su:
            for line in self:
                if line.grooming_id.state in ('completed', 'cancelled'):
                    raise UserError(_('Checklist for %s grooming session %s is locked.', line.grooming_id.state, line.grooming_id.name))
        if 'is_done' in vals:
            vals = dict(vals)
            if vals['is_done']:
                vals.setdefault('done_at', fields.Datetime.now())
                vals.setdefault('done_by_id', self.env.user.id)
            else:
                vals['done_at'] = False
                vals['done_by_id'] = False
        return super().write(vals)


class PawcareGrooming(models.Model):
    _name = 'pawcare.grooming'
    _description = 'Pet Grooming Session'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'scheduled_datetime desc'

    _LOCKED_AFTER_FINAL = frozenset({
        'pet_id',
        'partner_id',
        'groomer_id',
        'bay_id',
        'scheduled_datetime',
        'duration_minutes',
        'price',
        'service_line_ids',
    })

    name = fields.Char(string='Grooming Ref', readonly=True, copy=False, default='New', index=True)
    pet_id = fields.Many2one('pawcare.pet', string='Pet', required=True, tracking=True, index=True)
    partner_id = fields.Many2one('res.partner', string='Pet Parent', required=True, tracking=True)
    pet_temperament = fields.Selection(related='pet_id.temperament', string='Temperament', readonly=True)
    appointment_id = fields.Many2one('pawcare.appointment', string='Appointment')
    groomer_id = fields.Many2one(
        'pawcare.staff',
        string='Groomer',
        required=True,
        domain=[('role', '=', 'groomer')],
        tracking=True,
    )
    bay_id = fields.Many2one(
        'pawcare.room',
        string='Grooming Bay',
        required=True,
        domain=[('room_type', '=', 'grooming')],
        tracking=True,
    )
    scheduled_datetime = fields.Datetime(string='Scheduled At', required=True, default=fields.Datetime.now, tracking=True, index=True)
    duration_minutes = fields.Integer(string='Duration (min)', default=60)
    end_datetime = fields.Datetime(string='End Time', compute='_compute_end_datetime', store=True, index=True)
    priority = fields.Selection(
        [('normal', 'Normal'), ('special_care', 'Special Care'), ('urgent', 'Urgent')],
        string='Priority',
        default='normal',
        tracking=True,
    )
    booking_source = fields.Selection(
        [('phone', 'Phone'), ('walk_in', 'Walk-in'), ('whatsapp', 'WhatsApp'), ('website', 'Website')],
        string='Booking Source',
        default='phone',
    )
    price = fields.Float(string='Total Price (INR)', default=1500.0)
    service_line_ids = fields.One2many('pawcare.grooming.service.line', 'grooming_id', string='Selected Services')
    checklist_ids = fields.One2many('pawcare.grooming.checklist.line', 'grooming_id', string='Grooming Checklist')
    next_recommended_date = fields.Date(string='Next Recommended Grooming')
    special_instructions = fields.Text(string='Special Instructions')
    bath_done = fields.Boolean(string='Bath Completed')
    haircut_done = fields.Boolean(string='Haircut / Styling')
    nail_trim_done = fields.Boolean(string='Nail Trim')
    ear_clean_done = fields.Boolean(string='Ear Cleaning')
    before_photo = fields.Image(string='Before Photo', max_width=1024, max_height=1024)
    after_photo = fields.Image(string='After Photo', max_width=1024, max_height=1024)
    invoice_id = fields.Many2one('account.move', string='Invoice', readonly=True, copy=False)
    state = fields.Selection(
        [
            ('scheduled', 'Scheduled'),
            ('checked_in', 'Checked In'),
            ('in_progress', 'In Progress'),
            ('waiting_owner', 'Waiting for Owner'),
            ('completed', 'Completed'),
            ('cancelled', 'Cancelled'),
        ],
        string='Status',
        default='scheduled',
        required=True,
        tracking=True,
        index=True,
    )
    notes = fields.Text(string='Groomer Notes')
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company)

    def _is_manager_or_admin(self):
        user = self.env.user
        return (
            self.env.su
            or user.has_group('pawcare_core.group_pawcare_admin')
            or user.has_group('pawcare_core.group_pawcare_manager')
        )

    def _is_groomer_or_manager(self):
        return (
            self._is_manager_or_admin()
            or self.env.user.has_group('pawcare_core.group_pawcare_groomer')
        )

    def _can_bill(self):
        return (
            self._is_manager_or_admin()
            or self.env.user.has_group('pawcare_core.group_pawcare_front_desk')
        )

    @api.depends('scheduled_datetime', 'duration_minutes')
    def _compute_end_datetime(self):
        for rec in self:
            if rec.scheduled_datetime:
                rec.end_datetime = rec.scheduled_datetime + timedelta(minutes=max(rec.duration_minutes or 60, 10))
            else:
                rec.end_datetime = False

    @api.onchange('pet_id')
    def _onchange_pet_id(self):
        if self.pet_id:
            self.partner_id = self.pet_id.partner_id

    @api.constrains('price', 'duration_minutes')
    def _check_positive_amounts(self):
        for rec in self:
            if (rec.price or 0.0) < 0:
                raise ValidationError(_('Total grooming price cannot be negative.'))
            if (rec.duration_minutes or 0) <= 0:
                raise ValidationError(_('Grooming duration must be greater than zero minutes.'))

    @api.constrains('pet_id', 'groomer_id', 'bay_id', 'scheduled_datetime', 'end_datetime', 'state')
    def _check_grooming_rules(self):
        tz = pytz.timezone(self.env.user.tz or self.env.context.get('tz') or 'Asia/Kolkata')
        Appt = self.env['pawcare.appointment'] if 'pawcare.appointment' in self.env else None
        for rec in self:
            if rec.state == 'cancelled':
                continue
            if rec.groomer_id.role != 'groomer' or not rec.groomer_id.active:
                raise ValidationError(_('Assigned staff member %s must be an active groomer.', rec.groomer_id.name))
            if rec.bay_id.room_type != 'grooming' or not rec.bay_id.active:
                raise ValidationError(_('Selected room %s is not an active grooming bay.', rec.bay_id.name))
            if rec.bay_id.status == 'maintenance':
                raise ValidationError(_('Grooming bay %s is currently under maintenance and cannot be booked.', rec.bay_id.name))
            if rec.pet_id.temperament in ('anxious', 'reactive') and not rec.groomer_id.is_senior:
                raise ValidationError(_(
                    'Pet %s is %s and must be assigned to a Senior Groomer.',
                    rec.pet_id.name,
                    rec.pet_id.temperament,
                ))
            if not rec.scheduled_datetime or not rec.end_datetime:
                continue

            # Staff availability & leave check
            if not rec.groomer_id.is_available_for_slot(rec.scheduled_datetime, rec.end_datetime):
                raise ValidationError(_(
                    'Groomer %s is unavailable or on leave during the selected time slot.',
                    rec.groomer_id.name,
                ))

            # Shift working-hours check (in clinic local timezone)
            local_start = pytz.utc.localize(rec.scheduled_datetime).astimezone(tz)
            local_end = pytz.utc.localize(rec.end_datetime).astimezone(tz)
            start_hr = local_start.hour + (local_start.minute / 60.0)
            end_hr = local_end.hour + (local_end.minute / 60.0)
            if local_start.date() != local_end.date() or start_hr < rec.groomer_id.work_start_hour or end_hr > rec.groomer_id.work_end_hour:
                if rec.state in ('scheduled', 'checked_in'):
                    raise ValidationError(_(
                        'Selected slot is outside %(name)s working hours (%(s).1f - %(e).1f).',
                        name=rec.groomer_id.name,
                        s=rec.groomer_id.work_start_hour,
                        e=rec.groomer_id.work_end_hour,
                    ))

            # Concurrency-safe deterministic advisory locks (multi-worker safe)
            self.env.cr.execute("SELECT pg_advisory_xact_lock(%s, %s)", (_LOCK_GROOMER, rec.groomer_id.id or 0))
            self.env.cr.execute("SELECT pg_advisory_xact_lock(%s, %s)", (_LOCK_BAY, rec.bay_id.id or 0))

            groomer_conflict = self.search([
                ('id', '!=', rec.id),
                ('groomer_id', '=', rec.groomer_id.id),
                ('state', '!=', 'cancelled'),
                ('scheduled_datetime', '<', rec.end_datetime),
                ('end_datetime', '>', rec.scheduled_datetime),
            ], limit=1)
            if groomer_conflict:
                raise ValidationError(_(
                    'Groomer conflict: %s is already booked by %s during this time slot.',
                    rec.groomer_id.name,
                    groomer_conflict.name,
                ))
            bay_conflict = self.search([
                ('id', '!=', rec.id),
                ('bay_id', '=', rec.bay_id.id),
                ('state', '!=', 'cancelled'),
                ('scheduled_datetime', '<', rec.end_datetime),
                ('end_datetime', '>', rec.scheduled_datetime),
            ], limit=1)
            if bay_conflict:
                raise ValidationError(_(
                    'Grooming bay conflict: %s is already booked by %s during this time slot.',
                    rec.bay_id.name,
                    bay_conflict.name,
                ))

            # Cross-module appointment overlap check (exclude linked appointment itself)
            if Appt is not None:
                appt_domain = [
                    ('state', 'not in', ('cancelled', 'no_show')),
                    ('appointment_datetime', '<', rec.end_datetime),
                    ('end_datetime', '>', rec.scheduled_datetime),
                    '|',
                    ('groomer_id', '=', rec.groomer_id.id),
                    ('room_id', '=', rec.bay_id.id),
                ]
                if rec.appointment_id:
                    appt_domain.append(('id', '!=', rec.appointment_id.id))
                appt_conflict = Appt.search(appt_domain, limit=1)
                if appt_conflict:
                    raise ValidationError(_(
                        'Scheduling conflict with Appointment %s during this time slot.',
                        appt_conflict.name,
                    ))

    def _ensure_checklist(self):
        Line = self.env['pawcare.grooming.checklist.line'].sudo()
        for rec in self:
            if not rec.checklist_ids:
                for idx, step in enumerate(CHECKLIST_STEPS, start=1):
                    Line.create({'grooming_id': rec.id, 'sequence': idx * 10, 'name': step})

    def _sync_summary_flags_from_checklist(self):
        mapping = {
            'bathing': 'bath_done',
            'haircut': 'haircut_done',
            'nail': 'nail_trim_done',
            'ear': 'ear_clean_done',
        }
        for rec in self:
            vals = {}
            for line in rec.checklist_ids:
                low = (line.name or '').lower()
                for key, field_name in mapping.items():
                    if key in low:
                        vals[field_name] = bool(line.is_done)
            if vals:
                super(PawcareGrooming, rec).write(vals)

    def _assert_checklist_complete(self):
        for rec in self:
            rec._ensure_checklist()
            incomplete = rec.checklist_ids.filtered(lambda c: not c.is_done)
            if incomplete:
                raise ValidationError(_(
                    'Cannot complete grooming session %(ref)s: %(count)d mandatory checklist step(s) remain incomplete (e.g. %(step)s).',
                    ref=rec.name,
                    count=len(incomplete),
                    step=incomplete[0].name,
                ))

    @api.model_create_multi
    def create(self, vals_list):
        seq = self.env['ir.sequence']
        for vals in vals_list:
            if not self.env.su and vals.get('state') == 'completed':
                raise ValidationError(_('New grooming sessions cannot be created directly as Completed; complete the mandatory checklist first.'))
            if vals.get('name', 'New') == 'New':
                vals['name'] = seq.next_by_code('pawcare.grooming') or 'New'
            if vals.get('pet_id'):
                pet = self.env['pawcare.pet'].browse(vals['pet_id']).exists()
                if pet:
                    vals['partner_id'] = pet.partner_id.id
        records = super().create(vals_list)
        records._ensure_checklist()
        return records

    def write(self, vals):
        override = bool(self.env.context.get('manager_override')) and self._is_manager_or_admin()
        if vals.get('pet_id'):
            pet = self.env['pawcare.pet'].browse(vals['pet_id']).exists()
            if pet:
                vals = dict(vals)
                vals['partner_id'] = pet.partner_id.id

        if 'state' in vals:
            target = vals['state']
            if target == 'completed':
                if not self._is_groomer_or_manager():
                    raise AccessError(_('Only authorized Groomers or Clinic Managers can mark a grooming session completed.'))
                self._assert_checklist_complete()
            if not override and not self.env.su:
                for rec in self:
                    if rec.state != target and target not in ALLOWED_TRANSITIONS.get(rec.state, set()):
                        raise UserError(_(
                            'Invalid grooming status transition from %(src)s to %(dst)s on %(ref)s.',
                            src=rec.state,
                            dst=target,
                            ref=rec.name,
                        ))

        if not override and not self.env.su:
            locked_keys = self._LOCKED_AFTER_FINAL.intersection(vals.keys())
            for rec in self:
                if rec.state in ('completed', 'cancelled') and locked_keys:
                    raise UserError(_(
                        'Grooming session %s is %s and its booking/pricing details are locked.',
                        rec.name,
                        rec.state,
                    ))

        res = super().write(vals)
        if vals.get('state') == 'completed':
            self._sync_summary_flags_from_checklist()
        if override:
            for rec in self:
                rec.message_post(body=_('Manager override applied on grooming session by %s.', self.env.user.name))
        return res

    def unlink(self):
        if not (self.env.su or self.env.user.has_group('pawcare_core.group_pawcare_admin')):
            for rec in self:
                if rec.state == 'completed' or rec.invoice_id:
                    raise UserError(_('Completed or invoiced grooming session %s cannot be deleted.', rec.name))
        return super().unlink()

    def action_start(self):
        self.write({'state': 'in_progress'})

    def action_complete(self):
        if not self._is_groomer_or_manager():
            raise AccessError(_('Only authorized Groomers or Clinic Managers can mark a grooming session completed.'))
        self._assert_checklist_complete()
        self.write({'state': 'completed'})
        self._sync_summary_flags_from_checklist()

    def action_cancel(self):
        for rec in self:
            if rec.state == 'completed':
                raise UserError(_('Completed grooming session %s cannot be cancelled.', rec.name))
        self.write({'state': 'cancelled'})

    def action_create_invoice(self):
        self.ensure_one()
        if not self._can_bill():
            raise AccessError(_('Only Front Desk or Clinic Managers can generate grooming invoices.'))
        if self.state == 'cancelled':
            raise UserError(_('Cannot generate an invoice for a cancelled grooming session.'))

        # Prevent duplicate invoices under concurrent clicks/requests
        self.env.cr.execute("SELECT pg_advisory_xact_lock(%s, %s)", (_LOCK_INVOICE, self.id))
        self.invalidate_recordset(['invoice_id'])
        if self.invoice_id:
            return {
                'type': 'ir.actions.act_window',
                'res_model': 'account.move',
                'res_id': self.invoice_id.id,
                'view_mode': 'form',
            }

        default_product = self.env.ref('pawcare_core.product_service_grooming', raise_if_not_found=False)
        if not default_product:
            raise UserError(_('Full Grooming Session product is not configured.'))

        inv_lines = []
        if self.service_line_ids:
            for sl in self.service_line_ids:
                prod = sl.service_id.product_id or default_product
                inv_lines.append((0, 0, {
                    'product_id': prod.id,
                    'name': f'{sl.service_id.name} - {self.pet_id.name} ({self.name})',
                    'quantity': float(sl.quantity or 1),
                    'price_unit': sl.unit_price if sl.unit_price is not None else sl.service_id.price,
                }))
        else:
            inv_lines.append((0, 0, {
                'product_id': default_product.id,
                'name': f'Full Grooming Session - {self.pet_id.name} ({self.name})',
                'quantity': 1.0,
                'price_unit': self.price if self.price is not None else default_product.list_price,
            }))

        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner_id.id,
            'invoice_origin': self.name,
            'invoice_line_ids': inv_lines,
        })
        super(PawcareGrooming, self).write({'invoice_id': invoice.id})
        self.message_post(body=_('Invoice %(inv)s created by %(user)s.', inv=invoice.name or invoice.id, user=self.env.user.name))
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'account.move',
            'res_id': invoice.id,
            'view_mode': 'form',
        }
