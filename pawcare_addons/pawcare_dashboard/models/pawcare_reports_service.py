# -*- coding: utf-8 -*-
import base64
import csv
import io
from datetime import date, datetime, time, timedelta
import pytz
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


REPORT_CATALOG = [
    # 1. Financial Reports
    {'key': 'revenue_summary', 'cat': 'financial', 'label': 'Revenue Summary', 'sensitive': True},
    {'key': 'service_revenue', 'cat': 'financial', 'label': 'Service-wise Revenue', 'sensitive': True},
    {'key': 'payment_methods', 'cat': 'financial', 'label': 'Payment Method Summary', 'sensitive': True},
    {'key': 'outstanding_invoices', 'cat': 'financial', 'label': 'Outstanding Invoices', 'sensitive': True},
    {'key': 'tax_gst_summary', 'cat': 'financial', 'label': 'Tax / GST Summary', 'sensitive': True},
    {'key': 'refunds', 'cat': 'financial', 'label': 'Refunds & Credit Notes', 'sensitive': True},
    {'key': 'payment_collection', 'cat': 'financial', 'label': 'Payment Collection', 'sensitive': True},
    # 2. Appointment & Veterinary Reports
    {'key': 'appointment_summary', 'cat': 'clinical', 'label': 'Appointment Summary', 'sensitive': False},
    {'key': 'appointment_status', 'cat': 'clinical', 'label': 'Appointment Status', 'sensitive': False},
    {'key': 'vet_workload', 'cat': 'clinical', 'label': 'Veterinarian Workload', 'sensitive': False},
    {'key': 'consultation_summary', 'cat': 'clinical', 'label': 'Consultation Summary', 'sensitive': True},
    {'key': 'followup_summary', 'cat': 'clinical', 'label': 'Follow-up Summary', 'sensitive': False},
    {'key': 'noshow_analysis', 'cat': 'clinical', 'label': 'No-show Analysis', 'sensitive': False},
    # 3. Customer & Pet Reports
    {'key': 'parent_growth', 'cat': 'customers', 'label': 'Pet Parent Growth', 'sensitive': False},
    {'key': 'visit_history', 'cat': 'customers', 'label': 'Customer Visit History', 'sensitive': False},
    {'key': 'active_customers', 'cat': 'customers', 'label': 'Active Customers', 'sensitive': False},
    {'key': 'pets_species_breed', 'cat': 'customers', 'label': 'Registered Pets by Species / Breed', 'sensitive': False},
    {'key': 'customer_retention', 'cat': 'customers', 'label': 'Customer Retention', 'sensitive': False},
    # 4. Grooming & Boarding Reports
    {'key': 'grooming_performance', 'cat': 'services', 'label': 'Grooming Service Performance', 'sensitive': False},
    {'key': 'groomer_workload', 'cat': 'services', 'label': 'Groomer Workload', 'sensitive': False},
    {'key': 'boarding_bookings', 'cat': 'services', 'label': 'Boarding Bookings', 'sensitive': False},
    {'key': 'kennel_occupancy', 'cat': 'services', 'label': 'Kennel Occupancy', 'sensitive': False},
    {'key': 'boarding_revenue', 'cat': 'services', 'label': 'Boarding Revenue', 'sensitive': True},
    {'key': 'care_checklist', 'cat': 'services', 'label': 'Care Checklist Completion', 'sensitive': False},
    # 5. Pharmacy & Inventory Reports
    {'key': 'product_stock', 'cat': 'pharmacy', 'label': 'Product Stock Summary', 'sensitive': False},
    {'key': 'stock_movement', 'cat': 'pharmacy', 'label': 'Stock Movement', 'sensitive': False},
    {'key': 'low_stock', 'cat': 'pharmacy', 'label': 'Low Stock Report', 'sensitive': False},
    {'key': 'expiry_batches', 'cat': 'pharmacy', 'label': 'Expiry / Batches', 'sensitive': False},
    {'key': 'purchase_summary', 'cat': 'pharmacy', 'label': 'Purchase Summary', 'sensitive': True},
    {'key': 'medicine_sales', 'cat': 'pharmacy', 'label': 'Medicine Sales', 'sensitive': True},
    # 6. Packages & Membership Reports
    {'key': 'package_sales', 'cat': 'memberships', 'label': 'Package Sales', 'sensitive': True},
    {'key': 'active_memberships', 'cat': 'memberships', 'label': 'Active Memberships', 'sensitive': False},
    {'key': 'expiring_memberships', 'cat': 'memberships', 'label': 'Expiring Memberships', 'sensitive': False},
    {'key': 'membership_renewals', 'cat': 'memberships', 'label': 'Membership Renewals', 'sensitive': False},
    {'key': 'credit_utilization', 'cat': 'memberships', 'label': 'Service Credit Utilization', 'sensitive': False},
]


def _csv_safe(val):
    if isinstance(val, (int, float)):
        return val
    s = str(val if val is not None else '')
    if s and s[0] in ('=', '+', '-', '@', '\t', '\r'):
        return "'" + s
    return s


class PawcareReportsServiceApi(models.AbstractModel):
    _name = 'pawcare.reports.service.api'
    _description = 'PawCare Reports & Analytics 2-Page ORM Service'

    def _get_tz(self):
        tz_name = self.env.user.tz or self.env.context.get('tz') or 'Asia/Kolkata'
        try:
            return pytz.timezone(tz_name)
        except Exception:
            return pytz.timezone('Asia/Kolkata')

    def _local_today(self):
        return datetime.now(self._get_tz()).date()

    def _local_bounds_utc(self, start_d, end_d):
        tz = self._get_tz()
        s_utc = tz.localize(datetime.combine(start_d, time.min)).astimezone(pytz.utc).replace(tzinfo=None)
        e_utc = tz.localize(datetime.combine(end_d, time.max)).astimezone(pytz.utc).replace(tzinfo=None)
        return s_utc, e_utc

    def _is_manager(self):
        user = self.env.user
        return (
            self.env.su
            or user.has_group('pawcare_core.group_pawcare_admin')
            or user.has_group('pawcare_core.group_pawcare_manager')
            or user.has_group('account.group_account_manager')
        )

    def _can_view_medical(self):
        return self._is_manager() or self.env.user.has_group('pawcare_core.group_pawcare_vet')

    def _can_view_pharmacy(self):
        return self._is_manager() or self.env.user.has_group('pawcare_core.group_pawcare_pharmacy')

    def _is_internal_clinic_user(self):
        user = self.env.user
        return (
            self._is_manager()
            or user.has_group('pawcare_core.group_pawcare_front_desk')
            or user.has_group('pawcare_core.group_pawcare_vet')
            or user.has_group('pawcare_core.group_pawcare_groomer')
            or user.has_group('pawcare_core.group_pawcare_caretaker')
            or user.has_group('pawcare_core.group_pawcare_pharmacy')
        )

    def _check_internal_access(self):
        if not self._is_internal_clinic_user():
            raise AccessError(_('You are not authorized to access PawCare Reports & Analytics.'))

    def _can_access_report(self, meta):
        key = meta['key']
        cat = meta['cat']
        if self._is_manager():
            return True
        if key == 'consultation_summary':
            return self._can_view_medical()
        if cat == 'pharmacy' and not meta['sensitive']:
            return self._can_view_pharmacy() or self._can_view_medical()
        if meta['sensitive']:
            return False
        if cat == 'clinical':
            return self.env.user.has_group('pawcare_core.group_pawcare_vet') or self.env.user.has_group('pawcare_core.group_pawcare_front_desk')
        if cat == 'customers':
            return self.env.user.has_group('pawcare_core.group_pawcare_front_desk') or self.env.user.has_group('pawcare_core.group_pawcare_vet')
        if cat == 'services':
            return (
                self.env.user.has_group('pawcare_core.group_pawcare_front_desk')
                or self.env.user.has_group('pawcare_core.group_pawcare_groomer')
                or self.env.user.has_group('pawcare_core.group_pawcare_caretaker')
            )
        if cat == 'memberships':
            return self.env.user.has_group('pawcare_core.group_pawcare_front_desk') or self.env.user.has_group('pawcare_core.group_pawcare_pharmacy')
        return False

    def _safe_int(self, val, label='value'):
        try:
            return int(val)
        except (ValueError, TypeError):
            raise ValidationError(_('Invalid numeric %(label)s.', label=label))

    def _safe_date(self, val, label='date'):
        try:
            d = fields.Date.from_string(str(val).strip())
        except Exception:
            raise ValidationError(_('Invalid %(label)s format. Expected YYYY-MM-DD.', label=label))
        if not d:
            raise ValidationError(_('Invalid %(label)s format. Expected YYYY-MM-DD.', label=label))
        return d

    def _resolve_range(self, preset='month', date_from='', date_to=''):
        today = self._local_today()
        if preset == 'today':
            start, end = today, today
        elif preset == 'week':
            start = today - timedelta(days=today.weekday())
            end = start + timedelta(days=6)
        elif preset == 'quarter':
            q = (today.month - 1) // 3
            start = date(today.year, q * 3 + 1, 1)
            end_m = q * 3 + 3
            next_m = date(today.year + (1 if end_m == 12 else 0), 1 if end_m == 12 else end_m + 1, 1)
            end = next_m - timedelta(days=1)
        elif preset == 'year':
            start = date(today.year, 1, 1)
            end = date(today.year, 12, 31)
        elif preset == 'custom' and date_from and date_to:
            start = self._safe_date(date_from, 'start date')
            end = self._safe_date(date_to, 'end date')
            if end < start:
                raise ValidationError(_('End date cannot be earlier than start date.'))
        else:
            start = date(today.year, today.month, 1)
            next_m = date(today.year + (1 if today.month == 12 else 0), 1 if today.month == 12 else today.month + 1, 1)
            end = next_m - timedelta(days=1)
        span = max((end - start).days + 1, 1)
        prev_end = start - timedelta(days=1)
        prev_start = prev_end - timedelta(days=span - 1)
        return start, end, prev_start, prev_end

    def _pct_delta(self, cur, prev):
        if prev in (0, 0.0, None):
            return 100.0 if cur else 0.0
        return round(((cur - prev) / abs(prev)) * 100.0, 1)

    @api.model
    def get_catalog(self):
        self._check_internal_access()
        is_mgr = self._is_manager()
        return {
            'is_manager': is_mgr,
            'reports': [r for r in REPORT_CATALOG if self._can_access_report(r)],
        }

    @api.model
    def get_analytics_dashboard(self, preset='month', date_from='', date_to=''):
        self._check_internal_access()
        is_mgr = self._is_manager()
        start, end, p_start, p_end = self._resolve_range(preset, date_from, date_to)
        start_dt, end_dt = self._local_bounds_utc(start, end)
        p_start_dt, p_end_dt = self._local_bounds_utc(p_start, p_end)
        today = self._local_today()
        company_id = self.env.company.id

        can_med = self._can_view_medical()
        can_pharm = self._can_view_pharmacy()
        can_ops = is_mgr or self.env.user.has_group('pawcare_core.group_pawcare_front_desk') or can_med or self.env.user.has_group('pawcare_core.group_pawcare_groomer') or self.env.user.has_group('pawcare_core.group_pawcare_caretaker')
        is_pharmacy_only = can_pharm and not is_mgr and not self.env.user.has_group('pawcare_core.group_pawcare_front_desk') and not can_med

        Move = self.env['account.move'].sudo() if is_mgr else None
        Appt = self.env['pawcare.appointment'].sudo() if (can_ops and not is_pharmacy_only) else None
        Partner = self.env['res.partner']
        Pet = self.env['pawcare.pet']
        Consult = self.env['pawcare.consultation']
        Groom = self.env['pawcare.grooming']
        Kennel = self.env['pawcare.kennel']
        Vac = self.env['pawcare.vaccination']
        Mem = self.env['pawcare.membership']
        Lot = self.env['stock.lot']
        Product = self.env['product.template']

        # Financial KPIs (strictly Manager/Accounting only; scoped to company)
        rev_cur = rev_prev = outstanding = pharmacy_sales = 0.0
        rev_trend = []
        service_revenue = []
        inv_cur_partner_ids = set()
        overdue_inv_cnt = 0
        if Move is not None:
            inv_cur = Move.search([('company_id', '=', company_id), ('move_type', '=', 'out_invoice'), ('state', '=', 'posted'), ('invoice_date', '>=', start), ('invoice_date', '<=', end)])
            ref_cur = Move.search([('company_id', '=', company_id), ('move_type', '=', 'out_refund'), ('state', '=', 'posted'), ('invoice_date', '>=', start), ('invoice_date', '<=', end)])
            rev_cur = sum(inv_cur.mapped('amount_total')) - sum(ref_cur.mapped('amount_total'))
            inv_cur_partner_ids = set(inv_cur.mapped('partner_id').ids)

            inv_prev = Move.search([('company_id', '=', company_id), ('move_type', '=', 'out_invoice'), ('state', '=', 'posted'), ('invoice_date', '>=', p_start), ('invoice_date', '<=', p_end)])
            ref_prev = Move.search([('company_id', '=', company_id), ('move_type', '=', 'out_refund'), ('state', '=', 'posted'), ('invoice_date', '>=', p_start), ('invoice_date', '<=', p_end)])
            rev_prev = sum(inv_prev.mapped('amount_total')) - sum(ref_prev.mapped('amount_total'))

            outstanding = sum(Move.search([('company_id', '=', company_id), ('move_type', '=', 'out_invoice'), ('state', '=', 'posted'), ('amount_residual', '>', 0)]).mapped('amount_residual'))
            pharmacy_sales = sum(inv_cur.filtered(lambda m: m.pawcare_service_type == 'pharmacy').mapped('amount_total'))
            overdue_inv_cnt = Move.search_count([
                ('company_id', '=', company_id),
                ('move_type', '=', 'out_invoice'),
                ('state', '=', 'posted'),
                ('payment_state', 'not in', ('paid', 'in_payment', 'reversed')),
                ('invoice_date_due', '<', today),
            ])

            # Net Revenue Trend (invoices minus credit notes)
            span_days = (end - start).days + 1
            trend_buckets = {}
            def _bucket(d):
                if span_days <= 14:
                    return d.strftime('%Y-%m-%d'), d.strftime('%d %b')
                if span_days <= 95:
                    iy, iw, _ = d.isocalendar()
                    return f'{iy}-W{iw:02d}', f'W{iw}'
                return d.strftime('%Y-%m'), d.strftime('%b %y')

            for m in inv_cur:
                key, lbl = _bucket(m.invoice_date or today)
                trend_buckets.setdefault(key, {'key': key, 'label': lbl, 'amount': 0.0})['amount'] += (m.amount_total or 0.0)
            for r in ref_cur:
                key, lbl = _bucket(r.invoice_date or today)
                trend_buckets.setdefault(key, {'key': key, 'label': lbl, 'amount': 0.0})['amount'] -= (r.amount_total or 0.0)
            rev_trend = sorted(trend_buckets.values(), key=lambda x: x['key'])
            max_tr = max((abs(x['amount']) for x in rev_trend), default=1.0) or 1.0
            for x in rev_trend:
                x['amount'] = round(x['amount'], 2)
                x['pct'] = max(round((max(x['amount'], 0.0) / max_tr) * 100), 0)

            srv_labels = dict(Move._fields['pawcare_service_type'].selection)
            srv_buckets = {}
            for m in inv_cur:
                lbl = srv_labels.get(m.pawcare_service_type or 'other', 'Other')
                srv_buckets[lbl] = srv_buckets.get(lbl, 0.0) + (m.amount_total or 0.0)
            for r in ref_cur:
                lbl = srv_labels.get(r.pawcare_service_type or 'other', 'Other')
                srv_buckets[lbl] = srv_buckets.get(lbl, 0.0) - (r.amount_total or 0.0)
            max_srv = max((abs(v) for v in srv_buckets.values()), default=1.0) or 1.0
            service_revenue = [
                {'label': k, 'amount': round(v, 2), 'pct': max(round((max(v, 0.0) / max_srv) * 100), 0)}
                for k, v in sorted(srv_buckets.items(), key=lambda x: x[1], reverse=True)
            ]

        # Operational KPIs (strictly role-guarded)
        appts_cur = Appt.search([('start_datetime', '>=', start_dt), ('start_datetime', '<=', end_dt)]) if Appt is not None else self.env['pawcare.appointment'].sudo().browse([])
        appts_prev_cnt = Appt.search_count([('start_datetime', '>=', p_start_dt), ('start_datetime', '<=', p_end_dt)]) if Appt is not None else 0

        new_parents_cur = Partner.search_count([('is_pet_parent', '=', True), ('create_date', '>=', start_dt), ('create_date', '<=', end_dt)]) if not is_pharmacy_only else 0
        new_parents_prev = Partner.search_count([('is_pet_parent', '=', True), ('create_date', '>=', p_start_dt), ('create_date', '<=', p_end_dt)]) if not is_pharmacy_only else 0
        total_pets = Pet.search_count([('active', '=', True)]) if not is_pharmacy_only else 0

        consults_cur = Consult.sudo().search_count([('consultation_date', '>=', start_dt), ('consultation_date', '<=', end_dt)]) if can_med else 0
        consults_prev = Consult.sudo().search_count([('consultation_date', '>=', p_start_dt), ('consultation_date', '<=', p_end_dt)]) if can_med else 0

        groom_cur = Groom.sudo().search_count([('scheduled_datetime', '>=', start_dt), ('scheduled_datetime', '<=', end_dt)]) if not is_pharmacy_only else 0
        groom_prev = Groom.sudo().search_count([('scheduled_datetime', '>=', p_start_dt), ('scheduled_datetime', '<=', p_end_dt)]) if not is_pharmacy_only else 0

        # Only completed, non-cancelled vaccinations count as Vaccinations Done
        vac_cur = Vac.sudo().search_count([('is_completed', '=', True), ('is_cancelled', '=', False), ('date_administered', '>=', start), ('date_administered', '<=', end)]) if not is_pharmacy_only else 0
        vac_prev = Vac.sudo().search_count([('is_completed', '=', True), ('is_cancelled', '=', False), ('date_administered', '>=', p_start), ('date_administered', '<=', p_end)]) if not is_pharmacy_only else 0

        all_kennels = Kennel.sudo().search([('active', '=', True)]) if not is_pharmacy_only else Kennel.sudo().browse([])
        usable_kennels = all_kennels.filtered(lambda k: k.status not in ('maintenance', 'cleaning'))
        occupied_kennels = usable_kennels.filtered(lambda k: k.status == 'occupied')
        occupancy_pct = round((len(occupied_kennels) / len(usable_kennels)) * 100.0, 1) if usable_kennels else 0.0

        appt_buckets = {}
        for a in appts_cur:
            appt_buckets[a.state] = appt_buckets.get(a.state, 0) + 1
        tot_appts = len(appts_cur) or 1
        appt_chart = [
            {'label': k.replace('_', ' ').title(), 'count': v, 'pct': round((v / tot_appts) * 100)}
            for k, v in appt_buckets.items()
        ]

        period_partners = (set(appts_cur.mapped('partner_id').ids) | inv_cur_partner_ids) if not is_pharmacy_only else set()
        returning_cnt = Partner.search_count([('id', 'in', list(period_partners)), ('create_date', '<', start_dt)]) if period_partners else 0

        species_buckets = {}
        if not is_pharmacy_only:
            for pt in Pet.sudo().search([('active', '=', True)]):
                sk = (pt.species or 'other').title()
                species_buckets[sk] = species_buckets.get(sk, 0) + 1
        pet_chart = [
            {'label': k, 'count': v, 'pct': round((v / (total_pets or 1)) * 100)}
            for k, v in sorted(species_buckets.items(), key=lambda x: x[1], reverse=True)
        ]

        k_buckets = {}
        for k in all_kennels:
            k_buckets[k.status] = k_buckets.get(k.status, 0) + 1
        tot_k = len(all_kennels) or 1
        boarding_chart = [{'label': (k or 'available').replace('_', ' ').title(), 'count': v, 'pct': round((v / tot_k) * 100)} for k, v in k_buckets.items()]

        pharm_prods = Product.sudo().search([('is_pharmacy_product', '=', True), ('active', '=', True)]) if can_pharm else Product.sudo().browse([])
        low_stock_prods = pharm_prods.filtered(lambda p: (p.qty_available or 0.0) <= (p.low_stock_threshold or 0.0)) if can_pharm else Product.sudo().browse([])
        exp_cutoff = fields.Datetime.now() + timedelta(days=30)
        expiring_lots = Lot.sudo().search([('product_id.is_pharmacy_product', '=', True), ('expiration_date', '!=', False), ('expiration_date', '<=', exp_cutoff)]) if can_pharm else Lot.sudo().browse([])

        active_mems = Mem.sudo().search_count([('state', '=', 'active')]) if (is_mgr or self.env.user.has_group('pawcare_core.group_pawcare_front_desk')) else 0
        renewals_cur = Mem.sudo().search_count([('renewed_from_id', '!=', False), ('state', '!=', 'cancelled'), ('purchase_date', '>=', start), ('purchase_date', '<=', end)]) if (is_mgr or self.env.user.has_group('pawcare_core.group_pawcare_front_desk')) else 0
        pkg_sales_cur = Mem.sudo().search_count([('state', 'in', ('active', 'paused', 'expired')), ('purchase_date', '>=', start), ('purchase_date', '<=', end)]) if (is_mgr or self.env.user.has_group('pawcare_core.group_pawcare_front_desk')) else 0

        vac_due_cnt = Vac.sudo().search_count([('state', 'in', ('due_today', 'overdue'))]) if not is_pharmacy_only else 0
        alerts = []
        if low_stock_prods and can_pharm:
            alerts.append({'level': 'warn', 'text': f'{len(low_stock_prods)} pharmacy product(s) at or below reorder level', 'action': 'pawcare_dashboard.pharmacy'})
        if expiring_lots and can_pharm:
            alerts.append({'level': 'danger', 'text': f'{len(expiring_lots)} medicine/vaccine batch(es) expired or expiring within 30 days', 'action': 'pawcare_dashboard.pharmacy'})
        if overdue_inv_cnt and is_mgr:
            alerts.append({'level': 'danger', 'text': f'{overdue_inv_cnt} overdue customer invoice(s) awaiting payment', 'action': 'pawcare_dashboard.billing'})
        if vac_due_cnt and not is_pharmacy_only:
            alerts.append({'level': 'warn', 'text': f'{vac_due_cnt} vaccination(s) due today or overdue', 'action': 'pawcare_dashboard.vaccinations'})
        if occupancy_pct >= 85 and not is_pharmacy_only:
            alerts.append({'level': 'warn', 'text': f'Boarding occupancy high at {occupancy_pct}%', 'action': 'pawcare_dashboard.boarding'})

        kpis = []
        if is_pharmacy_only:
            kpis = [
                {'label': 'Pharmacy Products', 'value': str(len(pharm_prods)), 'delta': None, 'icon': 'fa-medkit'},
                {'label': 'Low Stock Items', 'value': str(len(low_stock_prods)), 'delta': None, 'icon': 'fa-exclamation-triangle'},
                {'label': 'Expiring Batches (30d)', 'value': str(len(expiring_lots)), 'delta': None, 'icon': 'fa-clock-o'},
            ]
        else:
            if is_mgr:
                kpis.append({'label': 'Total Revenue', 'value': f'₹{round(rev_cur):,}', 'delta': self._pct_delta(rev_cur, rev_prev), 'icon': 'fa-inr'})
            kpis += [
                {'label': 'Total Appointments', 'value': str(len(appts_cur)), 'delta': self._pct_delta(len(appts_cur), appts_prev_cnt), 'icon': 'fa-calendar'},
                {'label': 'New Pet Parents', 'value': str(new_parents_cur), 'delta': self._pct_delta(new_parents_cur, new_parents_prev), 'icon': 'fa-user-plus'},
                {'label': 'Registered Pets', 'value': str(total_pets), 'delta': None, 'icon': 'fa-paw'},
            ]
            if can_med:
                kpis.append({'label': 'Consultations', 'value': str(consults_cur), 'delta': self._pct_delta(consults_cur, consults_prev), 'icon': 'fa-stethoscope'})
            kpis += [
                {'label': 'Grooming Sessions', 'value': str(groom_cur), 'delta': self._pct_delta(groom_cur, groom_prev), 'icon': 'fa-scissors'},
                {'label': 'Boarding Occupancy', 'value': f'{occupancy_pct}%', 'delta': None, 'icon': 'fa-bed'},
                {'label': 'Vaccinations Done', 'value': str(vac_cur), 'delta': self._pct_delta(vac_cur, vac_prev), 'icon': 'fa-medkit'},
            ]
            if is_mgr:
                kpis += [
                    {'label': 'Pharmacy Sales', 'value': f'₹{round(pharmacy_sales):,}', 'delta': None, 'icon': 'fa-shopping-bag'},
                    {'label': 'Outstanding Dues', 'value': f'₹{round(outstanding):,}', 'delta': None, 'icon': 'fa-exclamation-circle'},
                ]

        return {
            'period_label': f'{start} to {end}',
            'start_date': str(start),
            'end_date': str(end),
            'is_manager': is_mgr,
            'kpis': kpis,
            'revenue_trend': rev_trend,
            'service_revenue': service_revenue,
            'appointment_chart': appt_chart,
            'customer_growth': {'new_parents': new_parents_cur, 'returning_parents': returning_cnt},
            'pet_chart': pet_chart,
            'boarding_chart': boarding_chart,
            'pharmacy_summary': {'total': len(pharm_prods), 'low_stock': len(low_stock_prods), 'expiring': len(expiring_lots)},
            'membership_summary': {'active': active_mems, 'renewals': renewals_cur, 'sales': pkg_sales_cur},
            'alerts': alerts,
        }

    def _build_report_rows(self, report_key, start, end, search=''):
        self._check_internal_access()
        start_dt, end_dt = self._local_bounds_utc(start, end)
        company_id = self.env.company.id
        today = self._local_today()
        q = (search or '').strip().lower()
        meta = next((r for r in REPORT_CATALOG if r['key'] == report_key), None)
        if not meta:
            raise ValidationError(_('Unknown report key: %s', report_key))
        if not self._can_access_report(meta):
            raise AccessError(_('You are not authorized to access the "%s" report.', meta['label']))

        columns, rows, totals = [], [], {}
        Move = self.env['account.move']
        Appt = self.env['pawcare.appointment']

        if report_key in ('revenue_summary', 'outstanding_invoices', 'refunds', 'boarding_revenue', 'medicine_sales'):
            dom = [('company_id', '=', company_id), ('state', '=', 'posted'), ('invoice_date', '>=', start), ('invoice_date', '<=', end)]
            if report_key == 'refunds':
                dom.append(('move_type', '=', 'out_refund'))
            else:
                dom.append(('move_type', '=', 'out_invoice'))
            if report_key == 'outstanding_invoices':
                dom.append(('amount_residual', '>', 0))
            elif report_key == 'boarding_revenue':
                dom.append(('pawcare_service_type', '=', 'boarding'))
            elif report_key == 'medicine_sales':
                dom.append(('pawcare_service_type', '=', 'pharmacy'))
            columns = ['Invoice #', 'Customer', 'Pet', 'Date', 'Subtotal', 'Tax', 'Total', 'Balance']
            recs = Move.search(dom, order='invoice_date desc, id desc')
            for m in recs:
                rows.append([m.name, m.partner_id.name, m.pawcare_pet_id.name or '—', str(m.invoice_date), round(m.amount_untaxed, 2), round(m.amount_tax, 2), round(m.amount_total, 2), round(m.amount_residual, 2)])
            totals = {'Subtotal': round(sum(recs.mapped('amount_untaxed')), 2), 'Tax': round(sum(recs.mapped('amount_tax')), 2), 'Total': round(sum(recs.mapped('amount_total')), 2), 'Balance': round(sum(recs.mapped('amount_residual')), 2)}

        elif report_key == 'service_revenue':
            columns = ['Service Type', 'Invoices', 'Subtotal', 'Tax', 'Total']
            buckets = {}
            srv_map = dict(Move._fields['pawcare_service_type'].selection)
            for m in Move.search([('company_id', '=', company_id), ('move_type', '=', 'out_invoice'), ('state', '=', 'posted'), ('invoice_date', '>=', start), ('invoice_date', '<=', end)]):
                k = srv_map.get(m.pawcare_service_type or 'other', 'Other')
                b = buckets.setdefault(k, [0, 0.0, 0.0, 0.0])
                b[0] += 1; b[1] += m.amount_untaxed; b[2] += m.amount_tax; b[3] += m.amount_total
            rows = [[k, v[0], round(v[1], 2), round(v[2], 2), round(v[3], 2)] for k, v in buckets.items()]
            totals = {'Invoices': sum(v[0] for v in buckets.values()), 'Total': round(sum(v[3] for v in buckets.values()), 2)}

        elif report_key in ('payment_methods', 'payment_collection'):
            pays = self.env['account.payment'].search([
                ('company_id', '=', company_id),
                ('payment_type', '=', 'inbound'),
                ('partner_type', '=', 'customer'),
                ('state', 'not in', ('draft', 'canceled', 'rejected')),
                ('date', '>=', start),
                ('date', '<=', end),
            ], order='date desc')
            m_map = dict(self.env['account.payment']._fields['pawcare_method_label'].selection)
            if report_key == 'payment_methods':
                columns = ['Method', 'Transactions', 'Collected Amount']
                b = {}
                for p in pays:
                    lbl = m_map.get(p.pawcare_method_label or 'cash', 'Cash')
                    b.setdefault(lbl, [0, 0.0])
                    b[lbl][0] += 1; b[lbl][1] += p.amount
                rows = [[k, v[0], round(v[1], 2)] for k, v in b.items()]
            else:
                columns = ['Payment Ref', 'Customer', 'Date', 'Method', 'UTR Ref', 'Amount']
                rows = [[p.name, p.partner_id.name, str(p.date), m_map.get(p.pawcare_method_label or 'cash', 'Cash'), p.pawcare_tx_ref or '—', round(p.amount, 2)] for p in pays]
            totals = {'Collected': round(sum(pays.mapped('amount')), 2)}

        elif report_key == 'tax_gst_summary':
            columns = ['Tax / GST Name', 'Invoice Lines', 'Tax Amount']
            b = {}
            invs = Move.search([('company_id', '=', company_id), ('move_type', '=', 'out_invoice'), ('state', '=', 'posted'), ('invoice_date', '>=', start), ('invoice_date', '<=', end)])
            for tln in invs.mapped('line_ids').filtered(lambda l: l.tax_line_id):
                k = tln.tax_line_id.name
                b.setdefault(k, [0, 0.0])
                b[k][0] += 1; b[k][1] += abs(tln.balance)
            rows = [[k, v[0], round(v[1], 2)] for k, v in b.items()]
            totals = {'Total Tax': round(sum(v[1] for v in b.values()), 2)}

        elif report_key in ('appointment_summary', 'appointment_status', 'vet_workload', 'noshow_analysis', 'followup_summary'):
            dom = [('start_datetime', '>=', start_dt), ('start_datetime', '<=', end_dt)]
            if report_key == 'noshow_analysis':
                dom.append(('state', '=', 'no_show'))
            elif report_key == 'followup_summary':
                dom.append(('service_type', '=', 'follow_up'))
            appts = Appt.search(dom, order='start_datetime desc')
            if report_key == 'appointment_status':
                columns = ['Status', 'Count']
                b = {}
                for a in appts: b[a.state] = b.get(a.state, 0) + 1
                rows = [[k.replace('_', ' ').title(), v] for k, v in b.items()]
                totals = {'Total': len(appts)}
            elif report_key == 'vet_workload':
                columns = ['Staff', 'Role', 'Appointments', 'Completed']
                b = {}
                for a in appts:
                    key = (a.staff_id.name or 'Unassigned', a.staff_id.role or '')
                    b.setdefault(key, [0, 0]); b[key][0] += 1
                    if a.state == 'completed': b[key][1] += 1
                rows = [[k[0], k[1], v[0], v[1]] for k, v in b.items()]
                totals = {'Total': len(appts)}
            else:
                columns = ['Ref', 'Pet', 'Parent', 'Service', 'Date', 'Staff', 'Status']
                rows = [[a.name, a.pet_id.name, a.partner_id.name, a.service_type, fields.Datetime.to_string(a.start_datetime)[:16] if a.start_datetime else '', a.staff_id.name or '—', a.state] for a in appts]
                totals = {'Count': len(appts)}

        elif report_key == 'consultation_summary':
            cons = self.env['pawcare.consultation'].search([('consultation_date', '>=', start_dt), ('consultation_date', '<=', end_dt)], order='consultation_date desc')
            columns = ['Ref', 'Pet', 'Parent', 'Date', 'Vet', 'Follow-up']
            rows = [[c.name, c.pet_id.name, c.partner_id.name, str(c.consultation_date or ''), c.vet_id.name or '—', str(c.follow_up_date or '—')] for c in cons]
            totals = {'Consultations': len(cons)}

        elif report_key in ('parent_growth', 'active_customers', 'customer_retention', 'visit_history'):
            parents = self.env['res.partner'].search([('is_pet_parent', '=', True)], order='create_date desc')
            if report_key == 'parent_growth':
                parents = parents.filtered(lambda p: p.create_date and start_dt <= p.create_date <= end_dt)
            pet_counts = {}
            if parents:
                for partner_rec, cnt in self.env['pawcare.pet']._read_group([('partner_id', 'in', parents.ids)], ['partner_id'], ['__count']):
                    pet_counts[partner_rec.id] = cnt
            columns = ['Parent', 'Phone', 'Email', 'Registered On', 'Pets Count']
            rows = [[p.name, p.phone or '—', p.email or '—', fields.Datetime.to_string(p.create_date)[:10] if p.create_date else '', pet_counts.get(p.id, 0)] for p in parents]
            totals = {'Customers': len(rows)}

        elif report_key == 'pets_species_breed':
            pets = self.env['pawcare.pet'].search([('active', '=', True)])
            b = {}
            for pt in pets:
                k = ((pt.species or 'other').title(), pt.breed or 'Mixed')
                b[k] = b.get(k, 0) + 1
            columns = ['Species', 'Breed', 'Count']
            rows = [[k[0], k[1], v] for k, v in sorted(b.items(), key=lambda x: x[1], reverse=True)]
            totals = {'Total Pets': len(pets)}

        elif report_key in ('grooming_performance', 'groomer_workload'):
            grooms = self.env['pawcare.grooming'].search([('scheduled_datetime', '>=', start_dt), ('scheduled_datetime', '<=', end_dt)])
            if report_key == 'groomer_workload':
                b = {}
                for g in grooms:
                    k = g.groomer_id.name or 'Unassigned'
                    b.setdefault(k, [0, 0.0]); b[k][0] += 1; b[k][1] += g.price or 0.0
                columns = ['Groomer', 'Sessions', 'Estimated Value']
                rows = [[k, v[0], round(v[1], 2)] for k, v in b.items()]
                totals = {'Sessions': len(grooms)}
            else:
                columns = ['Ref', 'Pet', 'Date', 'Groomer', 'Price', 'Status']
                rows = [[g.name, g.pet_id.name, fields.Datetime.to_string(g.scheduled_datetime)[:10] if g.scheduled_datetime else '', g.groomer_id.name or '—', round(g.price or 0.0, 2), g.state] for g in grooms]
                totals = {'Total': round(sum(grooms.mapped('price')), 2)}

        elif report_key in ('boarding_bookings', 'kennel_occupancy', 'care_checklist'):
            if report_key == 'kennel_occupancy':
                ks = self.env['pawcare.kennel'].search([('active', '=', True)])
                columns = ['Code', 'Kennel', 'Type', 'Size', 'Status']
                rows = [[k.code, k.name, k.kennel_type, k.size or 'standard', k.status] for k in ks]
                totals = {'Total Kennels': len(ks)}
            else:
                brds = self.env['pawcare.boarding.booking'].search([('check_in_date', '>=', start), ('check_in_date', '<=', end)])
                columns = ['Ref', 'Pet', 'Kennel', 'Check-in', 'Check-out', 'Nights', 'Status']
                rows = [[b.name, b.pet_id.name, b.kennel_id.name or '—', str(b.check_in_date), str(b.check_out_date), b.nights, b.state] for b in brds]
                totals = {'Bookings': len(brds)}

        elif report_key in ('product_stock', 'low_stock'):
            prods = self.env['product.template'].search([('is_pharmacy_product', '=', True), ('active', '=', True)])
            if report_key == 'low_stock':
                prods = prods.filtered(lambda p: (p.qty_available or 0.0) <= (p.low_stock_threshold or 0.0))
            columns = ['SKU', 'Product', 'Category', 'On Hand', 'Reorder', 'Sale Price']
            rows = [[p.default_code or '—', p.name, p.pharmacy_category or '—', p.qty_available, p.low_stock_threshold, round(p.list_price, 2)] for p in prods]
            totals = {'Products': len(prods)}

        elif report_key == 'stock_movement':
            moves = self.env['stock.move'].search([('product_id.is_pharmacy_product', '=', True), ('date', '>=', start_dt), ('date', '<=', end_dt)], order='date desc', limit=200)
            columns = ['Date', 'Product', 'Qty', 'From', 'To', 'State']
            rows = [[fields.Datetime.to_string(m.date)[:16], m.product_id.name, m.product_uom_qty, m.location_id.display_name, m.location_dest_id.display_name, m.state] for m in moves]
            totals = {'Moves': len(moves)}

        elif report_key == 'expiry_batches':
            lots = self.env['stock.lot'].search([('product_id.is_pharmacy_product', '=', True), ('expiration_date', '!=', False)], order='expiration_date asc')
            columns = ['Batch / Lot', 'Product', 'Expiry Date', 'Status']
            now = fields.Datetime.now()
            rows = [[l.name, l.product_id.name, str(l.expiration_date.date()), 'Expired' if l.expiration_date <= now else 'Valid'] for l in lots]
            totals = {'Batches': len(lots)}

        elif report_key == 'purchase_summary':
            pos = self.env['purchase.order'].search([
                ('company_id', '=', company_id),
                ('state', '!=', 'cancel'),
                ('date_order', '>=', start_dt),
                ('date_order', '<=', end_dt),
            ], order='date_order desc')
            columns = ['PO Ref', 'Supplier', 'Date', 'Total', 'Status']
            rows = [[po.name, po.partner_id.name, fields.Datetime.to_string(po.date_order)[:10] if po.date_order else '', round(po.amount_total, 2), po.state] for po in pos]
            totals = {'Total PO Value': round(sum(pos.mapped('amount_total')), 2)}

        else:
            Mem = self.env['pawcare.membership']
            if report_key == 'active_memberships':
                m_dom = [('state', '=', 'active')]
            elif report_key == 'expiring_memberships':
                m_dom = [('state', '=', 'active'), ('expiry_date', '<=', today + timedelta(days=30))]
            elif report_key == 'membership_renewals':
                m_dom = [('renewed_from_id', '!=', False), ('state', '!=', 'cancelled')]
            else:
                m_dom = [('state', 'in', ('active', 'paused', 'expired')), ('purchase_date', '>=', start), ('purchase_date', '<=', end)]
            mems = Mem.search(m_dom, order='start_date desc')
            if report_key == 'credit_utilization':
                columns = ['Ref', 'Parent', 'Package', 'Total Credits', 'Remaining', 'Status']
                rows = [[m.name, m.partner_id.name, m.package_id.name, 'Unlimited' if m.has_unlimited_consults else m.total_credits, m.remaining_credits, m.state] for m in mems]
                totals = {'Count': len(mems)}
            else:
                columns = ['Ref', 'Parent', 'Pet', 'Package', 'Start', 'Expiry', 'Price', 'Status']
                rows = [[m.name, m.partner_id.name, m.pet_id.name if m.pet_id else 'All', m.package_id.name, str(m.start_date), str(m.expiry_date), round(m.total_price or 0.0, 2), m.state] for m in mems]
                totals = {'Count': len(mems), 'Revenue': round(sum((m.total_price or 0.0) for m in mems), 2)}

        if q:
            rows = [r for r in rows if any(q in str(cell).lower() for cell in r)]
        return meta, columns, rows, totals

    @api.model
    def get_detailed_report(self, report_key='revenue_summary', preset='month', date_from='', date_to='', search='', page=1, page_size=15):
        self._check_internal_access()
        start, end, _, _ = self._resolve_range(preset, date_from, date_to)
        meta, columns, rows, totals = self._build_report_rows(report_key, start, end, search=search)
        total = len(rows)
        page_num = max(self._safe_int(page or 1, 'page'), 1)
        size_num = min(max(self._safe_int(page_size or 15, 'page size'), 1), 200)
        total_pages = max((total + size_num - 1) // size_num, 1)
        page_num = min(page_num, total_pages)
        start_idx = (page_num - 1) * size_num
        return {
            'key': report_key,
            'title': meta['label'],
            'category': meta['cat'],
            'period_label': f'{start} to {end}',
            'generated_at': fields.Datetime.to_string(fields.Datetime.now()),
            'columns': columns,
            'rows': rows[start_idx:start_idx + size_num],
            'totals': totals,
            'pagination': {'page': page_num, 'page_size': size_num, 'total_records': total, 'total_pages': total_pages},
        }

    @api.model
    def export_report(self, report_key='revenue_summary', fmt='csv', preset='month', date_from='', date_to='', search=''):
        self._check_internal_access()
        if fmt not in ('csv', 'xlsx'):
            raise ValidationError(_('Unsupported export format. Allowed: csv, xlsx.'))
        start, end, _, _ = self._resolve_range(preset, date_from, date_to)
        meta, columns, rows, totals = self._build_report_rows(report_key, start, end, search=search)
        gen_at = fields.Datetime.to_string(fields.Datetime.now())

        if meta['sensitive']:
            self.env['ir.logging'].sudo().create({
                'name': 'pawcare.reports.export',
                'type': 'server',
                'dbname': self.env.cr.dbname,
                'level': 'INFO',
                'message': f'User {self.env.user.login} exported {report_key} ({fmt}) for {start}..{end} ({len(rows)} rows)',
                'path': 'pawcare_reports_service.py',
                'func': 'export_report',
                'line': '1',
            })

        if fmt == 'xlsx':
            try:
                import xlsxwriter
                bio = io.BytesIO()
                wb = xlsxwriter.Workbook(bio, {'in_memory': True})
                ws = wb.add_worksheet(meta['label'][:31])
                bold = wb.add_format({'bold': True})
                ws.write_string(0, 0, f'PawCare Report: {meta["label"]}', bold)
                ws.write_string(1, 0, f'Period: {start} to {end} | Generated: {gen_at}')
                for c_idx, col in enumerate(columns):
                    ws.write_string(3, c_idx, str(col), bold)
                for r_idx, row in enumerate(rows, start=4):
                    for c_idx, val in enumerate(row):
                        if isinstance(val, (int, float)):
                            ws.write_number(r_idx, c_idx, val)
                        else:
                            ws.write_string(r_idx, c_idx, str(_csv_safe(val)))
                if totals:
                    tr = 4 + len(rows) + 1
                    ws.write_string(tr, 0, 'TOTALS: ' + ', '.join(f'{k}={v}' for k, v in totals.items()), bold)
                wb.close()
                return {
                    'filename': f'pawcare_{report_key}_{start}_{end}.xlsx',
                    'mimetype': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                    'content_b64': base64.b64encode(bio.getvalue()).decode('ascii'),
                    'format': 'xlsx',
                }
            except ImportError:
                fmt = 'csv'

        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([_csv_safe(f'PawCare Report: {meta["label"]}')])
        writer.writerow([f'Period: {start} to {end}', f'Generated: {gen_at}'])
        writer.writerow([])
        writer.writerow([_csv_safe(c) for c in columns])
        for r in rows:
            writer.writerow([_csv_safe(cell) for cell in r])
        if totals:
            writer.writerow([])
            writer.writerow(['TOTALS'] + [f'{k}: {v}' for k, v in totals.items()])
        return {
            'filename': f'pawcare_{report_key}_{start}_{end}.csv',
            'mimetype': 'text/csv;charset=utf-8;',
            'content_b64': base64.b64encode(buf.getvalue().encode('utf-8')).decode('ascii'),
            'format': 'csv',
        }
