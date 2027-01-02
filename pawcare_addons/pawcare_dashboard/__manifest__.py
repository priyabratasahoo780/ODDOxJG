# -*- coding: utf-8 -*-
{
    'name': 'PawCare Management Dashboard',
    'version': '19.0.1.0.0',
    'category': 'Healthcare/Veterinary',
    'summary': 'Warm cream & orange SaaS-style OWL Management Dashboard powered by live Odoo ORM data',
    'author': 'PashuMitra Pet Care / ODDOxJG',
    'license': 'LGPL-3',
    'depends': [
        'pawcare_core',
        'pawcare_appointment',
        'pawcare_medical',
        'pawcare_vaccination',
        'pawcare_grooming',
        'pawcare_boarding',
        'pawcare_pharmacy',
        'pawcare_membership',
    ],
    'data': [
        'views/pawcare_dashboard_views.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'pawcare_dashboard/static/src/scss/pawcare_dashboard.scss',
            'pawcare_dashboard/static/src/components/pawcare_dashboard.js',
            'pawcare_dashboard/static/src/components/pawcare_dashboard.xml',
        ],
    },
    'installable': True,
    'application': False,
}
