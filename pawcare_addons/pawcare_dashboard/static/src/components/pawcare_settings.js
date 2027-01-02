/** @odoo-module */

import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { Component, useState, onWillStart } from "@odoo/owl";
import { filterNavForUser } from "./pawcare_rbac";

const IMG_BASE = "/pawcare_dashboard/static/src/img";

const NAV_ITEMS = [
    { id: "dashboard", label: "Dashboard", icon: "fa-th-large", clientAction: "pawcare_dashboard.main_dashboard" },
    { id: "parents", label: "Pet Parents", icon: "fa-users", clientAction: "pawcare_dashboard.pet_parents" },
    { id: "pets", label: "Pets", icon: "fa-paw", clientAction: "pawcare_dashboard.pets" },
    { id: "appointments", label: "Appointments", icon: "fa-calendar", clientAction: "pawcare_dashboard.appointments" },
    { id: "consultations", label: "Consultations", icon: "fa-stethoscope", clientAction: "pawcare_dashboard.vet_consultation" },
    { id: "vaccinations", label: "Vaccinations", icon: "fa-eyedropper", clientAction: "pawcare_dashboard.vaccinations" },
    { id: "grooming", label: "Grooming", icon: "fa-scissors", clientAction: "pawcare_dashboard.grooming" },
    { id: "boarding", label: "Boarding & Kennels", icon: "fa-home", clientAction: "pawcare_dashboard.boarding" },
    { id: "pharmacy", label: "Pharmacy & Inventory", icon: "fa-medkit", clientAction: "pawcare_dashboard.pharmacy" },
    { id: "memberships", label: "Packages & Memberships", icon: "fa-briefcase", clientAction: "pawcare_dashboard.memberships" },
    { id: "billing", label: "Billing & Payments", icon: "fa-credit-card", clientAction: "pawcare_dashboard.billing" },
    { id: "enquiries", label: "CRM & Enquiries", icon: "fa-file-text-o", clientAction: "pawcare_dashboard.crm_enquiries" },
    { id: "reports", label: "Reports & Analytics", icon: "fa-bar-chart", clientAction: "pawcare_dashboard.reports" },
    { id: "staff", label: "Staff Management", icon: "fa-users", clientAction: "pawcare_dashboard.staff" },
    { id: "settings", label: "Settings", icon: "fa-cog", active: true },
];

export class PawcareSettings extends Component {
    static template = "pawcare_dashboard.PawcareSettings";

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.imgBase = IMG_BASE;
        this.navItems = NAV_ITEMS;

        this.state = useState({
            loading: true,
            saving: false,
            accessDenied: false,
            errorMessage: "",
            mobileMenuOpen: false,
            canManage: false,
            isAdmin: false,
            todayLabel: "",
            unreadAlerts: 0,
            user: { full_name: "Clinic Manager", role_label: "Clinic Manager" },
            clinic: { name: "", phone: "", email: "", street: "", city: "", zip: "" },
            params: {
                open_hour: 9,
                close_hour: 20,
                consultation_duration: 20,
                grooming_duration: 60,
                boarding_nightly_rate: 900,
                boarding_advance_pct: 50,
                expiry_alert_days: 30,
                portal_cancel_cutoff_hours: 2,
                clinic_working_hours: "",
            },
            summary: { rooms: 0, kennels: 0, staff: 0, users: 0 },
        });

        onWillStart(async () => {
            this.navItems = await filterNavForUser(this.orm, NAV_ITEMS);
            await this.loadSettings();
        });
    }

    onNavClick(item) {
        if (item.id === "settings") {
            this.loadSettings();
            return;
        }
        if (item.clientAction) {
            this.action.doAction({ type: "ir.actions.client", tag: item.clientAction, name: item.label });
            return;
        }
        this.action.doAction({
            type: "ir.actions.act_window",
            name: item.label,
            res_model: item.model,
            views: item.viewModes || [[false, "list"], [false, "form"]],
            context: item.ctx || {},
        });
    }

    async loadSettings() {
        this.state.loading = true;
        this.state.errorMessage = "";
        this.state.accessDenied = false;
        try {
            const res = await this.orm.call("pawcare.admin.service", "get_settings", []);
            this.state.canManage = res.can_manage;
            this.state.isAdmin = res.is_admin;
            this.state.clinic = { ...res.clinic };
            this.state.params = { ...res.params };
            this.state.summary = res.summary;
            this.state.todayLabel = res.today_label || "";
            this.state.unreadAlerts = res.unread_alerts || 0;
            if (res.user) this.state.user = res.user;
        } catch (err) {
            const msg = err?.data?.message || err?.message || "Could not load clinic settings.";
            if (msg.toLowerCase().includes("access denied") || msg.toLowerCase().includes("only administrators")) {
                this.state.accessDenied = true;
            }
            this.state.errorMessage = msg;
        } finally {
            this.state.loading = false;
        }
    }

    async saveSettings() {
        this.state.saving = true;
        this.state.errorMessage = "";
        try {
            await this.orm.call("pawcare.admin.service", "save_settings", [
                this.state.clinic,
                this.state.params,
            ]);
            this.notification.add("Clinic settings saved successfully!", { type: "success" });
            await this.loadSettings();
        } catch (err) {
            this.state.errorMessage = err?.data?.message || err?.message || "Could not save settings.";
        } finally {
            this.state.saving = false;
        }
    }

    openOdooSettings() {
        this.action.doAction({
            type: "ir.actions.act_window",
            name: "Advanced Odoo Settings",
            res_model: "res.config.settings",
            views: [[false, "form"]],
            context: { module: "pawcare_core" },
        });
    }
}

registry.category("actions").add("pawcare_dashboard.settings", PawcareSettings);
