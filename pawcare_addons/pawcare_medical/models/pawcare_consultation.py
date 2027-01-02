# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class PawcareConsultation(models.Model):
    _name = 'pawcare.consultation'
    _description = 'Veterinary Consultation'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'consultation_date desc'

    name = fields.Char(string='Consultation Ref', readonly=True, copy=False, default='New', index=True)
    pet_id = fields.Many2one('pawcare.pet', string='Pet', required=True, tracking=True, index=True)
    partner_id = fields.Many2one('res.partner', string='Pet Parent', required=True, tracking=True, index=True)
    vet_id = fields.Many2one(
        'pawcare.staff',
        string='Veterinarian',
        required=True,
        domain=[('role', '=', 'vet')],
        tracking=True,
    )
    appointment_id = fields.Many2one('pawcare.appointment', string='Appointment', tracking=True)
    consultation_date = fields.Datetime(
        string='Consultation Date',
        required=True,
        default=fields.Datetime.now,
        tracking=True,
    )
    weight = fields.Float(string='Weight (kg)', digits=(6, 2), tracking=True)
    temperature = fields.Float(string='Temperature (°C)', digits=(4, 1))
    heart_rate = fields.Integer(string='Heart Rate (bpm)')
    respiratory_rate = fields.Integer(string='Respiratory Rate (rpm)')
    symptoms = fields.Text(string='Symptoms / Presenting Complaint', required=True)
    physical_exam = fields.Text(string='Physical Examination')
    observations = fields.Text(string='Clinical Observations')
    observation_line_ids = fields.One2many(
        'pawcare.medical.observation',
        'consultation_id',
        string='Structured Observations',
    )
    diagnosis_line_ids = fields.One2many(
        'pawcare.diagnosis.line',
        'consultation_id',
        string='Diagnosis Entries',
    )
    diagnosis = fields.Text(string='Diagnosis', tracking=True)
    treatment_plan = fields.Text(string='Treatment Plan')
    advice = fields.Text(string='Advice & Follow-up Recommendations')
    follow_up_date = fields.Date(string='Follow-up Date', tracking=True)
    notes = fields.Text(string='Additional Notes')
    attachment_ids = fields.Many2many(
        'ir.attachment',
        'pawcare_consultation_attachment_rel',
        'consultation_id',
        'attachment_id',
        string='Reports & Clinical Images',
    )
    completed_at = fields.Datetime(string='Completed At', readonly=True, copy=False)
    completed_by_id = fields.Many2one('res.users', string='Finalized By', readonly=True, copy=False)
    prescription_ids = fields.One2many('pawcare.prescription', 'consultation_id', string='Prescriptions')
    prescription_line_ids = fields.One2many(
        'pawcare.prescription.line',
        'consultation_id',
        string='Prescribed Medicines',
    )
    invoice_id = fields.Many2one('account.move', string='Invoice', readonly=True, copy=False)
    state = fields.Selection(
        [
            ('draft', 'Draft'),
            ('in_progress', 'In Consultation'),
            ('done', 'Completed'),
        ],
        string='Status',
        default='draft',
        required=True,
        tracking=True,
    )
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company)

    @api.onchange('pet_id')
    def _onchange_pet_id(self):
        if self.pet_id:
            self.partner_id = self.pet_id.partner_id
            if not self.weight:
                self.weight = self.pet_id.weight

    @api.onchange('appointment_id')
    def _onchange_appointment_id(self):
        if self.appointment_id:
            self.pet_id = self.appointment_id.pet_id
            self.partner_id = self.appointment_id.partner_id
            if self.appointment_id.staff_id.role == 'vet':
                self.vet_id = self.appointment_id.staff_id
            if not self.symptoms and self.appointment_id.reason:
                self.symptoms = self.appointment_id.reason

    @api.model_create_multi
    def create(self, vals_list):
        seq = self.env['ir.sequence']
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = seq.next_by_code('pawcare.consultation') or 'New'
            if vals.get('pet_id') and not vals.get('partner_id'):
                vals['partner_id'] = self.env['pawcare.pet'].browse(vals['pet_id']).partner_id.id
        records = super().create(vals_list)
        records._sync_pet_weight()
        return records

    def write(self, vals):
        # Clinical safety: only authorized vets/managers can modify medical records
        if not (
            self.env.user.has_group('pawcare_core.group_pawcare_vet')
            or self.env.user.has_group('pawcare_core.group_pawcare_manager')
            or self.env.su
        ):
            raise UserError(_('Only authorized veterinary staff may modify clinical consultation records.'))
        clinical_fields = {'symptoms', 'physical_exam', 'observations', 'diagnosis', 'treatment_plan', 'advice'}
        if any(f in vals for f in clinical_fields):
            for rec in self:
                if rec.state == 'done' and not self.env.user.has_group('pawcare_core.group_pawcare_manager') and not self.env.su:
                    raise UserError(_('Finalized consultation %s is locked. Contact a Clinic Manager for audited amendments.', rec.name))
        old_diag = {rec.id: (rec.diagnosis or '') for rec in self} if 'diagnosis' in vals else {}
        res = super().write(vals)
        if 'diagnosis' in vals and 'pawcare.audit.log' in self.env:
            for rec in self:
                if old_diag.get(rec.id, '') != (rec.diagnosis or ''):
                    self.env['pawcare.audit.log'].log_event(
                        'diagnosis_updated',
                        summary=f'Diagnosis updated on consultation {rec.name}',
                        target_model='pawcare.consultation',
                        target_res_id=rec.id,
                        target_name=rec.name,
                        old_value=(old_diag.get(rec.id) or '')[:120],
                        new_value=(rec.diagnosis or '')[:120],
                    )
        if 'weight' in vals:
            self._sync_pet_weight()
        return res

    def unlink(self):
        if not self.env.su and any(rec.state == 'done' for rec in self):
            raise UserError(_('Completed medical consultations cannot be permanently deleted.'))
        return super().unlink()

    def _sync_pet_weight(self):
        for rec in self:
            if rec.weight and rec.weight > 0 and rec.pet_id:
                rec.pet_id.sudo().write({'weight': rec.weight})

    def action_start(self):
        self.write({'state': 'in_progress'})
        for rec in self:
            if rec.appointment_id and rec.appointment_id.state in ('confirmed', 'checked_in'):
                rec.appointment_id.state = 'in_progress'

    def action_complete(self):
        for rec in self:
            if not (rec.diagnosis or rec.diagnosis_line_ids):
                raise UserError(_('Please record at least one diagnosis before completing the consultation.'))
            vals = {
                'state': 'done',
                'completed_at': fields.Datetime.now(),
                'completed_by_id': self.env.user.id,
            }
            if rec.diagnosis_line_ids and not rec.diagnosis:
                vals['diagnosis'] = '; '.join(rec.diagnosis_line_ids.mapped('name'))
            rec.write(vals)
            if rec.appointment_id and rec.appointment_id.state != 'completed':
                rec.appointment_id.sudo().write({'state': 'completed'})
            if rec.prescription_line_ids and not rec.prescription_ids:
                rx = self.env['pawcare.prescription'].create({
                    'consultation_id': rec.id,
                    'pet_id': rec.pet_id.id,
                    'partner_id': rec.partner_id.id,
                    'vet_id': rec.vet_id.id,
                    'notes': rec.treatment_plan or '',
                    'state': 'active',
                })
                rec.prescription_line_ids.write({'prescription_id': rx.id})

    def action_create_invoice(self):
        self.ensure_one()
        if self.invoice_id:
            return {
                'type': 'ir.actions.act_window',
                'res_model': 'account.move',
                'res_id': self.invoice_id.id,
                'view_mode': 'form',
            }
        product = self.env.ref('pawcare_core.product_service_consultation', raise_if_not_found=False)
        if not product:
            raise UserError(_('Consultation service product is not configured.'))
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner_id.id,
            'invoice_origin': self.name,
            'invoice_line_ids': [(0, 0, {
                'product_id': product.id,
                'name': f'Veterinary Consultation - {self.pet_id.name} ({self.name})',
                'quantity': 1.0,
                'price_unit': product.list_price,
            })],
        })
        self.invoice_id = invoice.id
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'account.move',
            'res_id': invoice.id,
            'view_mode': 'form',
        }


class PawcareMedicalObservation(models.Model):
    _name = 'pawcare.medical.observation'
    _description = 'Structured Medical Observation'
    _order = 'id asc'

    consultation_id = fields.Many2one('pawcare.consultation', required=True, ondelete='cascade')
    category = fields.Selection(
        [
            ('general', 'General Appearance'),
            ('coat_skin', 'Coat & Skin'),
            ('eyes_ears', 'Eyes & Ears'),
            ('dental', 'Oral / Dental'),
            ('cardio_resp', 'Heart & Lungs'),
            ('abdomen', 'Abdomen / GI'),
            ('musculo', 'Musculoskeletal'),
            ('other', 'Other'),
        ],
        string='System',
        default='general',
        required=True,
    )
    finding = fields.Char(string='Finding', required=True)
    severity = fields.Selection(
        [('normal', 'Normal'), ('mild', 'Mild'), ('moderate', 'Moderate'), ('severe', 'Severe')],
        string='Severity',
        default='normal',
    )


class PawcareDiagnosisLine(models.Model):
    _name = 'pawcare.diagnosis.line'
    _description = 'Structured Consultation Diagnosis Entry'
    _order = 'id asc'

    consultation_id = fields.Many2one('pawcare.consultation', required=True, ondelete='cascade')
    name = fields.Char(string='Diagnosis', required=True)
    severity = fields.Selection(
        [('mild', 'Mild'), ('moderate', 'Moderate'), ('severe', 'Severe'), ('chronic', 'Chronic')],
        string='Severity',
        default='mild',
    )
    notes = fields.Char(string='Clinical Notes')
