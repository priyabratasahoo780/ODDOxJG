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
                'enquiries', 'vaccinations', 'grooming', 'boarding', 'memberships',
                'billing',
            ],
            'vet': [
                'dashboard', 'pets', 'parents', 'appointments', 'consultations',
                'vaccinations', 'boarding',
            ],
            'groomer': [
                'dashboard', 'pets', 'appointments', 'grooming',
            ],
            'caretaker': [
                'dashboard', 'pets', 'boarding',
            ],
            'pharmacy': [
                'dashboard', 'pharmacy', 'reports',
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

        role_key = self._get_role_key(user)
        Partner = self.env['res.partner'].sudo()
        # Extra live executive KPIs for Admin / Manager
        total_parents = Partner.search_count([('is_pet_parent', '=', True), ('active', '=', True)]) if role_key in ('admin', 'manager') else 0
        outstanding_payments = round(sum(Invoice.sudo().search([('company_id', '=', self.env.company.id), ('move_type', '=', 'out_invoice'), ('state', '=', 'posted'), ('amount_residual', '>', 0)]).mapped('amount_residual')), 2) if role_key in ('admin', 'manager') else 0.0
        active_boarding_cnt = self.env['pawcare.boarding.booking'].sudo().search_count([('state', 'in', ('reserved', 'confirmed', 'checked_in'))]) if role_key in ('admin', 'manager') else 0
        active_memberships_cnt = self.env['pawcare.membership'].sudo().search_count([('state', '=', 'active')]) if role_key in ('admin', 'manager') else 0

        # Build dedicated live role_dashboard payload (zero unauthorized KPIs)
        role_dashboard = {'kpis': [], 'primary_title': '', 'primary_rows': [], 'secondary_title': '', 'secondary_rows': [], 'tertiary_title': '', 'tertiary_rows': [], 'extra_stats': [], 'quick_actions': [], 'kennel_grid': [], 'care_slots': []}
        if role_key == 'front_desk':
            today_appts_recs = Appt.search([('start_datetime', '>=', today_start), ('start_datetime', '<=', today_end)], order='start_datetime asc', limit=8)
            waiting_recs = Appt.search([('start_datetime', '>=', today_start), ('start_datetime', '<=', today_end), ('state', 'in', ('pending', 'confirmed', 'checked_in'))], order='is_emergency desc, start_datetime asc', limit=6)
            checked_in_cnt = Appt.search_count([('start_datetime', '>=', today_start), ('start_datetime', '<=', today_end), ('state', '=', 'checked_in')])
            upcoming_cnt = Appt.search_count([('start_datetime', '>', today_end), ('state', 'not in', ('cancelled', 'no_show'))])
            new_parents_today = Partner.search_count([('is_pet_parent', '=', True), ('create_date', '>=', today_start), ('create_date', '<=', today_end)])
            recent_parents = Partner.search([('is_pet_parent', '=', True), ('active', '=', True)], order='create_date desc', limit=5)
            avail_vets = self.env['pawcare.staff'].sudo().search_count([('role', '=', 'vet'), ('active', '=', True), ('is_available', '=', True)])
            avail_rooms = self.env['pawcare.room'].sudo().search_count([('active', '=', True)])
            avail_ken = Kennel.search_count([('active', '=', True), ('status', '=', 'available')])
            role_dashboard = {
                'kpis': [
                    {'label': "Today's Appointments", 'value': str(todays_appts_count), 'icon': 'fa-calendar', 'tag': 'pawcare_dashboard.appointments'},
                    {'label': 'Waiting Patients', 'value': str(len(waiting_recs)), 'icon': 'fa-clock-o', 'tag': 'pawcare_dashboard.vet_consultation'},
                    {'label': 'Checked-in Patients', 'value': str(checked_in_cnt), 'icon': 'fa-sign-in', 'tag': 'pawcare_dashboard.vet_consultation'},
                    {'label': 'New Pet Parents Today', 'value': str(new_parents_today), 'icon': 'fa-user-plus', 'tag': 'pawcare_dashboard.pet_parents'},
                    {'label': 'New Enquiries', 'value': str(new_enquiries), 'icon': 'fa-commenting', 'tag': 'pawcare_dashboard.crm_enquiries'},
                    {'label': 'Upcoming Appointments', 'value': str(upcoming_cnt), 'icon': 'fa-calendar-check-o', 'tag': 'pawcare_dashboard.appointments'},
                ],
                'primary_title': "Today's Appointment Schedule",
                'primary_rows': [
                    {
                        'col1': pytz.utc.localize(a.start_datetime).astimezone(clinic_tz).strftime('%I:%M %p') if a.start_datetime else '—',
                        'col2': a.pet_id.name,
                        'col3': a.partner_id.name,
                        'col4': a.staff_id.name or '—',
                        'col5': (a.service_type or '').replace('_', ' ').title(),
                        'badge': (a.state or '').replace('_', ' ').title(),
                        'tag': 'pawcare_dashboard.appointments',
                    }
                    for a in today_appts_recs
                ],
                'secondary_title': 'Recent Pet Parents',
                'secondary_rows': [
                    {'title': p.name, 'sub': p.phone or p.email or 'No contact yet', 'badge': p.city or 'Active', 'tag': 'pawcare_dashboard.pet_parents'}
                    for p in recent_parents
                ],
                'extra_stats': [
                    {'label': 'Available Vets', 'value': str(avail_vets), 'icon': 'fa-user-md'},
                    {'label': 'Rooms & Bays', 'value': str(avail_rooms), 'icon': 'fa-hospital-o'},
                    {'label': 'Available Kennels', 'value': str(avail_ken), 'icon': 'fa-bed'},
                ],
                'quick_actions': [
                    {'label': 'Register Parent', 'icon': 'fa-user-plus', 'tag': 'pawcare_dashboard.pet_parents'},
                    {'label': 'Register Pet', 'icon': 'fa-paw', 'tag': 'pawcare_dashboard.pets'},
                    {'label': 'Book Appointment', 'icon': 'fa-calendar-plus-o', 'tag': 'pawcare_dashboard.appointments'},
                    {'label': 'Add Enquiry', 'icon': 'fa-commenting', 'tag': 'pawcare_dashboard.crm_enquiries'},
                    {'label': 'Waiting Queue', 'icon': 'fa-stethoscope', 'tag': 'pawcare_dashboard.vet_consultation'},
                    {'label': 'Billing', 'icon': 'fa-credit-card', 'tag': 'pawcare_dashboard.billing'},
                ],
            }
        elif role_key == 'vet':
            vet_appts = Appt.search([('start_datetime', '>=', today_start), ('start_datetime', '<=', today_end), ('service_type', 'in', ('consultation', 'vaccination', 'follow_up', 'emergency'))], order='is_emergency desc, start_datetime asc', limit=8)
            in_cons = len(vet_appts.filtered(lambda a: a.state == 'in_progress'))
            done_v = len(vet_appts.filtered(lambda a: a.state == 'completed'))
            waiting_v = len(vet_appts.filtered(lambda a: a.state in ('pending', 'confirmed', 'checked_in')))
            emg_recs = Appt.search([('start_datetime', '>=', today_start), ('start_datetime', '<=', today_end), ('is_emergency', '=', True)], order='start_datetime asc', limit=5)
            fu_recs = self.env['pawcare.consultation'].sudo().search([('follow_up_date', '!=', False), ('follow_up_date', '>=', today)], order='follow_up_date asc', limit=5)
            vac_alerts = Vac.search([('state', 'in', ('overdue', 'due_today', 'upcoming'))], order='next_due_date asc', limit=5)
            role_dashboard = {
                'kpis': [
                    {'label': "Today's Consultations", 'value': str(len(vet_appts)), 'icon': 'fa-stethoscope', 'tag': 'pawcare_dashboard.vet_consultation'},
                    {'label': 'Waiting Patients', 'value': str(waiting_v), 'icon': 'fa-clock-o', 'tag': 'pawcare_dashboard.vet_consultation'},
                    {'label': 'In Consultation', 'value': str(in_cons), 'icon': 'fa-heartbeat', 'tag': 'pawcare_dashboard.vet_consultation'},
                    {'label': 'Completed Today', 'value': str(done_v), 'icon': 'fa-check-circle-o', 'tag': 'pawcare_dashboard.vet_consultation'},
                    {'label': 'Emergency Cases', 'value': str(len(emg_recs)), 'icon': 'fa-ambulance', 'tag': 'pawcare_dashboard.vet_consultation'},
                    {'label': 'Follow-ups Due', 'value': str(len(fu_recs)), 'icon': 'fa-repeat', 'tag': 'pawcare_dashboard.vet_consultation'},
                ],
                'primary_title': "Today's Consultation Queue",
                'primary_rows': [
                    {
                        'col1': pytz.utc.localize(a.start_datetime).astimezone(clinic_tz).strftime('%I:%M %p') if a.start_datetime else '—',
                        'col2': a.pet_id.name,
                        'col3': a.partner_id.name,
                        'col4': a.pet_id.breed or a.pet_id.species or '—',
                        'col5': (a.reason or (a.service_type or '').replace('_', ' ').title())[:34],
                        'badge': ('Emergency' if a.is_emergency else (a.state or '').replace('_', ' ').title()),
                        'tag': 'pawcare_dashboard.vet_consultation',
                    }
                    for a in vet_appts
                ],
                'secondary_title': 'Emergency & Follow-up Reminders',
                'secondary_rows': [
                    {'title': f'{e.pet_id.name} (EMERGENCY)', 'sub': e.reason or 'Immediate clinical review', 'badge': 'Urgent', 'tag': 'pawcare_dashboard.vet_consultation'}
                    for e in emg_recs
                ] + [
                    {'title': f'{c.pet_id.name} — Follow-up', 'sub': f'Due {c.follow_up_date} · {c.vet_id.name or "Vet"}', 'badge': 'Follow-up', 'tag': 'pawcare_dashboard.vet_consultation'}
                    for c in fu_recs
                ],
                'tertiary_title': 'Vaccination Alerts',
                'tertiary_rows': [
                    {'title': f'{v.pet_id.name} — {v.vaccine_name}', 'sub': f'Due: {v.next_due_date or "—"}', 'badge': (v.state or '').replace('_', ' ').title(), 'tag': 'pawcare_dashboard.vaccinations'}
                    for v in vac_alerts
                ],
                'quick_actions': [
                    {'label': 'Start Consultation', 'icon': 'fa-stethoscope', 'tag': 'pawcare_dashboard.vet_consultation'},
                    {'label': 'Patient Profiles', 'icon': 'fa-paw', 'tag': 'pawcare_dashboard.pets'},
                    {'label': 'Vaccinations', 'icon': 'fa-medkit', 'tag': 'pawcare_dashboard.vaccinations'},
                    {'label': 'Boarding Health', 'icon': 'fa-home', 'tag': 'pawcare_dashboard.boarding'},
                    {'label': 'Appointments', 'icon': 'fa-calendar', 'tag': 'pawcare_dashboard.appointments'},
                ],
            }
        elif role_key == 'groomer':
            Groom = self.env['pawcare.grooming'].sudo()
            g_today = Groom.search([('scheduled_datetime', '>=', today_start), ('scheduled_datetime', '<=', today_end)], order='scheduled_datetime asc', limit=8)
            if not g_today:
                g_today = Groom.search([('state', 'in', ('scheduled', 'checked_in', 'in_progress'))], order='scheduled_datetime asc', limit=8)
            g_pend = Groom.search_count([('state', 'in', ('scheduled', 'checked_in'))])
            g_prog = Groom.search_count([('state', '=', 'in_progress')])
            g_done = Groom.search_count([('state', '=', 'completed')])
            g_chk_pend = self.env['pawcare.grooming.checklist.line'].sudo().search_count([('is_done', '=', False), ('grooming_id.state', 'in', ('scheduled', 'checked_in', 'in_progress'))])
            safety_pets = g_today.mapped('pet_id').filtered(lambda p: p.temperament in ('anxious', 'reactive') or p.allergies or p.special_care_instructions)[:5]
            role_dashboard = {
                'kpis': [
                    {'label': "Today's Grooming", 'value': str(len(g_today)), 'icon': 'fa-scissors', 'tag': 'pawcare_dashboard.grooming'},
                    {'label': 'Pending Grooming', 'value': str(g_pend), 'icon': 'fa-hourglass-half', 'tag': 'pawcare_dashboard.grooming'},
                    {'label': 'In Progress', 'value': str(g_prog), 'icon': 'fa-spinner', 'tag': 'pawcare_dashboard.grooming'},
                    {'label': 'Completed Today', 'value': str(g_done), 'icon': 'fa-check-circle-o', 'tag': 'pawcare_dashboard.grooming'},
                    {'label': 'Assigned Pets', 'value': str(len(set(g_today.mapped('pet_id').ids))), 'icon': 'fa-paw', 'tag': 'pawcare_dashboard.pets'},
                    {'label': 'Pending Checklists', 'value': str(g_chk_pend), 'icon': 'fa-list-alt', 'tag': 'pawcare_dashboard.grooming'},
                ],
                'primary_title': "Today's Grooming Schedule",
                'primary_rows': [
                    {
                        'col1': pytz.utc.localize(g.scheduled_datetime).astimezone(clinic_tz).strftime('%I:%M %p') if g.scheduled_datetime else '—',
                        'col2': g.pet_id.name,
                        'col3': g.pet_id.breed or g.pet_id.species or '—',
                        'col4': g.groomer_id.name or 'Unassigned',
                        'col5': f'{g.duration_minutes or 60} min · {g.bay_id.name or "Bay"}',
                        'badge': (g.state or '').replace('_', ' ').title(),
                        'tag': 'pawcare_dashboard.grooming',
                    }
                    for g in g_today
                ],
                'secondary_title': 'Pet Safety & Special Care Alerts',
                'secondary_rows': [
                    {'title': f'{p.name} ({(p.temperament or "calm").title()})', 'sub': p.allergies or p.special_care_instructions or 'Handle with extra care', 'badge': 'Care Note', 'tag': 'pawcare_dashboard.pets'}
                    for p in safety_pets
                ],
                'quick_actions': [
                    {'label': 'Grooming Schedule', 'icon': 'fa-scissors', 'tag': 'pawcare_dashboard.grooming'},
                    {'label': 'My Appointments', 'icon': 'fa-calendar', 'tag': 'pawcare_dashboard.appointments'},
                    {'label': 'Assigned Pets', 'icon': 'fa-paw', 'tag': 'pawcare_dashboard.pets'},
                ],
            }
        elif role_key == 'caretaker':
            Bkg = self.env['pawcare.boarding.booking'].sudo()
            Task = self.env['pawcare.boarding.task'].sudo()
            all_k = Kennel.search([('active', '=', True)], order='name asc')
            active_b = Bkg.search([('state', 'in', ('reserved', 'confirmed', 'checked_in'))], order='check_in_date asc', limit=8)
            pend_in = Bkg.search_count([('state', 'in', ('reserved', 'confirmed')), ('check_in_date', '<=', today)])
            pend_out = Bkg.search_count([('state', '=', 'checked_in'), ('check_out_date', '<=', today)])
            all_tasks = Task.search([('booking_id.state', '=', 'checked_in')])
            tot_t = len(all_tasks)
            done_t = len(all_tasks.filtered(lambda t: t.is_completed))
            pend_t = max(tot_t - done_t, 0)
            care_slots = [
                {'slot': 'Morning Feeding & Water', 'done': len(all_tasks.filtered(lambda t: t.morning_feeding)), 'total': tot_t},
                {'slot': 'Afternoon Feeding', 'done': len(all_tasks.filtered(lambda t: t.afternoon_feeding)), 'total': tot_t},
                {'slot': 'Evening Feeding', 'done': len(all_tasks.filtered(lambda t: t.evening_feeding)), 'total': tot_t},
                {'slot': 'Kennel Cleaning', 'done': len(all_tasks.filtered(lambda t: t.kennel_cleaned)), 'total': tot_t},
                {'slot': 'Exercise / Playtime', 'done': len(all_tasks.filtered(lambda t: t.morning_walk)), 'total': tot_t},
                {'slot': 'Medication Check', 'done': len(all_tasks.filtered(lambda t: t.medication_given)), 'total': tot_t},
            ]
            for cs in care_slots:
                cs['pct'] = round((cs['done'] / cs['total']) * 100) if cs['total'] else 0
            kennel_grid = []
            for k in all_k:
                bk = active_b.filtered(lambda b, kid=k.id: b.kennel_id.id == kid)[:1]
                kennel_grid.append({
                    'name': k.name,
                    'status': (k.status or 'available').replace('_', ' ').title(),
                    'status_key': k.status or 'available',
                    'pet_name': bk.pet_id.name if bk else 'Empty',
                    'check_out': str(bk.check_out_date) if bk and bk.check_out_date else '',
                })
            role_dashboard = {
                'kpis': [
                    {'label': 'Assigned Kennels', 'value': str(len(all_k)), 'icon': 'fa-home', 'tag': 'pawcare_dashboard.boarding'},
                    {'label': 'Assigned Boarding Pets', 'value': str(len(active_b)), 'icon': 'fa-paw', 'tag': 'pawcare_dashboard.pets'},
                    {'label': 'Pending Care Tasks', 'value': str(pend_t), 'icon': 'fa-tasks', 'tag': 'pawcare_dashboard.boarding'},
                    {'label': 'Completed Care Tasks', 'value': str(done_t), 'icon': 'fa-check-square-o', 'tag': 'pawcare_dashboard.boarding'},
                    {'label': 'Pending Check-ins', 'value': str(pend_in), 'icon': 'fa-sign-in', 'tag': 'pawcare_dashboard.boarding'},
                    {'label': 'Pending Check-outs', 'value': str(pend_out), 'icon': 'fa-sign-out', 'tag': 'pawcare_dashboard.boarding'},
                ],
                'kennel_grid': kennel_grid,
                'care_slots': care_slots,
                'secondary_title': 'Active Boarders & Care Info',
                'secondary_rows': [
                    {'title': f'{b.pet_id.name} — {b.kennel_id.name or "Kennel"}', 'sub': f'Out: {b.check_out_date or "—"} · {(b.pet_id.dietary_requirements or "Standard diet")[:40]}', 'badge': (b.state or '').replace('_', ' ').title(), 'tag': 'pawcare_dashboard.boarding'}
                    for b in active_b
                ],
                'quick_actions': [
                    {'label': 'Open Kennel Board', 'icon': 'fa-home', 'tag': 'pawcare_dashboard.boarding'},
                    {'label': 'Boarding Pets', 'icon': 'fa-paw', 'tag': 'pawcare_dashboard.pets'},
                ],
            }
        elif role_key == 'pharmacy':
            Rx = self.env['pawcare.prescription'].sudo()
            PO = self.env['purchase.order'].sudo()
            pend_rx = Rx.search([('state', '=', 'active')], order='prescription_date desc', limit=8)
            disp_today = Rx.search_count([('state', '=', 'dispensed'), ('write_date', '>=', today_start)])
            all_pharm = Product.search([('is_pharmacy_product', '=', True), ('active', '=', True)])
            total_stock_qty = int(sum(all_pharm.mapped('qty_available')))
            now_dt = fields.Datetime.now()
            expired_lots = Lot.search([('product_id.is_pharmacy_product', '=', True), ('expiration_date', '!=', False), ('expiration_date', '<', now_dt)], limit=8)
            draft_pos = PO.search_count([('state', 'in', ('draft', 'sent'))])
            role_dashboard = {
                'kpis': [
                    {'label': 'Total Medicine Products', 'value': str(len(all_pharm)), 'icon': 'fa-medkit', 'tag': 'pawcare_dashboard.pharmacy'},
                    {'label': 'Available Stock Units', 'value': str(total_stock_qty), 'icon': 'fa-cubes', 'tag': 'pawcare_dashboard.pharmacy'},
                    {'label': 'Low Stock Products', 'value': str(len(low_products)), 'icon': 'fa-exclamation-triangle', 'tag': 'pawcare_dashboard.pharmacy'},
                    {'label': 'Expiring / Expired', 'value': str(len(exp_lots)), 'icon': 'fa-clock-o', 'tag': 'pawcare_dashboard.pharmacy'},
                    {'label': 'Pending Prescriptions', 'value': str(len(pend_rx)), 'icon': 'fa-file-text-o', 'tag': 'pawcare_dashboard.pharmacy'},
                    {'label': 'Dispensed / Draft POs', 'value': f'{disp_today} / {draft_pos}', 'icon': 'fa-truck', 'tag': 'pawcare_dashboard.pharmacy'},
                ],
                'primary_title': 'Pending Finalized Prescriptions',
                'primary_rows': [
                    {
                        'col1': r.name,
                        'col2': r.pet_id.name,
                        'col3': r.vet_id.name or 'Vet',
                        'col4': str(r.prescription_date or ''),
                        'col5': f'{len(r.line_ids)} item(s)',
                        'badge': 'Ready',
                        'tag': 'pawcare_dashboard.pharmacy',
                    }
                    for r in pend_rx
                ],
                'secondary_title': 'Low Stock Alerts',
                'secondary_rows': [
                    {'title': f'{p.name} ({p.default_code or "SKU"})', 'sub': f'Qty: {int(p.qty_available)} · Reorder: {int(p.low_stock_threshold)}', 'badge': 'Low Stock', 'tag': 'pawcare_dashboard.pharmacy'}
                    for p in low_products[:6]
                ],
                'tertiary_title': 'Expiry Management',
                'tertiary_rows': [
                    {'title': f'{l.product_id.name} — {l.name}', 'sub': f'Exp: {str(l.expiration_date)[:10]}', 'badge': ('Expired' if l in expired_lots else 'Expiring Soon'), 'tag': 'pawcare_dashboard.pharmacy'}
                    for l in exp_lots[:6]
                ],
                'quick_actions': [
                    {'label': 'Open Pharmacy Hub', 'icon': 'fa-medkit', 'tag': 'pawcare_dashboard.pharmacy'},
                    {'label': 'Expiry & Stock Reports', 'icon': 'fa-bar-chart', 'tag': 'pawcare_dashboard.reports'},
                ],
            }

        # Ensure every key exists for safe OWL template rendering across all roles
        for _k in ('kpis', 'primary_rows', 'secondary_rows', 'tertiary_rows', 'extra_stats', 'quick_actions', 'kennel_grid', 'care_slots'):
            role_dashboard.setdefault(_k, [])
        for _k in ('primary_title', 'secondary_title', 'tertiary_title'):
            role_dashboard.setdefault(_k, '')

        return {
            'greeting': greeting,
            'today_label': now_local.strftime('%a, %b %d, %Y'),
            'can_view_financial': can_view_fin,
            'role_key': role_key,
            'allowed_nav': self._allowed_nav_for_user(user),
            'role_dashboard': role_dashboard,
            'user': {
                'first_name': (user.name or 'Admin').split(' ')[0],
                'full_name': user.name or 'Admin',
                'role_label': self._get_role_label(user),
                'id': user.id,
            },
            'kpis': {
                'total_parents': total_parents,
                'total_pets': total_pets,
                'pets_trend_pct': int(pets_trend_pct),
                'todays_appointments': todays_appts_count if can_appts else 0,
                'appts_trend_pct': int(appts_trend_pct) if can_appts else 0,
                'todays_revenue': todays_revenue if can_view_fin else 0,
                'revenue_trend_pct': int(revenue_trend_pct) if can_view_fin else 0,
                'outstanding_payments': outstanding_payments,
                'active_boarding': active_boarding_cnt,
                'active_memberships': active_memberships_cnt,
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
        rk = self._get_role_key(self.env.user)
        results = []
        if rk in ('admin', 'manager', 'front_desk', 'vet', 'groomer'):
            for pet in self.env['pawcare.pet'].search(['|', ('name', 'ilike', q), ('breed', 'ilike', q)], limit=4):
                results.append({'type': 'Pet', 'label': pet.name, 'sub': f'{pet.breed or pet.species}', 'model': 'pawcare.pet', 'res_id': pet.id})
        if rk == 'caretaker':
            for bk in self.env['pawcare.boarding.booking'].sudo().search([('state', 'in', ('reserved', 'confirmed', 'checked_in')), ('pet_id.name', 'ilike', q)], limit=4):
                results.append({'type': 'Boarder', 'label': bk.pet_id.name, 'sub': f'Kennel {bk.kennel_id.name or "—"}', 'model': 'pawcare.boarding.booking', 'res_id': bk.id})
        if rk in ('admin', 'manager', 'front_desk', 'vet'):
            for parent in self.env['res.partner'].search([('is_pet_parent', '=', True), '|', ('name', 'ilike', q), ('phone', 'ilike', q)], limit=4):
                results.append({'type': 'Parent', 'label': parent.name, 'sub': parent.phone or parent.email or '', 'model': 'res.partner', 'res_id': parent.id})
        if rk in ('admin', 'manager', 'pharmacy'):
            for prod in self.env['product.template'].search([('is_pharmacy_product', '=', True), ('name', 'ilike', q)], limit=4):
                results.append({'type': 'Pharmacy', 'label': prod.name, 'sub': f'₹{prod.list_price:.0f}', 'model': 'product.template', 'res_id': prod.id})
        if rk == 'pharmacy':
            for rx in self.env['pawcare.prescription'].sudo().search([('state', 'in', ('active', 'dispensed')), '|', ('name', 'ilike', q), ('pet_id.name', 'ilike', q)], limit=4):
                results.append({'type': 'Rx', 'label': f'{rx.name} ({rx.pet_id.name})', 'sub': rx.state.title(), 'model': 'pawcare.prescription', 'res_id': rx.id})
        return results[:8]
