# -*- coding: utf-8 -*-
from datetime import timedelta
import pytz
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError, UserError


class PawcareAppointment(models.Model):
    _name = 'pawcare.appointment'
    _description = 'PawCare Appointment'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'start_datetime desc'

    name = fields.Char(string='Appointment Ref', readonly=True, copy=False, default='New', index=True)
    pet_id = fields.Many2one('pawcare.pet', string='Pet', required=True, tracking=True, index=True)
    partner_id = fields.Many2one(
        'res.partner',
        string='Pet Parent',
        required=True,
        tracking=True,
        index=True,
    )
    service_type = fields.Selection(
        [
            ('consultation', 'Veterinary Consultation'),
            ('vaccination', 'Vaccination'),
            ('grooming', 'Grooming Session'),
            ('boarding_checkin', 'Boarding Check-in'),
            ('follow_up', 'Follow-up Check'),
            ('emergency', 'Emergency Walk-in'),
        ],
        string='Service Type',
        required=True,
        default='consultation',
        tracking=True,
        index=True,
    )
    priority = fields.Selection(
        [
            ('normal', 'Normal'),
            ('urgent', 'Urgent'),
            ('emergency', 'Emergency'),
        ],
        string='Priority',
        default='normal',
        required=True,
        tracking=True,
        index=True,
    )
    booking_source = fields.Selection(
        [
            ('phone', 'Phone'),
            ('walk_in', 'Walk-in'),
            ('whatsapp', 'WhatsApp'),
            ('website', 'Website'),
            ('portal', 'Customer Portal'),
        ],
        string='Booking Source',
        default='phone',
        tracking=True,
    )
    staff_id = fields.Many2one(
        'pawcare.staff',
        string='Veterinarian / Groomer',
        required=True,
        tracking=True,
        index=True,
    )
    room_id = fields.Many2one(
        'pawcare.room',
        string='Consultation Room / Grooming Bay',
        required=True,
        tracking=True,
        index=True,
    )
    start_datetime = fields.Datetime(string='Start Time', required=True, tracking=True, index=True)
    duration_minutes = fields.Integer(
        string='Duration (min)',
        required=True,
        default=20,
        tracking=True,
    )
    end_datetime = fields.Datetime(
        string='End Time',
        compute='_compute_end_datetime',
        store=True,
        index=True,
    )
    is_emergency = fields.Boolean(string='Emergency Walk-in', default=False, tracking=True)
    manager_override = fields.Boolean(
        string='Manager Schedule Override',
        default=False,
        help='Allows Clinic Managers to override working-hours or emergency policy checks.',
    )
    state = fields.Selection(
        [
            ('pending', 'Pending'),
            ('confirmed', 'Confirmed'),
            ('checked_in', 'Checked In'),
            ('in_progress', 'In Progress'),
            ('completed', 'Completed'),
            ('cancelled', 'Cancelled'),
            ('no_show', 'No Show'),
        ],
        string='Status',
        default='confirmed',
        required=True,
        tracking=True,
        index=True,
    )
    reason = fields.Text(string='Reason / Chief Complaint')
    special_instructions = fields.Text(string='Special Instructions')
    notes = fields.Text(string='Internal Notes')
    reminder_sent = fields.Boolean(string='1-Day Reminder Sent', default=False)
    calendar_event_id = fields.Many2one('calendar.event', string='Calendar Event', readonly=True)
    company_id = fields.Many2one(
        'res.company',
        string='Company',
        default=lambda self: self.env.company,
    )

    @api.onchange('pet_id')
    def _onchange_pet_id(self):
        if self.pet_id:
            self.partner_id = self.pet_id.partner_id

    @api.onchange('service_type')
    def _onchange_service_type(self):
        icp = self.env['ir.config_parameter'].sudo()
        if self.service_type == 'grooming':
            self.duration_minutes = int(icp.get_param('pawcare.grooming_duration', 60))
        else:
            self.duration_minutes = int(icp.get_param('pawcare.consultation_duration', 20))
        if self.service_type == 'emergency':
            self.is_emergency = True

    @api.depends('start_datetime', 'duration_minutes')
    def _compute_end_datetime(self):
        for rec in self:
            if rec.start_datetime and rec.duration_minutes:
                rec.end_datetime = rec.start_datetime + timedelta(minutes=rec.duration_minutes)
            else:
                rec.end_datetime = rec.start_datetime

    @api.constrains('duration_minutes')
    def _check_duration(self):
        for rec in self:
            if rec.duration_minutes <= 0:
                raise ValidationError(_('Appointment duration must be greater than zero minutes.'))

    @api.constrains('staff_id', 'room_id', 'start_datetime', 'end_datetime', 'state', 'manager_override')
    def _check_scheduling_conflicts(self):
        icp = self.env['ir.config_parameter'].sudo()
        open_hour = float(icp.get_param('pawcare.open_hour', 9.0))
        close_hour = float(icp.get_param('pawcare.close_hour', 20.0))
        clinic_tz = pytz.timezone(self.env.user.tz or 'Asia/Kolkata')

        for rec in self:
            if rec.state in ('cancelled', 'no_show') or not rec.start_datetime or not rec.end_datetime:
                continue

            # Serialize concurrent booking attempts per staff & room using advisory locks
            self.env.cr.execute(
                "SELECT pg_advisory_xact_lock(%s, %s)",
                (hash('pawcare_staff') & 0x7FFFFFFF, rec.staff_id.id or 0),
            )
            self.env.cr.execute(
                "SELECT pg_advisory_xact_lock(%s, %s)",
                (hash('pawcare_room') & 0x7FFFFFFF, rec.room_id.id or 0),
            )

            # Working hours check (unless manager override)
            if not rec.manager_override:
                start_local = pytz.utc.localize(rec.start_datetime).astimezone(clinic_tz)
                end_local = pytz.utc.localize(rec.end_datetime).astimezone(clinic_tz)
                start_h = start_local.hour + start_local.minute / 60.0
                end_h = end_local.hour + end_local.minute / 60.0
                if start_local.date() != end_local.date() or start_h < open_hour or end_h > close_hour:
                    raise ValidationError(_(
                        'Appointment must fall within clinic working hours (%(open).2f - %(close).2f).',
                        open=open_hour,
                        close=close_hour,
                    ))

            # Staff availability / leave check
            if not rec.manager_override and not rec.staff_id.is_available_for_slot(rec.start_datetime, rec.end_datetime):
                raise ValidationError(_(
                    'Staff member %s is unavailable or on leave during the selected slot.',
                    rec.staff_id.name,
                ))

            # Room type & staff qualification compatibility
            if rec.service_type == 'grooming':
                if rec.room_id.room_type != 'grooming':
                    raise ValidationError(_('Grooming appointments must be assigned to a Grooming Bay.'))
                if not rec.manager_override and rec.staff_id.role != 'groomer':
                    raise ValidationError(_('Staff member %s is not qualified as a Groomer.', rec.staff_id.name))
            elif rec.service_type in ('consultation', 'vaccination', 'follow_up', 'emergency'):
                if rec.room_id.room_type == 'grooming':
                    raise ValidationError(_('Veterinary appointments cannot be assigned to a Grooming Bay.'))
                if not rec.manager_override and rec.staff_id.role != 'vet':
                    raise ValidationError(_('Staff member %s is not qualified as a Veterinarian.', rec.staff_id.name))

            # Overlapping staff check (BR-004, BR-005)
            staff_conflict = self.search([
                ('id', '!=', rec.id),
                ('staff_id', '=', rec.staff_id.id),
                ('state', 'not in', ('cancelled', 'no_show')),
                ('start_datetime', '<', rec.end_datetime),
                ('end_datetime', '>', rec.start_datetime),
            ], limit=1)
            if staff_conflict:
                raise ValidationError(_(
                    'Scheduling conflict: %s already has appointment %s overlapping this time slot.',
                    rec.staff_id.name,
                    staff_conflict.name,
                ))

            # Overlapping physical room / bay check (BR-006, BR-007)
            room_conflict = self.search([
                ('id', '!=', rec.id),
                ('room_id', '=', rec.room_id.id),
                ('state', 'not in', ('cancelled', 'no_show')),
                ('start_datetime', '<', rec.end_datetime),
                ('end_datetime', '>', rec.start_datetime),
            ], limit=1)
            if room_conflict:
                raise ValidationError(_(
                    'Resource conflict: %s is already booked by appointment %s during this time slot.',
                    rec.room_id.name,
                    room_conflict.name,
                ))

    @api.model_create_multi
    def create(self, vals_list):
        seq = self.env['ir.sequence']
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = seq.next_by_code('pawcare.appointment') or 'New'
            if vals.get('pet_id') and not vals.get('partner_id'):
                vals['partner_id'] = self.env['pawcare.pet'].browse(vals['pet_id']).partner_id.id
            if vals.get('manager_override') and not self.env.user.has_group('pawcare_core.group_pawcare_manager'):
                raise UserError(_('Only a Clinic Manager can override scheduling policies.'))
        records = super().create(vals_list)
        records._sync_calendar_event()
        for rec in records:
            if rec.manager_override:
                rec.message_post(body=_('Manager scheduling override applied by %s.', self.env.user.name))
        return records

    def write(self, vals):
        if vals.get('manager_override') and not self.env.user.has_group('pawcare_core.group_pawcare_manager'):
            raise UserError(_('Only a Clinic Manager can override scheduling policies.'))
        res = super().write(vals)
        if vals.get('manager_override'):
            for rec in self:
                rec.message_post(body=_('Manager scheduling override applied by %s.', self.env.user.name))
        if any(k in vals for k in ('start_datetime', 'duration_minutes', 'pet_id', 'staff_id', 'room_id', 'state')):
            self._sync_calendar_event()
        return res

    def _sync_calendar_event(self):
        CalendarEvent = self.env['calendar.event'].sudo()
        for rec in self:
            if rec.state in ('cancelled', 'no_show'):
                if rec.calendar_event_id:
                    rec.calendar_event_id.active = False
                continue
            vals = {
                'name': f'[{rec.name}] {rec.pet_id.name} - {dict(rec._fields["service_type"].selection).get(rec.service_type, "")}',
                'start': rec.start_datetime,
                'stop': rec.end_datetime or rec.start_datetime + timedelta(minutes=rec.duration_minutes or 20),
                'description': f'Parent: {rec.partner_id.name}\nStaff: {rec.staff_id.name}\nRoom: {rec.room_id.name}\nReason: {rec.reason or ""}',
                'active': True,
            }
            if rec.calendar_event_id:
                rec.calendar_event_id.write(vals)
            else:
                event = CalendarEvent.create(vals)
                super(PawcareAppointment, rec).write({'calendar_event_id': event.id})

    def action_confirm(self):
        self.write({'state': 'confirmed'})

    def action_check_in(self):
        self.write({'state': 'checked_in'})

    def action_start(self):
        self.write({'state': 'in_progress'})

    def action_complete(self):
        self.write({'state': 'completed'})

    def action_cancel(self):
        self.write({'state': 'cancelled'})

    def action_no_show(self):
        self.write({'state': 'no_show'})

    @api.model
    def get_available_slots(self, target_date, service_type='consultation', staff_id=False):
        """Return available slot dictionaries for a given date (YYYY-MM-DD)."""
        icp = self.env['ir.config_parameter'].sudo()
        open_hour = int(float(icp.get_param('pawcare.open_hour', 9.0)))
        close_hour = int(float(icp.get_param('pawcare.close_hour', 20.0)))
        duration = int(icp.get_param(
            'pawcare.grooming_duration' if service_type == 'grooming' else 'pawcare.consultation_duration',
            60 if service_type == 'grooming' else 20,
        ))
        clinic_tz = pytz.timezone(self.env.user.tz or 'Asia/Kolkata')
        day_obj = fields.Date.from_string(target_date) if isinstance(target_date, str) else target_date

        staff_role = 'groomer' if service_type == 'grooming' else 'vet'
        staff_domain = [('role', '=', staff_role), ('active', '=', True), ('is_available', '=', True)]
        if staff_id:
            staff_domain.append(('id', '=', int(staff_id)))
        staff_recs = self.env['pawcare.staff'].search(staff_domain)

        room_type = 'grooming' if service_type == 'grooming' else 'consultation'
        rooms = self.env['pawcare.room'].search([('room_type', '=', room_type), ('active', '=', True), ('status', '!=', 'maintenance')])

        day_start_utc = clinic_tz.localize(fields.Datetime.to_datetime(day_obj).replace(hour=open_hour, minute=0)).astimezone(pytz.utc).replace(tzinfo=None)
        day_end_utc = clinic_tz.localize(fields.Datetime.to_datetime(day_obj).replace(hour=close_hour, minute=0)).astimezone(pytz.utc).replace(tzinfo=None)

        existing = self.search([
            ('state', 'not in', ('cancelled', 'no_show')),
            ('start_datetime', '<', day_end_utc),
            ('end_datetime', '>', day_start_utc),
        ])

        slots = []
        cursor = day_start_utc
        while cursor + timedelta(minutes=duration) <= day_end_utc:
            slot_end = cursor + timedelta(minutes=duration)
            free_staff = [
                s for s in staff_recs
                if not any(a.staff_id.id == s.id and a.start_datetime < slot_end and a.end_datetime > cursor for a in existing)
                and s.is_available_for_slot(cursor, slot_end)
            ]
            free_rooms = [
                r for r in rooms
                if not any(a.room_id.id == r.id and a.start_datetime < slot_end and a.end_datetime > cursor for a in existing)
            ]
            if free_staff and free_rooms:
                local_start = pytz.utc.localize(cursor).astimezone(clinic_tz)
                slots.append({
                    'start_utc': fields.Datetime.to_string(cursor),
                    'label': local_start.strftime('%I:%M %p'),
                    'staff_id': free_staff[0].id,
                    'staff_name': free_staff[0].name,
                    'room_id': free_rooms[0].id,
                    'room_name': free_rooms[0].name,
                })
            cursor += timedelta(minutes=duration)
        return slots

    @api.model
    def _cron_send_appointment_reminders(self):
        tomorrow_start = fields.Datetime.now() + timedelta(hours=12)
        tomorrow_end = fields.Datetime.now() + timedelta(hours=36)
        appointments = self.search([
            ('state', '=', 'confirmed'),
            ('reminder_sent', '=', False),
            ('start_datetime', '>=', tomorrow_start),
            ('start_datetime', '<=', tomorrow_end),
        ])
        for appt in appointments:
            appt.message_post(
                body=_(
                    'Appointment reminder: %(pet)s is scheduled for %(service)s with %(staff)s at %(start)s.',
                    pet=appt.pet_id.name,
                    service=dict(appt._fields['service_type'].selection).get(appt.service_type, ''),
                    staff=appt.staff_id.name,
                    start=appt.start_datetime,
                ),
            )
            appt.reminder_sent = True
