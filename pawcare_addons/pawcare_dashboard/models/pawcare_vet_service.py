# -*- coding: utf-8 -*-
import base64
import re
from datetime import date, datetime
import pytz
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError, UserError, AccessError

ALLOWED_ATT_EXTS = {'.pdf', '.jpg', '.jpeg', '.png', '.webp', '.gif', '.txt', '.csv', '.doc', '.docx'}


class PawcareVetService(models.AbstractModel):
    _name = 'pawcare.vet.service'
    _description = 'PawCare Veterinary & Consultation 3-Page ORM Service'

    def _can_edit_clinical(self):
        return (
            self.env.user.has_group('pawcare_core.group_pawcare_vet')
            or self.env.user.has_group('pawcare_core.group_pawcare_manager')
            or self.env.su
        )

    def _check_queue_access(self):
        user = self.env.user
        if user._is_public() or (user.has_group('base.group_portal') and not user.has_group('base.group_user')):
            raise AccessError(_('Portal or public users cannot access the veterinary consultation queue.'))
        if not (
            self.env.su
            or user.has_group('pawcare_core.group_pawcare_admin')
            or user.has_group('pawcare_core.group_pawcare_manager')
            or user.has_group('pawcare_core.group_pawcare_vet')
            or user.has_group('pawcare_core.group_pawcare_front_desk')
        ):
            raise AccessError(_('Only Front Desk, Veterinarians, or Clinic Managers can view the consultation queue.'))

    def _check_medical_read(self, allow_pharmacy=False):
        user = self.env.user
        if user._is_public() or (user.has_group('base.group_portal') and not user.has_group('base.group_user')):
            raise AccessError(_('Portal or public users cannot access internal medical records.'))
        ok = self._can_edit_clinical() or (allow_pharmacy and user.has_group('pawcare_core.group_pawcare_pharmacy'))
        if not ok:
            raise AccessError(_('Only authorized veterinary or clinic management staff can access medical records.'))

    def _get_tz(self):
        return pytz.timezone(self.env.user.tz or 'Asia/Kolkata')

    def _format_local_time(self, utc_dt):
        if not utc_dt:
            return ''
        return pytz.utc.localize(utc_dt).astimezone(self._get_tz()).strftime('%I:%M %p')

    def _waiting_duration(self, start_utc, state):
        if not start_utc or state in ('completed', 'cancelled', 'no_show'):
            return '—'
        now = fields.Datetime.now()
        mins = int(max((now - start_utc).total_seconds(), 0) // 60)
        if mins == 0:
            return 'On time'
        if mins < 60:
            return f'{mins} min'
        return f'{mins // 60}h {mins % 60}m'

    def _get_role_label(self, user):
        if user.has_group('pawcare_core.group_pawcare_admin'):
            return 'System Administrator'
        if user.has_group('pawcare_core.group_pawcare_manager'):
            return 'Clinic Manager'
        if user.has_group('pawcare_core.group_pawcare_vet'):
            return 'Veterinarian'
        if user.has_group('pawcare_core.group_pawcare_front_desk'):
            return 'Front Desk Staff'
        if user.has_group('pawcare_core.group_pawcare_pharmacy'):
            return 'Pharmacy Staff'
        return 'Clinic Staff'

    def _get_topbar_meta(self):
        user = self.env.user
        today_local = datetime.now(self._get_tz()).date()
        can_vac = (
            user.has_group('pawcare_core.group_pawcare_admin')
            or user.has_group('pawcare_core.group_pawcare_manager')
            or user.has_group('pawcare_core.group_pawcare_front_desk')
            or user.has_group('pawcare_core.group_pawcare_vet')
        )
        alerts = self.env['pawcare.vaccination'].sudo().search_count([('state', 'in', ('overdue', 'due_today'))]) if can_vac else 0
        return {
            'today_label': today_local.strftime('%a, %b %d, %Y'),
            'unread_alerts': alerts,
            'user': {
                'id': user.id,
                'full_name': user.name or 'User',
                'role_label': self._get_role_label(user),
            },
        }

    @api.model
    def get_queue_data(self, target_date='', vet_filter='all', state_filter='all', priority_filter='all', search=''):
        self._check_queue_access()
        tz = self._get_tz()
        d = fields.Date.from_string(target_date) if target_date else datetime.now(tz).date()
        day_start = tz.localize(datetime(d.year, d.month, d.day, 0, 0)).astimezone(pytz.utc).replace(tzinfo=None)
        day_end = tz.localize(datetime(d.year, d.month, d.day, 23, 59, 59)).astimezone(pytz.utc).replace(tzinfo=None)

        Appt = self.env['pawcare.appointment']
        Cons = self.env['pawcare.consultation']

        base_domain = [
            ('service_type', 'in', ('consultation', 'vaccination', 'follow_up', 'emergency')),
            ('start_datetime', '>=', day_start),
            ('start_datetime', '<=', day_end),
        ]
        all_day = Appt.search(base_domain)
        kpis = {
            'total_today': len(all_day),
            'waiting': len(all_day.filtered(lambda a: a.state in ('pending', 'confirmed', 'checked_in'))),
            'in_consultation': len(all_day.filtered(lambda a: a.state == 'in_progress')),
            'completed': len(all_day.filtered(lambda a: a.state == 'completed')),
            'emergency': len(all_day.filtered(lambda a: a.is_emergency or a.priority == 'emergency')),
        }

        domain = list(base_domain)
        if vet_filter and vet_filter != 'all':
            domain.append(('staff_id', '=', int(vet_filter)))
        if state_filter and state_filter != 'all':
            domain.append(('state', '=', state_filter))
        if priority_filter and priority_filter != 'all':
            domain.append(('priority', '=', priority_filter))

        records = Appt.search(domain, order='is_emergency desc, start_datetime asc')
        q = (search or '').strip().lower()
        service_labels = dict(Appt._fields['service_type'].selection) if 'service_type' in Appt._fields else {}
        rows = []
        for a in records:
            if q and not (
                q in (a.pet_id.name or '').lower()
                or q in (a.partner_id.name or '').lower()
                or q in (a.name or '').lower()
            ):
                continue
            cons = Cons.search([('appointment_id', '=', a.id)], limit=1)
            rows.append({
                'id': a.id,
                'name': a.name,
                'pet_id': a.pet_id.id,
                'pet_name': a.pet_id.name,
                'pet_breed': a.pet_id.breed or (a.pet_id.species or 'Pet').title(),
                'pet_species': a.pet_id.species or 'dog',
                'pet_has_image': bool(a.pet_id.image_128),
                'partner_id': a.partner_id.id,
                'partner_name': a.partner_id.name,
                'service_label': service_labels.get(a.service_type, (a.service_type or '').replace('_', ' ').title()),
                'reason': a.reason or service_labels.get(a.service_type, ''),
                'time_label': self._format_local_time(a.start_datetime),
                'vet_id': a.staff_id.id,
                'vet_name': a.staff_id.name,
                'room_name': a.room_id.name,
                'waiting': self._waiting_duration(a.start_datetime, a.state),
                'state': a.state,
                'priority': a.priority or 'normal',
                'is_emergency': bool(a.is_emergency or a.priority == 'emergency'),
                'consultation_id': cons.id if cons else False,
            })

        # Consultation room availability
        rooms = self.env['pawcare.room'].search([('room_type', '=', 'consultation'), ('active', '=', True)])
        room_status = []
        for r in rooms:
            active_in_room = all_day.filtered(lambda a, rid=r.id: a.room_id.id == rid and a.state == 'in_progress')
            room_status.append({
                'id': r.id,
                'name': r.name,
                'busy': bool(active_in_room),
                'pet_name': active_in_room[0].pet_id.name if active_in_room else '',
                'vet_name': active_in_room[0].staff_id.name if active_in_room else '',
            })

        vets = self.env['pawcare.staff'].search([('role', '=', 'vet'), ('active', '=', True)], order='name')
        res = {
            'target_date': str(d),
            'can_edit_clinical': self._can_edit_clinical(),
            'kpis': kpis,
            'rows': rows,
            'rooms': room_status,
            'vets': [{'id': v.id, 'name': v.name} for v in vets],
        }
        res.update(self._get_topbar_meta())
        return res

    @api.model
    def queue_action(self, appt_id, action_type, vet_id=False):
        self._check_queue_access()
        appt = self.env['pawcare.appointment'].browse(int(appt_id)).exists()
        if not appt:
            raise UserError(_('Appointment not found.'))
        if action_type == 'check_in':
            appt.action_check_in()
            return {'ok': True}
        if action_type == 'cancel':
            appt.action_cancel()
            return {'ok': True}
        if action_type == 'no_show':
            appt.action_no_show()
            return {'ok': True}
        if action_type == 'reassign' and vet_id:
            appt.write({'staff_id': int(vet_id)})
            return {'ok': True}
        if action_type == 'start':
            if not self._can_edit_clinical():
                raise AccessError(_('Only authorized Veterinarians can start a clinical consultation.'))
            Cons = self.env['pawcare.consultation']
            cons = Cons.search([('appointment_id', '=', appt.id)], limit=1)
            if not cons:
                vet = appt.staff_id if appt.staff_id.role == 'vet' else self.env['pawcare.staff'].search([('role', '=', 'vet')], limit=1)
                cons = Cons.create({
                    'appointment_id': appt.id,
                    'pet_id': appt.pet_id.id,
                    'partner_id': appt.partner_id.id,
                    'vet_id': vet.id,
                    'weight': appt.pet_id.weight or 0.0,
                    'symptoms': appt.reason or 'General veterinary consultation',
                    'state': 'in_progress',
                })
            elif cons.state == 'draft':
                cons.action_start()
            appt.sudo().write({'state': 'in_progress'})
            return {'ok': True, 'consultation_id': cons.id}
        raise ValidationError(_('Unknown queue action.'))

    @api.model
    def get_workspace_data(self, consultation_id):
        self._check_medical_read(allow_pharmacy=False)
        cons = self.env['pawcare.consultation'].browse(int(consultation_id)).exists()
        if not cons:
            raise UserError(_('Consultation record not found.'))
        pet = cons.pet_id

        prev_cons = self.env['pawcare.consultation'].search([
            ('pet_id', '=', pet.id),
            ('id', '!=', cons.id),
        ], order='consultation_date desc', limit=5)
        vacs = self.env['pawcare.vaccination'].search([('pet_id', '=', pet.id)], order='next_due_date asc', limit=5)
        msgs = self.env['mail.message'].search([
            ('model', '=', 'pawcare.consultation'),
            ('res_id', '=', cons.id),
            ('message_type', 'in', ('comment', 'notification')),
        ], order='date desc', limit=15)

        return {
            'can_edit_clinical': self._can_edit_clinical(),
            'locked': (cons.state == 'done' and not self.env.user.has_group('pawcare_core.group_pawcare_manager')),
            'consultation': {
                'id': cons.id,
                'name': cons.name,
                'state': cons.state,
                'appointment_id': cons.appointment_id.id or False,
                'appointment_name': cons.appointment_id.name or 'Walk-in',
                'vet_id': cons.vet_id.id,
                'vet_name': cons.vet_id.name,
                'weight': cons.weight or 0.0,
                'temperature': cons.temperature or 0.0,
                'heart_rate': cons.heart_rate or 0,
                'respiratory_rate': cons.respiratory_rate or 0,
                'symptoms': cons.symptoms or '',
                'physical_exam': cons.physical_exam or '',
                'observations': cons.observations or '',
                'diagnosis': cons.diagnosis or '',
                'treatment_plan': cons.treatment_plan or '',
                'advice': cons.advice or '',
                'follow_up_date': str(cons.follow_up_date) if cons.follow_up_date else '',
                'notes': cons.notes or '',
                'completed_at': fields.Datetime.to_string(cons.completed_at)[:16] if cons.completed_at else '',
                'completed_by': cons.completed_by_id.name or '',
                'diagnoses': [{'id': d.id, 'name': d.name, 'severity': d.severity, 'notes': d.notes or ''} for d in cons.diagnosis_line_ids],
                'attachments': [{'id': att.id, 'name': att.name, 'mimetype': att.mimetype} for att in cons.attachment_ids],
                'prescription_count': len(cons.prescription_ids),
            },
            'pet': {
                'id': pet.id,
                'code': pet.code or '',
                'name': pet.name,
                'species': pet.species,
                'breed': pet.breed or '',
                'age_display': pet.age_display or 'Unknown',
                'gender': pet.gender or '',
                'weight': pet.weight or 0.0,
                'allergies': pet.allergies or '',
                'medical_conditions': pet.medical_conditions or '',
                'special_care': pet.special_care_instructions or '',
                'partner_id': pet.partner_id.id,
                'partner_name': pet.partner_id.name,
                'partner_phone': pet.partner_phone or '',
                'has_image': bool(pet.image_128),
            },
            'previous_consultations': [{
                'id': p.id,
                'name': p.name,
                'date': fields.Datetime.to_string(p.consultation_date)[:10] if p.consultation_date else '',
                'diagnosis': p.diagnosis or p.symptoms or '',
                'vet_name': p.vet_id.name,
            } for p in prev_cons],
            'vaccinations': [{
                'id': v.id,
                'vaccine_name': v.vaccine_name,
                'next_due_date': str(v.next_due_date) if v.next_due_date else '',
                'state': v.state,
            } for v in vacs],
            'audit_logs': [{
                'id': m.id,
                'author': m.author_id.name or 'System',
                'date': fields.Datetime.to_string(m.date)[:16] if m.date else '',
                'body': re.sub(r'<[^>]+>', ' ', m.body or '').strip(),
            } for m in msgs if (m.body or '').strip()],
        }

    @api.model
    def save_consultation(self, consultation_id, vals, finalize=False):
        if not self._can_edit_clinical():
            raise UserError(_('Only authorized Veterinarians can save or finalize clinical records.'))
        cons = self.env['pawcare.consultation'].browse(int(consultation_id)).exists()
        if not cons:
            raise UserError(_('Consultation not found.'))

        symptoms = (vals.get('symptoms') or '').strip()
        if not symptoms:
            raise ValidationError(_('Chief Complaint / Symptoms is required.'))

        diagnoses = vals.get('diagnoses') or []
        diag_text = (vals.get('diagnosis') or '').strip()
        if finalize and not diag_text and not any((d.get('name') or '').strip() for d in diagnoses):
            raise ValidationError(_('Please enter at least one diagnosis before completing the consultation.'))

        weight = float(vals.get('weight') or 0.0)
        temperature = float(vals.get('temperature') or 0.0)
        heart_rate = int(vals.get('heart_rate') or 0)
        resp_rate = int(vals.get('respiratory_rate') or 0)
        if weight < 0:
            raise ValidationError(_('Weight cannot be negative.'))
        if temperature and (temperature < 25.0 or temperature > 46.0):
            raise ValidationError(_('Temperature must be a valid clinical reading in °C (25–46).'))
        if heart_rate < 0:
            raise ValidationError(_('Heart rate cannot be negative.'))
        if resp_rate < 0:
            raise ValidationError(_('Respiratory rate cannot be negative.'))

        clean_vals = {
            'weight': weight,
            'temperature': temperature,
            'heart_rate': heart_rate,
            'respiratory_rate': resp_rate,
            'symptoms': symptoms,
            'physical_exam': (vals.get('physical_exam') or '').strip() or False,
            'observations': (vals.get('observations') or '').strip() or False,
            'diagnosis': diag_text or ('; '.join(d['name'].strip() for d in diagnoses if (d.get('name') or '').strip()) or False),
            'treatment_plan': (vals.get('treatment_plan') or '').strip() or False,
            'advice': (vals.get('advice') or '').strip() or False,
            'follow_up_date': fields.Date.from_string(vals['follow_up_date']) if vals.get('follow_up_date') else False,
            'notes': (vals.get('notes') or '').strip() or False,
        }
        cons.write(clean_vals)

        # Sync structured diagnosis lines cleanly
        cons.diagnosis_line_ids.unlink()
        for d in diagnoses:
            dname = (d.get('name') or '').strip()
            if dname:
                self.env['pawcare.diagnosis.line'].create({
                    'consultation_id': cons.id,
                    'name': dname,
                    'severity': d.get('severity') or 'mild',
                    'notes': (d.get('notes') or '').strip() or False,
                })

        if finalize:
            cons.action_complete()
            cons.message_post(body=_('Consultation finalized by %s.', self.env.user.name))
        else:
            cons.message_post(body=_('Consultation draft saved by %s.', self.env.user.name))

        return {'ok': True}

    @api.model
    def upload_attachment(self, consultation_id, filename, data_url):
        if not self._can_edit_clinical():
            raise UserError(_('Only authorized Veterinarians can attach clinical files.'))
        cons = self.env['pawcare.consultation'].browse(int(consultation_id)).exists()
        if not cons:
            raise UserError(_('Consultation not found.'))
        raw_b64 = data_url.split(',', 1)[1] if ',' in (data_url or '') else (data_url or '')
        try:
            raw = base64.b64decode(raw_b64)
        except Exception:
            raise ValidationError(_('Invalid attachment data.'))
        if len(raw) > 5 * 1024 * 1024:
            raise ValidationError(_('Attachment must be smaller than 5 MB.'))
        safe_name = re.sub(r'[^A-Za-z0-9._\-]', '_', (filename or 'clinical_report').strip())
        ext = ('.' + safe_name.rsplit('.', 1)[-1].lower()) if '.' in safe_name else ''
        if ext not in ALLOWED_ATT_EXTS:
            raise ValidationError(_('Unsupported file type. Allowed: PDF, images (JPG/PNG/WebP/GIF), TXT, CSV, DOC/DOCX.'))
        att = self.env['ir.attachment'].create({
            'name': safe_name,
            'datas': raw_b64,
            'res_model': 'pawcare.consultation',
            'res_id': cons.id,
        })
        cons.write({'attachment_ids': [(4, att.id)]})
        return {'ok': True, 'attachment': {'id': att.id, 'name': att.name, 'mimetype': att.mimetype}}

    @api.model
    def search_medicines(self, query=''):
        self._check_medical_read(allow_pharmacy=True)
        domain = [('sale_ok', '=', True)]
        if 'is_pharmacy_product' in self.env['product.product']._fields:
            domain = ['|', ('is_pharmacy_product', '=', True), ('type', '=', 'consu')]
        q = (query or '').strip()
        if q:
            domain.append(('name', 'ilike', q))
        prods = self.env['product.product'].search(domain, order='name', limit=40)
        return [{'id': p.id, 'name': p.name, 'code': p.default_code or ''} for p in prods]

    @api.model
    def get_history_and_rx(self, pet_id, search='', date_from='', date_to='', consultation_id=False):
        self._check_medical_read(allow_pharmacy=True)
        can_full_med = self._can_edit_clinical()
        pet = self.env['pawcare.pet'].browse(int(pet_id)).exists()
        if not pet:
            raise UserError(_('Pet record not found.'))

        c_domain = [('pet_id', '=', pet.id)]
        if date_from:
            c_domain.append(('consultation_date', '>=', f'{date_from} 00:00:00'))
        if date_to:
            c_domain.append(('consultation_date', '<=', f'{date_to} 23:59:59'))
        q = (search or '').strip()
        if q:
            c_domain += ['|', '|', ('diagnosis', 'ilike', q), ('symptoms', 'ilike', q), ('name', 'ilike', q)]
        consultations = self.env['pawcare.consultation'].search(c_domain, order='consultation_date desc') if can_full_med else self.env['pawcare.consultation'].browse([])

        rx_domain = [('pet_id', '=', pet.id)]
        if consultation_id:
            rx_domain.append(('consultation_id', '=', int(consultation_id)))
        prescriptions = self.env['pawcare.prescription'].search(rx_domain, order='prescription_date desc')
        attachments = []
        if consultations:
            atts = self.env['ir.attachment'].sudo().search([
                ('res_model', '=', 'pawcare.consultation'),
                ('res_id', 'in', consultations.ids),
            ], order='create_date desc', limit=20)
            attachments = [{'id': att.id, 'name': att.name, 'mimetype': att.mimetype} for att in atts]
        last_cons_date = consultations[0].consultation_date.strftime('%d %b %Y') if consultations and consultations[0].consultation_date else '—'

        res = {
            'can_edit_clinical': self._can_edit_clinical(),
            'kpis': {
                'total_consultations': len(consultations),
                'total_rx': len(prescriptions),
                'active_rx': len(prescriptions.filtered(lambda r: r.state == 'active')),
                'last_consultation': last_cons_date,
            },
            'pet': {
                'id': pet.id,
                'code': pet.code or '',
                'name': pet.name,
                'species': pet.species,
                'breed': pet.breed or '',
                'gender': (pet.gender or '').title(),
                'age_display': pet.age_display or 'Unknown',
                'blood_group': getattr(pet, 'blood_group', '') or 'Not Recorded',
                'allergies': pet.allergies or '',
                'medical_conditions': pet.medical_conditions or '',
                'special_care': pet.special_care_instructions or '',
                'active': bool(pet.active),
                'partner_id': pet.partner_id.id,
                'partner_name': pet.partner_id.name,
                'partner_phone': pet.partner_phone or '',
                'has_image': bool(pet.image_128),
            },
            'consultations': [{
                'id': c.id,
                'name': c.name,
                'date': fields.Datetime.to_string(c.consultation_date)[:10] if c.consultation_date else '',
                'date_short': c.consultation_date.strftime('%b %d, %Y') if c.consultation_date else '—',
                'vet_name': c.vet_id.name,
                'symptoms': c.symptoms or '',
                'diagnosis': c.diagnosis or '',
                'treatment_plan': c.treatment_plan or '',
                'advice': c.advice or '',
                'follow_up_date': str(c.follow_up_date) if c.follow_up_date else '',
                'state': c.state,
            } for c in consultations],
            'prescriptions': [{
                'id': rx.id,
                'name': rx.name,
                'consultation_id': rx.consultation_id.id or False,
                'consultation_name': rx.consultation_id.name or '',
                'date': str(rx.prescription_date) if rx.prescription_date else '',
                'vet_id': rx.vet_id.id,
                'vet_name': rx.vet_id.name,
                'state': rx.state or 'active',
                'notes': rx.notes or '',
                'lines': [{
                    'id': ln.id,
                    'product_id': ln.product_id.id,
                    'product_name': ln.product_id.name,
                    'dosage': ln.dosage,
                    'frequency': ln.frequency,
                    'duration': ln.duration,
                    'route': ln.route or 'oral',
                    'instructions': ln.instructions or '',
                } for ln in rx.line_ids],
            } for rx in prescriptions],
            'attachments': attachments,
            'medicines': self.search_medicines(''),
        }
        res.update(self._get_topbar_meta())
        return res

    @api.model
    def save_prescription(self, pet_id, vals, rx_id=False):
        if not self._can_edit_clinical():
            raise UserError(_('Only authorized Veterinarians can create or edit prescriptions.'))
        pet = self.env['pawcare.pet'].browse(int(pet_id)).exists()
        if not pet:
            raise UserError(_('Pet record not found.'))
        lines = vals.get('lines') or []
        valid_lines = [l for l in lines if l.get('product_id') and (l.get('dosage') or '').strip() and (l.get('frequency') or '').strip() and (l.get('duration') or '').strip()]
        if not valid_lines:
            raise ValidationError(_('Add at least one medicine with dosage, frequency, and duration.'))

        cons_id = int(vals.get('consultation_id') or 0) or False
        vet_id = int(vals.get('vet_id') or 0)
        if not vet_id and cons_id:
            vet_id = self.env['pawcare.consultation'].browse(cons_id).vet_id.id
        if not vet_id:
            vet_id = self.env['pawcare.staff'].search([('role', '=', 'vet')], limit=1).id

        Rx = self.env['pawcare.prescription']
        if rx_id:
            rx = Rx.browse(int(rx_id)).exists()
            if not rx:
                raise UserError(_('Prescription not found.'))
            if rx.state == 'dispensed' and not self.env.user.has_group('pawcare_core.group_pawcare_manager') and not self.env.su:
                raise UserError(_('Dispensed prescriptions are locked to preserve clinical history.'))
            rx.write({
                'notes': (vals.get('notes') or '').strip() or False,
                'state': vals.get('state') or 'active',
            })
            rx.line_ids.unlink()
        else:
            rx = Rx.create({
                'pet_id': pet.id,
                'partner_id': pet.partner_id.id,
                'consultation_id': cons_id,
                'vet_id': vet_id,
                'notes': (vals.get('notes') or '').strip() or False,
                'state': vals.get('state') or 'active',
            })

        for ln in valid_lines:
            self.env['pawcare.prescription.line'].create({
                'prescription_id': rx.id,
                'consultation_id': cons_id,
                'product_id': int(ln['product_id']),
                'dosage': ln['dosage'].strip(),
                'frequency': ln['frequency'].strip(),
                'duration': ln['duration'].strip(),
                'route': ln.get('route') or 'oral',
                'instructions': (ln.get('instructions') or '').strip() or False,
            })
        return {'ok': True, 'rx_id': rx.id}
