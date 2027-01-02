# -*- coding: utf-8 -*-
from datetime import date, timedelta
from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError


class PawcareMembershipServiceApi(models.AbstractModel):
    _name = 'pawcare.membership.service.api'
    _description = 'PawCare Packages & Memberships 2-Page ORM Service'

    def _is_manager(self):
        return self.env.user.has_group('pawcare_core.group_pawcare_manager') or self.env.su

    def _can_operate(self):
        return (
            self.env.user.has_group('pawcare_core.group_pawcare_front_desk')
            or self.env.user.has_group('pawcare_core.group_pawcare_manager')
            or self.env.su
        )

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
            parts.append(f'{int(pkg.pharmacy_discount_pct) if pkg.pharmacy_discount_pct.is_integer() else pkg.pharmacy_discount_pct}% Rx Disc.')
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
            'allow_pause': bool(m.package_id.allow_pause),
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
        Package = self.env['pawcare.service.package'].with_context(active_test=False)
        Membership = self.env['pawcare.membership']

        pkg_domain = []
        if category and category != 'all':
            pkg_domain.append(('category', '=', category))
        all_pkgs = Package.search(pkg_domain)
        active_pkgs = all_pkgs.filtered(lambda p: p.active)

        mem_domain = []
        if category and category != 'all':
            mem_domain.append(('package_id.category', '=', category))
        if status and status not in ('all', 'renewal_due'):
            mem_domain.append(('state', '=', status))
        if date_from:
            mem_domain.append(('purchase_date', '>=', date_from))
        if date_to:
            mem_domain.append(('purchase_date', '<=', date_to))

        memberships = Membership.search(mem_domain)
        if status == 'renewal_due':
            memberships = memberships.filtered(lambda m: m.is_renewal_due)

        all_mems = Membership.search([])
        active_counts = {}
        sold_counts = {}
        for m in all_mems:
            pid = m.package_id.id
            if m.state != 'cancelled':
                sold_counts[pid] = sold_counts.get(pid, 0) + 1
            if m.state == 'active':
                active_counts[pid] = active_counts.get(pid, 0) + 1

        today = date.today()
        reminder_days = int(self.env['ir.config_parameter'].sudo().get_param('pawcare.membership_reminder_days', 30))
        cutoff = today + timedelta(days=reminder_days)

        non_cancelled = memberships.filtered(lambda m: m.state != 'cancelled')
        active_mems = memberships.filtered(lambda m: m.state == 'active')
        expiring_mems = active_mems.filtered(lambda m: m.expiry_date and today <= m.expiry_date <= cutoff)
        renewals_count = len(memberships.filtered(lambda m: bool(m.renewed_from_id)))
        total_revenue = sum((m.total_price or m.package_id.price or 0.0) for m in non_cancelled)

        # Package performance chart
        perf_buckets = {}
        for m in non_cancelled:
            key = m.package_id.name
            if key not in perf_buckets:
                perf_buckets[key] = {'label': key, 'count': 0, 'revenue': 0.0}
            perf_buckets[key]['count'] += 1
            perf_buckets[key]['revenue'] += (m.total_price or m.package_id.price or 0.0)
        max_rev = max((v['revenue'] for v in perf_buckets.values()), default=1.0) or 1.0
        package_chart = [
            {
                'label': v['label'],
                'count': v['count'],
                'revenue': round(v['revenue'], 2),
                'pct': round((v['revenue'] / max_rev) * 100),
            }
            for v in sorted(perf_buckets.values(), key=lambda x: x['revenue'], reverse=True)
        ]

        # Status distribution
        st_labels = dict(Membership._fields['state'].selection)
        st_buckets = {}
        for m in memberships:
            st_buckets[m.state] = st_buckets.get(m.state, 0) + 1
        total_st = len(memberships) or 1
        status_chart = [
            {'state': k, 'label': st_labels.get(k, k), 'count': v, 'pct': round((v / total_st) * 100)}
            for k, v in st_buckets.items()
        ]

        # Recent membership activity from mail.message
        recent_msgs = self.env['mail.message'].search([
            ('model', '=', 'pawcare.membership'),
            ('message_type', 'in', ('comment', 'notification')),
            ('body', '!=', False),
        ], order='date desc', limit=8)
        activity_rows = []
        import re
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
            'is_manager': self._is_manager(),
            'can_operate': self._can_operate(),
            'kpis': {
                'total_packages': len(active_pkgs),
                'active_memberships': len(active_mems),
                'packages_sold': len(non_cancelled),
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
        Package = self.env['pawcare.service.package'].with_context(active_test=False)
        Membership = self.env['pawcare.membership']

        all_pkgs = Package.search([], order='active desc, price asc')
        all_mems = Membership.search([])
        active_counts = {}
        sold_counts = {}
        for m in all_mems:
            pid = m.package_id.id
            if m.state != 'cancelled':
                sold_counts[pid] = sold_counts.get(pid, 0) + 1
            if m.state == 'active':
                active_counts[pid] = active_counts.get(pid, 0) + 1

        selected_pkg = Package.browse(int(package_id)).exists() if package_id else (all_pkgs[:1] if all_pkgs else False)
        mem_domain = []
        if selected_pkg:
            mem_domain.append(('package_id', '=', selected_pkg.id))
        if status and status not in ('all', 'renewal_due'):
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
        page = max(int(page or 1), 1)
        page_size = max(int(page_size or 10), 1)
        total_pages = max((total + page_size - 1) // page_size, 1)
        page = min(page, total_pages)
        start = (page - 1) * page_size

        # Selected membership detail (redemption + activity history)
        sel_mem = False
        if membership_id:
            sel_mem = Membership.browse(int(membership_id)).exists()
        elif mems:
            sel_mem = mems[0]

        redemptions = []
        activity = []
        if sel_mem:
            redemptions = [self._serialize_redemption(r) for r in sel_mem.redemption_ids]
            import re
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
            'is_manager': self._is_manager(),
            'can_operate': self._can_operate(),
            'packages': [self._serialize_package(p, active_counts, sold_counts) for p in all_pkgs],
            'selected_package': self._serialize_package(selected_pkg, active_counts, sold_counts) if selected_pkg else None,
            'rows': rows[start:start + page_size],
            'pagination': {'page': page, 'page_size': page_size, 'total_records': total, 'total_pages': total_pages},
            'selected_membership': self._serialize_membership(sel_mem) if sel_mem else None,
            'redemptions': redemptions,
            'activity': activity,
        }

    @api.model
    def get_form_lookups(self):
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
        if not self._is_manager():
            raise UserError(_('Only Clinic Managers can create or modify packages.'))
        name = (vals.get('name') or '').strip()
        if not name:
            raise ValidationError(_('Package name is required.'))
        Package = self.env['pawcare.service.package'].with_context(active_test=False)
        clean = {
            'name': name,
            'category': vals.get('category') or 'combined',
            'billing_type': vals.get('billing_type') or 'fixed',
            'price': float(vals.get('price') or 0.0),
            'duration_days': int(vals.get('duration_days') or 365),
            'included_consultations': int(vals.get('included_consultations') or 0),
            'included_vaccinations': int(vals.get('included_vaccinations') or 0),
            'included_deworming': int(vals.get('included_deworming') or 0),
            'included_grooming': int(vals.get('included_grooming') or 0),
            'included_boarding_nights': int(vals.get('included_boarding_nights') or 0),
            'pharmacy_discount_pct': float(vals.get('pharmacy_discount_pct') or 0.0),
            'allow_duplicate_active': bool(vals.get('allow_duplicate_active', False)),
            'allow_pause': bool(vals.get('allow_pause', True)),
            'max_pause_days': int(vals.get('max_pause_days') or 30),
            'usage_limits_note': (vals.get('usage_limits_note') or '').strip() or False,
            'terms_conditions': (vals.get('terms_conditions') or '').strip() or False,
            'description': (vals.get('description') or '').strip() or False,
            'active': bool(vals.get('active', True)),
        }
        if pkg_id:
            pkg = Package.browse(int(pkg_id)).exists()
            if not pkg:
                raise UserError(_('Package not found.'))
            pkg.write(clean)
        else:
            # Link or create native service product for Odoo Sales/Accounting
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
        if not self._is_manager():
            raise UserError(_('Only Clinic Managers can activate or deactivate packages.'))
        pkg = self.env['pawcare.service.package'].with_context(active_test=False).browse(int(pkg_id)).exists()
        if not pkg:
            raise UserError(_('Package not found.'))
        pkg.write({'active': not pkg.active})
        return {'ok': True, 'active': bool(pkg.active)}

    @api.model
    def assign_membership(self, vals):
        if not self._can_operate():
            raise UserError(_('Only Front Desk or Clinic Managers can assign memberships.'))
        partner_id = int(vals.get('partner_id') or 0)
        package_id = int(vals.get('package_id') or 0)
        if not partner_id or not package_id:
            raise ValidationError(_('Pet Parent and Package are required.'))
        pkg = self.env['pawcare.service.package'].browse(package_id).exists()
        if not pkg:
            raise UserError(_('Selected package does not exist.'))
        start = vals.get('start_date') or fields.Date.context_today(self)
        mem = self.env['pawcare.membership'].create({
            'partner_id': partner_id,
            'pet_id': int(vals['pet_id']) if vals.get('pet_id') else False,
            'package_id': pkg.id,
            'purchase_date': fields.Date.context_today(self),
            'start_date': start,
            'total_price': float(vals.get('total_price') or pkg.price),
            'state': 'active' if vals.get('activate_now', True) else 'draft',
        })
        invoice_action = False
        if vals.get('create_invoice'):
            invoice_action = mem.action_create_invoice()
        return {'ok': True, 'membership_id': mem.id, 'name': mem.name, 'invoice_action': invoice_action}

    @api.model
    def redeem_benefit(self, membership_id, service_type, pet_id=False, staff_name='', notes='', override=False, override_reason='', service_date=''):
        if not self._can_operate():
            raise UserError(_('Only authorized staff can redeem membership credits.'))
        mem = self.env['pawcare.membership'].browse(int(membership_id)).exists()
        if not mem:
            raise UserError(_('Membership not found.'))
        red = mem.action_redeem_service(
            service_type=service_type,
            pet_id=pet_id,
            staff_name=staff_name,
            notes=notes,
            override=bool(override),
            override_reason=override_reason,
            service_date=service_date or None,
        )
        return {'ok': True, 'redemption_id': red.id}

    @api.model
    def renew_membership(self, membership_id, start_date=''):
        if not self._can_operate():
            raise UserError(_('Only authorized staff can renew memberships.'))
        mem = self.env['pawcare.membership'].browse(int(membership_id)).exists()
        if not mem:
            raise UserError(_('Membership not found.'))
        new_mem = mem.action_renew(start_date=start_date or None)
        return {'ok': True, 'new_membership_id': new_mem.id, 'new_ref': new_mem.name}

    @api.model
    def pause_membership(self, membership_id, reason=''):
        if not self._can_operate():
            raise UserError(_('Only authorized staff can pause memberships.'))
        mem = self.env['pawcare.membership'].browse(int(membership_id)).exists()
        if not mem:
            raise UserError(_('Membership not found.'))
        mem.action_pause(reason=reason)
        return {'ok': True}

    @api.model
    def resume_membership(self, membership_id):
        if not self._can_operate():
            raise UserError(_('Only authorized staff can resume memberships.'))
        mem = self.env['pawcare.membership'].browse(int(membership_id)).exists()
        if not mem:
            raise UserError(_('Membership not found.'))
        mem.action_resume()
        return {'ok': True}

    @api.model
    def cancel_membership(self, membership_id, reason=''):
        if not self._can_operate():
            raise UserError(_('Only authorized staff can cancel memberships.'))
        if not (reason or '').strip():
            raise ValidationError(_('Please provide a cancellation reason.'))
        mem = self.env['pawcare.membership'].browse(int(membership_id)).exists()
        if not mem:
            raise UserError(_('Membership not found.'))
        mem.action_cancel(reason=reason)
        return {'ok': True}

    @api.model
    def create_or_open_invoice(self, membership_id):
        mem = self.env['pawcare.membership'].browse(int(membership_id)).exists()
        if not mem:
            raise UserError(_('Membership not found.'))
        return mem.action_create_invoice()
