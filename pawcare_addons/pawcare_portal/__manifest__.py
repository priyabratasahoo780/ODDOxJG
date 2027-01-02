# -*- coding: utf-8 -*-
{
    'name': 'PawCare Customer Portal',
    'version': '19.0.1.0.0',
    'category': 'Healthcare/Veterinary',
    'summary': 'Mobile-first Pet Parent portal for health cards, appointments, vaccinations, boarding & billing',
    'author': 'PashuMitra Pet Care / ODDOxJG',
    'license': 'LGPL-3',
    'depends': [
        'portal',
        'pawcare_core',
        'pawcare_appointment',
        'pawcare_medical',
        'pawcare_vaccination',
        'pawcare_boarding',
    ],
    'data': [
        'views/portal_templates.xml',
    ],
    'installable': True,
    'application': False,
}
