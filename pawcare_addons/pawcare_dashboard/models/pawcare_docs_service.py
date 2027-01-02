# -*- coding: utf-8 -*-
import ast
import os
import re
from datetime import datetime
from odoo import api, fields, models, _
from odoo.exceptions import AccessError

ADDONS_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))

_SKIP_DIRS = {'__pycache__', '.git', '.pytest_cache', 'node_modules'}
_SKIP_EXTS = {'.pyc', '.pyo', '.pyd', '.env', '.log'}
_MAX_TREE_DEPTH = 4

_FILE_PURPOSE = {
    '__manifest__.py': 'Odoo 19 addon manifest declaring metadata, version, dependencies, data XML/CSV, and asset bundles.',
    '__init__.py': 'Python package initializer importing module submodules.',
    'ir.model.access.csv': 'Model-level Access Control Lists (ACL) mapping Odoo groups to read/write/create/unlink permissions.',
    'pawcare_security.xml': 'Odoo 19 3-tier security architecture (res.groups.privilege + res.groups hierarchy).',
    'pawcare_record_rules.xml': 'Row-level ir.rule domain isolation for portal users and multi-company safety.',
    'auth.py': 'HTTP authentication controller: split-screen Login/Sign Up, reset/verify tokens, role redirects, rate limiting.',
    'portal.py': 'Customer Portal HTTP/JSONRPC controller (/my/pawcare/*) with strict ownership validation.',
    'res_users.py': 'Inherited res.users with deterministic primary role resolution, safe redirects, and hashed verification tokens.',
    'pawcare_auth_log.py': 'Authentication audit log, reusable rate limiter, and SHA-256 single-use password reset tokens.',
    'pawcare_docs_service.py': 'Live read-only repository & ORM documentation introspection service powering this dashboard.',
    'auth_templates.xml': 'Split-screen QWeb Login and Pet Parent Sign Up templates with inline forgot/reset/resend panels.',
    'portal_templates.xml': '4-page Customer Portal QWeb templates (Dashboard, My Pets, Appointments, Billing & Memberships).',
    'pawcare_theme.scss': 'Global PawCare warm peach/orange color variables and editorial typography tokens.',
    'pawcare_menus.xml': 'Root PawCare application menus and global Google Fonts loader (Cormorant Garamond + Plus Jakarta Sans).',
}


def _describe_file(name, rel_path):
    if name in _FILE_PURPOSE:
        return _FILE_PURPOSE[name]
    if name.endswith('_service.py'):
        return 'AbstractModel RPC backend service serving OWL UI components with RBAC guards and validation.'
    if name.endswith('_rules.xml'):
        return 'Row-level ir.rule record rules enforcing portal ownership or multi-company isolation.'
    if name.endswith('_views.xml'):
        return 'Odoo 19 backend list, form, search, and action XML view definitions.'
    if name.endswith('_data.xml') or name.endswith('_sequence.xml'):
        return 'Seed master data, IR sequences, and scheduled ir.cron automation jobs.'
    if name.endswith('_demo.xml'):
        return 'Demo dataset loaded only when demo data is enabled.'
    if name.endswith('_report.xml'):
        return 'Printable QWeb PDF report definition (ir.actions.report).'
    if name.startswith('test_') and name.endswith('.py'):
        return 'Automated Odoo TransactionCase test suite verifying business rules and RBAC.'
    if name.endswith('.js'):
        return 'Odoo 19 OWL interactive frontend component.'
    if name.endswith('.scss'):
        return 'SCSS stylesheet following the approved warm peach/orange PawCare design system.'
    if name.endswith('.jpg') or name.endswith('.png'):
        return 'Static image asset committed inside the addon.'
    if name.endswith('.xml') and '/components/' in rel_path.replace('\\', '/'):
        return 'Odoo 19 OWL client-action XML template.'
    if name.endswith('.py'):
        return 'Odoo 19 Python ORM model or inheritance extension.'
    return 'Project configuration or documentation file.'


class PawcareDocsServiceApi(models.AbstractModel):
    _name = 'pawcare.docs.service.api'
    _description = 'PawCare Project Documentation Dashboard Service'

    def _is_manager(self):
        u = self.env.user
        return (
            self.env.su
            or u.has_group('pawcare_core.group_pawcare_admin')
            or u.has_group('pawcare_core.group_pawcare_manager')
            or u.has_group('base.group_system')
        )

    def _is_internal_user(self):
        return self.env.su or self.env.user.has_group('base.group_user')

    def _check_access(self):
        if not self._is_internal_user():
            raise AccessError(_('Only internal PawCare staff can access the Project Documentation Dashboard.'))

    def _safe_scan_manifests(self):
        addons = []
        if not os.path.isdir(ADDONS_ROOT):
            return addons
        for name in sorted(os.listdir(ADDONS_ROOT)):
            if not name.startswith('pawcare_'):
                continue
            mp = os.path.join(ADDONS_ROOT, name, '__manifest__.py')
            if not os.path.isfile(mp):
                continue
            try:
                with open(mp, 'r', encoding='utf-8') as f:
                    meta = ast.literal_eval(f.read())
                addons.append({
                    'technical_name': name,
                    'display_name': meta.get('name', name),
                    'version': meta.get('version', '19.0.1.0.0'),
                    'license': meta.get('license', 'LGPL-3'),
                    'application': bool(meta.get('application', False)),
                    'depends': list(meta.get('depends', [])),
                    'summary': meta.get('summary', ''),
                })
            except Exception:
                continue
        return addons

    def _build_folder_tree(self, abs_dir, rel_prefix='', depth=0, addon_name=''):
        if depth > _MAX_TREE_DEPTH or not os.path.isdir(abs_dir):
            return []
        entries = []
        try:
            items = sorted(os.listdir(abs_dir), key=lambda x: (not os.path.isdir(os.path.join(abs_dir, x)), x.lower()))
        except OSError:
            return []
        for item in items:
            if item in _SKIP_DIRS or item.startswith('.env'):
                continue
            full = os.path.join(abs_dir, item)
            rel = f'{rel_prefix}/{item}' if rel_prefix else item
            if os.path.isdir(full):
                mod = item if depth == 0 else addon_name
                children = self._build_folder_tree(full, rel, depth + 1, mod)
                entries.append({
                    'id': rel,
                    'name': item,
                    'path': f'pawcare_addons/{rel}',
                    'type': 'folder',
                    'module': mod,
                    'purpose': f'Directory inside {mod}' if mod else 'Addons directory',
                    'children': children,
                    'count': len(children),
                })
            else:
                ext = os.path.splitext(item)[1].lower()
                if ext in _SKIP_EXTS:
                    continue
                try:
                    size_bytes = os.path.getsize(full)
                except OSError:
                    size_bytes = 0
                entries.append({
                    'id': rel,
                    'name': item,
                    'path': f'pawcare_addons/{rel}',
                    'type': 'file',
                    'ext': ext.lstrip('.') or 'file',
                    'size_kb': round(size_bytes / 1024.0, 1),
                    'module': addon_name or 'pawcare',
                    'purpose': _describe_file(item, rel),
                })
        return entries

    def _parse_routes(self):
        routes = []
        targets = [
            ('pawcare_auth', 'controllers/auth.py', 'Public / Role Redirect'),
            ('pawcare_portal', 'controllers/portal.py', 'Authenticated Pet Parent (Own Records)'),
        ]
        pat = re.compile(r"@http\.route\(([^\n]+)\)\s*\n\s*def\s+(\w+)")
        for addon, rel, default_roles in targets:
            fp = os.path.join(ADDONS_ROOT, addon, rel)
            if not os.path.isfile(fp):
                continue
            try:
                with open(fp, 'r', encoding='utf-8') as f:
                    src = f.read()
            except OSError:
                continue
            for m in pat.finditer(src):
                args = m.group(1)
                func = m.group(2)
                ep_m = re.search(r"\['([^']+)'\]|'([^']+)'", args)
                endpoint = (ep_m.group(1) or ep_m.group(2)) if ep_m else func
                type_m = re.search(r"type='([^']+)'", args)
                rtype = type_m.group(1) if type_m else 'http'
                auth_m = re.search(r"auth='([^']+)'", args)
                auth_mode = auth_m.group(1) if auth_m else 'user'
                meth_m = re.search(r"methods=\[([^\]]+)\]", args)
                if rtype == 'jsonrpc':
                    methods = 'JSONRPC'
                elif meth_m:
                    methods = meth_m.group(1).replace("'", '').replace(' ', '').replace(',', ' / ')
                else:
                    methods = 'GET'
                csrf = 'Yes' if "csrf=True" in args or 'POST' in methods else '—'
                routes.append({
                    'method': methods,
                    'endpoint': endpoint,
                    'handler': f'{addon}.{func}',
                    'auth': auth_mode,
                    'csrf': csrf,
                    'roles': default_roles if auth_mode == 'user' else 'Public (rate-limited & CSRF-protected)',
                    'purpose': func.replace('_', ' ').replace('portal ', 'Portal: ').replace('pawcare ', 'Auth: ').title(),
                    'params': 'CSRF token + validated form fields' if 'POST' in methods else ('Route ID / query params' if '<int:' in endpoint else 'Optional query params'),
                    'response': 'JSON slot list / error payload' if rtype == 'jsonrpc' else 'QWeb HTML (200) or HTTP Redirect (303)',
                    'errors': '403 AccessError (ownership mismatch) · 303 Login redirect · Inline validation alert',
                })
        return routes

    def _introspect_db_models(self):
        IrModel = self.env['ir.model'].sudo()
        models_out = []
        target_models = IrModel.search([
            '|', ('model', 'like', 'pawcare.%'),
            ('model', 'in', ('res.partner', 'res.users', 'crm.lead', 'account.move', 'account.payment', 'product.template', 'stock.lot', 'sale.order', 'purchase.order')),
        ], order='model asc')
        for m in target_models:
            if m.model.endswith('.service') or m.model.endswith('.service.api'):
                continue
            rel_fields = []
            for fl in m.field_id.filtered(lambda f: f.ttype in ('many2one', 'one2many', 'many2many') and (f.relation or '').startswith(('pawcare.', 'res.partner', 'res.users', 'account.', 'crm.', 'stock.', 'product.', 'calendar.'))):
                rel_fields.append({
                    'name': fl.name,
                    'label': fl.field_description,
                    'ttype': fl.ttype,
                    'target': fl.relation,
                })
            sample_fields = [
                {'name': fl.name, 'label': fl.field_description, 'ttype': fl.ttype, 'required': bool(fl.required)}
                for fl in m.field_id.filtered(lambda f: f.name in ('name', 'code', 'state', 'status', 'partner_id', 'pet_id', 'species', 'breed', 'microchip_number', 'start_datetime', 'consultation_date', 'check_in_date', 'check_out_date', 'amount_total', 'amount_residual', 'is_pet_parent', 'pawcare_email_verified', 'role', 'kennel_type', 'expiration_date'))[:10]
            ]
            models_out.append({
                'model': m.model,
                'name': m.name,
                'transient': bool(m.transient),
                'field_count': len(m.field_id),
                'relations': rel_fields[:12],
                'key_fields': sample_fields,
                'is_core_pawcare': m.model.startswith('pawcare.'),
            })
        return models_out

    def _count_live_stats(self, manifests):
        installed_addons = self.env['ir.module.module'].sudo().search([
            ('name', 'like', 'pawcare_%'),
            ('state', '=', 'installed'),
        ])
        acl_count = 0
        rule_count = 0
        cron_count = 0
        test_count = 0
        for addon in os.listdir(ADDONS_ROOT) if os.path.isdir(ADDONS_ROOT) else []:
            if not addon.startswith('pawcare_'):
                continue
            acl_fp = os.path.join(ADDONS_ROOT, addon, 'security', 'ir.model.access.csv')
            if os.path.isfile(acl_fp):
                try:
                    with open(acl_fp, 'r', encoding='utf-8') as f:
                        acl_count += max(sum(1 for _ in f) - 1, 0)
                except OSError:
                    pass
            sec_dir = os.path.join(ADDONS_ROOT, addon, 'security')
            if os.path.isdir(sec_dir):
                for fn in os.listdir(sec_dir):
                    if fn.endswith('.xml'):
                        try:
                            rule_count += open(os.path.join(sec_dir, fn), encoding='utf-8').read().count('model="ir.rule"')
                        except OSError:
                            pass
            data_dir = os.path.join(ADDONS_ROOT, addon, 'data')
            if os.path.isdir(data_dir):
                for fn in os.listdir(data_dir):
                    if fn.endswith('.xml'):
                        try:
                            cron_count += open(os.path.join(data_dir, fn), encoding='utf-8').read().count('model="ir.cron"')
                        except OSError:
                            pass
            tdir = os.path.join(ADDONS_ROOT, addon, 'tests')
            if os.path.isdir(tdir):
                for fn in os.listdir(tdir):
                    if fn.startswith('test_') and fn.endswith('.py'):
                        try:
                            test_count += len(re.findall(r'def (test_\w+)\(', open(os.path.join(tdir, fn), encoding='utf-8').read()))
                        except OSError:
                            pass
        return {
            'addons_total': len(manifests),
            'addons_installed': len(installed_addons),
            'installed_names': set(installed_addons.mapped('name')),
            'acl_rules': acl_count,
            'record_rules': rule_count,
            'cron_jobs': cron_count,
            'test_methods': test_count,
            'live_pets': self.env['pawcare.pet'].sudo().search_count([('active', '=', True)]),
            'live_parents': self.env['res.partner'].sudo().search_count([('is_pet_parent', '=', True)]),
            'live_kennels': self.env['pawcare.kennel'].sudo().search_count([('active', '=', True)]),
        }

    @api.model
    def get_documentation_data(self):
        self._check_access()
        is_mgr = self._is_manager()
        manifests = self._safe_scan_manifests()
        stats = self._count_live_stats(manifests)
        installed_set = stats.pop('installed_names')
        for m in manifests:
            m['installed'] = m['technical_name'] in installed_set

        folder_tree = self._build_folder_tree(ADDONS_ROOT)
        routes = self._parse_routes()
        db_models = self._introspect_db_models()

        modules_doc = [
            {'num': 1, 'name': 'Dashboard', 'pages': 1, 'addon': 'pawcare_dashboard', 'status': 'Implemented', 'desc': 'Central clinic overview with live KPIs, revenue trends, today’s appointments, kennel overview, alerts, and quick actions.', 'features': ['Live role-scoped KPIs', 'Revenue curve & service split', 'Global search across pets/parents/appointments', 'Operational alerts & quick actions'], 'connected': ['Pet Profiles', 'Appointments', 'Boarding', 'Billing', 'Pharmacy'], 'models': ['pawcare.dashboard.service']},
            {'num': 2, 'name': 'Pet Parents Management', 'pages': 3, 'addon': 'pawcare_core', 'status': 'Implemented', 'desc': 'Searchable customer directory, validated Add/Edit form, and 360° parent profile linked to pets, visits, and invoices.', 'features': ['Search/sort/paginate Pet Parents', 'Duplicate email/phone check', 'Emergency contact & notes', 'Safe archive/restore'], 'connected': ['Pet Profiles', 'CRM', 'Appointments', 'Billing'], 'models': ['res.partner', 'pawcare.parents.service']},
            {'num': 3, 'name': 'Pet Profiles', 'pages': 3, 'addon': 'pawcare_core', 'status': 'Implemented', 'desc': 'Complete pet registry with species/breed filters, auto-calculated age, microchip uniqueness, health alerts, and PDF health card.', 'features': ['Species/breed/age/health filters', 'Duplicate microchip guard', 'Allergies & vaccination dates', 'Digital Pet Health Card PDF'], 'connected': ['Pet Parents', 'Veterinary', 'Vaccination', 'Grooming', 'Boarding'], 'models': ['pawcare.pet', 'pawcare.pets.service']},
            {'num': 4, 'name': 'CRM & Enquiries', 'pages': 2, 'addon': 'pawcare_core', 'status': 'Implemented', 'desc': '6-stage interactive enquiry pipeline synced with native Odoo CRM leads and idempotent conversion into Pet Parents.', 'features': ['Kanban (New -> Converted/Lost)', 'Follow-up scheduling', 'Lost reason validation', 'Idempotent parent conversion'], 'connected': ['Pet Parents', 'Appointments', 'Packages'], 'models': ['pawcare.enquiry', 'crm.lead', 'pawcare.crm.service']},
            {'num': 5, 'name': 'Appointment Management', 'pages': 3, 'addon': 'pawcare_appointment', 'status': 'Implemented', 'desc': 'Day/Week/Month calendar, list view, and booking form with real-time conflict prevention across vets, rooms, and leaves.', 'features': ['Day/Week/Month calendar', 'Resource & shift conflict locks', 'calendar.event sync', '1-day reminder cron'], 'connected': ['Pet Profiles', 'Veterinary', 'Grooming', 'Customer Portal'], 'models': ['pawcare.appointment', 'pawcare.room', 'pawcare.appointments.service']},
            {'num': 6, 'name': 'Veterinary & Consultation', 'pages': 3, 'addon': 'pawcare_medical', 'status': 'Implemented', 'desc': 'Live consultation queue, clinical exam workspace with vitals validation, finalized record locking, and prescriptions PDF.', 'features': ['Live waiting queue & tokens', 'Vitals, observations & diagnoses', 'Locked finalized consultations', 'Prescription dispensing lock'], 'connected': ['Appointments', 'Pharmacy', 'Billing', 'Customer Portal'], 'models': ['pawcare.consultation', 'pawcare.prescription', 'pawcare.vet.service']},
            {'num': 7, 'name': 'Vaccination Management', 'pages': 2, 'addon': 'pawcare_vaccination', 'status': 'Implemented', 'desc': 'Protocol-driven vaccination schedules and immutable administration records tied to real medicine batch expiry checks.', 'features': ['Upcoming/Due/Overdue tracker', 'Lot & expiry blocking', 'Vet-only administration guard', 'Vaccination Certificate PDF'], 'connected': ['Pet Profiles', 'Pharmacy', 'Customer Portal'], 'models': ['pawcare.vaccine.schedule', 'pawcare.vaccination', 'pawcare.vaccination.service']},
            {'num': 8, 'name': 'Grooming Management', 'pages': 2, 'addon': 'pawcare_grooming', 'status': 'Implemented', 'desc': 'Grooming bookings, bay conflict checks, senior groomer rule for anxious pets, 4-step checklists, and before/after photos.', 'features': ['Schedule & list views', 'Senior groomer enforcement', '4-step checklist & photos', 'Idempotent invoicing'], 'connected': ['Pet Profiles', 'Appointments', 'Billing'], 'models': ['pawcare.grooming', 'pawcare.grooming.service', 'pawcare.grooming.service.api']},
            {'num': 9, 'name': 'Boarding & Kennel Management', 'pages': 3, 'addon': 'pawcare_boarding', 'status': 'Implemented', 'desc': 'Live 12-kennel board (8 Dog + 4 Cat), bookings, species compatibility checks, 50% advance policy, and daily caretaker logs.', 'features': ['Dog/Cat kennel visual board', 'Maintenance & overlap blocking', 'Daily feeding/med checklists', 'Health logs & stay photos'], 'connected': ['Pet Profiles', 'Billing', 'Customer Portal'], 'models': ['pawcare.kennel', 'pawcare.boarding.booking', 'pawcare.boarding.task', 'pawcare.boarding.service.api']},
            {'num': 10, 'name': 'Pharmacy & Inventory', 'pages': 3, 'addon': 'pawcare_pharmacy', 'status': 'Implemented', 'desc': 'Native Odoo Inventory/Purchase integration for medicines, vaccines, and retail stock with FEFO lot sorting and expiry blocking.', 'features': ['Low-stock & expiry dashboard', 'Unique SKU & Rx flags', 'Expired-lot sale blocking', 'Purchase Order & receipt workflow'], 'connected': ['Veterinary', 'Vaccination', 'Memberships', 'Billing'], 'models': ['product.template', 'stock.lot', 'purchase.order', 'pawcare.pharmacy.service.api']},
            {'num': 11, 'name': 'Packages & Memberships', 'pages': 2, 'addon': 'pawcare_membership', 'status': 'Implemented', 'desc': 'Wellness packages (Puppy Starter Pack ₹4,500; Annual Wellness ₹8,000/yr), credit redemption ledger, and 10% pharmacy discount.', 'features': ['Package catalog & snapshots', 'Pause/resume/cancel/renew', 'Credit limit & duplicate guard', 'Renewal reminder cron'], 'connected': ['Pet Parents', 'Pharmacy', 'Billing', 'Customer Portal'], 'models': ['pawcare.service.package', 'pawcare.membership', 'pawcare.membership.redemption']},
            {'num': 12, 'name': 'Billing & Payments', 'pages': 2, 'addon': 'pawcare_core', 'status': 'Implemented', 'desc': 'GST-compliant invoicing on native Odoo account.move and account.payment with partial payments, credit notes, and duplicate guards.', 'features': ['Revenue & overdue KPIs', 'Cash/UPI/Card/Bank payments', 'Unique TX ref enforcement', 'Non-destructive credit notes'], 'connected': ['Veterinary', 'Grooming', 'Boarding', 'Pharmacy', 'Memberships'], 'models': ['account.move', 'account.payment', 'pawcare.billing.service.api']},
            {'num': 13, 'name': 'Customer Portal', 'pages': 4, 'addon': 'pawcare_portal', 'status': 'Implemented', 'desc': 'Responsive Pet Parent self-service portal (/my/pawcare/*) with strict commercial_partner_id isolation and clinic-approval requests.', 'features': ['Portal Dashboard & reminders', 'My Pets & approval requests', 'Slot-checked appointment booking', 'Invoices, memberships & Rx view'], 'connected': ['Pet Profiles', 'Appointments', 'Billing', 'Auth'], 'models': ['pawcare.pet.request', 'portal.py']},
            {'num': 14, 'name': 'Reports & Analytics', 'pages': 2, 'addon': 'pawcare_reports', 'status': 'Implemented', 'desc': 'Date-range analytics dashboard and 35-report Export Center with RBAC filtering, formula-safe CSV/XLSX export, and audit logging.', 'features': ['6 report categories (35 reports)', 'Period-over-period deltas', 'Formula-safe CSV & XLSX export', 'Sensitive export audit logging'], 'connected': ['All Clinic Modules', 'Accounting', 'Inventory'], 'models': ['pawcare.reports.service.api']},
        ]

        tech_stack = [
            {'category': 'ERP Framework', 'name': 'Odoo', 'version': '19.0', 'icon': 'fa-cubes', 'purpose': 'Core modular ERP runtime, security, crons, HTTP routing, and ORM.'},
            {'category': 'Backend', 'name': 'Python', 'version': '3.x (3.14 static check)', 'icon': 'fa-code', 'purpose': 'Models, constraints, AbstractModel RPC services, HTTP controllers, and tests.'},
            {'category': 'Database', 'name': 'PostgreSQL', 'version': '16', 'icon': 'fa-database', 'purpose': 'ACID relational storage, advisory locking, and company/portal record isolation.'},
            {'category': 'Frontend (Internal)', 'name': 'Odoo OWL + SCSS', 'version': 'Odoo 19 native', 'icon': 'fa-desktop', 'purpose': '14 interactive client-action dashboards inside the warm peach/orange backend shell.'},
            {'category': 'Frontend (Portal/Auth)', 'name': 'QWeb + Bootstrap + Font Awesome', 'version': 'Odoo 19 native', 'icon': 'fa-globe', 'purpose': 'Responsive split-screen Login/Sign Up and 4-page Customer Portal.'},
            {'category': 'Authentication', 'name': 'Odoo Session + SHA-256 Tokens', 'version': 'Native + hashlib/secrets', 'icon': 'fa-lock', 'purpose': 'Encrypted sessions, Pet Parent signup, rate limiting, hashed reset/verify tokens.'},
            {'category': 'Authorization', 'name': 'RBAC (res.groups.privilege)', 'version': f"{stats['acl_rules']} ACLs · {stats['record_rules']} Rules", 'icon': 'fa-shield', 'purpose': 'Least-privilege access enforcement across 7 roles and portal ownership rules.'},
            {'category': 'API / RPC', 'name': 'Odoo HTTP / JSONRPC + ORM RPC', 'version': f'{len(routes)} Routes · 14 Services', 'icon': 'fa-exchange', 'purpose': 'Controller endpoints for Auth/Portal plus orm.call() RPC services for OWL.'},
            {'category': 'Reporting', 'name': 'QWeb PDF + CSV / XLSX', 'version': '3 PDFs · 35 Catalog Reports', 'icon': 'fa-file-pdf-o', 'purpose': 'Health cards, certificates, formula-safe CSV/XLSX exports, browser print.'},
            {'category': 'Testing', 'name': 'Odoo TransactionCase + Static Check', 'version': f"{stats['test_methods']} Test Methods", 'icon': 'fa-check-square-o', 'purpose': 'Automated unit/RBAC/rule suites plus scripts/validate_addons.py.'},
            {'category': 'DevOps / Containers', 'name': 'Docker Compose + Git/GitHub', 'version': 'postgres:16 + odoo:19.0', 'icon': 'fa-git', 'purpose': 'Reproducible local runtime, version control, and addon upgrade workflow.'},
        ]

        roles_info = [
            {'key': 'admin', 'name': 'Admin / Clinic Manager', 'group': 'group_pawcare_admin / manager', 'landing': 'Main ERP Dashboard', 'desc': 'Full clinic oversight, financial billing/refunds, override approvals, all reports, and admin-only staff provisioning.'},
            {'key': 'front_desk', 'name': 'Front Desk', 'group': 'group_pawcare_front_desk', 'landing': 'Appointments UI', 'desc': 'CRM enquiries, Pet Parent & Pet registration, booking management, vaccination scheduling, and pet request approvals.'},
            {'key': 'vet', 'name': 'Veterinarian', 'group': 'group_pawcare_vet', 'landing': 'Consultation Queue UI', 'desc': 'Clinical examinations, vitals, diagnoses, prescriptions, vaccine administration, and boarding health observations.'},
            {'key': 'groomer', 'name': 'Groomer', 'group': 'group_pawcare_groomer', 'landing': 'Grooming Schedule UI', 'desc': 'Assigned grooming appointments, pet care alerts, 4-step checklists, and before/after photo documentation.'},
            {'key': 'caretaker', 'name': 'Boarding Caretaker', 'group': 'group_pawcare_caretaker', 'landing': 'Kennel Board UI', 'desc': 'Kennel status updates, daily feeding/medication checklists, stay health logs, and care photos.'},
            {'key': 'pharmacy', 'name': 'Pharmacist', 'group': 'group_pawcare_pharmacy', 'landing': 'Pharmacy Hub UI', 'desc': 'Products, lots/FEFO/expiry tracking, purchase orders, membership discounts, and Rx dispensing lines.'},
            {'key': 'pet_parent', 'name': 'Pet Parent', 'group': 'base.group_portal + group_pawcare_pet_parent', 'landing': '/my/pawcare', 'desc': 'Public self-registerable portal role with strict access only to own pets, appointments, invoices, and memberships.'},
        ]

        permission_matrix = [
            {'module': 'Dashboard', 'perms': ['Full Access', 'Restricted', 'Restricted', 'Restricted', 'Restricted', 'Restricted', 'Not Allowed']},
            {'module': 'Pet Parents', 'perms': ['Full Access', 'Create / Edit', 'View Only', 'Restricted', 'Restricted', 'Restricted', 'Restricted']},
            {'module': 'Pet Profiles', 'perms': ['Full Access', 'Create / Edit', 'Create / Edit', 'View Only', 'View Only', 'View Only', 'View Only']},
            {'module': 'CRM & Enquiries', 'perms': ['Full Access', 'Create / Edit', 'Not Allowed', 'Not Allowed', 'Not Allowed', 'Not Allowed', 'Not Allowed']},
            {'module': 'Appointments', 'perms': ['Full Access', 'Create / Edit', 'Create / Edit', 'Restricted', 'Not Allowed', 'Not Allowed', 'Restricted']},
            {'module': 'Consultations', 'perms': ['Full Access', 'View Only', 'Create / Edit', 'Not Allowed', 'Not Allowed', 'Not Allowed', 'View Only']},
            {'module': 'Prescriptions', 'perms': ['Full Access', 'Not Allowed', 'Create / Edit', 'Not Allowed', 'Not Allowed', 'Restricted', 'View Only']},
            {'module': 'Vaccinations', 'perms': ['Full Access', 'Create / Edit', 'Create / Edit', 'Not Allowed', 'Not Allowed', 'Not Allowed', 'View Only']},
            {'module': 'Grooming', 'perms': ['Full Access', 'Create / Edit', 'View Only', 'Create / Edit', 'Not Allowed', 'Not Allowed', 'Not Allowed']},
            {'module': 'Boarding & Kennels', 'perms': ['Full Access', 'Create / Edit', 'View Only', 'Not Allowed', 'Create / Edit', 'Not Allowed', 'View Only']},
            {'module': 'Pharmacy & Stock', 'perms': ['Full Access', 'Not Allowed', 'Not Allowed', 'Not Allowed', 'Not Allowed', 'Create / Edit', 'Not Allowed']},
            {'module': 'Memberships', 'perms': ['Full Access', 'Create / Edit', 'Not Allowed', 'Not Allowed', 'Not Allowed', 'View Only', 'Restricted']},
            {'module': 'Billing & Payments', 'perms': ['Full Access', 'Restricted', 'Not Allowed', 'Not Allowed', 'Not Allowed', 'Not Allowed', 'View Only']},
            {'module': 'Customer Portal', 'perms': ['Restricted', 'Restricted', 'Restricted', 'Restricted', 'Restricted', 'Restricted', 'Restricted']},
            {'module': 'Reports & Analytics', 'perms': ['Full Access', 'Restricted', 'Restricted', 'Restricted', 'Restricted', 'Restricted', 'Not Allowed']},
            {'module': 'Project Documentation', 'perms': ['Full Access', 'View Only', 'View Only', 'View Only', 'View Only', 'View Only', 'Not Allowed']},
            {'module': 'User Management & Settings', 'perms': ['Full Access', 'Not Allowed', 'Not Allowed', 'Not Allowed', 'Not Allowed', 'Not Allowed', 'Not Allowed']},
        ]

        workflows = [
            {'id': 'wf1', 'title': '1. Customer Registration', 'modules': ['Auth', 'Pet Parents', 'Customer Portal'], 'steps': ['Visit /pawcare/signup', 'Honeypot & input validation', 'Duplicate user/partner check', 'Create portal-only Pet Parent', 'Issue hashed 24h verify token', 'Redirect to /pawcare/login', 'Sign in -> /my/pawcare']},
            {'id': 'wf2', 'title': '2. CRM to Appointment', 'modules': ['CRM', 'Pet Parents', 'Pet Profiles', 'Appointments'], 'steps': ['Log enquiry (WhatsApp/Phone/Web)', 'Assign staff & follow-up', 'Advance stage pipeline', 'Idempotent convert to Pet Parent', 'Register/link pet', 'Check vet/room availability', 'Confirm & sync calendar.event']},
            {'id': 'wf3', 'title': '3. Veterinary Consultation', 'modules': ['Appointments', 'Veterinary', 'Pharmacy', 'Billing'], 'steps': ['Pet checked in to queue', 'Open Consultation Workspace', 'Record vitals & observations', 'Add diagnoses & Rx lines', 'Finalize & lock record', 'Generate PDF summary', 'Create draft invoice']},
            {'id': 'wf4', 'title': '4. Vaccination', 'modules': ['Vaccination', 'Pharmacy', 'Customer Portal'], 'steps': ['Choose vaccine protocol', 'Schedule dose', 'Automated due/overdue cron', 'Select valid non-expired stock.lot', 'Vet administers vaccine', 'Lock record & next due date', 'Issue Certificate PDF']},
            {'id': 'wf5', 'title': '5. Grooming', 'modules': ['Grooming', 'Appointments', 'Billing'], 'steps': ['Select grooming service', 'Verify bay & senior groomer rule', 'Review allergy/behavior alerts', 'Execute 4-step checklist', 'Upload before/after photos', 'Complete session', 'Idempotent invoice creation']},
            {'id': 'wf6', 'title': '6. Boarding & Kennels', 'modules': ['Boarding', 'Billing', 'Customer Portal'], 'steps': ['Pick typed kennel (8 Dog / 4 Cat)', 'Check species & date overlap', 'Apply 50% advance policy', 'Check-in & generate daily tasks', 'Log feeding, meds & photos', 'Check-out -> Cleaning status', 'Final invoice & settlement']},
            {'id': 'wf7', 'title': '7. Pharmacy & Inventory', 'modules': ['Pharmacy', 'Veterinary', 'Memberships'], 'steps': ['Create storable product & SKU', 'Purchase Order & goods receipt', 'Assign lot/batch & expiry', 'FEFO batch selection', 'Block expired/mismatched lots', 'Apply membership discount', 'Low-stock & 30-day expiry crons']},
            {'id': 'wf8', 'title': '8. Billing & Payments', 'modules': ['Billing', 'All Services', 'Customer Portal'], 'steps': ['Service completed', 'Create invoice (dup-ref guard)', 'Calculate discounts & GST', 'Post account.move', 'Record Cash/UPI/Card/Bank payment', 'Reconcile partial/full balance', 'Credit note reversal if needed']},
            {'id': 'wf9', 'title': '9. Customer Portal', 'modules': ['Customer Portal', 'Auth', 'Billing'], 'steps': ['Pet Parent logs in -> /my/pawcare', 'View own pets & reminders', 'Request pet add/edit (approval)', 'Check slots & book appointment', 'Request cancel / reschedule', 'View invoices & memberships', 'Sign out cleanly']},
            {'id': 'wf10', 'title': '10. Reports & Analytics', 'modules': ['Reports', 'Accounting', 'All Modules'], 'steps': ['Select date range preset/custom', 'Calculate role-scoped KPIs', 'Compare previous period delta', 'Pick from 35-report catalog', 'Preview paginated table', 'Export formula-safe CSV/XLSX', 'Audit log sensitive exports']},
        ]

        business_rules = [
            {'id': 'BR-01', 'rule': 'Appointment Conflict Prevention', 'module': 'Appointments', 'desc': 'Prevents overlapping bookings for the same veterinarian, room, or leave window unless manager override is audited.', 'status': 'Active'},
            {'id': 'BR-02', 'rule': 'Unique Kennel Code & Typing', 'module': 'Boarding', 'desc': 'SQL UNIQUE(code) on pawcare.kennel; enforces Dog/Cat species compatibility and blocks maintenance/cleaning kennels.', 'status': 'Active'},
            {'id': 'BR-03', 'rule': 'Boarding Advance Payment Policy', 'module': 'Boarding', 'desc': 'Configurable percentage via pawcare.boarding_advance_pct (default 50%) tracked prior to check-in.', 'status': 'Configurable'},
            {'id': 'BR-04', 'rule': 'Senior Groomer Enforcement', 'module': 'Grooming', 'desc': 'Anxious or reactive pets require assignment to a senior groomer (is_senior=True) plus bay availability check.', 'status': 'Active'},
            {'id': 'BR-05', 'rule': 'Duplicate Microchip Guard', 'module': 'Pet Profiles', 'desc': 'Prevents registering duplicate microchip numbers across active pet profiles.', 'status': 'Active'},
            {'id': 'BR-06', 'rule': 'Vaccine Lot & Expiry Safety', 'module': 'Vaccination', 'desc': 'Blocks mismatched, empty, or expired stock.lot batches; only Vet/Manager can administer; records lock post-administration.', 'status': 'Active'},
            {'id': 'BR-07', 'rule': 'Medicine Expiry & FEFO Sorting', 'module': 'Pharmacy', 'desc': 'Blocks expired lot sales (even when no lot is picked if all batches expired) and orders valid batches FEFO.', 'status': 'Active'},
            {'id': 'BR-08', 'rule': 'Membership Terms Snapshot', 'module': 'Memberships', 'desc': 'Prevents duplicate active memberships per parent/pet/package; snapshots pricing/credits so future package edits never mutate history.', 'status': 'Active'},
            {'id': 'BR-09', 'rule': 'Invoice & Payment Consistency', 'module': 'Billing', 'desc': 'Blocks duplicate source invoices, pet/parent mismatches, duplicate TX references, and duplicate credit notes.', 'status': 'Active'},
            {'id': 'BR-10', 'rule': 'Customer Data Isolation', 'module': 'Customer Portal', 'desc': 'commercial_partner_id checks + 10 ir.rule record rules prevent Pet Parents from viewing or editing other customers’ records.', 'status': 'Active'},
            {'id': 'BR-11', 'rule': 'Pet Parent-Only Public Signup', 'module': 'Authentication', 'desc': 'Ignores client-supplied roles, blocks unlinked res.partner hijacking, and redirects uninvited /web/signup.', 'status': 'Active'},
            {'id': 'BR-12', 'rule': 'Export Formula-Injection Guard', 'module': 'Reports', 'desc': 'Escapes leading =, +, -, @, tab, CR in CSV/XLSX exports and logs sensitive export access to ir.logging.', 'status': 'Active'},
        ]

        testing_rows = [
            {'module': 'Role-Based Auth (6 tests + E2E)', 'ui': 'Passed', 'backend': 'Passed', 'security': 'Passed', 'integration': 'Passed', 'status': 'Passed'},
            {'module': 'Static Addon Validation (12 addons)', 'ui': 'Passed', 'backend': 'Passed', 'security': 'Passed', 'integration': 'Passed', 'status': 'Passed'},
            {'module': 'Dashboard (4 tests)', 'ui': 'Blocked', 'backend': 'Failed', 'security': 'Blocked', 'integration': 'Blocked', 'status': 'In Progress'},
            {'module': 'Pet Parents & Pet Profiles (7 tests)', 'ui': 'Blocked', 'backend': 'Failed', 'security': 'Blocked', 'integration': 'Blocked', 'status': 'In Progress'},
            {'module': 'CRM & Enquiries (3 tests)', 'ui': 'Blocked', 'backend': 'Failed', 'security': 'Blocked', 'integration': 'Blocked', 'status': 'In Progress'},
            {'module': 'Appointments & Grooming (6 tests)', 'ui': 'Blocked', 'backend': 'Failed', 'security': 'Blocked', 'integration': 'Blocked', 'status': 'In Progress'},
            {'module': 'Veterinary & Vaccination (10 tests)', 'ui': 'Blocked', 'backend': 'Failed', 'security': 'Blocked', 'integration': 'Blocked', 'status': 'In Progress'},
            {'module': 'Boarding & Kennels (3 tests)', 'ui': 'Blocked', 'backend': 'Failed', 'security': 'Blocked', 'integration': 'Blocked', 'status': 'In Progress'},
            {'module': 'Pharmacy & Memberships (16 tests)', 'ui': 'Blocked', 'backend': 'Failed', 'security': 'Blocked', 'integration': 'Blocked', 'status': 'In Progress'},
            {'module': 'Billing & Payments (7 tests)', 'ui': 'Blocked', 'backend': 'Failed', 'security': 'Blocked', 'integration': 'Blocked', 'status': 'In Progress'},
            {'module': 'Customer Portal (7 tests + HTTP 200)', 'ui': 'Passed', 'backend': 'Failed', 'security': 'Blocked', 'integration': 'Passed', 'status': 'In Progress'},
            {'module': 'Reports & Analytics (4 tests)', 'ui': 'Blocked', 'backend': 'Failed', 'security': 'Blocked', 'integration': 'Blocked', 'status': 'In Progress'},
        ]

        return {
            'last_updated': fields.Datetime.to_string(fields.Datetime.now()),
            'is_manager': is_mgr,
            'doc_status': 'Live Synced with Odoo 19 & Repository',
            'stats': stats,
            'project': {
                'name': 'PawCare',
                'title': 'Pet Care & Veterinary Clinic Management ERP',
                'tagline': 'Complete Pet Care. One Smart Platform.',
                'clinic': 'PashuMitra Pet Care — Ahmedabad, Gujarat, India',
                'odoo_version': 'Odoo 19.0',
                'currency': 'INR (₹) / Asia/Kolkata',
                'description': 'PawCare unifies front desk reception, CRM enquiries, appointment scheduling, veterinary consultations, vaccinations, grooming, kennel boarding, pharmacy inventory, wellness packages, GST billing, customer self-service portal, analytics, and role-based authentication on a single Odoo 19.0 platform.',
                'problem': 'Traditional clinics juggle paper registers, double-booked schedules, untracked vaccine expiries, disconnected billing, and zero self-service visibility for pet parents.',
                'solution': 'One modular Odoo 19 ERP backed by PostgreSQL 16 reusing native Contacts, CRM, Calendar, Inventory, Purchase, Sales, Accounting, and Portal engines with strict server-side RBAC.',
                'objectives': [
                    'Eliminate duplicate records and scheduling conflicts across clinic staff & rooms.',
                    'Protect patient safety via lot/expiry validation, senior-groomer rules, and species-typed kennels.',
                    'Automate GST invoicing, partial payment reconciliation, and renewal/vaccine reminders.',
                    'Deliver isolated, mobile-friendly self-service to Pet Parents via /my/pawcare.',
                ],
                'target_users': ['Clinic Admins & Managers', 'Front Desk Receptionists', 'Veterinarians', 'Groomers', 'Boarding Caretakers', 'Pharmacists', 'Pet Parents'],
            },
            'kpis': [
                {'label': 'Total Modules', 'value': '14', 'sub': '+ Role-Based Auth', 'icon': 'fa-th-large'},
                {'label': 'Application Pages', 'value': '35', 'sub': '+ 2 Auth Pages', 'icon': 'fa-file-text-o'},
                {'label': 'User Roles', 'value': '7', 'sub': 'Server-side RBAC', 'icon': 'fa-users'},
                {'label': 'Doc Sections', 'value': '17', 'sub': 'Interactive Hub', 'icon': 'fa-book'},
                {'label': 'Tech Stack', 'value': str(len(tech_stack)), 'sub': f"{stats['addons_installed']}/{stats['addons_total']} Addons Live", 'icon': 'fa-cubes'},
                {'label': 'Project Version', 'value': 'Odoo 19.0', 'sub': f"{stats['test_methods']} Test Methods", 'icon': 'fa-tag'},
            ],
            'manifests': manifests,
            'tech_stack': tech_stack,
            'folders': folder_tree,
            'modules': modules_doc,
            'roles': roles_info,
            'permission_matrix': permission_matrix,
            'workflows': workflows,
            'db_models': db_models,
            'routes': routes,
            'security_checklist': [
                {'item': 'Public signup locked to Pet Parent portal groups only', 'status': 'Verified'},
                {'item': 'Unlinked res.partner hijacking blocked on signup', 'status': 'Verified'},
                {'item': 'SHA-256 hashed single-use reset (30m) & verify (24h) tokens', 'status': 'Verified'},
                {'item': 'Open redirect, CRLF & portal->/odoo redirect guards', 'status': 'Verified'},
                {'item': 'Rate limiting on Login, Forgot, Reset, Resend & Signup', 'status': 'Verified'},
                {'item': 'CSRF tokens & HTML-escaped outgoing auth emails', 'status': 'Verified'},
                {'item': '101 ACL rules + 10 row-level ir.rule portal/company isolations', 'status': 'Verified'},
                {'item': 'No secrets/passwords/env values exposed in docs service', 'status': 'Verified'},
                {'item': 'HTTPS reverse proxy, Secure cookies & production SMTP', 'status': 'Pending Prod'},
            ],
            'business_rules': business_rules,
            'palette': [
                {'name': 'Main Background', 'hex': '#FFF0DF', 'usage': 'Global page canvas'},
                {'name': 'Sidebar Surface', 'hex': '#FFE7D0', 'usage': 'Left navigation panel'},
                {'name': 'Primary Orange', 'hex': '#FF861B', 'usage': 'Primary buttons & active states'},
                {'name': 'Deep Orange', 'hex': '#E96A12', 'usage': 'Hover emphasis & links'},
                {'name': 'Soft Orange', 'hex': '#FFE0BF', 'usage': 'Badges & highlight pills'},
                {'name': 'Card Surface', 'hex': '#FFFFFF', 'usage': 'Cards, tables & modals'},
                {'name': 'Main Text', 'hex': '#24212B', 'usage': 'Headings & body copy'},
                {'name': 'Secondary Text', 'hex': '#77716B', 'usage': 'Subtitles & metadata'},
                {'name': 'Warm Border', 'hex': '#F5DCC5', 'usage': 'Card outlines & dividers'},
            ],
            'install_steps': [
                {'title': '1. Clone Repository', 'cmd': 'git clone https://github.com/priyabratasahoo780/ODDOxJG.git && cd ODDOxJG'},
                {'title': '2. Start PostgreSQL 16 & Odoo 19.0', 'cmd': 'docker compose up -d'},
                {'title': '3. Install All 12 Custom Addons', 'cmd': 'docker compose exec odoo odoo -c /etc/odoo/odoo.conf -d pawcare -i pawcare_core,pawcare_appointment,pawcare_medical,pawcare_vaccination,pawcare_grooming,pawcare_boarding,pawcare_pharmacy,pawcare_membership,pawcare_portal,pawcare_dashboard,pawcare_reports,pawcare_auth --stop-after-init'},
                {'title': '4. Restart Server', 'cmd': 'docker compose restart odoo'},
                {'title': '5. Run Static Validator', 'cmd': 'python scripts/validate_addons.py'},
                {'title': '6. Run Automated Odoo Tests', 'cmd': 'docker compose exec odoo odoo -c /etc/odoo/odoo.conf -d pawcare --test-tags /pawcare_auth,/pawcare_core,/pawcare_dashboard,/pawcare_membership,/pawcare_pharmacy,/pawcare_portal,/pawcare_reports --stop-after-init'},
            ],
            'testing_rows': testing_rows,
            'deployment': {
                'implemented': [
                    'Docker Compose stack (postgres:16 + odoo:19.0)',
                    'Persistent named volumes (pawcare-db-data, pawcare-web-data)',
                    'Read-only config & addon mounts',
                    'Static convention validator (scripts/validate_addons.py)',
                ],
                'recommended': [
                    'Replace default dev passwords & disable list_db in production',
                    'Terminate TLS/HTTPS via Nginx or Caddy with proxy_mode = True',
                    'Configure production SMTP server & enable require_email_verification',
                    'Schedule automated pg_dump + filestore backups with restore drills',
                    'Install xlsxwriter in production image for native .xlsx exports',
                    'Centralized logging, uptime monitoring & CI test gating',
                ],
            },
            'roadmap': [
                {'phase': 'Completed', 'items': ['12 Odoo 19.0 custom addons & 14 UI workspaces', 'Split-screen Login & Pet Parent Sign Up with Ghibli art & peach background', 'Site-wide Cormorant Garamond + Plus Jakarta Sans typography', 'Comprehensive README.md & Project Documentation Dashboard']},
                {'phase': 'In Progress', 'items': ['Resolving remaining live Odoo 19 TransactionCase test failures (fresh CoA/journal + test field names + ACL polish)', 'End-to-end browser QA across all 7 roles']},
                {'phase': 'Planned', 'items': ['Online payment gateway (Razorpay/Stripe) in Customer Portal', 'WhatsApp & SMS notification gateway', 'Dedicated mobile companion app', 'GitHub Actions CI & advanced forecasting analytics']},
            ],
            'architecture_layers': [
                {'id': 'users', 'name': 'Users & Browsers', 'desc': 'Clinic staff (Admin, Front Desk, Vet, Groomer, Caretaker, Pharmacist) and Pet Parents accessing via desktop, tablet, or mobile browsers.'},
                {'id': 'auth', 'name': 'Authentication (pawcare_auth)', 'desc': 'Split-screen /pawcare/login & /pawcare/signup, rate limiting, honeypot, SHA-256 single-use reset/verify tokens, and /web/login + /web/signup overrides.'},
                {'id': 'rbac', 'name': 'Role-Based Authorization', 'desc': f"Odoo 19 res.groups.privilege hierarchy, {stats['acl_rules']} ACL rules, {stats['record_rules']} ir.rule record rules, and Python service guards."},
                {'id': 'ui', 'name': 'Frontend (OWL & QWeb)', 'desc': '14 interactive OWL client actions inside the Odoo backend plus 4 responsive QWeb Customer Portal pages using Cormorant Garamond + Plus Jakarta Sans.'},
                {'id': 'logic', 'name': 'Controllers & RPC Services', 'desc': f'{len(routes)} HTTP/JSONRPC routes and 14 AbstractModel RPC services enforcing validations, conflicts, lot expiry checks, and timezone safety.'},
                {'id': 'orm', 'name': 'Odoo 19 ORM & Native Engines', 'desc': 'Transactions, advisory locks, constraints, and native Contacts, CRM, Calendar, Inventory, Purchase, Sales, Accounting & Mail.'},
                {'id': 'db', 'name': 'PostgreSQL 16 Database', 'desc': f"Persistent relational storage hosting {stats['live_pets']} active pets, {stats['live_parents']} pet parents, {stats['live_kennels']} kennels, and full audit history."},
            ],
        }
