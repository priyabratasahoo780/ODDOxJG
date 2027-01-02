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
    { id: "staff", label: "Staff Management", icon: "fa-users", active: true },
    { id: "settings", label: "Settings", icon: "fa-cog", clientAction: "pawcare_dashboard.settings" },
];

const EMPTY_FORM = () => ({
    id: null,
    name: "",
    role: "vet",
    is_senior: false,
    specialization: "",
    phone: "",
    email: "",
    work_start_hour: 9,
    work_end_hour: 20,
    is_available: true,
    user_id: "",
});

export class PawcareStaff extends Component {
    static template = "pawcare_dashboard.PawcareStaff";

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
            activeTab: "staff",
            canManage: false,
            isAdmin: false,
            search: "",
            roleFilter: "all",
            statusFilter: "active",
            todayLabel: "",
            unreadAlerts: 0,
            user: { full_name: "Clinic Manager", role_label: "Clinic Manager" },
            kpis: { total_staff: 0, vets: 0, groomers: 0, available_now: 0 },
            rows: [],
            users: [],
            roleOptions: [],
            roleDrafts: {},
            auditLogs: [],
            auditLoading: false,
            showModal: false,
            form: EMPTY_FORM(),
            formError: "",
        });

        onWillStart(async () => {
            this.navItems = await filterNavForUser(this.orm, NAV_ITEMS);
            await this.loadList();
        });
    }

    initials(name) {
        const parts = (name || "S").trim().split(/\s+/);
        return (parts[0][0] + (parts[1]?.[0] || "")).toUpperCase();
    }

    roleBadgeCls(role) {
        if (role === "vet") return "pp-pill-green";
        if (role === "groomer") return "pvet-pill-soft-orange";
        if (role === "manager" || role === "admin") return "pvet-pill-solid-orange";
        return "pp-pill-amber";
    }

    fmtHour(h) {
        const val = Number(h);
        if (Number.isNaN(val)) return "09:00";
        const hh = Math.floor(val);
        const mm = Math.round((val - hh) * 60);
        return ("" + hh).padStart(2, "0") + ":" + ("" + mm).padStart(2, "0");
    }

    onNavClick(item) {
        if (item.id === "staff") {
            this.loadList();
            return;
        }
        if (item.clientAction) {
            this.action.doAction({ type: "ir.actions.client", tag: item.clientAction, name: item.label });
            return;
        }
    }

    goDashboard() {
        this.action.doAction({ type: "ir.actions.client", tag: "pawcare_dashboard.main_dashboard", name: "Dashboard" });
    }

    async switchTab(tab) {
        this.state.activeTab = tab;
        if (tab === "audit") {
            await this.loadAuditLogs();
        }
    }

    async loadList() {
        this.state.loading = true;
        this.state.errorMessage = "";
        this.state.accessDenied = false;
        try {
            const res = await this.orm.call("pawcare.admin.service", "get_staff_list", [
                this.state.search,
                this.state.roleFilter,
                this.state.statusFilter,
            ]);
            this.state.canManage = res.can_manage;
            this.state.isAdmin = res.is_admin;
            this.state.kpis = res.kpis;
            this.state.rows = res.rows;
            this.state.users = res.users || [];
            this.state.roleOptions = res.role_options || [];
            const drafts = {};
            for (const u of this.state.users) {
                drafts[u.id] = u.role_key;
            }
            this.state.roleDrafts = drafts;
            this.state.todayLabel = res.today_label || "";
            this.state.unreadAlerts = res.unread_alerts || 0;
            if (res.user) this.state.user = res.user;
        } catch (err) {
            const msg = err?.data?.message || err?.message || "Could not load staff directory.";
            if (msg.toLowerCase().includes("access denied") || msg.toLowerCase().includes("only administrators")) {
                this.state.accessDenied = true;
            }
            this.state.errorMessage = msg;
        } finally {
            this.state.loading = false;
        }
    }

    async loadAuditLogs() {
        this.state.auditLoading = true;
        try {
            this.state.auditLogs = await this.orm.call("pawcare.admin.service", "get_audit_logs", [80, "all"]);
        } catch (err) {
            this.notification.add(err?.data?.message || err?.message || "Could not load audit logs.", { type: "danger" });
        } finally {
            this.state.auditLoading = false;
        }
    }

    async onFilterChange(key, ev) {
        this.state[key] = ev.target.value;
        await this.loadList();
    }

    async clearFilters() {
        this.state.search = "";
        this.state.roleFilter = "all";
        this.state.statusFilter = "active";
        await this.loadList();
    }

    openAddModal() {
        this.state.form = EMPTY_FORM();
        this.state.formError = "";
        this.state.showModal = true;
    }

    openEditModal(row) {
        this.state.form = {
            id: row.id,
            name: row.name,
            role: row.role,
            is_senior: row.is_senior,
            specialization: row.specialization,
            phone: row.phone,
            email: row.email,
            work_start_hour: row.work_start_hour,
            work_end_hour: row.work_end_hour,
            is_available: row.is_available,
            user_id: row.user_id ? "" + row.user_id : "",
        };
        this.state.formError = "";
        this.state.showModal = true;
    }

    async saveStaff() {
        if (!this.state.form.name.trim()) {
            this.state.formError = "Staff name is required.";
            return;
        }
        this.state.saving = true;
        this.state.formError = "";
        try {
            await this.orm.call("pawcare.admin.service", "save_staff", [
                this.state.form,
                this.state.form.id || false,
            ]);
            this.state.showModal = false;
            this.notification.add(
                this.state.form.id ? "Staff profile updated." : "Staff member added!",
                { type: "success" }
            );
            await this.loadList();
        } catch (err) {
            this.state.formError = err?.data?.message || err?.message || "Could not save staff member.";
        } finally {
            this.state.saving = false;
        }
    }

    async toggleAvailable(row) {
        try {
            await this.orm.call("pawcare.admin.service", "toggle_staff_available", [row.id]);
            this.notification.add(`${row.name} availability updated.`, { type: "success" });
            await this.loadList();
        } catch (err) {
            this.notification.add(err?.data?.message || err?.message || "Action denied.", { type: "danger" });
        }
    }

    async toggleArchive(row) {
        try {
            const res = await this.orm.call("pawcare.admin.service", "archive_or_restore_staff", [row.id]);
            this.notification.add(
                res.active ? `${row.name} restored.` : `${row.name} archived.`,
                { type: res.active ? "success" : "warning" }
            );
            await this.loadList();
        } catch (err) {
            this.notification.add(err?.data?.message || err?.message || "Action denied.", { type: "danger" });
        }
    }

    onRoleDraftChange(userId, ev) {
        this.state.roleDrafts[userId] = ev.target.value;
    }

    async applyUserRole(u) {
        const newRole = this.state.roleDrafts[u.id];
        if (!newRole || newRole === u.role_key) return;
        try {
            await this.orm.call("pawcare.admin.service", "update_user_role", [
                u.id,
                newRole,
                "Changed by " + this.state.user.full_name,
            ]);
            this.notification.add(`Role updated for ${u.login}. Previous sessions invalidated.`, { type: "success" });
            await this.loadList();
        } catch (err) {
            this.notification.add(err?.data?.message || err?.message || "Role update denied.", { type: "danger" });
        }
    }

    async toggleUserActive(u) {
        try {
            const res = await this.orm.call("pawcare.admin.service", "toggle_user_active", [
                u.id,
                "Toggled by " + this.state.user.full_name,
            ]);
            this.notification.add(
                res.active ? `${u.login} activated.` : `${u.login} deactivated & sessions revoked.`,
                { type: res.active ? "success" : "warning" }
            );
            await this.loadList();
        } catch (err) {
            this.notification.add(err?.data?.message || err?.message || "Action denied.", { type: "danger" });
        }
    }
}

registry.category("actions").add("pawcare_dashboard.staff", PawcareStaff);
