# PawCare – Smart Pet Clinic & Care Management ERP (Odoo 19.0)

Built for **PashuMitra Pet Care** (Ahmedabad, Gujarat, India) on **Odoo 19.0**.

> "One Platform. Every Pet. Complete Care."

## Addon Architecture (`pawcare_addons/`)

| Addon | Version | Purpose |
|---|---|---|
| `pawcare_core` | `19.0.1.0.0` | RBAC roles (Odoo 19 `res.groups.privilege` architecture), Pet Parents (`res.partner`), Pet Profiles (`pawcare.pet`), Rooms & Grooming Bays, Clinic Staff & Leaves, Enquiries & CRM pipeline, Settings, PawCare Indigo/Teal/Coral theme |
| `pawcare_appointment` | `19.0.1.0.0` | Intelligent scheduling with PostgreSQL advisory-lock conflict prevention (staff, rooms, grooming bay, working hours, leaves), slot availability API, `calendar.event` sync, 1-day reminder cron |
| `pawcare_medical` | `19.0.1.0.0` | Veterinary consultations, vitals & weight auto-sync, structured observations, prescriptions, invoicing, QWeb Consultation Summary PDF |
| `pawcare_vaccination` | `19.0.1.0.0` | Vaccine protocols, lot/expiry integration (`product_expiry`), automated due/overdue status & reminder cron, printable Vaccination Certificate PDF |
| `pawcare_grooming` | `19.0.1.0.0` | Grooming bookings, senior groomer enforcement for anxious/reactive pets, 4-step checklist, before/after photos, invoicing |
| `pawcare_boarding` | `19.0.1.0.0` | 12 Kennels (8 Dog + 4 Cat), overlap prevention with advisory locks, species-to-kennel enforcement, nightly billing + 50% advance tracking, auto-generated daily caretaker checklists & photo logs, check-in/check-out crons |
| `pawcare_pharmacy` | `19.0.1.0.0` | Storable pharmacy products (`is_storable=True`), lot expiry sale blocking, low-stock & expiry alert crons, Odoo Inventory/Sales/Purchase integration |
| `pawcare_membership` | `19.0.1.0.0` | Puppy Starter Pack (₹4,500) & Annual Wellness Plan (₹8,000/yr), benefit redemption tracking, automatic 10% pharmacy discount (duplicate-proof), renewal reminder cron |
| `pawcare_portal` | `19.0.1.0.0` | Mobile-first Customer Portal (`/my/pawcare/*`): Family Dashboard, My Pets, Digital Health Cards, Appointment booking/cancellation, Vaccinations, Prescriptions, Boarding updates |
| `pawcare_dashboard` | `19.0.1.0.0` | Live OWL Management Dashboard with date-range filtering, drill-down KPI cards, revenue trends, service revenue breakdown, kennel occupancy, appointment status distribution, top pharmacy items |
| `pawcare_reports` | `19.0.1.0.0` | Printable Digital Pet Health Card PDF & management pivot/graph reports (Revenue, Outstanding Payments, Boarding Occupancy, Appointments, Pharmacy Sales, Enquiry Conversion) |

## Quick Start (Docker + Odoo 19.0)

1. Start Docker Desktop, then run:
   ```bash
   docker compose up -d
   ```
2. Install all PawCare addons with demo data:
   ```bash
   docker compose exec odoo odoo -c /etc/odoo/odoo.conf -d pawcare -i pawcare_core,pawcare_appointment,pawcare_medical,pawcare_vaccination,pawcare_grooming,pawcare_boarding,pawcare_pharmacy,pawcare_membership,pawcare_portal,pawcare_dashboard,pawcare_reports --stop-after-init
   ```
3. Restart Odoo and open `http://localhost:8069`:
   ```bash
   docker compose restart odoo
   ```

## Static Validation

Run the Odoo 19.0 syntax & convention checker:

```bash
python scripts/validate_addons.py
```

## Key Demo Data Included

- 20 Pet Parents (Ahmedabad) & 30 interconnected Pets
- 3 Veterinarians, 4 Groomers, 2 Boarding Caretakers
- 2 Consultation Rooms, 1 Grooming Bay, 12 Kennels (8 Dog + 4 Cat)
- 15 Appointments, 10 Consultations, 10 Vaccinations, 5 Boarding Reservations, 3 Grooming Sessions
- 20 Pharmacy Products across all 7 categories, 6 Enquiries, 2 Active Memberships
