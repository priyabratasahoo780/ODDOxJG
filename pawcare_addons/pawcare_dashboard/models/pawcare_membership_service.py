# -*- coding: utf-8 -*-
import re
from datetime import date, datetime, timedelta
import pytz
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError

_ALLOWED_CATEGORIES = {'veterinary', 'vaccination', 'grooming', 'wellness', 'combined'}
_ALLOWED_BILLING_TYPES = {'fixed', 'recurring'}
_ALLOWED_STATES = {'draft', 'active', 'paused', 'expired', 'cancelled', 'renewal_due', 'all'}


class PawcareMembershipServiceApi(models.AbstractModel):
    _name = 'pawcare.membership.service.api'
    _description = 'PawCare Packages & Memberships 2-Page ORM Service'

    def _local_today(self):
        tz_name = self.env.user.tz or self.env.context.get('tz') or 'Asia/Kolkata'
        try:
            tz = pytz.timezone(tz_name)
        except Exception:
            tz = pytz.timezone('Asia/Kolkata')
        return datetime.now(tz).date()

    def _is_manager(self):
        user = self.env.user
        return (
            self.env.su
            or user.has_group('pawcare_core.group_pawcare_admin')
            or user.has_group('pawcare_core.group_pawcare_manager')
        )

    def _can_operate(self):
        return (
            self._is_manager()
            or self.env.user.has_group('pawcare_core.group_pawcare_front_desk')
        )

    def _can_read(self):
        return (
            self._can_operate()
            or self.env.user.has_group('pawcare_core.group_pawcare_pharmacy')
        )

    def _check_read_access(self):
        if not self._can_read():
            raise AccessError(_('You are not authorized to access Packages & Memberships.'))

    def _check_operate_access(self):
        if not self._can_operate():
            raise AccessError(_('Only Front Desk or Clinic Managers can perform membership operations.'))

    def _check_manager_access(self):
        if not self._is_manager():
            raise AccessError(_('Only Clinic Managers or Admins can create or modify packages.'))

    def _safe_int(self, val, label='value'):
        if val in (None, False, '', 'all'):
            return 0
        try:
            return int(val)
        except (ValueError, TypeError):
            raise ValidationError(_('Invalid numeric %(label)s.', label=label))

    def _safe_float(self, val, label='amount'):
        try:
            return float(val)
        except (ValueError, TypeError):
            raise ValidationError(_('Invalid numeric %(label)s.', label=label))

    def _safe_date(self, val, label='date'):
        if not val:
            return False
        if isinstance(val, date):
            return val
        try:
            d = fields.Date.from_string(str(val).strip())
        except Exception:
            raise ValidationError(_('Invalid %(label)s format. Expected YYYY-MM-DD.', label=label))
        if not d:
            raise ValidationError(_('Invalid %(label)s format. Expected YYYY-MM-DD.', label=label))
        return d

    def _serialize_package(self, pkg, active_counts=None, sold_counts=None):
        cat_map = dict(pkg._fields['category'].selection)
        bill_map = dict(pkg._fields['billing_type'].selection)
        parts = []
        if pkg.included_consultations == -1:
            parts.append('Unlimited Consults')
        elif pkg.included_consultations > 0:
            parts.append(f'{pkg.included_consultations} Consults')
        if pkg.included_vaccinations > 0:
            parts.append(f'{pkg.included_vaccinations} Vaccines')
        if pkg.included_deworming > 0:
            parts.append(f'{pkg.included_deworming} Deworming')
        if pkg.included_grooming > 0:
            parts.append(f'{pkg.included_grooming} Grooming')
        if pkg.included_boarding_nights > 0:
            parts.append(f'{pkg.included_boarding_nights} Boarding Nights')
        if pkg.pharmacy_discount_pct > 0:
            disc_txt = int(pkg.pharmacy_discount_pct) if pkg.pharmacy_discount_pct.is_integer() else pkg.pharmacy_discount_pct
            parts.append(f'{disc_txt}% Rx Disc.')
        return {
            'id': pkg.id,
            'name': pkg.name,
            'category': pkg.category or 'combined',
            'category_label': cat_map.get(pkg.category or 'combined', 'Combined Care'),
            'billing_type': pkg.billing_type or 'fixed',
            'billing_type_label': bill_map.get(pkg.billing_type or 'fixed', 'Fixed-Duration'),
            'price': round(pkg.price or 0.0, 2),
            'duration_days': pkg.duration_days or 365,
            'included_consultations': pkg.included_consultations,
            'included_vaccinations': pkg.included_vaccinations,
            'included_deworming': pkg.included_deworming,
            'included_grooming': pkg.included_grooming,
            'included_boarding_nights': pkg.included_boarding_nights,
            'pharmacy_discount_pct': pkg.pharmacy_discount_pct or 0.0,
            'allow_duplicate_active': bool(pkg.allow_duplicate_active),
            'allow_pause': bool(pkg.allow_pause),
            'max_pause_days': pkg.max_pause_days or 0,
            'usage_limits_note': pkg.usage_limits_note or '',
            'terms_conditions': pkg.terms_conditions or '',
            'description': pkg.description or '',
            'services_summary': parts,
            'active_customers': (active_counts or {}).get(pkg.id, 0),
            'total_sold': (sold_counts or {}).get(pkg.id, 0),
            'active': bool(pkg.active),
        }

    def _serialize_membership(self, m):
        st_map = dict(m._fields['state'].selection)
        pay_map = dict(m._fields['payment_status'].selection)
        rem_label = f'∞ + {m.remaining_credits}' if m.has_unlimited_consults else f'{m.remaining_credits} / {m.total_credits}'
        return {
            'id': m.id,
            'name': m.name,
            'partner_id': m.partner_id.id,
            'partner_name': m.partner_id.name,
            'pet_id': m.pet_id.id if m.pet_id else False,
            'pet_name': m.pet_id.name if m.pet_id else 'All Pets',
            'package_id': m.package_id.id,
            'package_name': m.package_id.name,
            'package_category': m.package_id.category or 'combined',
            'purchase_date': str(m.purchase_date) if m.purchase_date else '',
            'start_date': str(m.start_date) if m.start_date else '',
            'expiry_date': str(m.expiry_date) if m.expiry_date else '',
            'total_price': round(m.total_price or m.package_id.price or 0.0, 2),
            'invoice_id': m.invoice_id.id if m.invoice_id else False,
            'invoice_name': m.invoice_id.name if m.invoice_id else '',
            'payment_status': m.payment_status,
            'payment_status_label': pay_map.get(m.payment_status, 'Not Invoiced'),
            'consultations_used': m.consultations_used,
            'vaccinations_used': m.vaccinations_used,
            'deworming_used': m.deworming_used,
            'grooming_used': m.grooming_used,
            'boarding_used': m.boarding_used,
            'total_credits': m.total_credits,
            'remaining_credits': m.remaining_credits,
            'has_unlimited_consults': bool(m.has_unlimited_consults),
            'credits_label': rem_label,
            'pharmacy_discount_pct': m.pharmacy_discount_pct or 0.0,
            'is_renewal_due': bool(m.is_renewal_due),
            'renewed_from': m.renewed_from_id.name if m.renewed_from_id else '',
            'renewal_count': m.renewal_count or 0,
            'pause_reason': m.pause_reason or '',
            'cancel_reason': m.cancel_reason or '',
            'allow_pause': bool(m._eff_term('allow_pause')),
            'state': m.state,
            'state_label': st_map.get(m.state, m.state),
        }

    def _serialize_redemption(self, r):
        st_map = dict(r._fields['service_type'].selection)
        return {
            'id': r.id,
            'membership_id': r.membership_id.id,
            'membership_ref': r.membership_id.name,
            'service_date': str(r.service_date) if r.service_date else '',
            'service_type': r.service_type,
            'service_type_label': st_map.get(r.service_type, r.service_type),
            'pet_name': r.pet_id.name if r.pet_id else '—',
            'staff_name': r.staff_name or (r.staff_user_id.name if r.staff_user_id else '—'),
            'remaining_after': 'Unlimited' if r.remaining_after == -1 else r.remaining_after,
            'is_override': bool(r.is_override),
            'override_reason': r.override_reason or '',
            'reference': r.reference or '',
            'notes': r.notes or '',
        }

    @api.model
    def get_dashboard_data(self, category='all', status='all', date_from='', date_to=''):
        self._check_read_access()
        Package = self.env['pawcare.service.package'].with_context(active_test=False)
        Membership = self.env['pawcare.membership']

        pkg_domain = []
        if category and category != 'all':
            if category not in _ALLOWED_CATEGORIES:
                raise ValidationError(_('Invalid category filter.'))
            pkg_domain.append(('category', '=', category))
        all_pkgs = Package.search(pkg_domain)
        active_pkgs = all_pkgs.filtered(lambda p: p.active)

        if status and status not in _ALLOWED_STATES:
            raise ValidationError(_('Invalid status filter.'))

        mem_domain = []
        if category and category != 'all':
            mem_domain.append(('package_id.category', '=', category))
        if status and status not in ('all', 'renewal_due'):
            mem_domain.append(('state', '=', status))
        dt_from = self._safe_date(date_from, 'start date')
        dt_to = self._safe_date(date_to, 'end date')
        if dt_from and dt_to and dt_to < dt_from:
            raise ValidationError(_('End date cannot be earlier than start date.'))
        if dt_from:
            mem_domain.append(('purchase_date', '>=', dt_from))
        if dt_to:
            mem_domain.append(('purchase_date', '<=', dt_to))

        memberships = Membership.search(mem_domain)
        if status == 'renewal_due':
            memberships = memberships.filtered(lambda m: m.is_renewal_due)

        all_mems = Membership.search([])
        active_counts = {}
        sold_counts = {}
        for m in all_mems:
            pid = m.package_id.id
            if m.state in ('active', 'paused', 'expired'):
                sold_counts[pid] = sold_counts.get(pid, 0) + 1
            if m.state == 'active':
                active_counts[pid] = active_counts.get(pid, 0) + 1

        today = self._local_today()
        raw_days = self.env['ir.config_parameter'].sudo().get_param('pawcare.membership_reminder_days', 30)
        try:
            reminder_days = max(int(raw_days), 0)
        except (ValueError, TypeError):
            reminder_days = 30
        cutoff = today + timedelta(days=reminder_days)

        # Exclude cancelled and unpaid draft memberships from sold/revenue KPIs
        confirmed_mems = memberships.filtered(lambda m: m.state in ('active', 'paused', 'expired'))
        active_mems = memberships.filtered(lambda m: m.state == 'active')
        expiring_mems = active_mems.filtered(lambda m: m.expiry_date and today <= m.expiry_date <= cutoff)
        renewals_count = len(memberships.filtered(lambda m: bool(m.renewed_from_id) and m.state != 'cancelled'))
        total_revenue = sum((m.total_price or 0.0) for m in confirmed_mems) if self._can_operate() else 0.0

        perf_buckets = {}
        for m in confirmed_mems:
            key = m.package_id.name
            if key not in perf_buckets:
                perf_buckets[key] = {'label': key, 'count': 0, 'revenue': 0.0}
            perf_buckets[key]['count'] += 1
            perf_buckets[key]['revenue'] += (m.total_price or 0.0)
        max_rev = max((v['revenue'] for v in perf_buckets.values()), default=1.0) or 1.0
        package_chart = [
            {
                'label': v['label'],
                'count': v['count'],
                'revenue': round(v['revenue'], 2) if self._can_operate() else 0.0,
                'pct': round((v['revenue'] / max_rev) * 100),
            }
            for v in sorted(perf_buckets.values(), key=lambda x: x['revenue'], reverse=True)
        ]

        st_labels = dict(Membership._fields['state'].selection)
        st_buckets = {}
        for m in memberships:
            st_buckets[m.state] = st_buckets.get(m.state, 0) + 1
        total_st = len(memberships) or 1
        status_chart = [
            {'state': k, 'label': st_labels.get(k, k), 'count': v, 'pct': round((v / total_st) * 100)}
            for k, v in st_buckets.items()
        ]

        recent_msgs = self.env['mail.message'].search([
            ('model', '=', 'pawcare.membership'),
            ('message_type', 'in', ('comment', 'notification')),
            ('body', '!=', False),
        ], order='date desc', limit=8)
        activity_rows = []
        for msg in recent_msgs:
            clean_body = re.sub(r'<[^>]+>', '', msg.body or '').strip()
            if not clean_body:
                continue
            activity_rows.append({
                'id': msg.id,
                'date': fields.Datetime.to_string(msg.date)[:16] if msg.date else '',
                'author': msg.author_id.name if msg.author_id else 'System',
                'body': clean_body[:140],
                'res_id': msg.res_id,
            })

        return {
            'today': str(today),
            'is_manager': self._is_manager(),
            'can_operate': self._can_operate(),
            'kpis': {
                'total_packages': len(active_pkgs),
                'active_memberships': len(active_mems),
                'packages_sold': len(confirmed_mems),
                'expiring_soon': len(expiring_mems),
                'total_revenue': round(total_revenue, 2),
                'renewals': renewals_count,
            },
            'package_chart': package_chart,
            'status_chart': status_chart,
            'packages': [self._serialize_package(p, active_counts, sold_counts) for p in all_pkgs],
            'recent_purchases': [self._serialize_membership(m) for m in memberships.sorted(key=lambda r: (r.purchase_date or date.min, r.id), reverse=True)[:6]],
            'upcoming_expirations': [self._serialize_membership(m) for m in expiring_mems.sorted(key=lambda r: r.expiry_date or date.max)[:6]],
            'recent_activity': activity_rows,
        }

    @api.model
    def get_package_workspace(self, package_id=False, search='', status='all', sort_by='purchase_date', sort_dir='desc', page=1, page_size=10, membership_id=False):
        self._check_read_access()
        Package = self.env['pawcare.service.package'].with_context(active_test=False)
        Membership = self.env['pawcare.membership']

        all_pkgs = Package.search([], order='active desc, price asc')
        all_mems = Membership.search([])
        active_counts = {}
        sold_counts = {}
        for m in all_mems:
            pid = m.package_id.id
            if m.state in ('active', 'paused', 'expired'):
                sold_counts[pid] = sold_counts.get(pid, 0) + 1
            if m.state == 'active':
                active_counts[pid] = active_counts.get(pid, 0) + 1

        pkg_id = self._safe_int(package_id, 'package ID')
        selected_pkg = Package.browse(pkg_id).exists() if pkg_id else (all_pkgs[:1] if all_pkgs else False)
        mem_domain = []
        if selected_pkg:
            mem_domain.append(('package_id', '=', selected_pkg.id))
        if status and status not in ('all', 'renewal_due'):
            if status not in _ALLOWED_STATES:
                raise ValidationError(_('Invalid status filter.'))
            mem_domain.append(('state', '=', status))
        q = (search or '').strip()
        if q:
            mem_domain += ['|', '|', ('name', 'ilike', q), ('partner_id.name', 'ilike', q), ('pet_id.name', 'ilike', q)]

        mems = Membership.search(mem_domain)
        if status == 'renewal_due':
            mems = mems.filtered(lambda m: m.is_renewal_due)

        rows = [self._serialize_membership(m) for m in mems]
        sort_map = {
            'name': lambda r: r['name'],
            'partner_name': lambda r: (r['partner_name'] or '').lower(),
            'purchase_date': lambda r: r['purchase_date'] or '',
            'expiry_date': lambda r: r['expiry_date'] or '',
            'total_price': lambda r: r['total_price'],
            'remaining_credits': lambda r: r['remaining_credits'],
        }
        rows.sort(key=sort_map.get(sort_by, sort_map['purchase_date']), reverse=(sort_dir == 'desc'))

        total = len(rows)
        page_num = max(self._safe_int(page, 'page') or 1, 1)
        size_num = min(max(self._safe_int(page_size, 'page size') or 10, 1), 100)
        total_pages = max((total + size_num - 1) // size_num, 1)
        page_num = min(page_num, total_pages)
        start = (page_num - 1) * size_num

        sel_mem = False
        mid = self._safe_int(membership_id, 'membership ID')
        if mid:
            sel_mem = Membership.browse(mid).exists()
        elif mems:
            sel_mem = mems[0]

        redemptions = []
        activity = []
        if sel_mem:
            redemptions = [self._serialize_redemption(r) for r in sel_mem.redemption_ids]
            msgs = self.env['mail.message'].search([
                ('model', '=', 'pawcare.membership'),
                ('res_id', '=', sel_mem.id),
                ('message_type', 'in', ('comment', 'notification')),
            ], order='date desc', limit=20)
            for msg in msgs:
                txt = re.sub(r'<[^>]+>', '', msg.body or '').strip()
                if txt:
                    activity.append({
                        'id': msg.id,
                        'date': fields.Datetime.to_string(msg.date)[:16] if msg.date else '',
                        'author': msg.author_id.name if msg.author_id else 'System',
                        'body': txt,
                    })

        return {
            'today': str(self._local_today()),
            'is_manager': self._is_manager(),
            'can_operate': self._can_operate(),
            'packages': [self._serialize_package(p, active_counts, sold_counts) for p in all_pkgs],
            'selected_package': self._serialize_package(selected_pkg, active_counts, sold_counts) if selected_pkg else None,
            'rows': rows[start:start + size_num],
            'pagination': {'page': page_num, 'page_size': size_num, 'total_records': total, 'total_pages': total_pages},
            'selected_membership': self._serialize_membership(sel_mem) if sel_mem else None,
            'redemptions': redemptions,
            'activity': activity,
        }

    @api.model
    def get_form_lookups(self):
        self._check_operate_access()
        parents = self.env['res.partner'].search([('is_pet_parent', '=', True)], order='name', limit=200)
        pets = self.env['pawcare.pet'].search([('active', '=', True)], order='name', limit=300)
        pkgs = self.env['pawcare.service.package'].search([('active', '=', True)], order='price asc')
        staff = self.env['res.users'].search([('share', '=', False)], order='name', limit=50)
        return {
            'parents': [{'id': p.id, 'name': p.name} for p in parents],
            'pets': [{'id': pt.id, 'name': pt.name, 'parent_id': pt.partner_id.id if pt.partner_id else False} for pt in pets],
            'packages': [{'id': pk.id, 'name': pk.name, 'price': pk.price, 'duration_days': pk.duration_days} for pk in pkgs],
            'staff': [{'id': u.id, 'name': u.name} for u in staff],
        }

    @api.model
    def save_package(self, vals, pkg_id=False):
        self._check_manager_access()
        if not isinstance(vals, dict):
            raise ValidationError(_('Invalid package payload.'))
        name = (vals.get('name') or '').strip()
        if not name:
            raise ValidationError(_('Package name is required.'))
        category = vals.get('category') or 'combined'
        if category not in _ALLOWED_CATEGORIES:
            raise ValidationError(_('Invalid package category.'))
        billing_type = vals.get('billing_type') or 'fixed'
        if billing_type not in _ALLOWED_BILLING_TYPES:
            raise ValidationError(_('Invalid package billing type.'))

        price = self._safe_float(vals.get('price') or 0.0, 'price')
        duration_days = self._safe_int(vals.get('duration_days') or 365, 'validity days')
        if price < 0 or duration_days <= 0:
            raise ValidationError(_('Price cannot be negative and validity must be greater than 0 days.'))

        Package = self.env['pawcare.service.package'].with_context(active_test=False)
        clean = {
            'name': name,
            'category': category,
            'billing_type': billing_type,
            'price': price,
            'duration_days': duration_days,
            'included_consultations': self._safe_int(vals.get('included_consultations') or 0, 'consultations'),
            'included_vaccinations': self._safe_int(vals.get('included_vaccinations') or 0, 'vaccinations'),
            'included_deworming': self._safe_int(vals.get('included_deworming') or 0, 'deworming'),
            'included_grooming': self._safe_int(vals.get('included_grooming') or 0, 'grooming'),
            'included_boarding_nights': self._safe_int(vals.get('included_boarding_nights') or 0, 'boarding nights'),
            'pharmacy_discount_pct': self._safe_float(vals.get('pharmacy_discount_pct') or 0.0, 'pharmacy discount'),
            'allow_duplicate_active': bool(vals.get('allow_duplicate_active', False)),
            'allow_pause': bool(vals.get('allow_pause', True)),
            'max_pause_days': self._safe_int(vals.get('max_pause_days') or 30, 'max pause days'),
            'usage_limits_note': (vals.get('usage_limits_note') or '').strip() or False,
            'terms_conditions': (vals.get('terms_conditions') or '').strip() or False,
            'description': (vals.get('description') or '').strip() or False,
            'active': bool(vals.get('active', True)),
        }
        if pkg_id:
            pid = self._safe_int(pkg_id, 'package ID')
            pkg = Package.browse(pid).exists()
            if not pkg:
                raise UserError(_('Package not found.'))
            pkg.write(clean)
        else:
            prod = self.env['product.product'].create({
                'name': name,
                'type': 'service',
                'list_price': clean['price'],
                'sale_ok': True,
                'purchase_ok': False,
            })
            clean['product_id'] = prod.id
            pkg = Package.create(clean)
        return {'ok': True, 'package_id': pkg.id}

    @api.model
    def toggle_package_active(self, pkg_id):
        self._check_manager_access()
        pid = self._safe_int(pkg_id, 'package ID')
        pkg = self.env['pawcare.service.package'].with_context(active_test=False).browse(pid).exists()
        if not pkg:
            raise UserError(_('Package not found.'))
        pkg.write({'active': not pkg.active})
        return {'ok': True, 'active': bool(pkg.active)}

    @api.model
    def assign_membership(self, vals):
        self._check_operate_access()
        if not isinstance(vals, dict):
            raise ValidationError(_('Invalid membership payload.'))
        partner_id = self._safe_int(vals.get('partner_id'), 'pet parent ID')
        package_id = self._safe_int(vals.get('package_id'), 'package ID')
        pet_id = self._safe_int(vals.get('pet_id'), 'pet ID') or False
        if not partner_id or not package_id:
            raise ValidationError(_('Pet Parent and Package are required.'))
        partner = self.env['res.partner'].browse(partner_id).exists()
        if not partner or not partner.is_pet_parent:
            raise ValidationError(_('Selected customer is not a valid Pet Parent.'))
        pkg = self.env['pawcare.service.package'].browse(package_id).exists()
        if not pkg or not pkg.active:
            raise UserError(_('Selected package does not exist or is inactive.'))
        if pet_id:
            pet = self.env['pawcare.pet'].browse(pet_id).exists()
            if not pet:
                raise ValidationError(_('Selected pet not found.'))
            if pet.partner_id != partner:
                raise ValidationError(_('Selected pet does not belong to this Pet Parent.'))

        start = self._safe_date(vals.get('start_date'), 'start date') or self._local_today()
        if vals.get('total_price') not in (None, False, '') and self._is_manager():
            total_price = self._safe_float(vals.get('total_price'), 'total price')
            if total_price < 0:
                raise ValidationError(_('Total price cannot be negative.'))
        else:
            total_price = pkg.price

        mem = self.env['pawcare.membership'].create({
            'partner_id': partner.id,
            'pet_id': pet_id,
            'package_id': pkg.id,
            'purchase_date': self._local_today(),
            'start_date': start,
            'total_price': total_price,
            'state': 'active' if vals.get('activate_now', True) else 'draft',
        })
        invoice_action = False
        if vals.get('create_invoice'):
            invoice_action = mem.action_create_invoice()
        return {'ok': True, 'membership_id': mem.id, 'name': mem.name, 'invoice_action': invoice_action}

    @api.model
    def redeem_benefit(self, membership_id, service_type, pet_id=False, staff_name='', notes='', override=False, override_reason='', service_date=''):
        self._check_operate_access()
        mid = self._safe_int(membership_id, 'membership ID')
        mem = self.env['pawcare.membership'].browse(mid).exists()
        if not mem:
            raise UserError(_('Membership not found.'))
        sdate = self._safe_date(service_date, 'service date') if service_date else None
        red = mem.action_redeem_service(
            service_type=service_type,
            pet_id=self._safe_int(pet_id, 'pet ID') or False,
            staff_name=staff_name,
            notes=notes,
            override=bool(override),
            override_reason=override_reason,
            service_date=sdate,
        )
        return {'ok': True, 'redemption_id': red.id}

    @api.model
    def renew_membership(self, membership_id, start_date=''):
        self._check_operate_access()
        mid = self._safe_int(membership_id, 'membership ID')
        mem = self.env['pawcare.membership'].browse(mid).exists()
        if not mem:
            raise UserError(_('Membership not found.'))
        sdate = self._safe_date(start_date, 'renewal start date') if start_date else None
        new_mem = mem.action_renew(start_date=sdate)
        return {'ok': True, 'new_membership_id': new_mem.id, 'new_ref': new_mem.name}

    @api.model
    def pause_membership(self, membership_id, reason=''):
        self._check_operate_access()
        mid = self._safe_int(membership_id, 'membership ID')
        mem = self.env['pawcare.membership'].browse(mid).exists()
        if not mem:
            raise UserError(_('Membership not found.'))
        mem.action_pause(reason=reason)
        return {'ok': True}

    @api.model
    def resume_membership(self, membership_id):
        self._check_operate_access()
        mid = self._safe_int(membership_id, 'membership ID')
        mem = self.env['pawcare.membership'].browse(mid).exists()
        if not mem:
            raise UserError(_('Membership not found.'))
        mem.action_resume()
        return {'ok': True}

    @api.model
    def cancel_membership(self, membership_id, reason=''):
        self._check_operate_access()
        if not (reason or '').strip():
            raise ValidationError(_('Please provide a cancellation reason.'))
        mid = self._safe_int(membership_id, 'membership ID')
        mem = self.env['pawcare.membership'].browse(mid).exists()
        if not mem:
            raise UserError(_('Membership not found.'))
        mem.action_cancel(reason=reason)
        return {'ok': True}

    @api.model
    def create_or_open_invoice(self, membership_id):
        self._check_operate_access()
        mid = self._safe_int(membership_id, 'membership ID')
        mem = self.env['pawcare.membership'].browse(mid).exists()
        if not mem:
            raise UserError(_('Membership not found.'))
        return mem.action_create_invoice()
