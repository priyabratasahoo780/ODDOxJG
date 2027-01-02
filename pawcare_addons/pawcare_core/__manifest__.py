# -*- coding: utf-8 -*-
{
    'name': 'PawCare Core',
    'version': '19.0.1.0.0',
    'category': 'Healthcare/Veterinary',
    'summary': 'Core foundation for PawCare Smart Pet Clinic & Care Management ERP',
    'description': """
PawCare Core provides the foundational architecture for PashuMitra Pet Care:
- Role-Based Access Control (Admin, Clinic Manager, Front Desk, Veterinarian, Groomer, Caretaker, Pharmacy, Pet Parent)
- Pet Parent & Family Management (extending res.partner)
- Digital Pet Profile Management (pawcare.pet)
- Clinic Staff, Consultation Rooms & Grooming Bays
- Pet-Care Enquiry & CRM Pipeline (pawcare.enquiry + crm.lead link)
- Modern PawCare SaaS-inspired Backend Styling (Indigo / Teal / Soft Coral)
    """,
    'author': 'PashuMitra Pet Care / ODDOxJG',
    'license': 'LGPL-3',
    'depends': [
        'base',
        'web',
        'mail',
        'contacts',
        'crm',
        'account',
        'sale_management',
        'product',
        'stock',
    ],
    'data': [
        'security/pawcare_security.xml',
        'security/ir.model.access.csv',
        'security/pawcare_record_rules.xml',
        'data/pawcare_sequence.xml',
        'data/pawcare_core_data.xml',
        'views/pawcare_menus.xml',
        'views/res_partner_views.xml',
        'views/pawcare_pet_views.xml',
        'views/pawcare_room_views.xml',
        'views/pawcare_staff_views.xml',
        'views/pawcare_enquiry_views.xml',
        'views/crm_lead_views.xml',
        'views/account_move_views.xml',
        'views/res_config_settings_views.xml',
    ],
    'demo': [
        'demo/pawcare_core_demo.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'pawcare_core/static/src/scss/pawcare_theme.scss',
        ],
    },
    'application': True,
    'installable': True,
    'auto_install': False,
}
