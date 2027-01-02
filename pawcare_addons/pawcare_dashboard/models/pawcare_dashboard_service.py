# -*- coding: utf-8 -*-
from datetime import date, datetime, time, timedelta
import pytz
from odoo import api, fields, models, _
from odoo.exceptions import AccessError


class PawcareDashboardService(models.AbstractModel):
    _name = 'pawcare.dashboard.service'
    _description = 'PawCare Dashboard ORM Data Service'

    def _check_internal_access(self):
        user = self.env.user
        if user._is_public() or (user.has_group('base.group_portal') and not user.has_group('base.group_user')) or (not user.has_group('base.group_user') and not self.env.su):
            raise AccessError(_('Only authorized internal PawCare staff can access the clinic dashboard.'))

    def _can_view_financial(self):
        user = self.env.user
        return (
            self.env.su
            or user.has_group('pawcare_core.group_pawcare_admin')
            or user.has_group('pawcare_core.group_pawcare_manager')
            or user.has_group('account.group_account_invoice')
            or user.has_group('account.group_account_manager')
        )

    def _pct_delta(self, current, previous):
        if not previous:
            return 100.0 if current else 0.0
        return round(((current - previous) / previous) * 100.0, 1)

    def _relative_time(self, dt_value):
        if not dt_value:
            return ''
        now = fields.Datetime.now()
        delta = max((now - dt_value).total_seconds(), 0)
        if delta < 60:
            return 'Just now'
        mins = int(delta // 60)
        if mins < 60:
            return f'{mins} min{"s" if mins != 1 else ""} ago'
        hrs = int(mins // 60)
        if hrs < 24:
            return f'{hrs} hr{"s" if hrs != 1 else ""} ago'
        days = int(hrs // 24)
        return f'{days} day{"s" if days != 1 else ""} ago'

    def _get_role_key(self, user):
        if user.has_group('pawcare_core.group_pawcare_admin'):
            return 'admin'
        if user.has_group('pawcare_core.group_pawcare_manager'):
            return 'manager'
        if user.has_group('pawcare_core.group_pawcare_vet'):
            return 'vet'
        if user.has_group('pawcare_core.group_pawcare_groomer'):
            return 'groomer'
        if user.has_group('pawcare_core.group_pawcare_caretaker'):
            return 'caretaker'
        if user.has_group('pawcare_core.group_pawcare_pharmacy'):
            return 'pharmacy'
        return 'front_desk'

    def _allowed_nav_for_user(self, user):
        rk = self._get_role_key(user)
        if rk in ('admin', 'manager'):
            return [
                'dashboard', 'parents', 'pets', 'appointments', 'consultations',
                'vaccinations', 'grooming', 'boarding', 'pharmacy', 'memberships',
                'billing', 'enquiries', 'reports', 'staff', 'settings', 'docs',
            ]
        role_nav = {
            'front_desk': [
                'dashboard', 'parents', 'pets', 'appointments', 'consultations',
                'vaccinations', 'grooming', 'boarding', 'memberships', 'billing',
                'enquiries', 'reports',
            ],
            'vet': [
                'dashboard', 'parents', 'pets', 'appointments', 'consultations',
                'vaccinations', 'grooming', 'boarding', 'pharmacy', 'reports',
            ],
            'groomer': [
                'dashboard', 'parents', 'pets', 'appointments', 'grooming', 'reports',
            ],
            'caretaker': [
                'dashboard', 'parents', 'pets', 'appointments', 'boarding', 'reports',
            ],
            'pharmacy': [
                'dashboard', 'parents', 'pets', 'pharmacy', 'memberships', 'reports',
            ],
        }
        return role_nav.get(rk, ['dashboard'])

    @api.model
    def get_nav_permissions(self):
        self._check_internal_access()
        user = self.env.user
        rk = self._get_role_key(user)
        return {
            'role_key': rk,
            'role_label': self._get_role_label(user),
            'is_admin': rk == 'admin',
            'is_manager': rk in ('admin', 'manager'),
            'allowed_nav': self._allowed_nav_for_user(user),
        }

    def _get_role_label(self, user):
        if user.has_group('pawcare_core.group_pawcare_admin'):
            return 'System Administrator'
        if user.has_group('pawcare_core.group_pawcare_manager'):
            return 'Clinic Manager'
        if user.has_group('pawcare_core.group_pawcare_vet'):
            return 'Veterinarian'
        if user.has_group('pawcare_core.group_pawcare_groomer'):
            return 'Groomer'
        if user.has_group('pawcare_core.group_pawcare_caretaker'):
            return 'Boarding Caretaker'
        if user.has_group('pawcare_core.group_pawcare_pharmacy'):
            return 'Pharmacy Staff'
        return 'Front Desk Staff'

    @api.model
    def get_dashboard_data(self, period='this_month'):
        self._check_internal_access()
        if period not in ('this_month', 'last_month', 'this_year'):
            period = 'this_month'
        can_view_fin = self._can_view_financial()

        user = self.env.user
        clinic_tz = pytz.timezone(user.tz or 'Asia/Kolkata')
        now_local = datetime.now(clinic_tz)
        today = now_local.date()

        def _day_bounds_utc(d):
            start_loc = clinic_tz.localize(datetime.combine(d, time.min))
            end_loc = clinic_tz.localize(datetime.combine(d, time.max))
            return (
                start_loc.astimezone(pytz.utc).replace(tzinfo=None),
                end_loc.astimezone(pytz.utc).replace(tzinfo=None),
            )

        hour = now_local.hour
        if hour < 12:
            greeting = 'Good Morning'
        elif hour < 17:
            greeting = 'Good Afternoon'
        else:
            greeting = 'Good Evening'

        Pet = self.env['pawcare.pet']
        Appt = self.env['pawcare.appointment'].sudo()
        can_appts = can_view_fin or user.has_group('pawcare_core.group_pawcare_front_desk') or user.has_group('pawcare_core.group_pawcare_vet') or user.has_group('pawcare_core.group_pawcare_groomer')
        can_enq = can_view_fin or user.has_group('pawcare_core.group_pawcare_front_desk')
        can_vac = can_view_fin or user.has_group('pawcare_core.group_pawcare_front_desk') or user.has_group('pawcare_core.group_pawcare_vet')
        can_pharm = can_view_fin or user.has_group('pawcare_core.group_pawcare_pharmacy')
        Kennel = self.env['pawcare.kennel'].sudo()
        Enquiry = self.env['pawcare.enquiry'].sudo()
        Vac = self.env['pawcare.vaccination'].sudo()
        Product = self.env['product.template'].sudo()
        Lot = self.env['stock.lot'].sudo()
        Invoice = self.env['account.move']
        MoveLine = self.env['account.move.line']

        # --- KPI Row (5 cards) ---
        total_pets = Pet.search_count([])
        last_month_start = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
        this_month_start = today.replace(day=1)
        month_start_utc, _ = _day_bounds_utc(this_month_start)
        new_pets_this_month = Pet.search_count([('create_date', '>=', month_start_utc)])
        pets_base = max(total_pets - new_pets_this_month, 1)
        pets_trend_pct = round((new_pets_this_month / pets_base) * 100.0, 0) if total_pets else 0

        today_start, today_end = _day_bounds_utc(today)
        yesterday = today - timedelta(days=1)
        yest_start, yest_end = _day_bounds_utc(yesterday)

        todays_appts_count = Appt.search_count([
            ('start_datetime', '>=', today_start),
            ('start_datetime', '<=', today_end),
            ('state', 'not in', ('cancelled', 'no_show')),
        ])
        yest_appts_count = Appt.search_count([
            ('start_datetime', '>=', yest_start),
            ('start_datetime', '<=', yest_end),
            ('state', 'not in', ('cancelled', 'no_show')),
        ])
        appts_trend_pct = self._pct_delta(todays_appts_count, yest_appts_count)

        if can_view_fin:
            todays_invoices = Invoice.search([
                ('move_type', '=', 'out_invoice'),
                ('state', '=', 'posted'),
                ('invoice_date', '=', today),
            ])
            yest_invoices = Invoice.search([
                ('move_type', '=', 'out_invoice'),
                ('state', '=', 'posted'),
                ('invoice_date', '=', yesterday),
            ])
            todays_revenue = round(sum(todays_invoices.mapped('amount_total')), 2)
            yest_revenue = round(sum(yest_invoices.mapped('amount_total')), 2)
            revenue_trend_pct = self._pct_delta(todays_revenue, yest_revenue)
        else:
            todays_revenue = 0.0
            revenue_trend_pct = 0.0

        # Kennels (exclude maintenance/cleaning from usable occupancy denominator)
        total_kennels = Kennel.search_count([('active', '=', True)])
        usable_kennels = Kennel.search_count([('active', '=', True), ('status', 'not in', ('maintenance', 'cleaning'))])
        dog_kennels = Kennel.search_count([('active', '=', True), ('kennel_type', '=', 'dog')])
        cat_kennels = Kennel.search_count([('active', '=', True), ('kennel_type', '=', 'cat')])
        occupied_kennels = Kennel.search_count([('active', '=', True), ('status', 'in', ('occupied', 'reserved'))])
        available_kennels = max(usable_kennels - occupied_kennels, 0)
        occupancy_pct = round((occupied_kennels / usable_kennels) * 100.0) if usable_kennels else 0

        # New Enquiries (role-guarded)
        if can_enq:
            new_enquiries = Enquiry.search_count([('state', '=', 'new')])
            all_enquiries = Enquiry.search_count([])
            enquiries_trend_pct = round((new_enquiries / max(all_enquiries, 1)) * 100.0, 0) if all_enquiries else 0
        else:
            new_enquiries = 0
            enquiries_trend_pct = 0

        # --- Revenue Overview Chart (period toggle: this_month / last_month / this_year) ---
        if period == 'last_month':
            r_start = last_month_start
            r_end = this_month_start - timedelta(days=1)
            prev_start = (last_month_start - timedelta(days=1)).replace(day=1)
            prev_end = last_month_start - timedelta(days=1)
            delta_label = 'from prior month'
            buckets = 6
        elif period == 'this_year':
            r_start = date(today.year, 1, 1)
            r_end = date(today.year, 12, 31)
            prev_start = date(today.year - 1, 1, 1)
            prev_end = date(today.year - 1, 12, 31)
            delta_label = 'from last year'
            buckets = 12
        else:
            r_start = this_month_start
            next_m = (this_month_start + timedelta(days=32)).replace(day=1)
            r_end = next_m - timedelta(days=1)
            prev_start = last_month_start
            prev_end = this_month_start - timedelta(days=1)
            delta_label = 'from last month'
            buckets = 6

        if can_view_fin:
            period_invoices = Invoice.search([
                ('move_type', '=', 'out_invoice'),
                ('state', '=', 'posted'),
                ('invoice_date', '>=', r_start),
                ('invoice_date', '<=', r_end),
            ])
            prev_invoices = Invoice.search([
                ('move_type', '=', 'out_invoice'),
                ('state', '=', 'posted'),
                ('invoice_date', '>=', prev_start),
                ('invoice_date', '<=', prev_end),
            ])
            period_total = round(sum(period_invoices.mapped('amount_total')), 2)
            prev_total = round(sum(prev_invoices.mapped('amount_total')), 2)
            period_delta_pct = self._pct_delta(period_total, prev_total)
        else:
            period_invoices = Invoice.browse([])
            period_total = 0.0
            period_delta_pct = 0.0

        series = []
        if period == 'this_year':
            for m in range(1, 13):
                m_start = date(today.year, m, 1)
                m_end = (m_start + timedelta(days=32)).replace(day=1) - timedelta(days=1)
                amt = sum(period_invoices.filtered(
                    lambda inv, s=m_start, e=m_end: inv.invoice_date and s <= inv.invoice_date <= e
                ).mapped('amount_total')) if can_view_fin else 0.0
                series.append({'label': m_start.strftime('%b'), 'amount': round(amt, 2)})
        else:
            total_days = max((r_end - r_start).days + 1, 1)
            step = max(total_days // buckets, 1)
            cursor = r_start
            while cursor <= r_end and len(series) < 8:
                b_end = min(cursor + timedelta(days=step - 1), r_end)
                amt = sum(period_invoices.filtered(
                    lambda inv, s=cursor, e=b_end: inv.invoice_date and s <= inv.invoice_date <= e
                ).mapped('amount_total')) if can_view_fin else 0.0
                series.append({'label': f"{cursor.strftime('%b')} {cursor.day}", 'amount': round(amt, 2)})
                cursor = b_end + timedelta(days=1)

        # --- Today's Appointments (4 cards, role-guarded) ---
        if can_appts:
            appt_recs = Appt.search([
                ('start_datetime', '>=', today_start),
                ('start_datetime', '<=', today_end),
                ('state', 'not in', ('cancelled', 'no_show')),
            ], order='start_datetime asc', limit=4)
            if len(appt_recs) < 4:
                extra = Appt.search([
                    ('id', 'not in', appt_recs.ids),
                    ('start_datetime', '>', today_end),
                    ('state', 'not in', ('cancelled', 'no_show')),
                ], order='start_datetime asc', limit=4 - len(appt_recs))
                appt_recs = appt_recs | extra
        else:
            appt_recs = Appt.browse([])

        service_label_map = dict(Appt._fields['service_type'].selection)
        todays_appointments = []
        for idx, a in enumerate(appt_recs):
            local_dt = pytz.utc.localize(a.start_datetime).astimezone(clinic_tz) if a.start_datetime else now_local
            todays_appointments.append({
                'id': a.id,
                'pet_name': a.pet_id.name,
                'breed': a.pet_id.breed or (a.pet_id.species or '').title(),
                'species': a.pet_id.species or 'dog',
                'doctor_name': a.staff_id.name,
                'service_label': service_label_map.get(a.service_type, 'Visit').replace('Veterinary ', '').replace(' Session', ''),
                'time_label': local_dt.strftime('%I:%M %p'),
                'date_label': local_dt.strftime('%b %d'),
                'has_image': bool(a.pet_id.image_128),
                'pet_id': a.pet_id.id,
                'avatar_slot': idx % 4,
            })

        # --- Service Performance Donut (financial when authorized, operational counts otherwise) ---
        inv_lines = MoveLine.search([
            ('move_id', 'in', period_invoices.ids),
            ('display_type', '=', 'product'),
        ]) if (can_view_fin and period_invoices) else MoveLine.browse([])
        rev_buckets = {
            'Consultations': 0.0,
            'Grooming': 0.0,
            'Boarding': 0.0,
            'Pharmacy': 0.0,
        }
        for line in inv_lines:
            code = (line.product_id.default_code or '')
            amt = max(line.price_subtotal, 0.0)
            if line.product_id.is_pharmacy_product:
                rev_buckets['Pharmacy'] += amt
            elif code.startswith('SRV-GROOM'):
                rev_buckets['Grooming'] += amt
            elif code.startswith('SRV-BOARD'):
                rev_buckets['Boarding'] += amt
            else:
                rev_buckets['Consultations'] += amt

        total_bucket = sum(rev_buckets.values())
        if total_bucket == 0:
            # Operational mix fallback from live integer counts (no sensitive records exposed)
            rev_buckets['Consultations'] = float(self.env['pawcare.consultation'].sudo().search_count([]) or 0)
            rev_buckets['Grooming'] = float(self.env['pawcare.grooming'].sudo().search_count([]) or 0)
            rev_buckets['Boarding'] = float(self.env['pawcare.boarding.booking'].sudo().search_count([]) or 0)
            rev_buckets['Pharmacy'] = float(Product.search_count([('is_pharmacy_product', '=', True)]) or 0)
            total_bucket = sum(rev_buckets.values()) or 1.0

        seg_colors = {
            'Consultations': '#F97316',
            'Grooming': '#FB923C',
            'Boarding': '#FBBF24',
            'Pharmacy': '#FDE68A',
        }
        service_performance = [
            {
                'label': k,
                'amount': round(v, 2),
                'pct': round((v / total_bucket) * 100.0),
                'color': seg_colors[k],
            }
            for k, v in rev_buckets.items()
        ]

        # --- Recent Activities (live DB records) ---
        activities = []
        recent_pet = Pet.search([], order='create_date desc', limit=1)
        if recent_pet:
            activities.append({
                'sort_dt': recent_pet.create_date,
                'icon': 'fa-paw',
                'tone': 'green',
                'text': f'New pet registration: {recent_pet.name}',
                'time_ago': self._relative_time(recent_pet.create_date),
                'model': 'pawcare.pet',
                'res_id': recent_pet.id,
            })
        recent_done_appt = Appt.search([('state', '=', 'completed')], order='write_date desc', limit=1) if can_appts else Appt.browse([])
        if recent_done_appt:
            activities.append({
                'sort_dt': recent_done_appt.write_date,
                'icon': 'fa-calendar-check-o',
                'tone': 'blue',
                'text': f'Appointment completed: {recent_done_appt.pet_id.name}',
                'time_ago': self._relative_time(recent_done_appt.write_date),
                'model': 'pawcare.appointment',
                'res_id': recent_done_appt.id,
            })
        if can_view_fin:
            recent_inv = Invoice.search([('move_type', '=', 'out_invoice')], order='create_date desc', limit=1)
            if recent_inv:
                activities.append({
                    'sort_dt': recent_inv.create_date,
                    'icon': 'fa-file-text-o',
                    'tone': 'amber',
                    'text': f'Invoice generated: {recent_inv.name}',
                    'time_ago': self._relative_time(recent_inv.create_date),
                    'model': 'account.move',
                    'res_id': recent_inv.id,
                })
        recent_vac = Vac.search([], order='write_date desc', limit=1) if can_vac else Vac.browse([])
        if recent_vac:
            activities.append({
                'sort_dt': recent_vac.write_date,
                'icon': 'fa-medkit',
                'tone': 'orange',
                'text': f'Vaccination logged: {recent_vac.pet_id.name}',
                'time_ago': self._relative_time(recent_vac.write_date),
                'model': 'pawcare.vaccination',
                'res_id': recent_vac.id,
            })
        activities.sort(key=lambda x: x['sort_dt'] or fields.Datetime.now(), reverse=True)
        for act in activities:
            act.pop('sort_dt', None)

        # --- Important Alerts (live DB queries, role-filtered) ---
        alerts = []
        due_vacs = Vac.search_count([('state', 'in', ('overdue', 'due_today'))]) if can_vac else 0
        if due_vacs:
            alerts.append({
                'severity': 'danger',
                'icon': 'fa-exclamation-circle',
                'text': f'{due_vacs} pet{"s" if due_vacs != 1 else ""} due/overdue for vaccines',
                'model': 'pawcare.vaccination',
                'domain': [['state', 'in', ['overdue', 'due_today']]],
            })
        pharm_products = Product.search([('is_pharmacy_product', '=', True), ('is_storable', '=', True)]) if can_pharm else Product.browse([])
        low_products = pharm_products.filtered(lambda p: p.qty_available <= p.low_stock_threshold)
        if low_products:
            alerts.append({
                'severity': 'warning',
                'icon': 'fa-exclamation-triangle',
                'text': f'Low stock: {low_products[0].name}' + (f' (+{len(low_products) - 1} more)' if len(low_products) > 1 else ''),
                'model': 'product.template',
                'domain': [['is_pharmacy_product', '=', True]],
            })
        exp_days = int(self.env['ir.config_parameter'].sudo().get_param('pawcare.expiry_alert_days', 30))
        exp_cutoff = fields.Datetime.now() + timedelta(days=exp_days)
        exp_lots = Lot.search([
            ('product_id.is_pharmacy_product', '=', True),
            ('expiration_date', '!=', False),
            ('expiration_date', '<=', exp_cutoff),
        ], limit=5) if can_pharm else Lot.browse([])
        if exp_lots:
            alerts.append({
                'severity': 'warning',
                'icon': 'fa-clock-o',
                'text': f'Expiring soon: {exp_lots[0].product_id.name}',
                'model': 'stock.lot',
                'domain': [['product_id.is_pharmacy_product', '=', True]],
            })

        return {
            'greeting': greeting,
            'today_label': now_local.strftime('%a, %b %d, %Y'),
            'can_view_financial': can_view_fin,
            'role_key': self._get_role_key(user),
            'allowed_nav': self._allowed_nav_for_user(user),
            'user': {
                'first_name': (user.name or 'Admin').split(' ')[0],
                'full_name': user.name or 'Admin',
                'role_label': self._get_role_label(user),
                'id': user.id,
            },
            'kpis': {
                'total_pets': total_pets,
                'pets_trend_pct': int(pets_trend_pct),
                'todays_appointments': todays_appts_count if can_appts else 0,
                'appts_trend_pct': int(appts_trend_pct) if can_appts else 0,
                'todays_revenue': todays_revenue if can_view_fin else 0,
                'revenue_trend_pct': int(revenue_trend_pct) if can_view_fin else 0,
                'boarding_occupancy_pct': int(occupancy_pct) if (can_view_fin or user.has_group('pawcare_core.group_pawcare_caretaker') or user.has_group('pawcare_core.group_pawcare_front_desk')) else 0,
                'new_enquiries': new_enquiries if can_enq else 0,
                'enquiries_trend_pct': int(enquiries_trend_pct) if can_enq else 0,
            },
            'revenue_overview': {
                'period': period,
                'total': period_total,
                'delta_pct': period_delta_pct,
                'delta_label': delta_label,
                'series': series,
            },
            'todays_appointments': todays_appointments,
            'kennel_overview': {
                'total': total_kennels if (can_view_fin or user.has_group('pawcare_core.group_pawcare_caretaker') or user.has_group('pawcare_core.group_pawcare_front_desk')) else 0,
                'occupied': occupied_kennels if (can_view_fin or user.has_group('pawcare_core.group_pawcare_caretaker') or user.has_group('pawcare_core.group_pawcare_front_desk')) else 0,
                'available': available_kennels if (can_view_fin or user.has_group('pawcare_core.group_pawcare_caretaker') or user.has_group('pawcare_core.group_pawcare_front_desk')) else 0,
                'occupancy_pct': int(occupancy_pct) if (can_view_fin or user.has_group('pawcare_core.group_pawcare_caretaker') or user.has_group('pawcare_core.group_pawcare_front_desk')) else 0,
                'dog_total': dog_kennels if (can_view_fin or user.has_group('pawcare_core.group_pawcare_caretaker') or user.has_group('pawcare_core.group_pawcare_front_desk')) else 0,
                'cat_total': cat_kennels if (can_view_fin or user.has_group('pawcare_core.group_pawcare_caretaker') or user.has_group('pawcare_core.group_pawcare_front_desk')) else 0,
            },
            'service_performance': service_performance,
            'recent_activities': activities[:4],
            'important_alerts': alerts[:4],
            'alert_count': len(alerts),
        }

    @api.model
    def global_search(self, query):
        self._check_internal_access()
        q = (query or '').strip()
        if len(q) < 2:
            return []
        results = []
        for pet in self.env['pawcare.pet'].search(['|', ('name', 'ilike', q), ('breed', 'ilike', q)], limit=4):
            results.append({'type': 'Pet', 'label': pet.name, 'sub': f'{pet.breed or pet.species} · {pet.partner_id.name}', 'model': 'pawcare.pet', 'res_id': pet.id})
        for parent in self.env['res.partner'].search([('is_pet_parent', '=', True), '|', ('name', 'ilike', q), ('phone', 'ilike', q)], limit=4):
            results.append({'type': 'Parent', 'label': parent.name, 'sub': parent.phone or parent.email or '', 'model': 'res.partner', 'res_id': parent.id})
        for prod in self.env['product.template'].search([('is_pharmacy_product', '=', True), ('name', 'ilike', q)], limit=4):
            results.append({'type': 'Pharmacy', 'label': prod.name, 'sub': f'₹{prod.list_price:.0f}', 'model': 'product.template', 'res_id': prod.id})
        return results[:8]
