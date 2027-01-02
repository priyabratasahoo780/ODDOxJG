# -*- coding: utf-8 -*-
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    pawcare_open_hour = fields.Float(
        string='Clinic Opening Hour',
        config_parameter='pawcare.open_hour',
        default=9.0,
    )
    pawcare_close_hour = fields.Float(
        string='Clinic Closing Hour',
        config_parameter='pawcare.close_hour',
        default=20.0,
    )
    pawcare_consultation_duration = fields.Integer(
        string='Default Consultation Duration (min)',
        config_parameter='pawcare.consultation_duration',
        default=20,
    )
    pawcare_grooming_duration = fields.Integer(
        string='Default Grooming Duration (min)',
        config_parameter='pawcare.grooming_duration',
        default=60,
    )
    pawcare_boarding_nightly_rate = fields.Float(
        string='Boarding Rate per Night (INR)',
        config_parameter='pawcare.boarding_nightly_rate',
        default=900.0,
    )
    pawcare_boarding_advance_pct = fields.Float(
        string='Boarding Advance Payment (%)',
        config_parameter='pawcare.boarding_advance_pct',
        default=50.0,
    )
    pawcare_expiry_alert_days = fields.Integer(
        string='Medicine Expiry Alert Threshold (Days)',
        config_parameter='pawcare.expiry_alert_days',
        default=30,
    )
