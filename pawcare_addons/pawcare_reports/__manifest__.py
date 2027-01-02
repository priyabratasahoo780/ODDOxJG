# -*- coding: utf-8 -*-
{
    'name': 'PawCare Reports & Analytics',
    'version': '19.0.1.0.0',
    'category': 'Healthcare/Veterinary',
    'summary': 'Printable Pet Health Card PDF & management operational/financial report actions',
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
        'report/pet_health_card_report.xml',
        'views/pawcare_reports_views.xml',
    ],
    'installable': True,
    'application': False,
}
