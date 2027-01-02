# -*- coding: utf-8 -*-
{
    'name': 'PawCare Customer Portal',
    'version': '19.0.1.0.0',
    'category': 'Healthcare/Veterinary',
    'summary': 'Customer-facing Pet Parent portal (Dashboard & My Pets / Pet Details) in warm orange-peach theme',
    'author': 'PashuMitra Pet Care / ODDOxJG',
    'license': 'LGPL-3',
    'depends': [
        'portal',
        'pawcare_core',
        'pawcare_appointment',
        'pawcare_medical',
        'pawcare_vaccination',
        'pawcare_grooming',
        'pawcare_boarding',
        'pawcare_membership',
    ],
    'data': [
        'security/ir.model.access.csv',
        'security/pawcare_portal_rules.xml',
        'views/pawcare_pet_request_views.xml',
        'views/portal_templates.xml',
    ],
    'assets': {
        'web.assets_frontend': [
            'pawcare_portal/static/src/scss/pawcare_portal.scss',
        ],
    },
    'installable': True,
    'application': False,
}
