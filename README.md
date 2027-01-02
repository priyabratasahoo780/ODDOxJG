<p align="center">
  <img src="docs/assets/pawcare_healthy_pets.png" alt="PawCare — Healthy Pets... Happy Hearts..." width="420" />
</p>

# PawCare — Pet Care & Veterinary Clinic Management ERP

> **Complete Pet Care. One Smart Platform.**

Built for **PashuMitra Pet Care** (Ahmedabad, Gujarat, India) on **Odoo 19.0**, **PostgreSQL 16**, **OWL**, and **QWeb**.

![Odoo 19.0](https://img.shields.io/badge/Odoo-19.0-FF861B?style=flat-square)
![PostgreSQL 16](https://img.shields.io/badge/PostgreSQL-16-E96A12?style=flat-square)
![Addons](https://img.shields.io/badge/Custom%20Addons-12-FF861B?style=flat-square)
![Tests](https://img.shields.io/badge/Automated%20Tests-73%20Methods-FFE0BF?style=flat-square&labelColor=24212B)
![Manifest License](https://img.shields.io/badge/Addon%20Manifest%20License-LGPL--3-E96A12?style=flat-square)

---

## Table of Contents

1. [Project Overview](#1-project-overview)
2. [Project Objectives and Problem Statement](#2-project-objectives-and-problem-statement)
3. [Complete Technology Stack](#3-complete-technology-stack)
4. [Complete Project Folder Structure](#4-complete-project-folder-structure)
5. [System Architecture and System Design](#5-system-architecture-and-system-design)
6. [Complete Module-Wise Documentation (14 Modules + Authentication)](#6-complete-module-wise-documentation)
7. [Role-Wise Responsibilities and Permissions](#7-role-wise-responsibilities-and-permissions)
8. [Complete Business Workflows](#8-complete-business-workflows)
9. [Database Design and ER Diagram](#9-database-design-and-er-diagram)
10. [API, ORM Services and Routes Documentation](#10-api-orm-services-and-routes-documentation)
11. [Authentication and Security Design](#11-authentication-and-security-design)
12. [Business Rules and Validations](#12-business-rules-and-validations)
13. [User Interface and Design System](#13-user-interface-and-design-system)
14. [Installation and Setup Guide](#14-installation-and-setup-guide)
15. [Configuration Guide](#15-configuration-guide)
16. [Testing and Quality Assurance](#16-testing-and-quality-assurance)
17. [Deployment and Production Readiness](#17-deployment-and-production-readiness)
18. [Future Enhancements and Roadmap](#18-future-enhancements-and-roadmap)
19. [Project Visual Assets and Demo Data](#19-project-visual-assets-and-demo-data)
20. [Contribution Guidelines](#20-contribution-guidelines)
21. [License and Acknowledgements](#21-license-and-acknowledgements)

---

## 1. Project Overview

**PawCare** is a modular, role-based **Pet Care & Veterinary Clinic Management ERP** built directly on top of **Odoo 19.0**. It unifies every daily operation of a modern multi-service veterinary clinic — front desk reception, CRM lead conversion, intelligent appointment booking, veterinary consultations and prescriptions, vaccination batch tracking, grooming operations, kennel boarding, pharmacy inventory, wellness packages/memberships, GST-ready billing, a self-service Pet Parent Customer Portal, analytics/reporting, and split-screen role-based authentication.

| Attribute | Details |
| --- | --- |
| **Project Name** | PawCare |
| **Full Title** | PawCare – Pet Care & Veterinary Clinic Management ERP |
| **Tagline** | Complete Pet Care. One Smart Platform. |
| **Reference Clinic** | PashuMitra Pet Care, Ahmedabad, Gujarat, India |
| **Default Currency / Locale** | INR (`₹`) / `Asia/Kolkata` |
| **ERP Platform** | Odoo `19.0` (`19.0.1.0.0` across all 12 custom addons) |
| **Architecture** | 12 modular Odoo addons (`pawcare_addons/`), 13 OWL client-action UIs, 2 QWeb auth pages, 4 Customer Portal pages, 3 QWeb PDF reports |
| **Target Users** | Clinic Admin / Manager, Front Desk, Veterinarians, Groomers, Boarding Caretakers, Pharmacists, Pet Parents |
| **Scope** | 14 ERP & Portal modules (35 views/pages) + Role-Based Login & Register (2 main pages) |
| **Repository** | `https://github.com/priyabratasahoo780/ODDOxJG.git` |

### Real-World Use Case
A multi-disciplinary clinic handles walk-in emergencies, scheduled vet consults, recurring vaccinations tied to real medicine batches, grooming sessions requiring senior staff for anxious pets, overnight dog/cat boarding across separate kennel types, retail/Rx pharmacy stock with expiry risk, annual wellness plans, and GST invoicing — all while giving pet parents secure, isolated access to only their own pets' records. PawCare consolidates these workflows onto Odoo's native ORM, Contacts, CRM, Calendar, Inventory, Purchase, Sales, and Accounting engines instead of building disconnected sidecar databases.

---

## 2. Project Objectives and Problem Statement

Traditional veterinary and pet-care clinics often rely on spreadsheets, paper registers, disconnected billing software, and ad-hoc chat messages. PawCare replaces those silos with one auditable platform:

| Existing Problem | PawCare Solution | Expected Benefit |
| --- | --- | --- |
| Manual customer & pet registers | Centralized `res.partner` (Pet Parents) & `pawcare.pet` records with microchip uniqueness checks | Single source of truth for contact, allergy, and species data |
| Appointment double-booking across vets/rooms | Real-time overlap checks (`staff_id`, `room_id`, shift hours, leaves) + `calendar.event` sync + PostgreSQL advisory locks | Fewer scheduling clashes and clearer clinic capacity |
| Unstructured paper consultation notes | Structured `pawcare.consultation`, observations, diagnosis lines, `pawcare.prescription`, vitals validation & locked finalized records | Auditable medical history and safer prescribing |
| Missed or unsafe vaccination doses | `pawcare.vaccine.schedule` + `pawcare.vaccination` tied to `stock.lot` expiry/quantity checks + reminder cron | Improved preventive-care follow-through and expired-batch prevention |
| Groomer mismatch & incomplete prep | `pawcare.grooming` enforcing senior groomers for anxious pets, bay conflict checks, 4-step checklists & photo validation | Safer handling and consistent service quality |
| Boarding capacity & species mix-ups | 12 typed kennels (8 Dog, 4 Cat) with species compatibility checks, overlap prevention, 50% advance policy & daily care logs | Better kennel utilization and transparent stay logs |
| Unmonitored medicine stock & expiry | Native Odoo `stock`/`product_expiry`/`purchase` integration with FEFO sorting, expired-lot sale blocking & alert crons | Lower stock-out and expired-dispensing risk |
| Fragmented invoicing & payment tracking | Native `account.move` / `account.payment` with GST, duplicate-ref guards, partial payments, credit notes & reconciliation | Cleaner receivables and accounting audit trail |
| Disconnected customer enquiries | `pawcare.enquiry` 6-stage Kanban synced with `crm.lead` and idempotent Pet Parent conversion | Structured lead follow-up without duplicate contacts |
| No self-service for pet parents | Isolated `/my/pawcare/*` Customer Portal with approval-gated profile edits and booking requests | Reduced reception load with preserved data ownership |
| Lack of role-aware reporting | `pawcare.reports.service.api` (35 catalog reports) + CSV/XLSX exports + role-filtered KPIs | Faster operational visibility without exposing sensitive data |
| Weak staff/customer access separation | Odoo 19 `res.groups.privilege` RBAC, 101 ACL rules, 10 record rules & split-screen `pawcare_auth` | Least-privilege access and protection against escalation |

---

## 3. Complete Technology Stack

Only technologies actually present and verified in this repository are listed below:

| Layer | Technology | Purpose |
| --- | --- | --- |
| **ERP Framework** | Odoo `19.0` (`odoo:19.0` Docker image) | Core application runtime, HTTP routing, modules, security, crons |
| **Backend Language** | Python 3 (Odoo 19 runtime; static validation verified with Python 3.14 locally) | Models, business rules, OWL RPC services, HTTP controllers, tests |
| **Database** | PostgreSQL `16` (`postgres:16` Docker image) | Persistent relational storage and advisory locks |
| **ORM** | Odoo 19 ORM (`models.Model`, `models.AbstractModel`, `models.TransientModel`, `models.Constraint`, `_read_group`) | Schema mapping, record rules, transactions, queries |
| **Internal Frontend** | Odoo 19 OWL components (`.js` + `.xml` templates) + SCSS | 13 responsive client-action dashboards inside Odoo backend |
| **Portal / Auth Frontend** | Odoo QWeb templates + Bootstrap grid classes + Font Awesome (`fa-*`) + SCSS | Split-screen Login/Register (`pawcare_auth`) and Customer Portal (`pawcare_portal`) |
| **Native Odoo Addons Used** | `base`, `web`, `mail`, `contacts`, `crm`, `calendar`, `account`, `sale_management`, `sale_stock`, `product`, `stock`, `product_expiry`, `purchase`, `portal`, `auth_signup` | Reused accounting, inventory, CRM, portal, mail, and auth engines |
| **Authentication** | Odoo 19 `request.session.authenticate`, `auth_signup` override, SHA-256 hashed single-use tokens (`hashlib`, `secrets`) | Session login, Pet Parent signup, reset & email verification |
| **Authorization** | Odoo 19 `res.groups.privilege`, `res.groups`, 101 `ir.model.access.csv` rules, 10 `ir.rule` record rules, server-side Python guards | Role-based access and portal record isolation |
| **API / Communication** | Odoo HTTP/JSON controllers (`@http.route`, 23 routes) & OWL `orm.call()` RPC against 13 `AbstractModel` services | Frontend-to-backend communication |
| **Reporting & Export** | QWeb PDF reports (`ir.actions.report`, 3 PDFs), Python `csv` module, optional `xlsxwriter` (fallback to CSV), browser `window.print()` | Printable health cards, certificates, analytics exports |
| **Testing Tools** | Odoo `TransactionCase` (73 test methods), `scripts/validate_addons.py` | Automated unit/RBAC/rule tests & Odoo 19 static validation |
| **Containerization** | Docker Compose (`docker-compose.yml`) | Local PostgreSQL 16 + Odoo 19.0 orchestration |
| **Version Control** | Git & GitHub (`priyabratasahoo780/ODDOxJG`) | Source control and release history |

> **Note:** There is no external React/Next.js frontend, Redis cache, Celery worker, Node.js build pipeline, Chart.js bundle, `requirements.txt`, or `Dockerfile` in this repository. Dashboard/report visuals are rendered directly via OWL templates and SCSS inside Odoo 19.

---

## 4. Complete Project Folder Structure

Actual repository layout (excluding `.git/` and `__pycache__/`):

```text
ODDOxJG/
├── .gitignore
├── README.md
├── docker-compose.yml
├── config/
│   └── odoo.conf
├── scripts/
│   └── validate_addons.py
└── pawcare_addons/
    ├── pawcare_core/
    │   ├── __init__.py
    │   ├── __manifest__.py
    │   ├── data/
    │   │   ├── pawcare_core_data.xml
    │   │   └── pawcare_sequence.xml
    │   ├── demo/
    │   │   └── pawcare_core_demo.xml
    │   ├── models/
    │   │   ├── __init__.py
    │   │   ├── account_move.py
    │   │   ├── crm_lead.py
    │   │   ├── pawcare_enquiry.py
    │   │   ├── pawcare_pet.py
    │   │   ├── pawcare_room.py
    │   │   ├── pawcare_staff.py
    │   │   ├── res_config_settings.py
    │   │   └── res_partner.py
    │   ├── security/
    │   │   ├── ir.model.access.csv
    │   │   ├── pawcare_record_rules.xml
    │   │   └── pawcare_security.xml
    │   ├── static/src/scss/
    │   │   └── pawcare_theme.scss
    │   ├── tests/
    │   │   ├── __init__.py
    │   │   └── test_billing_rules.py
    │   └── views/
    │       ├── account_move_views.xml
    │       ├── crm_lead_views.xml
    │       ├── pawcare_enquiry_views.xml
    │       ├── pawcare_menus.xml
    │       ├── pawcare_pet_views.xml
    │       ├── pawcare_room_views.xml
    │       ├── pawcare_staff_views.xml
    │       ├── res_config_settings_views.xml
    │       └── res_partner_views.xml
    ├── pawcare_appointment/
    │   ├── __init__.py, __manifest__.py
    │   ├── data/pawcare_appointment_data.xml
    │   ├── demo/pawcare_appointment_demo.xml
    │   ├── models/ (pawcare_appointment.py, pawcare_pet.py)
    │   ├── security/ (ir.model.access.csv, pawcare_appointment_rules.xml)
    │   └── views/pawcare_appointment_views.xml
    ├── pawcare_medical/
    │   ├── __init__.py, __manifest__.py
    │   ├── data/pawcare_medical_data.xml
    │   ├── demo/pawcare_medical_demo.xml
    │   ├── models/ (pawcare_consultation.py, pawcare_pet.py, pawcare_prescription.py)
    │   ├── report/consultation_report.xml
    │   ├── security/ (ir.model.access.csv, pawcare_medical_rules.xml)
    │   └── views/pawcare_medical_views.xml
    ├── pawcare_vaccination/
    │   ├── __init__.py, __manifest__.py
    │   ├── data/pawcare_vaccination_data.xml
    │   ├── demo/pawcare_vaccination_demo.xml
    │   ├── models/ (pawcare_pet.py, pawcare_vaccination.py)
    │   ├── report/vaccination_certificate_report.xml
    │   ├── security/ (ir.model.access.csv, pawcare_vaccination_rules.xml)
    │   └── views/pawcare_vaccination_views.xml
    ├── pawcare_grooming/
    │   ├── __init__.py, __manifest__.py
    │   ├── data/pawcare_grooming_data.xml
    │   ├── demo/pawcare_grooming_demo.xml
    │   ├── models/ (pawcare_grooming.py, pawcare_pet.py)
    │   ├── security/ir.model.access.csv
    │   └── views/pawcare_grooming_views.xml
    ├── pawcare_boarding/
    │   ├── __init__.py, __manifest__.py
    │   ├── data/pawcare_boarding_data.xml
    │   ├── demo/pawcare_boarding_demo.xml
    │   ├── models/ (pawcare_boarding_booking.py, pawcare_kennel.py, pawcare_pet.py)
    │   ├── security/ (ir.model.access.csv, pawcare_boarding_rules.xml)
    │   └── views/pawcare_boarding_views.xml
    ├── pawcare_pharmacy/
    │   ├── __init__.py, __manifest__.py
    │   ├── data/pawcare_pharmacy_data.xml
    │   ├── demo/pawcare_pharmacy_demo.xml
    │   ├── models/ (product_template.py, sale_order.py, stock_lot.py)
    │   ├── security/ir.model.access.csv
    │   ├── tests/ (test_pharmacy_rules.py)
    │   └── views/pawcare_pharmacy_views.xml
    ├── pawcare_membership/
    │   ├── __init__.py, __manifest__.py
    │   ├── data/pawcare_membership_data.xml
    │   ├── demo/pawcare_membership_demo.xml
    │   ├── models/ (pawcare_membership.py, sale_order.py)
    │   ├── security/ir.model.access.csv
    │   ├── tests/ (test_membership_rules.py)
    │   └── views/pawcare_membership_views.xml
    ├── pawcare_dashboard/
    │   ├── __init__.py, __manifest__.py
    │   ├── models/ (13 *_service.py AbstractModel RPC backends)
    │   ├── static/src/
    │   │   ├── components/ (13 OWL .js + .xml pairs = 26 files)
    │   │   ├── img/ (8 .jpg visual assets)
    │   │   └── scss/ (13 module .scss stylesheets)
    │   ├── tests/ (9 service test files)
    │   └── views/pawcare_dashboard_views.xml
    ├── pawcare_reports/
    │   ├── __init__.py, __manifest__.py
    │   ├── report/pet_health_card_report.xml
    │   ├── tests/test_reports_logic.py
    │   └── views/pawcare_reports_views.xml
    ├── pawcare_portal/
    │   ├── __init__.py, __manifest__.py
    │   ├── controllers/portal.py
    │   ├── models/ (pawcare_appointment_portal.py, pawcare_pet_request.py)
    │   ├── security/ (ir.model.access.csv, pawcare_portal_rules.xml)
    │   ├── static/src/scss/pawcare_portal.scss
    │   ├── tests/test_portal_access.py
    │   └── views/ (pawcare_pet_request_views.xml, portal_templates.xml)
    └── pawcare_auth/
        ├── __init__.py, __manifest__.py
        ├── controllers/auth.py
        ├── models/ (pawcare_auth_log.py, res_users.py)
        ├── security/ir.model.access.csv
        ├── static/src/scss/pawcare_auth.scss
        ├── tests/test_auth_security.py
        └── views/auth_templates.xml
```

### Addon Dependency & Manifest Summary

| Addon | Version | App Flag | Depends On | Primary Role |
| --- | --- | :---: | --- | --- |
| `pawcare_core` | `19.0.1.0.0` | `True` | `base`, `web`, `mail`, `contacts`, `crm`, `account`, `sale_management`, `product`, `stock` | Foundation: RBAC groups, pets, parents, staff, rooms, enquiries, billing extensions, theme, settings |
| `pawcare_appointment` | `19.0.1.0.0` | `False` | `pawcare_core`, `calendar` | Scheduling engine, conflict locks, calendar sync, reminder cron |
| `pawcare_medical` | `19.0.1.0.0` | `False` | `pawcare_core`, `pawcare_appointment` | Consultations, observations, diagnoses, prescriptions, Consultation PDF |
| `pawcare_vaccination` | `19.0.1.0.0` | `False` | `pawcare_core`, `stock`, `product_expiry` | Vaccine schedules, lot/expiry safety, reminder cron, Certificate PDF |
| `pawcare_grooming` | `19.0.1.0.0` | `False` | `pawcare_core`, `pawcare_appointment` | Grooming services, senior-groomer rules, checklists, billing |
| `pawcare_boarding` | `19.0.1.0.0` | `False` | `pawcare_core` | 12 kennels (8 Dog / 4 Cat), bookings, daily care/health/photo logs |
| `pawcare_pharmacy` | `19.0.1.0.0` | `False` | `pawcare_core`, `stock`, `product_expiry`, `purchase`, `sale_stock` | Storable medicines, FEFO/expiry sale blocking, low-stock & expiry crons |
| `pawcare_membership` | `19.0.1.0.0` | `False` | `pawcare_core`, `pawcare_pharmacy` | Service packages, active memberships, credit redemptions, pharmacy discounts |
| `pawcare_reports` | `19.0.1.0.0` | `False` | All 8 domain addons above | Digital Pet Health Card PDF & reporting views/tests |
| `pawcare_dashboard` | `19.0.1.0.0` | `False` | All 8 domain addons above | 13 OWL client-action UIs + 13 `AbstractModel` RPC service layers |
| `pawcare_portal` | `19.0.1.0.0` | `False` | `portal`, `pawcare_core`, `pawcare_appointment`, `pawcare_medical`, `pawcare_vaccination`, `pawcare_grooming`, `pawcare_boarding`, `pawcare_membership` | Self-service Customer Portal (`/my/pawcare/*`) & approval requests |
| `pawcare_auth` | `19.0.1.0.0` | `False` | `base`, `web`, `mail`, `auth_signup`, `portal`, `pawcare_core`, `pawcare_dashboard`, `pawcare_portal` | Split-screen Login/Sign Up, role redirects, hashed reset/verify tokens |

### Standard Odoo Folder Purposes (as used in PawCare)
- `__manifest__.py` — Declares addon metadata, Odoo `19.0.*` version, `depends`, XML/CSV `data`, `demo`, and asset bundles (`web.assets_backend` / `web.assets_frontend`).
- `models/` — Python ORM models, inheritance extensions (`_inherit`), constraints, business methods, and `AbstractModel` RPC APIs (in `pawcare_dashboard/models/`).
- `controllers/` — HTTP/JSON controllers (`pawcare_auth/controllers/auth.py`, `pawcare_portal/controllers/portal.py`).
- `views/` — Backend `<list>`/`<form>`/`<search>` views, menus, settings, QWeb templates for auth & portal, and `ir.actions.client` records.
- `security/` — `pawcare_security.xml` (Odoo 19 `res.groups.privilege` + groups), `ir.model.access.csv` (101 ACLs), and `*_rules.xml` (10 `ir.rule` record rules).
- `data/` & `demo/` — Sequences, seed master data (rooms, kennels, grooming services, vaccine schedules, packages), 6 `ir.cron` jobs, and demo clinic records.
- `report/` — 3 QWeb PDF report definitions (`consultation_report.xml`, `vaccination_certificate_report.xml`, `pet_health_card_report.xml`).
- `static/` — OWL components, SCSS design tokens/styles, and 8 image assets.
- `tests/` — 15 Odoo `TransactionCase` test modules (73 test methods).
- `scripts/validate_addons.py` — Standalone static checker for Odoo 19 conventions.

---

## 5. System Architecture and System Design

PawCare follows Odoo 19's layered architecture: both internal staff (OWL backend client actions via RPC) and external Pet Parents (QWeb Customer Portal via HTTP/JSON routes) hit the **exact same** server-side RBAC rules, ORM models, business constraints, and PostgreSQL 16 database.

```mermaid
flowchart TD
    B_STAFF["Staff Browser (Internal Users)"]
    B_PARENT["Customer Browser (Pet Parents)"]

    AUTH["pawcare_auth\n(/pawcare/login, /pawcare/signup,\n/web/login & /web/signup overrides)"]
    RBAC["Server-Side RBAC\nOdoo 19 res.groups.privilege\n101 ACLs + 10 ir.rule Record Rules"]

    OWL["pawcare_dashboard OWL UI\n13 Client Actions (.js/.xml/.scss)"]
    PORTAL["pawcare_portal QWeb UI\n/my/pawcare/* (16 HTTP/JSON Routes)"]

    SVC["13 AbstractModel RPC Services\n(orm.call with role guards & validation)"]
    DOMAIN["Domain Addons\ncore, appointment, medical, vaccination,\ngrooming, boarding, pharmacy, membership, reports"]

    NATIVE["Native Odoo 19 Modules\ncontacts, crm, calendar, stock,\nproduct_expiry, purchase, sale, account, mail"]
    ORM["Odoo 19 ORM & Transaction Engine"]
    DB[("PostgreSQL 16\n(Advisory Locks + Relational Data)")]

    B_STAFF --> AUTH
    B_PARENT --> AUTH
    AUTH --> RBAC
    RBAC -->|Internal Roles| OWL
    RBAC -->|Portal Role Only| PORTAL
    OWL --> SVC
    SVC --> DOMAIN
    PORTAL --> DOMAIN
    DOMAIN --> NATIVE
    DOMAIN --> ORM
    NATIVE --> ORM
    ORM --> DB
```

### Request Flow
1. **Authentication:** Requests enter via `/pawcare/login`, `/web/login`, or session cookies validated by Odoo 19. Unauthenticated users hitting protected routes are redirected to login.
2. **Role Resolution:** `res.users.pawcare_get_primary_role()` resolves a single deterministic role from trusted server-side Odoo groups (`admin` → `manager` → `front_desk` → `vet` → `groomer` → `caretaker` → `pharmacy` → `pet_parent`), ignoring any client-supplied role parameters.
3. **UI Dispatch:** Staff land on their assigned OWL client action inside `/odoo/action-pawcare_dashboard.*`; Pet Parents land on `/my/pawcare`.
4. **Authorization & Business Logic:**
   - Every OWL action calls its dedicated `AbstractModel` service (`pawcare.*.service` / `*.service.api`), which performs explicit role checks, input validation, timezone normalization (`Asia/Kolkata`), and formula-safe exports before touching models.
   - Every Portal route checks `partner_id` ownership against `commercial_partner_id` in Python AND via PostgreSQL `ir.rule` record rules.
5. **Persistence & Native Integration:** Changes commit atomically via the Odoo ORM into PostgreSQL 16, triggering native Odoo modules (`calendar.event`, `crm.lead`, `stock.lot`, `purchase.order`, `account.move`, `account.payment`, `mail.mail`).

---

## 6. Complete Module-Wise Documentation

All 14 ERP/Portal modules plus the Role-Based Authentication module are implemented in code inside `pawcare_addons/`. Runtime/browser verification requires a running Docker/Odoo 19 instance (see [Section 16](#16-testing-and-quality-assurance)).

| No. | Module | Planned Pages | Primary Addon(s) | OWL / QWeb Implementation | Main Purpose |
| ---: | --- | ---: | --- | --- | --- |
| 1 | Dashboard | 1 | `pawcare_dashboard` | `pawcare_dashboard.js/.xml` | Clinic overview, KPIs, alerts, quick actions |
| 2 | Pet Parents Management | 3 | `pawcare_core`, `pawcare_dashboard` | `pawcare_parents.js/.xml` | Customer list, add/edit, 360° details |
| 3 | Pet Profiles | 3 | `pawcare_core`, `pawcare_dashboard` | `pawcare_pets.js/.xml` | Pet list, add/edit, complete health profile |
| 4 | CRM & Enquiries | 2 | `pawcare_core`, `pawcare_dashboard` | `pawcare_crm.js/.xml` | 6-stage Kanban pipeline & enquiry details |
| 5 | Appointment Management | 3 | `pawcare_appointment`, `pawcare_dashboard` | `pawcare_appointments.js/.xml` | Calendar, list, booking details & conflicts |
| 6 | Veterinary & Consultation | 3 | `pawcare_medical`, `pawcare_dashboard` | `pawcare_vet.js/.xml` | Live queue, exam workspace, Rx & history |
| 7 | Vaccination Management | 2 | `pawcare_vaccination`, `pawcare_dashboard` | `pawcare_vaccinations.js/.xml` | Schedule & records with lot/expiry safety |
| 8 | Grooming Management | 2 | `pawcare_grooming`, `pawcare_dashboard` | `pawcare_grooming.js/.xml` | Grooming schedule & checklist/details |
| 9 | Boarding & Kennel Management | 3 | `pawcare_boarding`, `pawcare_dashboard` | `pawcare_boarding.js/.xml` | Kennel board, bookings, care & health logs |
| 10 | Pharmacy & Inventory | 3 | `pawcare_pharmacy`, `pawcare_dashboard` | `pawcare_pharmacy.js/.xml` | Dashboard, products, stock/lots/POs |
| 11 | Packages & Memberships | 2 | `pawcare_membership`, `pawcare_dashboard` | `pawcare_memberships.js/.xml` | Packages overview & membership management |
| 12 | Billing & Payments | 2 | `pawcare_core`, `pawcare_dashboard` | `pawcare_billing.js/.xml` | Billing dashboard & invoice/payment workspace |
| 13 | Customer Portal | 4 | `pawcare_portal` | `portal_templates.xml` (`/my/pawcare/*`) | Self-service dashboard, pets, booking, billing |
| 14 | Reports & Analytics | 2 | `pawcare_reports`, `pawcare_dashboard` | `pawcare_reports.js/.xml` | Analytics dashboard & 35-report export center |
| + | Role-Based Login & Register | 2 | `pawcare_auth` | `auth_templates.xml` (`/pawcare/login`, `/pawcare/signup`) | Split-screen auth, inline reset & verification |

*(14 ERP/Portal modules = **35 views/pages** + Authentication = **2 main pages**.)*

### 6.1 Dashboard (1 Page)
- **Models / Service:** `pawcare.dashboard.service` aggregating live records across pets, appointments, boarding, enquiries, invoices, vaccinations, and pharmacy.
- **Features:** Greeting banner, date-range selector, KPI cards (financial KPIs masked for non-manager roles), revenue trend, today's appointments, kennel overview (excludes `maintenance`/`cleaning` from usable denominator), service performance, recent activities, operational alerts, quick actions, and global search.
- **Permissions:** Internal clinic roles only; portal users blocked. Financial figures restricted to Manager/Admin/Accountant.

### 6.2 Pet Parents Management (3 Pages)
- **Models / Service:** `res.partner` (`is_pet_parent=True`), `pawcare.parents.service`.
- **Pages:** (1) Searchable/sortable/paginated Pet Parents List with KPIs; (2) Add/Edit Pet Parent with duplicate email/phone validation & photo check; (3) Pet Parent Details showing linked pets, appointments, invoices, medical summary, and communication history.
- **Validations:** Required fields, format/duplicate checks, safe archive/restore when linked pets exist (no destructive deletion of history).

### 6.3 Pet Profiles (3 Pages)
- **Models / Service:** `pawcare.pet` (+ `One2many` extensions from appointment, medical, vaccination, grooming, boarding), `pawcare.pets.service`.
- **Pages:** (1) Pet List with species/breed/gender/age/health filters; (2) Reusable Add/Edit Pet form (auto-calculated age, microchip, parent link, allergies, vaccination dates, image validation); (3) Pet Profile Details with medical history, vaccinations, appointments, grooming, boarding tabs & printable Digital Pet Health Card PDF.
- **Validations:** Positive weight, DOB/vaccination date logic, duplicate microchip check, medical fields masked for unauthorized roles (e.g., Groomer).

### 6.4 CRM & Enquiries (2 Pages)
- **Models / Service:** `pawcare.enquiry` synced with `crm.lead` (`pawcare_enquiry_id`, `pawcare_pet_id`), `pawcare.crm.service`.
- **Pages:** (1) Enquiry Pipeline Kanban (New, Contacted, Interested, Follow-up, Converted, Lost) with KPIs, filters & CSV export; (2) Enquiry Details with follow-ups, staff assignment, lost-reason validation, and idempotent conversion into `res.partner` (Pet Parent).
- **Permissions:** Front Desk, Manager, Admin (blocked for Portal/Groomer).

### 6.5 Appointment Management (3 Pages)
- **Models / Service:** `pawcare.appointment` synced with `calendar.event`, `pawcare.appointments.service`.
- **Pages:** (1) Day/Week/Month Appointment Calendar; (2) Searchable/sortable Appointment List; (3) Booking Details / Form with slot availability lookup and emergency walk-in markers.
- **Validations:** Positive duration, vet/room/groomer/bay overlap checks, shift hours & staff leave checks, audited manager-only override, cancel releases slot, 1-day reminder cron.

### 6.6 Veterinary & Consultation (3 Pages)
- **Models / Service:** `pawcare.consultation`, `pawcare.medical.observation`, `pawcare.diagnosis.line`, `pawcare.prescription`, `pawcare.prescription.line`, `pawcare.vet.service`.
- **Pages:** (1) Live Consultation Queue (Waiting, Checked In, In Consultation, Completed, Emergency); (2) Consultation Workspace (vitals bounds, chief complaint, observations, diagnoses, attachments, Rx lines); (3) Prescription & Medical History + Consultation Summary QWeb PDF.
- **Validations:** Finalized consultations locked from tampering; dispensed prescriptions locked; Pharmacists see Rx dispensing lines without full consultation diagnoses.

### 6.7 Vaccination Management (2 Pages)
- **Models / Service:** `pawcare.vaccine.schedule`, `pawcare.vaccination`, `stock.lot`, `pawcare.vaccination.service`.
- **Pages:** (1) Vaccination Schedule (Upcoming, Due Today, Overdue, Completed, Cancelled); (2) Vaccination Records + printable Vaccination Certificate QWeb PDF.
- **Validations:** Lot-to-product match, expired/empty lot blocking, Front Desk can schedule but only Vet/Manager can administer, administered records immutable, automated due/overdue reminder cron with duplicate-reminder prevention.

### 6.8 Grooming Management (2 Pages)
- **Models / Service:** `pawcare.grooming`, `pawcare.grooming.service`, `pawcare.grooming.service.line`, `pawcare.grooming.checklist.line`, `pawcare.grooming.service.api`.
- **Pages:** (1) Grooming Schedule (Day/Week/Month + list); (2) Grooming Details (checklist, before/after photos, special-care alerts, invoicing).
- **Validations:** Senior groomer (`is_senior=True`) enforced for anxious/reactive pets, bay/groomer overlap prevention, maintenance bay block, photo MIME/size validation, idempotent invoice creation.

### 6.9 Boarding & Kennel Management (3 Pages)
- **Models / Service:** `pawcare.kennel` (12 configured: 8 Dog, 4 Cat; `UNIQUE(code)`), `pawcare.boarding.booking`, `pawcare.boarding.task`, `pawcare.boarding.health.log`, `pawcare.boarding.photo`, `pawcare.boarding.service.api`.
- **Pages:** (1) Live Kennel Board grouped by Dog/Cat Kennels; (2) Boarding Bookings list; (3) Boarding Details & Care (feeding, walks, medication locks, health logs, photos, check-in/out, billing).
- **Validations:** Dog/cat species compatibility, maintenance/cleaning block, date overlap prevention, nightly rate & 50% advance policy (configurable via `pawcare.boarding_advance_pct`), daily reminder cron.

### 6.10 Pharmacy & Inventory (3 Pages)
- **Models / Service:** Extended `product.template` (`is_pharmacy_product`, `low_stock_threshold`), `stock.lot`, `sale.order` / `sale.order.line` (`pawcare_lot_id`), `purchase.order`, `pawcare.pharmacy.service.api`.
- **Pages:** (1) Pharmacy & Inventory Dashboard (real-time KPIs, alerts, movements); (2) Medicine & Products Management (CRUD, SKU uniqueness, prescription flag, reorder levels); (3) Stock Details & Purchase Management (lots/batches, adjustments, transfers, PO workflow).
- **Validations:** Expired lot sales blocked, mismatched lot/product blocked, all-expired-batch sale blocked even without explicit lot, FEFO sorting excluding expired lots, non-negative prices/thresholds, low-stock & expiry alert crons.

### 6.11 Packages & Memberships (2 Pages)
- **Models / Service:** `pawcare.service.package` (seeds: Puppy Starter Pack ₹4,500; Annual Wellness ₹8,000/yr), `pawcare.membership`, `pawcare.membership.redemption`, `sale.order` discount hook, `pawcare.membership.service.api`.
- **Pages:** (1) Packages & Memberships Dashboard; (2) Package Details & Membership Management (enroll, pause/resume, cancel, renew, redeem credits).
- **Validations:** No duplicate active memberships for same parent/pet/package, pet-parent ownership match, historical terms snapshot preserved when package price/limits change, redemption credit limit & duplicate-ref checks, duplicate-proof 10% pharmacy discount, renewal cron.

### 6.12 Billing & Payments (2 Pages)
- **Models / Service:** Native `account.move` (`pawcare_pet_id`, `pawcare_service_type`, `pawcare_source_ref`) & `account.payment` (`pawcare_method_label`, `pawcare_tx_ref`, `pawcare_received_by_id`), `pawcare.billing.service.api`.
- **Pages:** (1) Billing & Payments Dashboard (revenue, collected, pending, overdue, partial, refunds); (2) Invoice Details & Payment Management (GST, discounts, line items, partial/multi-payments, credit notes, reconciliation).
- **Validations:** Duplicate source invoice blocked, pet/parent mismatch blocked, duplicate payment transaction ref blocked, duplicate credit note blocked, credit-note reversal preserves original invoice.

### 6.13 Customer Portal (4 Pages)
- **Models / Controller:** `pawcare_portal/controllers/portal.py`, `pawcare.pet.request`, `pawcare.appointment` portal extensions, `portal_templates.xml`.
- **Pages:** (1) Customer Portal Dashboard (`/my/pawcare`); (2) My Pets & Pet Details (`/my/pawcare/pets`, `/my/pawcare/pets/<id>`, approval-gated new/update requests); (3) My Appointments & Booking (`/my/pawcare/appointments`, slot JSON API, cancel/reschedule requests); (4) My Billing, Payments & Memberships (`/my/pawcare/billing`, renewal/purchase requests), plus dedicated sub-views for vaccinations (`/my/pawcare/vaccinations`), prescriptions (`/my/pawcare/prescriptions`), and boarding (`/my/pawcare/boarding`).
- **Validations:** Strict `commercial_partner_id` ownership checks on every route, `ir.rule` isolation, portal users cannot self-approve requests or modify verified pet records directly.

### 6.14 Reports & Analytics (2 Pages)
- **Models / Service:** `pawcare.reports.service.api` (35-report catalog across 6 categories: Financial, Clinical, Customers & Pets, Grooming & Boarding, Pharmacy & Inventory, Memberships), `pawcare_reports/report/pet_health_card_report.xml`.
- **Pages:** (1) Reports & Analytics Dashboard (date presets + custom range, period-over-period deltas, role-filtered KPIs/charts/alerts); (2) Detailed Reports & Export Center (search, pagination, CSV/XLSX formula-safe export, browser print).
- **Security:** `consultation_summary` restricted to Vet/Manager/Admin; financial reports restricted to Manager/Admin/Account Manager; pharmacy reports restricted to Pharmacy/Vet/Manager/Admin; sensitive exports logged to `ir.logging`.

### + Role-Based Login & Register (2 Main Pages)
- **Module:** `pawcare_auth` (`controllers/auth.py`, `models/res_users.py`, `models/pawcare_auth_log.py`, `views/auth_templates.xml`).
- **Pages:** (1) Split-screen Login (`/pawcare/login`) with inline Forgot Password, Reset Password & Resend Verification panels; (2) Split-screen Pet Parent Sign Up (`/pawcare/signup`). See [Section 11](#11-authentication-and-security-design).

---

## 7. Role-Wise Responsibilities and Permissions

Derived directly from `pawcare_core/security/pawcare_security.xml`, 101 `ir.model.access.csv` rules, 10 `ir.rule` record rules, and server-side service/controller guards.

Legend: **Full Access** (CRUD) | **Create / Edit** (RWC, no unlink) | **View Only** (R) | **Restricted** (scoped/own records or masked fields) | **Not Allowed**

| Module / Activity | Admin / Manager | Front Desk | Veterinarian | Groomer | Boarding Caretaker | Pharmacist | Pet Parent |
| --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| Dashboard | Full Access | Restricted | Restricted | Restricted | Restricted | Restricted | Not Allowed |
| Pet Parents (`res.partner`) | Full Access | Create / Edit | View Only | Restricted | Restricted | Restricted | Restricted (Own) |
| Pet Profiles (`pawcare.pet`) | Full Access | Create / Edit | Create / Edit | View Only | View Only | View Only | View Only (Own) |
| CRM & Enquiries (`pawcare.enquiry`) | Full Access | Create / Edit | Not Allowed | Not Allowed | Not Allowed | Not Allowed | Not Allowed |
| Appointments (`pawcare.appointment`) | Full Access | Create / Edit | Create / Edit | Restricted (RW) | Not Allowed | Not Allowed | Restricted (Own) |
| Consultations (`pawcare.consultation`) | Full Access | View Only | Create / Edit | Not Allowed | Not Allowed | Not Allowed | View Only (Own) |
| Diagnoses (`pawcare.diagnosis.line`) | Full Access | View Only | Full Access | Not Allowed | Not Allowed | Not Allowed | Not Allowed |
| Prescriptions (`pawcare.prescription`) | Full Access | Not Allowed | Create / Edit | Not Allowed | Not Allowed | Restricted (Rx lines) | View Only (Own) |
| Vaccinations (`pawcare.vaccination`) | Full Access | Create / Edit (Schedule only) | Create / Edit (Administer) | Not Allowed | Not Allowed | Not Allowed | View Only (Own) |
| Grooming (`pawcare.grooming`) | Full Access | Create / Edit | View Only | Create / Edit | Not Allowed | Not Allowed | Not Allowed |
| Boarding & Kennels | Full Access | Create / Edit (Reserve) | View Only (Health Log RWC) | Not Allowed | Create / Edit (Care/Logs) | Not Allowed | View Only (Own) |
| Pharmacy / Stock / Purchase | Full Access | Not Allowed | Not Allowed | Not Allowed | Not Allowed | Create / Edit | Not Allowed |
| Packages & Memberships | Full Access | Create / Edit | Not Allowed | Not Allowed | Not Allowed | View Only | Restricted (Own) |
| Billing & Payments (`account.move`) | Full Access | Restricted* | Not Allowed | Not Allowed | Not Allowed | Not Allowed | View Only (Own) |
| Customer Portal (`/my/pawcare/*`) | Restricted | Restricted | Restricted | Restricted | Restricted | Restricted | Restricted (Own) |
| Reports & Analytics | Full Access | Restricted | Restricted | Restricted | Restricted | Restricted | Not Allowed |
| Staff / User Management | Full Access (Admin) | Not Allowed | Not Allowed | Not Allowed | Not Allowed | Not Allowed | Not Allowed |
| System Settings & Auth Tokens | Full Access (Admin) | Not Allowed | Not Allowed | Not Allowed | Not Allowed | Not Allowed | Not Allowed |

*\*`group_pawcare_manager` implies `account.group_account_invoice`; Front Desk and clinical roles do not receive full accounting/refund permissions by default.*

### Role Responsibilities & Landing Dashboards

| Role | Odoo Group XML ID | Landing Route | Main Allowed Operations |
| --- | --- | --- | --- |
| **Admin / Clinic Manager** | `pawcare_core.group_pawcare_admin` / `group_pawcare_manager` | `/odoo/action-pawcare_dashboard.action_pawcare_main_dashboard` | Full clinic oversight, financial billing/refunds, override approvals, all reports, staff provisioning (Admin only) |
| **Front Desk** | `pawcare_core.group_pawcare_front_desk` | `/odoo/action-pawcare_dashboard.action_pawcare_appointments_ui` | Enquiries/CRM conversion, Pet Parent & Pet registration, appointment/grooming/boarding booking, vaccination scheduling, pet-request approvals |
| **Veterinarian** | `pawcare_core.group_pawcare_vet` | `/odoo/action-pawcare_dashboard.action_pawcare_vet_ui` | Consultation queue, exams/vitals/diagnoses, prescriptions, vaccine administration, boarding health logs, medical reports |
| **Groomer** | `pawcare_core.group_pawcare_groomer` | `/odoo/action-pawcare_dashboard.action_pawcare_grooming_ui` | Assigned grooming schedule, checklists, before/after photos, pet care alerts |
| **Boarding Caretaker** | `pawcare_core.group_pawcare_caretaker` | `/odoo/action-pawcare_dashboard.action_pawcare_boarding_ui` | Kennel board updates, daily feeding/medication checklists, health observations, pet stay photos |
| **Pharmacist** | `pawcare_core.group_pawcare_pharmacy` | `/odoo/action-pawcare_dashboard.action_pawcare_pharmacy_ui` | Pharmacy products, stock lots/FEFO/expiry tracking, purchase orders, membership discount lookup, Rx dispensing lines |
| **Pet Parent** | `base.group_portal` + `pawcare_core.group_pawcare_pet_parent` | `/my/pawcare` | Self-register publicly; view own pets/vaccines/Rx/boarding/invoices; submit pet, appointment & renewal requests |

> **Important:** `pawcare_auth` ignores any client-supplied role/group field on public signup and hard-locks public accounts to `base.group_portal` + `group_pawcare_pet_parent`. Staff accounts can only be provisioned by administrators (`base.group_system` / `group_pawcare_admin`).

---

## 8. Complete Business Workflows

### End-to-End Clinic Lifecycle

```mermaid
flowchart LR
    CRM["CRM & Enquiries"] --> PP["Pet Parent & Pet"]
    PP --> APT["Appointment Booking"]
    APT --> VET["Vet Consultation & Rx"]
    APT --> VAC["Vaccination"]
    APT --> GRM["Grooming"]
    PP --> BRD["Boarding & Kennels"]
    VET --> PHR["Pharmacy Dispensing"]
    VAC --> PHR
    PP --> MEM["Packages & Memberships"]
    VET --> BIL["Billing & GST Invoices"]
    VAC --> BIL
    GRM --> BIL
    BRD --> BIL
    PHR --> BIL
    MEM --> BIL
    BIL --> PORT["Customer Portal"]
    BIL --> RPT["Reports & Analytics"]
```

### Workflow 1: Customer Registration (Pet Parent Only)
```mermaid
flowchart TD
    A["Customer Visits /pawcare/signup"] --> B["Submit Form + Honeypot Check"]
    B --> C["Validate Name, Email, 10-15 Digit Phone, Strong PW, Terms"]
    C --> D{"Duplicate User or Existing Partner?"}
    D -->|Yes| E["Reject Safely (Direct to Login / Reception)"]
    D -->|No| F["Create res.partner + res.users (Portal + Pet Parent Only)"]
    F --> G["Issue Hashed 24h Verify Token + Send Email"]
    G --> H["Verify Email (when required) & Login -> /my/pawcare"]
```

### Workflow 2: CRM to Appointment
```mermaid
flowchart TD
    A["New Enquiry (WhatsApp/Phone/Web/Walk-in)"] --> B["Assign Staff & Schedule Follow-up"]
    B --> C["Stage Pipeline: Contacted -> Interested -> Follow-up"]
    C --> D["Idempotent Conversion to Pet Parent (res.partner)"]
    D --> E["Register or Link Pet (pawcare.pet)"]
    E --> F["Book Appointment (Slot / Staff / Room / Leave Check)"]
    F --> G["Confirmed + calendar.event Sync + 1-Day Reminder Cron"]
```

### Workflow 3: Veterinary Consultation
```mermaid
flowchart TD
    A["Appointment Checked In"] --> B["Live Consultation Queue"]
    B --> C["Start Consultation Workspace"]
    C --> D["Record Vitals, Symptoms, Observations & Diagnoses"]
    D --> E["Create Prescription Lines & Follow-up Date"]
    E --> F["Finalize Consultation (Locked Record)"]
    F --> G["Update Pet History + Generate PDF + Draft Invoice"]
```

### Workflow 4: Vaccination
```mermaid
flowchart TD
    A["Select Protocol (pawcare.vaccine.schedule)"] --> B["Schedule Dose (Front Desk / Vet)"]
    B --> C["Reminder Cron (Due Today / Overdue)"]
    C --> D["Select stock.lot (Match Product, Non-Expired, Qty > 0)"]
    D --> E["Administer Vaccine (Vet / Manager Only)"]
    E --> F["Lock Record + Compute Next Due Date + Certificate PDF"]
```

### Workflow 5: Grooming
```mermaid
flowchart TD
    A["Grooming Booking + Service Selection"] --> B["Check Bay Availability & Senior Groomer Rule"]
    B --> C["Verify Allergy / Behavior Alerts"]
    C --> D["Execute 4-Step Grooming Checklist + Before/After Photos"]
    D --> E["Complete Session -> Idempotent Invoice"]
```

### Workflow 6: Boarding & Kennel Operations
```mermaid
flowchart TD
    A["Select Available Kennel (8 Dog / 4 Cat)"] --> B["Check Species Compatibility & Overlap"]
    B --> C["Reserve Stay + 50% Advance Policy Check"]
    C --> D["Check-In -> Auto-Generate Daily Care Tasks"]
    D --> E["Caretaker Logs Feeding, Meds, Health & Photos"]
    E --> F["Check-Out -> Release Kennel to Cleaning -> Final Invoice"]
```

### Workflow 7: Pharmacy & Inventory
```mermaid
flowchart TD
    A["Create Storable Product (is_storable=True, Unique SKU)"] --> B["Create Purchase Order & Receive Stock"]
    B --> C["Assign Lot / Batch & Expiry Date (stock.lot)"]
    C --> D["Rx Check / FEFO Lot Selection"]
    D --> E{"Batch Expired or Qty Insufficient?"}
    E -->|Yes| F["Block Dispensing / Sale"]
    E -->|No| G["Deduct Stock + Apply Membership Discount if Eligible"]
    G --> H["Cron Monitors Low-Stock & 30-Day Expiry Alerts"]
```

### Workflow 8: Billing & Payments
```mermaid
flowchart TD
    A["Completed Service (Vet/Groom/Board/Vac/Pharm/Pkg)"] --> B["Create Invoice (Duplicate Source Ref Guard)"]
    B --> C["Apply Discounts + GST Taxes & Post (account.move)"]
    C --> D["Record Payment (Cash/UPI/Card/Bank + Unique TX Ref)"]
    D --> E["Reconcile Partial or Full Payment"]
    E --> F["Optional Credit Note Reversal (Preserves Original)"]
```

### Workflow 9: Customer Portal
```mermaid
flowchart TD
    A["Pet Parent Logs In -> /my/pawcare"] --> B["View Own Pets, Health Alerts & Reminders"]
    B --> C["Request New Pet / Info Update (Clinic Approval)"]
    B --> D["Request Appointment / Cancel / Reschedule"]
    B --> E["View Invoices, Balances, Vaccinations, Rx & Boarding"]
```

### Workflow 10: Reports & Analytics
```mermaid
flowchart TD
    A["Authorized Staff Opens Reports & Analytics"] --> B["Filter Date Range (Today/Week/Month/Quarter/Year/Custom)"]
    B --> C["Compute Live Role-Scoped KPIs & Period Deltas"]
    C --> D["Select From 35-Report Catalog (RBAC Filtered)"]
    D --> E["Paginated Preview or Formula-Safe CSV / XLSX Export"]
    E --> F["Audit Log Entry (ir.logging) for Sensitive Exports"]
```

---

## 9. Database Design and ER Diagram

All core entities live in PostgreSQL 16 via Odoo 19 ORM models. Technical names below are verified directly from `pawcare_addons/*/models/*.py`.

```mermaid
erDiagram
    RES_USERS ||--o{ PAWCARE_STAFF : "linked_to"
    RES_USERS ||--o{ PAWCARE_AUTH_LOG : "audits"
    RES_USERS ||--o{ PAWCARE_AUTH_TOKEN : "owns_reset_token"
    RES_PARTNER ||--o{ PAWCARE_PET : "owns"
    RES_PARTNER ||--o{ PAWCARE_ENQUIRY : "submits"
    RES_PARTNER ||--o{ PAWCARE_MEMBERSHIP : "holds"
    RES_PARTNER ||--o{ ACCOUNT_MOVE : "billed_to"
    PAWCARE_ENQUIRY }o--o| CRM_LEAD : "syncs"
    PAWCARE_PET ||--o{ PAWCARE_APPOINTMENT : "books"
    PAWCARE_STAFF ||--o{ PAWCARE_APPOINTMENT : "assigned_to"
    PAWCARE_ROOM ||--o{ PAWCARE_APPOINTMENT : "hosts"
    PAWCARE_PET ||--o{ PAWCARE_CONSULTATION : "undergoes"
    PAWCARE_CONSULTATION ||--o{ PAWCARE_PRESCRIPTION : "issues"
    PAWCARE_PRESCRIPTION ||--o{ PAWCARE_PRESCRIPTION_LINE : "contains"
    PAWCARE_PET ||--o{ PAWCARE_VACCINATION : "receives"
    PAWCARE_VACCINE_SCHEDULE ||--o{ PAWCARE_VACCINATION : "defines"
    STOCK_LOT ||--o{ PAWCARE_VACCINATION : "supplies_batch"
    PAWCARE_PET ||--o{ PAWCARE_GROOMING : "receives"
    PAWCARE_GROOMING ||--o{ PAWCARE_GROOMING_CHECKLIST_LINE : "tracks"
    PAWCARE_PET ||--o{ PAWCARE_BOARDING_BOOKING : "stays"
    PAWCARE_KENNEL ||--o{ PAWCARE_BOARDING_BOOKING : "houses"
    PAWCARE_BOARDING_BOOKING ||--o{ PAWCARE_BOARDING_TASK : "schedules"
    PAWCARE_SERVICE_PACKAGE ||--o{ PAWCARE_MEMBERSHIP : "template_for"
    PAWCARE_MEMBERSHIP ||--o{ PAWCARE_MEMBERSHIP_REDEMPTION : "tracks"
    PAWCARE_PET ||--o{ PAWCARE_PET_REQUEST : "change_request"
```

### Key Models Summary

| Model Name | Addon | Important Relationships & Notes |
| --- | --- | --- |
| `res.users` (inherited) | `pawcare_auth` | `pawcare_email_verified`, `pawcare_verify_token_hash`, `pawcare_verify_token_expiry` (admin-protected) |
| `pawcare.auth.log` / `pawcare.auth.token` | `pawcare_auth` | Audit trail & SHA-256 hashed single-use password reset tokens |
| `res.partner` (inherited) | `pawcare_core` | `is_pet_parent`, `pet_ids`, `enquiry_ids` |
| `pawcare.pet` | `pawcare_core` | `partner_id`, `document_ids`, extended with `appointment_ids`, `consultation_ids`, `prescription_ids`, `vaccination_ids`, `grooming_ids`, `boarding_ids` |
| `pawcare.staff` / `pawcare.staff.leave` | `pawcare_core` | `user_id`, `role`, `is_senior`, `leave_ids`, `is_available_for_slot()` |
| `pawcare.room` | `pawcare_core` | Consultation rooms (2) & grooming bay (1) |
| `pawcare.enquiry` / `crm.lead` | `pawcare_core` | Bidirectional sync via `crm_lead_id` / `pawcare_enquiry_id` |
| `account.move` / `account.payment` | `pawcare_core` | `pawcare_pet_id`, `pawcare_service_type`, `pawcare_source_ref`, `pawcare_method_label`, `pawcare_tx_ref` |
| `pawcare.appointment` | `pawcare_appointment` | `pet_id`, `partner_id`, `staff_id`, `room_id`, `calendar_event_id` |
| `pawcare.consultation` | `pawcare_medical` | `observation_line_ids`, `diagnosis_line_ids`, `prescription_ids`, `attachment_ids`, `invoice_id` |
| `pawcare.prescription` / `.line` | `pawcare_medical` | Linked to consultation, pet, vet, and `product.product` |
| `pawcare.vaccine.schedule` / `pawcare.vaccination` | `pawcare_vaccination` | `product_id`, `lot_id` (`stock.lot`), `administered_by_user_id` |
| `pawcare.grooming` / `.service` / `.service.line` / `.checklist.line` | `pawcare_grooming` | `groomer_id`, `bay_id`, `invoice_id` |
| `pawcare.kennel` | `pawcare_boarding` | `code` (`UNIQUE(code)` SQL constraint), `kennel_type` (`dog`/`cat`), `size`, `status` |
| `pawcare.boarding.booking` / `.task` / `.health.log` / `.photo` | `pawcare_boarding` | `kennel_id`, `caretaker_id`, `advance_override_by_id`, `invoice_id` |
| `product.template` / `stock.lot` / `sale.order.line` | `pawcare_pharmacy` | `is_pharmacy_product`, `low_stock_threshold`, `pawcare_lot_id` |
| `pawcare.service.package` / `pawcare.membership` / `.redemption` | `pawcare_membership` | `renewed_from_id`, `invoice_id`, `sale.order` (`pawcare_membership_id`) |
| `pawcare.pet.request` | `pawcare_portal` | Approval queue for portal-submitted pet creations/updates (`reviewed_by_id`) |

---

## 10. API, ORM Services and Routes Documentation

PawCare uses **Odoo 19 HTTP/JSON controllers** (23 routes) for Auth & Customer Portal, plus **13 `AbstractModel` RPC services** called by OWL components via `this.orm.call()`. There is no standalone REST/Swagger API layer.

### HTTP / JSON Routes — Authentication (`pawcare_auth/controllers/auth.py`)

| Method | Endpoint | Purpose | Auth | CSRF |
| --- | --- | --- | --- | --- |
| `GET`, `POST` | `/pawcare/login` | Split-screen Login + role-based redirect | `public` | Yes |
| `POST` | `/pawcare/forgot-password` | Request single-use hashed reset link (rate limited) | `public` | Yes |
| `POST` | `/pawcare/resend-verification` | Resend Pet Parent verification link (rate limited) | `public` | Yes |
| `GET`, `POST` | `/pawcare/reset-password` | Validate reset token & set new password | `public` | Yes |
| `GET`, `POST` | `/pawcare/signup` | Pet Parent-only registration (blocks staff/role injection) | `public` | Yes |
| `GET` | `/pawcare/verify-email` | Consume single-use email verification token | `public` | — |
| `GET`, `POST` | `/pawcare/logout` | Audit-logged session logout | `public` | — |
| Override | `/web/login` (`PawcareHomeRedirect`) | Applies server-side role redirects + portal `/odoo` block | Odoo core | Yes |
| Override | `/web/signup` (`PawcareAuthSignupOverride`) | Redirects uninvited traffic to `/pawcare/signup`; allows `?token=` staff invites | Odoo core | Yes |

### HTTP / JSON Routes — Customer Portal (`pawcare_portal/controllers/portal.py`)

All portal routes require `auth='user'` and enforce `commercial_partner_id` ownership:

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/my/pawcare` | Customer Portal Dashboard |
| `GET` | `/my/pawcare/pets` | My Pets listing |
| `GET` | `/my/pawcare/pets/<int:pet_id>` | Own Pet Digital Health Card |
| `POST` | `/my/pawcare/pets/request` | Submit new pet approval request (`csrf=True`) |
| `POST` | `/my/pawcare/pets/<int:pet_id>/request-update` | Submit pet info update request (`csrf=True`) |
| `JSON` | `/my/pawcare/appointments/slots` | Return available booking slots for date/service |
| `GET` | `/my/pawcare/appointments` | My Appointments listing |
| `POST` | `/my/pawcare/appointments/book` | Book appointment with backend conflict check (`csrf=True`) |
| `POST` | `/my/pawcare/appointments/<int:appt_id>/request-cancel` | Request cancellation (`csrf=True`) |
| `POST` | `/my/pawcare/appointments/<int:appt_id>/request-reschedule` | Request reschedule (`csrf=True`) |
| `GET` | `/my/pawcare/billing` | My Invoices, Payments & Memberships |
| `POST` | `/my/pawcare/memberships/<int:mem_id>/request-renewal` | Request membership renewal (`csrf=True`) |
| `POST` | `/my/pawcare/packages/<int:pkg_id>/request-purchase` | Request package purchase (`csrf=True`) |
| `GET` | `/my/pawcare/vaccinations` | Own pets' vaccination records |
| `GET` | `/my/pawcare/boarding` | Own pets' boarding stays & updates |
| `GET` | `/my/pawcare/prescriptions` | Own pets' prescriptions |

### Internal OWL RPC Services (`pawcare_dashboard/models/`)

| Technical Model Name | File | Consuming OWL Component |
| --- | --- | --- |
| `pawcare.dashboard.service` | `pawcare_dashboard_service.py` | `pawcare_dashboard.js` |
| `pawcare.parents.service` | `pawcare_parents_service.py` | `pawcare_parents.js` |
| `pawcare.pets.service` | `pawcare_pets_service.py` | `pawcare_pets.js` |
| `pawcare.crm.service` | `pawcare_crm_service.py` | `pawcare_crm.js` |
| `pawcare.appointments.service` | `pawcare_appointments_service.py` | `pawcare_appointments.js` |
| `pawcare.vet.service` | `pawcare_vet_service.py` | `pawcare_vet.js` |
| `pawcare.vaccination.service` | `pawcare_vaccination_service.py` | `pawcare_vaccinations.js` |
| `pawcare.grooming.service.api` | `pawcare_grooming_service.py` | `pawcare_grooming.js` |
| `pawcare.boarding.service.api` | `pawcare_boarding_service.py` | `pawcare_boarding.js` |
| `pawcare.pharmacy.service.api` | `pawcare_pharmacy_service.py` | `pawcare_pharmacy.js` |
| `pawcare.membership.service.api` | `pawcare_membership_service.py` | `pawcare_memberships.js` |
| `pawcare.billing.service.api` | `pawcare_billing_service.py` | `pawcare_billing.js` |
| `pawcare.reports.service.api` | `pawcare_reports_service.py` | `pawcare_reports.js` |

---

## 11. Authentication and Security Design

```mermaid
flowchart TD
    REQ["Incoming Request"] --> CSRF["CSRF Token Check (POST Forms)"]
    CSRF --> RL["Rate Limiting (pawcare.auth.log)\nLogin, Forgot, Reset, Resend, Signup"]
    RL --> AUTH["Odoo 19 session.authenticate()"]
    AUTH --> REDIR["pawcare_safe_redirect_url()\nBlocks External, Encoded //, \\, CRLF & Portal->/odoo"]
    REDIR --> ROLE["pawcare_get_primary_role()\n(Server-Side Odoo Groups Only)"]
    ROLE --> ACL["101 ACL Rules + 10 ir.rule Record Rules\n+ Python Service Role Guards"]
```

### Implemented Security Controls
- **No Public Staff Signup:** `/pawcare/signup` hard-locks groups to `[base.group_portal, pawcare_core.group_pawcare_pet_parent]`; uninvited `/web/signup` redirects to `/pawcare/signup`. Staff provisioning (`res.users.pawcare_provision_staff_user`) is restricted to `group_pawcare_admin` / `base.group_system`.
- **Partner Hijacking Prevention:** Public signup rejects emails matching any existing `res.users` or unlinked `res.partner` instead of auto-linking or overwriting records.
- **Hashed Single-Use Tokens:** Password reset (30 min) and email verification (24 hr) tokens are generated via `secrets.token_urlsafe(32)`, stored only as SHA-256 hashes, restricted with `groups='base.group_system'`, and cleared/invalidated on use or reset.
- **Open-Redirect & URL-Safety Protection:** Blocks external hosts, protocol-relative `//`, percent-encoded `/%2f%2f` / `%5c`, backslashes, CRLF injection, auth loops, and portal redirects to `/odoo/` or `/web/`.
- **XSS / Reflected Error / Export Injection Protection:** `markupsafe.escape()` in outgoing auth emails; fixed `_SAFE_ERROR_MAP` codes instead of echoing `?error=` query strings; `_csv_safe()` + `ws.write_string()` / `ws.write_number()` in CSV/XLSX report exports; `classList.toggle` instead of `innerHTML`.
- **Bot & Brute-Force Defenses:** Honeypot field (`.pauth-hp`) on signup + `pawcare.auth.log.is_event_rate_limited()` covering login (5/login, 10/IP / 15m), forgot-password (3/email, 8/IP / 15m), reset probes (10/IP / 15m), resend-verify (3/email, 6/IP / 30m), and signup (5/IP / 60m).
- **Truthful Mail Status:** `_send_mail_safe()` checks `mail.state in ('sent', 'received')` before claiming delivery.
- **Record Isolation:** 10 `ir.rule` rules enforce portal ownership (`commercial_partner_id`) on pets, appointments, consultations, prescriptions, vaccinations, boarding bookings/tasks, and pet requests, plus multi-company scoping on pets and enquiries.

### Pending Runtime / Deployment Hardening
- Live HTTPS termination with `proxy_mode = True`, `Secure` + `HttpOnly` + `SameSite` cookie verification, production SMTP relay, and replacing default dev passwords in `docker-compose.yml` / `config/odoo.conf`.
- Automated CAPTCHA integration (not configured; honeypot + rate limiting are active).

---

## 12. Business Rules and Validations

| No. | Business Rule | Module | Enforced Constraint / Check |
| ---: | --- | --- | --- |
| 1 | Unique kennel code | `pawcare_boarding` | SQL `models.Constraint('UNIQUE(code)')` on `pawcare.kennel` |
| 2 | Valid pet weight & dates | `pawcare_core` | `_check_weight`, `_check_dates` on `pawcare.pet` |
| 3 | Duplicate microchip check | `pawcare_dashboard` | Server-side check in `pawcare.pets.service` |
| 4 | Appointment duration & resource conflicts | `pawcare_appointment` | `_check_duration`, `_check_scheduling_conflicts` (vet, room, leaves, override) |
| 5 | Grooming positivity, senior groomer & bay overlap | `pawcare_grooming` | `_check_positive_values`, `_check_line_values`, `_check_grooming_rules` |
| 6 | Boarding species compatibility, maintenance & dates | `pawcare_boarding` | `_check_boarding_rules` (Dog/Cat match, overlap, nightly rate) |
| 7 | Boarding advance payment policy | `pawcare_core` / `boarding` | Configurable via `pawcare.boarding_advance_pct` (default `50.0%`) |
| 8 | Vaccine interval, lot-product match, expiry & stock | `pawcare_vaccination` | `_check_intervals`, `_check_lot_product_match`, `_check_vaccine_expiry`, `_check_lot_stock_available`, `_check_dates_and_flags` |
| 9 | Pharmacy non-negative prices & reorder levels | `pawcare_pharmacy` | `_check_pharmacy_non_negative` on `product.template` |
| 10 | Expired / mismatched batch sale blocking | `pawcare_pharmacy` | `sale.order` lot checks + FEFO sorting |
| 11 | Membership positivity, ownership & no duplicate active | `pawcare_membership` | `_check_positive_rules`, `_check_pet_parent_match`, `_check_duplicate_active` |
| 12 | Invoice pet/parent match & duplicate source guard | `pawcare_core` | `_check_pet_parent_match`, `_check_duplicate_source_invoice` on `account.move` |
| 13 | Unique payment transaction reference | `pawcare_core` | `_check_duplicate_tx_ref` on `account.payment` |
| 14 | Portal pet request field & ownership validation | `pawcare_portal` | `_check_pet_request_fields`, `_check_ownership` on `pawcare.pet.request` |
| 15 | Strong password & 10–15 digit phone validation | `pawcare_auth` | `_password_strength_ok` (8–128 chars, blocks common/email reuse), `_phone_digits_ok` |

---

## 13. User Interface and Design System

All internal OWL modules, the Customer Portal, and Login/Register share PawCare's approved **Warm Peach & Orange** visual identity (defined in `pawcare_core/static/src/scss/pawcare_theme.scss`, `pawcare_auth.scss`, and `pawcare_portal.scss`). No blue, navy, or purple primary colors are used.

| Color Name | Hex Code | Usage |
| --- | --- | --- |
| Main Background | `#FFF0DF` | Page canvas background |
| Sidebar / Secondary | `#FFE7D0` | Navigation sidebar & panel gradients |
| Primary Orange | `#FF861B` | Primary CTA buttons, active states, focus rings |
| Deep Orange | `#E96A12` | Hover states, links, emphasis |
| Soft Orange | `#FFE0BF` | Highlight pills, badges, subtle fills |
| White Surface | `#FFFFFF` | Cards, tables, forms, modals |
| Main Text | `#24212B` | Headings and primary copy |
| Secondary Text | `#77716B` | Subtitles, metadata, muted labels |
| Border | `#F5DCC5` | Card borders, input outlines, dividers |

- **Typography:** `Inter`, system sans-serif stack (`-apple-system`, `Segoe UI`, `Roboto`).
- **Layout:** Consistent rounded cards, warm subtle shadows, left sidebar navigation with active highlight, top search/profile bar, responsive breakpoints down to tablet and mobile screens.
- **Reusable Patterns:** Loading/empty/error states, inline form validation, password visibility toggles (`classList.toggle`), double-submit button guards.

---

## 14. Installation and Setup Guide

### Prerequisites
- **Docker & Docker Compose** (recommended; matches `docker-compose.yml` running `postgres:16` + `odoo:19.0`)
- **Python 3** (for running `scripts/validate_addons.py` locally)
- **Git**

### Step 1 — Clone the Repository
```bash
git clone https://github.com/priyabratasahoo780/ODDOxJG.git
cd ODDOxJG
```

### Step 2 — Review Local Dev Configuration
Inspect `config/odoo.conf` and `docker-compose.yml`. Change the placeholder `admin_passwd` and PostgreSQL passwords before exposing the instance outside localhost. *(No `.env` or `requirements.txt` file is shipped in this repository.)*

### Step 3 — Start PostgreSQL 16 & Odoo 19.0
```bash
docker compose up -d
```

### Step 4 — Install All 12 Custom Addons (with Demo Data)
```bash
docker compose exec odoo odoo -c /etc/odoo/odoo.conf -d pawcare \
  -i pawcare_core,pawcare_appointment,pawcare_medical,pawcare_vaccination,pawcare_grooming,pawcare_boarding,pawcare_pharmacy,pawcare_membership,pawcare_portal,pawcare_dashboard,pawcare_reports,pawcare_auth \
  --stop-after-init
```
*(Add `--without-demo=all` for a clean production database without sample clinic records.)*

### Step 5 — Restart & Access
```bash
docker compose restart odoo
```
- **PawCare Login Page:** `http://localhost:8069/pawcare/login`
- **Pet Parent Sign Up:** `http://localhost:8069/pawcare/signup`
- **Customer Portal (after Pet Parent login):** `http://localhost:8069/my/pawcare`
- **Odoo Backend (after Staff login):** `http://localhost:8069/odoo`

### Upgrading Addons After Code Updates
```bash
docker compose exec odoo odoo -c /etc/odoo/odoo.conf -d pawcare \
  -u pawcare_core,pawcare_dashboard,pawcare_auth --stop-after-init
docker compose restart odoo
```

---

## 15. Configuration Guide

### Mandatory Configuration
| Setting | Location | Purpose |
| --- | --- | --- |
| `addons_path` | `config/odoo.conf` | Must include `/usr/lib/python3/dist-packages/odoo/addons,/mnt/extra-addons` |
| `db_host`, `db_port`, `db_user`, `db_password`, `db_name` | `config/odoo.conf` / `docker-compose.yml` | PostgreSQL connection (use strong secrets in production) |
| `admin_passwd` | `config/odoo.conf` | Odoo master database manager password (replace placeholder) |
| Company / Currency / Tax / Timezone | Odoo Settings → Companies & Users | Set clinic identity, INR (`₹`), GST taxes, `Asia/Kolkata` |
| User Groups | Odoo Settings → Users & Companies → Users | Assign clinic roles strictly via `group_pawcare_*` |

### Optional Clinic & Integration Parameters (`ir.config_parameter` / `res.config.settings`)
| Parameter Key | Default | Purpose |
| --- | --- | --- |
| `pawcare.open_hour` | `9.0` | Clinic opening hour (24h) |
| `pawcare.close_hour` | `20.0` | Clinic closing hour (24h) |
| `pawcare.consultation_duration` | `20` | Default consultation duration (minutes) |
| `pawcare.grooming_duration` | `60` | Default grooming duration (minutes) |
| `pawcare.boarding_nightly_rate` | `900.0` | Default nightly boarding rate (INR) |
| `pawcare.boarding_advance_pct` | `50.0` | Boarding advance payment percentage |
| `pawcare.expiry_alert_days` | `30` | Medicine expiry alert window (days) |
| `pawcare.require_email_verification` | `False` | Enforce email verification before portal login (`True`/`False`) |
| Outgoing Mail Server (SMTP) | Settings → Technical → Outgoing Mail Servers | Required for live reset, verification, invitation & reminder emails |
| `web.base.url` | Odoo System Parameters | Base URL used inside reset & verification links |

### Scheduled Cron Jobs (`ir.cron`, 6 Active Definitions)
- `PawCare: Send 1-Day Appointment Reminders` (`pawcare_appointment`)
- `PawCare: Vaccination Due & Overdue Reminders` (`pawcare_vaccination`)
- `PawCare: Boarding Check-In & Check-Out Reminders` (`pawcare_boarding`)
- `PawCare: Pharmacy Low-Stock Alerts` (`pawcare_pharmacy`)
- `PawCare: Pharmacy Lot Expiry Alerts` (`pawcare_pharmacy`)
- `PawCare: Membership Expiry & Renewal Reminders` (`pawcare_membership`)

---

## 16. Testing and Quality Assurance

### Static & Pure-Python Verification (Executed Locally)
```bash
python scripts/validate_addons.py
```

### Odoo 19 Automated Test Suite (73 `TransactionCase` Methods Across 15 Files)
Run once Docker Desktop and the Odoo container are running:
```bash
docker compose exec odoo odoo -c /etc/odoo/odoo.conf -d pawcare \
  --test-tags /pawcare_auth,/pawcare_core,/pawcare_dashboard,/pawcare_membership,/pawcare_pharmacy,/pawcare_portal,/pawcare_reports \
  --stop-after-init
```

### Module-Wise Testing Status

> **Honest Status Notice:** Docker Desktop was not running during the latest verification pass, so live Odoo 19 installation, PostgreSQL `TransactionCase` runs, SMTP delivery, cookie headers, and browser E2E checks are marked `BLOCKED`.

| Area / Module | Test File | Methods | Static Check | Live Odoo / Browser |
| --- | --- | ---: | :---: | :---: |
| Addon Conventions (all 12 addons) | `scripts/validate_addons.py` | — | `PASS` | `BLOCKED` |
| Dashboard | `pawcare_dashboard/tests/test_dashboard_service.py` | 4 | `PASS` | `BLOCKED` |
| Pet Parents | `pawcare_dashboard/tests/test_parents_service.py` | 4 | `PASS` | `BLOCKED` |
| Pet Profiles | `pawcare_dashboard/tests/test_pets_service.py` | 3 | `PASS` | `BLOCKED` |
| CRM & Enquiries | `pawcare_dashboard/tests/test_crm_service.py` | 3 | `PASS` | `BLOCKED` |
| Appointments | `pawcare_dashboard/tests/test_appointments_service.py` | 3 | `PASS` | `BLOCKED` |
| Veterinary & Consultation | `pawcare_dashboard/tests/test_vet_service.py` | 4 | `PASS` | `BLOCKED` |
| Vaccinations | `pawcare_dashboard/tests/test_vaccination_service.py` | 6 | `PASS` | `BLOCKED` |
| Grooming | `pawcare_dashboard/tests/test_grooming_service.py` | 3 | `PASS` | `BLOCKED` |
| Boarding & Kennels | `pawcare_dashboard/tests/test_boarding_service.py` | 3 | `PASS` | `BLOCKED` |
| Pharmacy & Inventory | `pawcare_pharmacy/tests/test_pharmacy_rules.py` | 8 | `PASS` | `BLOCKED` |
| Packages & Memberships | `pawcare_membership/tests/test_membership_rules.py` | 8 | `PASS` | `BLOCKED` |
| Billing & Payments | `pawcare_core/tests/test_billing_rules.py` | 7 | `PASS` | `BLOCKED` |
| Customer Portal | `pawcare_portal/tests/test_portal_access.py` | 7 | `PASS` | `BLOCKED` |
| Reports & Analytics | `pawcare_reports/tests/test_reports_logic.py` | 4 | `PASS` | `BLOCKED` |
| Role-Based Auth | `pawcare_auth/tests/test_auth_security.py` | 6 (+ 40 pure-Python helper assertions) | `PASS` | `BLOCKED` |
| **Total** | **15 test files** | **73** | **`PASS`** | **`BLOCKED`** |

---

## 17. Deployment and Production Readiness

### Currently Present in Repository
- Containerized dev stack (`docker-compose.yml` with `postgres:16` + `odoo:19.0` + named volumes `pawcare-db-data`, `pawcare-web-data`).
- Read-only mounts for `./config/odoo.conf` and `./pawcare_addons`.
- Static addon validator (`scripts/validate_addons.py`).

### Recommended Before Production Cutover (Not Yet Configured in Repo)
- Replace default `admin_passwd`, database credentials, and set `list_db = False` in `config/odoo.conf`.
- Deploy behind a reverse proxy (e.g., Nginx / Caddy) with TLS/HTTPS and set `proxy_mode = True`.
- Configure production SMTP server and set `pawcare.require_email_verification = True` if mandatory email confirmation is required.
- Install `xlsxwriter` in the Odoo image if native `.xlsx` export is preferred over automatic CSV fallback.
- Automate daily backups of both PostgreSQL (`pg_dump`) and Odoo filestore (`pawcare-web-data`) with restore drills.
- Configure centralized log aggregation, uptime monitoring, and online payment gateway credentials (UPI/Card gateway) if online portal checkout is enabled.
- Run the full 73-method `TransactionCase` suite and manual browser E2E walkthrough before going live.

---

## 18. Future Enhancements and Roadmap

| Priority | Enhancement | Description | Status |
| --- | --- | --- | --- |
| High | Live Runtime E2E & CI Pipeline | Run Docker + Odoo 19 `TransactionCase` & GitHub Actions CI automatically on PRs | Planned |
| High | Payment Gateway Integration | Live Razorpay/Stripe online checkout inside `/my/pawcare/billing` | Planned |
| Medium | WhatsApp / SMS Notifications | External gateway integration for appointment, vaccine & boarding updates | Planned |
| Medium | CAPTCHA on Public Auth | Optional Cloudflare Turnstile / hCaptcha alongside honeypot + rate limiting | Planned |
| Medium | Dedicated Mobile App | Native companion app for pet parents & clinic staff | Planned |
| Low | Advanced Charting / AI Insights | Forecasting, churn alerts, and deeper visual analytics | Planned |

---

## 19. Project Visual Assets and Demo Data

### Included Image Assets (`pawcare_addons/pawcare_dashboard/static/src/img/`)
These assets are actually committed in the repository and used by the Dashboard and Auth split-screen pages:
- `hero_pets_banner.jpg` — Hero banner (Dashboard & Login/Register pages)
- `sidebar_pets_doodle.jpg` — Sidebar illustration
- `avatar_dog_golden.jpg`, `avatar_dog_gsd.jpg`, `avatar_dog_beagle.jpg`, `avatar_cat_persian.jpg` — Demo pet avatars
- `icon_dog_kennel.jpg`, `icon_cat_kennel.jpg` — Kennel overview icons

*Full UI page screenshots (Dashboard, Pet Parents, Pet Profiles, CRM, Appointments, Veterinary, Vaccinations, Grooming, Boarding, Pharmacy, Memberships, Billing, Portal, Reports, Login, Register): **TODO** — capture from a live running Odoo 19 instance.*

### Verified Seed & Demo Data Counts
- **Master Data (`data/*.xml`):** `3` rooms (2 Consultation Rooms, 1 Grooming Bay), `12` kennels (8 Dog, 4 Cat), `5` clinic service products, `8` grooming services, `5` vaccine schedules, `2` service packages, `9` sequences, `6` cron jobs.
- **Demo Data (`demo/*.xml`):** `20` Pet Parents (`res.partner`), `30` Pets (`pawcare.pet`), `9` Clinic Staff (`pawcare.staff`), `6` Enquiries (`pawcare.enquiry`), `7` CRM Leads (`crm.lead`), `15` Appointments (`pawcare.appointment`), `10` Consultations (`pawcare.consultation`), `10` Vaccinations (`pawcare.vaccination`), `5` Boarding Reservations (`pawcare.boarding.booking`), `3` Grooming Sessions (`pawcare.grooming`), `20` Pharmacy Products (`product.template`), `2` Active Memberships (`pawcare.membership`).

---

## 20. Contribution Guidelines

1. **Branching:** Create feature/fix branches from `main` (e.g., `feat/module-name`, `fix/security-issue`).
2. **Odoo 19 Conventions:** Use `<list>` (not `<tree>`), `t-name="card"`, `<chatter/>`, `res.groups.privilege` (`privilege_id`), `group_ids`/`user_ids`, `models.Constraint`, `type='consu'` + `is_storable=True`, manifest versions `19.0.x.y.z`, and `license: 'LGPL-3'`.
3. **Design System:** Preserve the approved warm peach/orange palette (`#FFF0DF`, `#FFE7D0`, `#FF861B`, `#E96A12`, `#FFFFFF`, `#24212B`, `#77716B`, `#F5DCC5`). Do not introduce blue, navy, or purple as primary theme colors.
4. **Security & Secrets:** Enforce RBAC on the server side (`ir.model.access.csv`, `ir.rule`, and Python guards). Never commit `.env` files, real passwords, API keys, or local databases.
5. **Validation Before PR:**
   ```bash
   python scripts/validate_addons.py
   git diff --check
   ```
   Run relevant Odoo `--test-tags` tests against a live Odoo 19 database when modifying business logic.
6. **Commit Style:** Use Conventional Commits (`feat(...)`, `fix(...)`, `docs(...)`, `test(...)`). Avoid `git add -A` and never force-push shared branches.

---

## 21. License and Acknowledgements

- **Repository License:** No root `LICENSE` file is currently present in the repository. Individual custom addon `__manifest__.py` files declare `'license': 'LGPL-3'`. Add an explicit root `LICENSE` file before public redistribution.
- **Acknowledgements:** Built with **Odoo 19.0 Community**, **PostgreSQL 16**, **OWL (Odoo Web Library)**, **QWeb**, **Bootstrap**, and **Font Awesome** for **PashuMitra Pet Care** (`ODDOxJG`).
