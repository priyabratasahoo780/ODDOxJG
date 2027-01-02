# -*- coding: utf-8 -*-
import base64
from datetime import date, timedelta
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError, UserError, AccessError


def _is_valid_image_bytes(raw):
    if raw.startswith(b'\xff\xd8\xff'):  # JPEG
        return True
    if raw.startswith(b'\x89PNG\r\n\x1a\n'):  # PNG
        return True
    if raw.startswith((b'GIF87a', b'GIF89a')):  # GIF
        return True
    if len(raw) >= 12 and raw[:4] == b'RIFF' and raw[8:12] == b'WEBP':  # WebP
        return True
    return False


class PawcarePetsService(models.AbstractModel):
    _name = 'pawcare.pets.service'
    _description = 'PawCare Pet Profiles 3-Page ORM Service'

    def _check_internal_access(self):
        user = self.env.user
        if user._is_public() or (user.has_group('base.group_portal') and not user.has_group('base.group_user')) or (not user.has_group('base.group_user') and not self.env.su):
            raise AccessError(_('Only authorized internal PawCare staff can access pet profiles.'))

    def _check_write_access(self):
        self._check_internal_access()
        user = self.env.user
        if not (
            self.env.su
            or user.has_group('pawcare_core.group_pawcare_admin')
            or user.has_group('pawcare_core.group_pawcare_manager')
            or user.has_group('pawcare_core.group_pawcare_front_desk')
            or user.has_group('pawcare_core.group_pawcare_vet')
        ):
            raise AccessError(_('Only Front Desk, Veterinarians, or Clinic Managers can create, edit, or archive pet profiles.'))

    def _can_view_medical(self):
        user = self.env.user
        return (
            self.env.su
            or user.has_group('pawcare_core.group_pawcare_admin')
            or user.has_group('pawcare_core.group_pawcare_manager')
            or user.has_group('pawcare_core.group_pawcare_vet')
        )

    def _can_view_prescriptions(self):
        return self._can_view_medical() or self.env.user.has_group('pawcare_core.group_pawcare_pharmacy')

    def _serialize_pet_row(self, pet):
        return {
            'id': pet.id,
            'code': pet.code or '',
            'name': pet.name or '',
            'species': pet.species or 'dog',
            'species_label': dict(pet._fields['species'].selection).get(pet.species, pet.species or ''),
            'breed': pet.breed or '',
            'gender': pet.gender or 'unknown',
            'gender_label': dict(pet._fields['gender'].selection).get(pet.gender, ''),
            'date_of_birth': str(pet.date_of_birth) if pet.date_of_birth else '',
            'age_display': pet.age_display or 'Unknown',
            'age_years': pet.age_years,
            'weight': round(pet.weight or 0.0, 2),
            'color': pet.color or '',
            'microchip_number': pet.microchip_number or '',
            'blood_group': pet.blood_group or '',
            'is_neutered': bool(pet.is_neutered),
            'health_status': pet.health_status or 'healthy',
            'health_status_label': dict(pet._fields['health_status'].selection).get(pet.health_status, 'Healthy'),
            'temperament': pet.temperament or 'calm',
            'allergies': pet.allergies or '',
            'medical_conditions': pet.medical_conditions or '',
            'special_care_instructions': pet.special_care_instructions or '',
            'dietary_requirements': pet.dietary_requirements or '',
            'last_vaccination_date': str(pet.last_vaccination_date) if pet.last_vaccination_date else '',
            'next_vaccination_due_date': str(pet.next_vaccination_due_date) if pet.next_vaccination_due_date else '',
            'vaccination_status': pet.vaccination_status or 'not_recorded',
            'vaccination_status_label': dict(pet._fields['vaccination_status'].selection).get(pet.vaccination_status, 'Not Recorded'),
            'last_visit_date': str(pet.last_visit_date) if pet.last_visit_date else '',
            'registration_date': str(pet.registration_date) if pet.registration_date else '',
            'notes': pet.notes or '',
            'active': bool(pet.active),
            'partner_id': pet.partner_id.id,
            'partner_name': pet.partner_id.name or '',
            'partner_phone': pet.partner_phone or '',
            'partner_email': pet.partner_email or '',
            'partner_city': pet.partner_id.city or '',
            'partner_code': pet.partner_id.pawcare_code or '',
            'has_image': bool(pet.image_128),
        }

    @api.model
    def get_pets_list(
        self,
        search='',
        species_filter='all',
        breed_filter='all',
        gender_filter='all',
        age_filter='all',
        health_filter='all',
        active_filter='active',
        sort_by='name',
        sort_dir='asc',
        page=1,
        page_size=10,
    ):
        self._check_internal_access()
        Pet = self.env['pawcare.pet'].with_context(active_test=False)

        # Live KPI counts across active pets
        active_pets = Pet.search([('active', '=', True)])
        kpis = {
            'total_pets': len(active_pets),
            'dogs': len(active_pets.filtered(lambda p: p.species == 'dog')),
            'cats': len(active_pets.filtered(lambda p: p.species == 'cat')),
            'other_pets': len(active_pets.filtered(lambda p: p.species not in ('dog', 'cat'))),
        }
        breeds = sorted({p.breed.strip() for p in active_pets if p.breed and p.breed.strip()})

        domain = []
        if active_filter == 'active':
            domain.append(('active', '=', True))
        elif active_filter == 'archived':
            domain.append(('active', '=', False))

        if species_filter == 'other':
            domain.append(('species', 'not in', ('dog', 'cat')))
        elif species_filter and species_filter != 'all':
            domain.append(('species', '=', species_filter))

        if breed_filter and breed_filter != 'all':
            domain.append(('breed', '=ilike', breed_filter))

        if gender_filter and gender_filter != 'all':
            domain.append(('gender', '=', gender_filter))

        if health_filter and health_filter != 'all':
            domain.append(('health_status', '=', health_filter))

        q = (search or '').strip()
        if q:
            domain += [
                '|', '|', '|', '|',
                ('name', 'ilike', q),
                ('partner_id.name', 'ilike', q),
                ('microchip_number', 'ilike', q),
                ('breed', 'ilike', q),
                ('code', 'ilike', q),
            ]

        records = Pet.search(domain)
        rows = [self._serialize_pet_row(p) for p in records]

        # Age band filter (computed)
        if age_filter == 'baby':
            rows = [r for r in rows if 0 <= r['age_years'] < 1]
        elif age_filter == 'young':
            rows = [r for r in rows if 1 <= r['age_years'] < 3]
        elif age_filter == 'adult':
            rows = [r for r in rows if 3 <= r['age_years'] < 7]
        elif age_filter == 'senior':
            rows = [r for r in rows if r['age_years'] >= 7]

        sort_map = {
            'name': lambda r: (r['name'] or '').lower(),
            'species': lambda r: (r['species'] or '').lower(),
            'breed': lambda r: (r['breed'] or '').lower(),
            'gender': lambda r: (r['gender'] or '').lower(),
            'age_years': lambda r: r['age_years'],
            'partner_name': lambda r: (r['partner_name'] or '').lower(),
            'last_visit_date': lambda r: r['last_visit_date'] or '',
            'health_status': lambda r: (r['health_status'] or '').lower(),
        }
        rows.sort(key=sort_map.get(sort_by, sort_map['name']), reverse=(sort_dir == 'desc'))

        total_filtered = len(rows)
        page = max(int(page or 1), 1)
        page_size = max(int(page_size or 10), 1)
        total_pages = max((total_filtered + page_size - 1) // page_size, 1)
        page = min(page, total_pages)
        start = (page - 1) * page_size

        return {
            'user_label': self.env.user.name or 'Clinic Staff',
            'kpis': kpis,
            'breeds': breeds,
            'rows': rows[start:start + page_size],
            'export_rows': rows,
            'pagination': {
                'page': page,
                'page_size': page_size,
                'total_records': total_filtered,
                'total_pages': total_pages,
            },
        }

    @api.model
    def get_parent_options(self, search=''):
        self._check_internal_access()
        domain = [('is_pet_parent', '=', True)]
        q = (search or '').strip()
        if q:
            domain += [
                '|', '|', '|',
                ('name', 'ilike', q),
                ('phone', 'ilike', q),
                ('email', 'ilike', q),
                ('pawcare_code', 'ilike', q),
            ]
        partners = self.env['res.partner'].search(domain, order='name asc', limit=50)
        return [{
            'id': p.id,
            'name': p.name,
            'code': p.pawcare_code or '',
            'phone': p.phone or '',
            'email': p.email or '',
            'city': p.city or '',
        } for p in partners]

    @api.model
    def check_microchip_duplicate(self, microchip, exclude_id=False):
        self._check_internal_access()
        chip = (microchip or '').strip().upper()
        if not chip:
            return {'duplicate': False}
        domain = [('microchip_number', '=ilike', chip)]
        if exclude_id:
            domain.append(('id', '!=', int(exclude_id)))
        match = self.env['pawcare.pet'].with_context(active_test=False).search(domain, limit=1)
        if match:
            return {
                'duplicate': True,
                'message': _('Microchip "%(chip)s" is already registered to %(name)s (%(code)s).',
                             chip=chip, name=match.name, code=match.code or '—'),
            }
        return {'duplicate': False}

    @api.model
    def save_pet(self, vals, pet_id=False):
        self._check_write_access()
        name = (vals.get('name') or '').strip()
        species = vals.get('species') or ''
        partner_id = int(vals.get('partner_id') or 0)
        chip = (vals.get('microchip_number') or '').strip().upper()
        today = date.today()

        if not name:
            raise ValidationError(_('Pet name is required.'))
        if species not in ('dog', 'cat', 'bird', 'rabbit', 'other'):
            raise ValidationError(_('Please select a valid species.'))
        if not partner_id or not self.env['res.partner'].browse(partner_id).exists():
            raise ValidationError(_('Please select a valid existing Pet Parent.'))

        raw_weight = vals.get('weight')
        weight = 0.0
        if raw_weight not in (None, '', False):
            try:
                weight = float(raw_weight)
            except (ValueError, TypeError):
                raise ValidationError(_('Weight must be a valid number.'))
            if weight <= 0:
                raise ValidationError(_('Weight must be greater than zero.'))

        dob = fields.Date.from_string(vals['date_of_birth']) if vals.get('date_of_birth') else False
        if dob and dob > today:
            raise ValidationError(_('Date of birth cannot be in the future.'))

        last_vac = fields.Date.from_string(vals['last_vaccination_date']) if vals.get('last_vaccination_date') else False
        next_vac = fields.Date.from_string(vals['next_vaccination_due_date']) if vals.get('next_vaccination_due_date') else False
        if last_vac and last_vac > today:
            raise ValidationError(_('Last vaccination date cannot be in the future.'))
        if last_vac and next_vac and next_vac < last_vac:
            raise ValidationError(_('Next vaccination due date cannot be before last vaccination date.'))

        if chip:
            dup = self.check_microchip_duplicate(chip, exclude_id=pet_id)
            if dup['duplicate']:
                raise ValidationError(dup['message'])

        clean_vals = {
            'name': name,
            'species': species,
            'breed': (vals.get('breed') or '').strip() or False,
            'gender': vals.get('gender') or 'unknown',
            'date_of_birth': dob,
            'color': (vals.get('color') or '').strip() or False,
            'weight': weight,
            'microchip_number': chip or False,
            'blood_group': (vals.get('blood_group') or '').strip() or False,
            'partner_id': partner_id,
            'health_status': vals.get('health_status') or 'healthy',
            'temperament': vals.get('temperament') or 'calm',
            'is_neutered': bool(vals.get('is_neutered')),
            'allergies': (vals.get('allergies') or '').strip() or False,
            'medical_conditions': (vals.get('medical_conditions') or '').strip() or False,
            'special_care_instructions': (vals.get('special_care_instructions') or '').strip() or False,
            'dietary_requirements': (vals.get('dietary_requirements') or '').strip() or False,
            'last_vaccination_date': last_vac,
            'next_vaccination_due_date': next_vac,
            'registration_date': fields.Date.from_string(vals['registration_date']) if vals.get('registration_date') else today,
            'notes': (vals.get('notes') or '').strip() or False,
            'active': bool(vals.get('active', True)),
        }

        if vals.get('image_1920'):
            img_data = vals['image_1920']
            if ',' in img_data:
                img_data = img_data.split(',', 1)[1]
            # Server-side sanity check: valid base64, magic bytes & max ~5MB
            try:
                raw = base64.b64decode(img_data)
            except Exception:
                raise ValidationError(_('Uploaded pet photo is not a valid image file.'))
            if len(raw) > 5 * 1024 * 1024:
                raise ValidationError(_('Pet photo must be smaller than 5 MB.'))
            if not _is_valid_image_bytes(raw):
                raise ValidationError(_('Only JPEG, PNG, GIF, or WebP images are allowed.'))
            clean_vals['image_1920'] = img_data
        elif vals.get('clear_image'):
            clean_vals['image_1920'] = False

        Pet = self.env['pawcare.pet'].with_context(active_test=False)
        # Only Veterinarians and Clinic Managers/Admins may edit clinical medical fields
        if not self._can_view_medical():
            for restricted in ('blood_group', 'allergies', 'medical_conditions'):
                clean_vals.pop(restricted, None)
        if pet_id:
            pet = Pet.browse(int(pet_id)).exists()
            if not pet:
                raise UserError(_('Pet record not found.'))
            pet.write(clean_vals)
        else:
            pet = Pet.create(clean_vals)

        return {'ok': True, 'pet': self._serialize_pet_row(pet)}

    @api.model
    def toggle_archive_pet(self, pet_id):
        user = self.env.user
        if not (
            self.env.su
            or user.has_group('pawcare_core.group_pawcare_admin')
            or user.has_group('pawcare_core.group_pawcare_manager')
        ):
            raise AccessError(_('Only Clinic Managers or Administrators can archive or restore pet profiles.'))
        pet = self.env['pawcare.pet'].with_context(active_test=False).browse(int(pet_id)).exists()
        if not pet:
            raise UserError(_('Pet record not found.'))
        new_active = not pet.active
        pet.write({'active': new_active})
        return {
            'ok': True,
            'active': new_active,
            'message': _('"%s" restored to active profiles.', pet.name) if new_active else _('"%s" safely archived (all medical & history records preserved).', pet.name),
        }

    @api.model
    def get_pet_detail(self, pet_id):
        self._check_internal_access()
        can_med = self._can_view_medical()
        can_rx = self._can_view_prescriptions()
        pet = self.env['pawcare.pet'].with_context(active_test=False).browse(int(pet_id)).exists()
        if not pet:
            raise UserError(_('Pet record not found.'))

        today = date.today()
        soon = today + timedelta(days=30)

        consultations = [{
            'id': c.id,
            'name': c.name,
            'date': fields.Datetime.to_string(c.consultation_date) if c.consultation_date else '',
            'vet_name': c.vet_id.name,
            'weight': c.weight,
            'temperature': c.temperature,
            'symptoms': c.symptoms or '',
            'diagnosis': c.diagnosis or '',
            'treatment_plan': c.treatment_plan or '',
            'follow_up_date': str(c.follow_up_date) if c.follow_up_date else '',
            'state': c.state,
        } for c in self.env['pawcare.consultation'].search([('pet_id', '=', pet.id)], order='consultation_date desc')] if can_med else []

        vaccinations = []
        reminders = []
        Vac = self.env['pawcare.vaccination']
        if Vac.has_access('read'):
            for v in Vac.search([('pet_id', '=', pet.id)], order='next_due_date asc'):
                row = {
                    'id': v.id,
                    'name': v.name,
                    'vaccine_name': v.vaccine_name,
                    'batch_number': v.batch_number or '',
                    'vet_name': v.vet_id.name if v.vet_id else '',
                    'date_administered': str(v.date_administered) if v.date_administered else '',
                    'next_due_date': str(v.next_due_date) if v.next_due_date else '',
                    'state': v.state,
                }
                vaccinations.append(row)
                if v.state in ('overdue', 'due_today') or (v.next_due_date and today < v.next_due_date <= soon):
                    reminders.append({
                        'vaccine_name': v.vaccine_name,
                        'next_due_date': str(v.next_due_date),
                        'state': v.state,
                    })

        if not reminders and pet.next_vaccination_due_date and pet.next_vaccination_due_date <= soon:
            reminders.append({
                'vaccine_name': 'Next Scheduled Vaccination',
                'next_due_date': str(pet.next_vaccination_due_date),
                'state': 'overdue' if pet.next_vaccination_due_date < today else 'due_soon',
            })

        Appt = self.env['pawcare.appointment']
        appointments = [{
            'id': a.id,
            'name': a.name,
            'start_datetime': fields.Datetime.to_string(a.start_datetime) if a.start_datetime else '',
            'service_type': dict(a._fields['service_type'].selection).get(a.service_type, a.service_type),
            'staff_name': a.staff_id.name,
            'room_name': a.room_id.name,
            'reason': a.reason or '',
            'state': a.state,
        } for a in Appt.search([('pet_id', '=', pet.id)], order='start_datetime desc')] if Appt.has_access('read') else []

        Rx = self.env['pawcare.prescription']
        prescriptions = [{
            'id': rx.id,
            'name': rx.name,
            'date': str(rx.prescription_date) if rx.prescription_date else '',
            'vet_name': rx.vet_id.name,
            'notes': rx.notes or '',
            'lines': [{
                'product': line.product_id.name,
                'dosage': line.dosage,
                'frequency': line.frequency,
                'duration': line.duration,
                'instructions': line.instructions or '',
            } for line in rx.line_ids],
        } for rx in Rx.search([('pet_id', '=', pet.id)], order='prescription_date desc')] if (can_rx and Rx.has_access('read')) else []

        Groom = self.env['pawcare.grooming']
        groomings = [{
            'id': g.id,
            'name': g.name,
            'date': fields.Datetime.to_string(g.scheduled_datetime) if g.scheduled_datetime else '',
            'groomer_name': g.groomer_id.name,
            'price': g.price,
            'bath_done': g.bath_done,
            'haircut_done': g.haircut_done,
            'nail_trim_done': g.nail_trim_done,
            'ear_clean_done': g.ear_clean_done,
            'state': g.state,
        } for g in Groom.search([('pet_id', '=', pet.id)], order='scheduled_datetime desc')] if Groom.has_access('read') else []

        return {
            'can_view_medical': can_med,
            'can_view_prescriptions': can_rx,
            'pet': self._serialize_pet_row(pet),
            'reminders': reminders,
            'consultations': consultations,
            'vaccinations': vaccinations,
            'appointments': appointments,
            'prescriptions': prescriptions,
            'groomings': groomings,
        }
