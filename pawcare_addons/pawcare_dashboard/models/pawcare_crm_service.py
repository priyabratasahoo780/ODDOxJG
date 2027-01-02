# -*- coding: utf-8 -*-
import re
from datetime import date
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError, UserError, AccessError

EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')

STAGES = [
    ('new', 'New'),
    ('contacted', 'Contacted'),
    ('interested', 'Interested'),
    ('follow_up', 'Follow-up'),
    ('converted', 'Converted'),
    ('lost', 'Lost'),
]

PRIORITY_LABELS = {
    '0': 'Low',
    '1': 'Normal',
    '2': 'High',
    '3': 'Urgent',
}


class PawcareCrmService(models.AbstractModel):
    _name = 'pawcare.crm.service'
    _description = 'PawCare CRM & Enquiries ORM Service (backed by crm.lead)'

    def _check_crm_access(self):
        user = self.env.user
        if user._is_public() or (user.has_group('base.group_portal') and not user.has_group('base.group_user')):
            raise AccessError(_('Portal or public users cannot access CRM enquiries.'))
        if not (
            self.env.su
            or user.has_group('pawcare_core.group_pawcare_admin')
            or user.has_group('pawcare_core.group_pawcare_manager')
            or user.has_group('pawcare_core.group_pawcare_front_desk')
            or user.has_group('sales_team.group_sale_salesman')
        ):
            raise AccessError(_('Only Front Desk staff, Sales, or Clinic Managers can access CRM & Enquiries.'))

    def _is_manager(self):
        return (
            self.env.su
            or self.env.user.has_group('pawcare_core.group_pawcare_admin')
            or self.env.user.has_group('pawcare_core.group_pawcare_manager')
        )

    def _serialize_lead(self, lead):
        source_map = dict(lead._fields['pawcare_source'].selection)
        service_map = dict(lead._fields['pawcare_service_interest'].selection)
        stage_map = dict(lead._fields['pawcare_stage'].selection)
        species_map = dict(lead._fields['pawcare_species'].selection)
        pref_map = dict(lead._fields['pawcare_preferred_contact'].selection)
        plain_desc = re.sub(r'<[^>]+>', ' ', lead.description or '').strip()

        return {
            'id': lead.id,
            'code': lead.pawcare_code or f'CRM-{lead.id}',
            'name': lead.name or '',
            'contact_name': lead.contact_name or lead.partner_id.name or '',
            'phone': lead.phone or lead.partner_id.phone or '',
            'email': lead.email_from or lead.partner_id.email or '',
            'street': lead.street or '',
            'city': lead.city or '',
            'zip': lead.zip or '',
            'partner_id': lead.partner_id.id or False,
            'partner_name': lead.partner_id.name or '',
            'pet_id': lead.pawcare_pet_id.id or False,
            'pet_code': lead.pawcare_pet_id.code or '',
            'pet_name': lead.pawcare_pet_name or lead.pawcare_pet_id.name or '',
            'species': lead.pawcare_species or lead.pawcare_pet_id.species or '',
            'species_label': species_map.get(lead.pawcare_species or '', ''),
            'pet_breed': lead.pawcare_pet_breed or lead.pawcare_pet_id.breed or '',
            'pet_age': lead.pawcare_pet_age or '',
            'service': lead.pawcare_service_interest or '',
            'service_label': service_map.get(lead.pawcare_service_interest or '', 'General Enquiry'),
            'package_name': lead.pawcare_package_name or '',
            'expected_date': str(lead.pawcare_expected_date) if lead.pawcare_expected_date else '',
            'budget': round(lead.pawcare_budget or 0.0, 2),
            'source': lead.pawcare_source or 'whatsapp',
            'source_label': source_map.get(lead.pawcare_source or '', 'Other'),
            'preferred_contact': lead.pawcare_preferred_contact or 'whatsapp',
            'preferred_contact_label': pref_map.get(lead.pawcare_preferred_contact or '', ''),
            'preferences': lead.pawcare_preferences or '',
            'notes': plain_desc,
            'stage': lead.pawcare_stage or 'new',
            'stage_label': stage_map.get(lead.pawcare_stage or 'new', 'New'),
            'priority': lead.priority or '1',
            'priority_label': PRIORITY_LABELS.get(lead.priority or '1', 'Normal'),
            'user_id': lead.user_id.id or False,
            'user_name': lead.user_id.name or 'Unassigned',
            'next_followup': str(lead.pawcare_next_followup) if lead.pawcare_next_followup else '',
            'lost_reason': lead.pawcare_lost_reason_text or '',
            'created_date': fields.Datetime.to_string(lead.create_date)[:10] if lead.create_date else '',
            'active': bool(lead.active),
        }

    @api.model
    def get_staff_users(self):
        self._check_crm_access()
        users = self.env['res.users'].sudo().search([('share', '=', False), ('active', '=', True)], order='name asc')
        return [{'id': u.id, 'name': u.name} for u in users]

    @api.model
    def get_pipeline_data(
        self,
        search='',
        stage_filter='all',
        source_filter='all',
        service_filter='all',
        user_filter='all',
        date_filter='',
    ):
        self._check_crm_access()
        Lead = self.env['crm.lead'].sudo()
        today = date.today()

        all_leads = Lead.search([('is_pawcare_enquiry', '=', True), ('active', '=', True)])
        total = len(all_leads)
        new_count = len(all_leads.filtered(lambda l: l.pawcare_stage == 'new'))
        followups_today = len(all_leads.filtered(
            lambda l: l.pawcare_next_followup == today and l.pawcare_stage not in ('converted', 'lost')
        ))
        converted = len(all_leads.filtered(lambda l: l.pawcare_stage == 'converted'))
        conv_rate = round((converted / total) * 100.0, 2) if total else 0.0

        # Source summary (live)
        source_map = dict(Lead._fields['pawcare_source'].selection)
        source_counts = {}
        for l in all_leads:
            key = l.pawcare_source or 'whatsapp'
            source_counts[key] = source_counts.get(key, 0) + 1
        source_summary = sorted(
            [
                {
                    'code': k,
                    'label': source_map.get(k, k),
                    'count': v,
                    'pct': round((v / total) * 100.0) if total else 0,
                }
                for k, v in source_counts.items()
            ],
            key=lambda x: x['count'],
            reverse=True,
        )

        # Filtered domain for Kanban columns
        domain = [('is_pawcare_enquiry', '=', True), ('active', '=', True)]
        if stage_filter and stage_filter != 'all':
            domain.append(('pawcare_stage', '=', stage_filter))
        if source_filter and source_filter != 'all':
            domain.append(('pawcare_source', '=', source_filter))
        if service_filter and service_filter != 'all':
            domain.append(('pawcare_service_interest', '=', service_filter))
        if user_filter and user_filter != 'all':
            try:
                domain.append(('user_id', '=', int(user_filter)))
            except (ValueError, TypeError):
                raise ValidationError(_('Invalid staff filter value.'))
        if date_filter:
            domain += [
                ('create_date', '>=', f'{date_filter} 00:00:00'),
                ('create_date', '<=', f'{date_filter} 23:59:59'),
            ]
        q = (search or '').strip()
        if q:
            domain += [
                '|', '|', '|', '|',
                ('contact_name', 'ilike', q),
                ('phone', 'ilike', q),
                ('email_from', 'ilike', q),
                ('pawcare_pet_name', 'ilike', q),
                ('pawcare_code', 'ilike', q),
            ]

        filtered_leads = Lead.search(domain, order='priority desc, pawcare_next_followup asc, id desc')
        serialized = [self._serialize_lead(l) for l in filtered_leads]

        columns = []
        for code, label in STAGES:
            items = [r for r in serialized if r['stage'] == code]
            columns.append({
                'code': code,
                'label': label,
                'count': len(items),
                'items': items,
            })

        # Recent CRM activities panel
        recent_msgs = self.env['mail.message'].sudo().search([
            ('model', '=', 'crm.lead'),
            ('res_id', 'in', all_leads.ids or [0]),
            ('message_type', 'in', ('comment', 'notification')),
        ], order='date desc', limit=5)
        recent_activities = []
        lead_names = {l.id: (l.contact_name or l.name) for l in all_leads}
        for msg in recent_msgs:
            txt = re.sub(r'<[^>]+>', ' ', msg.body or '').strip()
            if not txt:
                continue
            recent_activities.append({
                'id': msg.id,
                'lead_id': msg.res_id,
                'lead_name': lead_names.get(msg.res_id, 'Enquiry'),
                'text': txt[:90] + ('…' if len(txt) > 90 else ''),
                'date': fields.Datetime.to_string(msg.date)[:16] if msg.date else '',
            })

        return {
            'kpis': {
                'total': total,
                'new': new_count,
                'followups_today': followups_today,
                'converted': converted,
                'conversion_rate': conv_rate,
            },
            'columns': columns,
            'export_rows': serialized,
            'source_summary': source_summary,
            'recent_activities': recent_activities,
            'staff_users': self.get_staff_users(),
        }

    @api.model
    def save_enquiry(self, vals, lead_id=False):
        self._check_crm_access()
        contact_name = (vals.get('contact_name') or '').strip()
        phone = (vals.get('phone') or '').strip()
        email = (vals.get('email') or '').strip()
        stage = vals.get('stage') or 'new'
        valid_stages = {k for k, _ in STAGES}
        if stage not in valid_stages:
            raise ValidationError(_('Invalid enquiry status.'))
        priority = str(vals.get('priority') or '1')
        if priority not in PRIORITY_LABELS:
            priority = '1'

        if not contact_name:
            raise ValidationError(_('Customer name is required.'))
        if not phone and not email:
            raise ValidationError(_('Please provide at least a phone number or email address.'))
        if email and not EMAIL_RE.match(email):
            raise ValidationError(_('Please enter a valid email address.'))
        if phone:
            digits = re.sub(r'\D', '', phone)
            if len(digits) < 7 or len(digits) > 15:
                raise ValidationError(_('Phone number must contain between 7 and 15 digits.'))
        if stage == 'lost' and not (vals.get('lost_reason') or '').strip():
            raise ValidationError(_('A lost reason is required when marking an enquiry as Lost.'))

        budget = 0.0
        if vals.get('budget') not in (None, '', False):
            try:
                budget = float(vals['budget'])
            except (ValueError, TypeError):
                raise ValidationError(_('Budget must be a valid number.'))
            if budget < 0:
                raise ValidationError(_('Budget cannot be negative.'))

        service = vals.get('service') or 'consultation'
        service_map = dict(self.env['crm.lead'].sudo()._fields['pawcare_service_interest'].selection)
        lead_title = f'{contact_name} - {service_map.get(service, "Enquiry")}'

        clean = {
            'name': (vals.get('name') or '').strip() or lead_title,
            'is_pawcare_enquiry': True,
            'contact_name': contact_name,
            'phone': phone or False,
            'email_from': email or False,
            'street': (vals.get('street') or '').strip() or False,
            'city': (vals.get('city') or '').strip() or False,
            'zip': (vals.get('zip') or '').strip() or False,
            'pawcare_pet_name': (vals.get('pet_name') or '').strip() or False,
            'pawcare_species': vals.get('species') or False,
            'pawcare_pet_breed': (vals.get('pet_breed') or '').strip() or False,
            'pawcare_pet_age': (vals.get('pet_age') or '').strip() or False,
            'pawcare_service_interest': service,
            'pawcare_package_name': (vals.get('package_name') or '').strip() or False,
            'pawcare_expected_date': fields.Date.from_string(vals['expected_date']) if vals.get('expected_date') else False,
            'pawcare_budget': budget,
            'pawcare_source': vals.get('source') or 'whatsapp',
            'pawcare_preferred_contact': vals.get('preferred_contact') or 'whatsapp',
            'pawcare_preferences': (vals.get('preferences') or '').strip() or False,
            'pawcare_stage': stage,
            'priority': priority,
            'user_id': int(vals['user_id']) if vals.get('user_id') else self.env.user.id,
            'pawcare_next_followup': fields.Date.from_string(vals['next_followup']) if vals.get('next_followup') else False,
            'pawcare_lost_reason_text': (vals.get('lost_reason') or '').strip() or False,
            'description': (vals.get('notes') or '').strip() or False,
        }

        Lead = self.env['crm.lead'].sudo()
        if lead_id:
            lead = Lead.browse(int(lead_id)).exists()
            if not lead:
                raise UserError(_('Enquiry not found.'))
            lead.write(clean)
        else:
            lead = Lead.create(clean)
            lead.message_post(body=_('Enquiry created from %s.', dict(lead._fields['pawcare_source'].selection).get(lead.pawcare_source, 'clinic')))
        return {'ok': True, 'lead': self._serialize_lead(lead)}

    @api.model
    def update_stage(self, lead_id, new_stage, lost_reason=''):
        self._check_crm_access()
        valid_stages = {k for k, _ in STAGES}
        if new_stage not in valid_stages:
            raise ValidationError(_('Invalid enquiry status.'))
        lead = self.env['crm.lead'].sudo().browse(int(lead_id)).exists()
        if not lead or not lead.is_pawcare_enquiry:
            raise UserError(_('Enquiry not found.'))
        if lead.pawcare_stage == 'converted' and new_stage != 'converted' and not self._is_manager():
            raise UserError(_('Only Clinic Managers can reopen or change the status of a converted enquiry.'))
        if new_stage == 'lost' and not (lost_reason or lead.pawcare_lost_reason_text or '').strip():
            return {'ok': False, 'needs_lost_reason': True}
        vals = {'pawcare_stage': new_stage}
        if lost_reason:
            vals['pawcare_lost_reason_text'] = lost_reason.strip()
        old_label = dict(lead._fields['pawcare_stage'].selection).get(lead.pawcare_stage, '')
        new_label = dict(lead._fields['pawcare_stage'].selection).get(new_stage, '')
        lead.write(vals)
        msg = _('Status changed from %(old)s to %(new)s.', old=old_label, new=new_label)
        if new_stage == 'lost' and vals.get('pawcare_lost_reason_text'):
            msg += ' ' + _('Reason: %s', vals['pawcare_lost_reason_text'])
        lead.message_post(body=msg)
        return {'ok': True, 'lead': self._serialize_lead(lead)}

    @api.model
    def assign_staff(self, lead_id, user_id):
        self._check_crm_access()
        lead = self.env['crm.lead'].sudo().browse(int(lead_id)).exists()
        if not lead or not lead.is_pawcare_enquiry:
            raise UserError(_('Enquiry not found.'))
        user = self.env['res.users'].sudo().browse(int(user_id)).exists()
        if not user or user.share:
            raise UserError(_('Selected internal staff member not found.'))
        lead.write({'user_id': user.id})
        lead.message_post(body=_('Enquiry assigned to %s.', user.name))
        return {'ok': True}

    @api.model
    def archive_enquiry(self, lead_id):
        self._check_crm_access()
        lead = self.env['crm.lead'].sudo().browse(int(lead_id)).exists()
        if not lead or not lead.is_pawcare_enquiry:
            raise UserError(_('Enquiry not found.'))
        lead.write({'active': False})
        return {'ok': True}

    @api.model
    def get_enquiry_detail(self, lead_id):
        self._check_crm_access()
        lead = self.env['crm.lead'].sudo().with_context(active_test=False).browse(int(lead_id)).exists()
        if not lead or not lead.is_pawcare_enquiry:
            raise UserError(_('Enquiry not found.'))

        # Communication timeline (real mail.message records)
        messages = []
        for msg in self.env['mail.message'].sudo().search([
            ('model', '=', 'crm.lead'),
            ('res_id', '=', lead.id),
            ('message_type', 'in', ('comment', 'email', 'notification')),
        ], order='date desc', limit=40):
            body_text = re.sub(r'<[^>]+>', ' ', msg.body or '').strip()
            if not body_text:
                continue
            messages.append({
                'id': msg.id,
                'author': msg.author_id.name or 'System',
                'date': fields.Datetime.to_string(msg.date)[:16] if msg.date else '',
                'body': body_text,
                'subject': msg.subject or '',
                'type': msg.message_type,
            })

        # Follow-up tasks (real mail.activity records)
        model_id = self.env['ir.model'].sudo()._get_id('crm.lead')
        activities = []
        for act in self.env['mail.activity'].sudo().search([
            ('res_model_id', '=', model_id),
            ('res_id', '=', lead.id),
        ], order='date_deadline asc'):
            activities.append({
                'id': act.id,
                'summary': act.summary or act.activity_type_id.name or 'Follow-up',
                'note': re.sub(r'<[^>]+>', ' ', act.note or '').strip(),
                'date_deadline': str(act.date_deadline) if act.date_deadline else '',
                'user_id': act.user_id.id,
                'user_name': act.user_id.name,
                'type_name': act.activity_type_id.name or 'To-Do',
            })

        # Check potential existing Pet Parent duplicate for transparent conversion
        existing_partner = self._find_matching_partner(lead)

        return {
            'lead': self._serialize_lead(lead),
            'messages': messages,
            'activities': activities,
            'existing_partner': {
                'id': existing_partner.id,
                'name': existing_partner.name,
                'code': existing_partner.pawcare_code or '',
                'phone': existing_partner.phone or '',
                'email': existing_partner.email or '',
            } if existing_partner else None,
            'staff_users': self.get_staff_users(),
        }

    def _find_matching_partner(self, lead):
        if lead.partner_id:
            return lead.partner_id
        Partner = self.env['res.partner']
        if lead.email_from:
            match = Partner.search([('email', '=ilike', lead.email_from.strip())], limit=1)
            if match:
                return match
        if lead.phone:
            match = Partner.search([('phone', '=', lead.phone.strip())], limit=1)
            if match:
                return match
        return Partner

    @api.model
    def log_communication(self, lead_id, channel, body):
        self._check_crm_access()
        text = (body or '').strip()
        if not text:
            raise ValidationError(_('Message text cannot be empty.'))
        lead = self.env['crm.lead'].sudo().browse(int(lead_id)).exists()
        if not lead or not lead.is_pawcare_enquiry:
            raise UserError(_('Enquiry not found.'))
        label = (channel or 'Note').upper()
        lead.message_post(
            body=f'[{label}] {text}',
            subject=f'{channel} Log',
            message_type='comment',
        )
        return {'ok': True}

    @api.model
    def save_followup(self, lead_id, vals, activity_id=False):
        self._check_crm_access()
        summary = (vals.get('summary') or '').strip()
        deadline = vals.get('date_deadline')
        if not summary:
            raise ValidationError(_('Follow-up summary is required.'))
        if not deadline:
            raise ValidationError(_('Due date is required.'))
        lead = self.env['crm.lead'].sudo().browse(int(lead_id)).exists()
        if not lead or not lead.is_pawcare_enquiry:
            raise UserError(_('Enquiry not found.'))
        user_id = int(vals['user_id']) if vals.get('user_id') else (lead.user_id.id or self.env.user.id)
        try:
            deadline_date = fields.Date.from_string(deadline)
        except Exception:
            raise ValidationError(_('Invalid follow-up date format.'))
        if not activity_id and deadline_date < date.today():
            raise ValidationError(_('New follow-up due date cannot be in the past.'))

        Activity = self.env['mail.activity'].sudo()
        if activity_id:
            act = Activity.browse(int(activity_id)).exists()
            if not act:
                raise UserError(_('Follow-up task not found.'))
            act.write({
                'summary': summary,
                'note': (vals.get('note') or '').strip() or False,
                'date_deadline': deadline_date,
                'user_id': user_id,
            })
        else:
            todo_type = self.env.ref('mail.mail_activity_data_todo', raise_if_not_found=False)
            model_id = self.env['ir.model'].sudo()._get_id('crm.lead')
            Activity.create({
                'res_model_id': model_id,
                'res_id': lead.id,
                'activity_type_id': todo_type.id if todo_type else False,
                'summary': summary,
                'note': (vals.get('note') or '').strip() or False,
                'date_deadline': deadline_date,
                'user_id': user_id,
            })
        lead.write({'pawcare_next_followup': deadline_date})
        if lead.pawcare_stage in ('new', 'contacted', 'interested'):
            lead.pawcare_stage = 'follow_up'
        return {'ok': True}

    @api.model
    def complete_followup(self, activity_id, feedback=''):
        self._check_crm_access()
        act = self.env['mail.activity'].sudo().browse(int(activity_id)).exists()
        if not act:
            raise UserError(_('Follow-up task not found.'))
        act.action_feedback(feedback=feedback or _('Follow-up completed.'))
        return {'ok': True}

    @api.model
    def convert_to_pet_parent(self, lead_id, create_pet=True):
        self._check_crm_access()
        lead = self.env['crm.lead'].sudo().browse(int(lead_id)).exists()
        if not lead or not lead.is_pawcare_enquiry:
            raise UserError(_('Enquiry not found.'))
        # Idempotent guard: repeated clicks return existing linked records cleanly
        if lead.pawcare_stage == 'converted' and lead.partner_id:
            return {
                'ok': True,
                'already_converted': True,
                'partner_id': lead.partner_id.id,
                'partner_name': lead.partner_id.name,
                'reused_partner': True,
                'pet_id': lead.pawcare_pet_id.id if lead.pawcare_pet_id else False,
                'pet_name': lead.pawcare_pet_id.name if lead.pawcare_pet_id else '',
                'created_pet': False,
            }
        contact_name = (lead.contact_name or lead.partner_id.name or '').strip()
        if not contact_name:
            raise ValidationError(_('Customer name is required before converting to a Pet Parent.'))
        if not (lead.phone or lead.email_from or lead.partner_id):
            raise ValidationError(_('A phone number or email address is required before conversion.'))

        existing = self._find_matching_partner(lead)
        reused_partner = False
        if existing:
            partner = existing
            reused_partner = True
            if not partner.is_pet_parent:
                partner.write({'is_pet_parent': True})
        else:
            partner = self.env['res.partner'].create({
                'name': contact_name,
                'phone': lead.phone or False,
                'email': lead.email_from or False,
                'street': lead.street or False,
                'city': lead.city or False,
                'zip': lead.zip or False,
                'is_pet_parent': True,
                'customer_rank': 1,
                'registration_date': date.today(),
                'pet_parent_notes': f'Converted from CRM enquiry {lead.pawcare_code or lead.name}.',
            })

        pet = lead.pawcare_pet_id
        created_pet = False
        if create_pet and not pet and lead.pawcare_pet_name and lead.pawcare_species:
            existing_pet = self.env['pawcare.pet'].search([
                ('partner_id', '=', partner.id),
                ('name', '=ilike', lead.pawcare_pet_name.strip()),
            ], limit=1)
            if existing_pet:
                pet = existing_pet
            else:
                pet = self.env['pawcare.pet'].create({
                    'name': lead.pawcare_pet_name.strip(),
                    'partner_id': partner.id,
                    'species': lead.pawcare_species,
                    'breed': lead.pawcare_pet_breed or False,
                    'registration_date': date.today(),
                    'notes': f'Created from CRM enquiry {lead.pawcare_code or lead.name}.',
                })
                created_pet = True

        lead.write({
            'partner_id': partner.id,
            'pawcare_pet_id': pet.id if pet else False,
            'pawcare_stage': 'converted',
        })
        lead.message_post(body=_(
            'Enquiry converted to Pet Parent %(parent)s (%(mode)s)%(pet_note)s.',
            parent=partner.name,
            mode=_('linked existing contact') if reused_partner else _('created new contact'),
            pet_note=(f' and pet {pet.name}' if pet else ''),
        ))
        partner.message_post(body=_(
            'Linked from PawCare CRM enquiry %(code)s (%(service)s).',
            code=lead.pawcare_code or lead.name,
            service=dict(lead._fields['pawcare_service_interest'].selection).get(lead.pawcare_service_interest, ''),
        ))

        return {
            'ok': True,
            'partner_id': partner.id,
            'partner_name': partner.name,
            'reused_partner': reused_partner,
            'pet_id': pet.id if pet else False,
            'pet_name': pet.name if pet else '',
            'created_pet': created_pet,
        }
