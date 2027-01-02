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
    { id: "reports", label: "Reports & Analytics", icon: "fa-bar-chart", active: true },
    { id: "staff", label: "Staff Management", icon: "fa-users", clientAction: "pawcare_dashboard.staff" },
    { id: "settings", label: "Settings", icon: "fa-cog", clientAction: "pawcare_dashboard.settings" },
];

const CATEGORIES = [
    { id: "financial", label: "Financial" },
    { id: "clinical", label: "Appointments & Vet" },
    { id: "customers", label: "Customers & Pets" },
    { id: "services", label: "Grooming & Boarding" },
    { id: "pharmacy", label: "Pharmacy & Stock" },
    { id: "memberships", label: "Packages & Memberships" },
];

export class PawcareReportsUI extends Component {
    static template = "pawcare_dashboard.PawcareReportsUI";

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");

        this.imgBase = IMG_BASE;
        this.navItems = NAV_ITEMS;
        this.categories = CATEGORIES;

        this.state = useState({
            page: "dashboard", // EXACTLY 2 pages: "dashboard" | "center"
            loading: true,
            exporting: false,
            errorBanner: "",

            // Shared date range filters
            preset: "month", // today | week | month | quarter | year | custom
            dateFrom: "",
            dateTo: "",

            // Page 1 data
            dash: null,

            // Page 2 Report Center
            catalog: [],
            activeCat: "financial",
            catalogSearch: "",
            selectedKey: "revenue_summary",
            tableSearch: "",
            currentPage: 1,
            pageSize: 15,
            report: null,
        });

        onWillStart(async () => {
            this.navItems = await filterNavForUser(this.orm, NAV_ITEMS);
            try {
                const cat = await this.orm.call("pawcare.reports.service.api", "get_catalog", []);
                this.state.catalog = cat.reports || [];
                if (this.state.catalog.length) {
                    this.state.selectedKey = this.state.catalog[0].key;
                    this.state.activeCat = this.state.catalog[0].cat;
                }
                await this.loadDashboard();
            } catch (err) {
                this.state.errorBanner = err.data?.message || err.message || "You are not authorized to access Reports & Analytics.";
                this.state.loading = false;
            }
        });
    }

    formatINR(v) {
        return "₹" + Math.round(Number(v || 0)).toLocaleString("en-IN");
    }

    get visibleReports() {
        const q = (this.state.catalogSearch || "").trim().toLowerCase();
        return this.state.catalog.filter((r) => {
            if (q) return r.label.toLowerCase().includes(q);
            return r.cat === this.state.activeCat;
        });
    }

    get totalEntries() {
        if (!this.state.report || !this.state.report.totals) return [];
        return Object.entries(this.state.report.totals);
    }

    onNavClick(item) {
        if (item.id === "reports") { this.loadDashboard(); return; }
        if (item.clientAction) {
            this.action.doAction({ type: "ir.actions.client", tag: item.clientAction, name: item.label });
            return;
        }
        this.action.doAction({
            type: "ir.actions.act_window", name: item.label, res_model: item.model,
            views: item.viewModes || [[false, "list"], [false, "form"]], domain: item.domain || [], context: item.ctx || {},
        });
    }

    openAction(tag) {
        this.action.doAction({ type: "ir.actions.client", tag });
    }

    async setPreset(p) {
        this.state.preset = p;
        if (p !== "custom") {
            if (this.state.page === "dashboard") await this.loadDashboard();
            else await this.loadReport();
        }
    }

    async applyCustomDates() {
        if (this.state.preset === "custom" && this.state.dateFrom && this.state.dateTo) {
            if (this.state.page === "dashboard") await this.loadDashboard();
            else await this.loadReport();
        }
    }

    async loadDashboard() {
        this.state.page = "dashboard";
        this.state.loading = true;
        this.state.errorBanner = "";
        try {
            this.state.dash = await this.orm.call("pawcare.reports.service.api", "get_analytics_dashboard", [
                this.state.preset, this.state.dateFrom, this.state.dateTo,
            ]);
        } catch (err) {
            this.state.errorBanner = err.data?.message || err.message || "Could not load analytics dashboard.";
        } finally {
            this.state.loading = false;
        }
    }

    async openCenter(reportKey = null) {
        this.state.page = "center";
        if (reportKey) this.state.selectedKey = reportKey;
        this.state.currentPage = 1;
        await this.loadReport();
    }

    async selectCategory(catId) {
        this.state.activeCat = catId;
        this.state.catalogSearch = "";
        const first = this.state.catalog.find((r) => r.cat === catId);
        if (first) {
            this.state.selectedKey = first.key;
            this.state.currentPage = 1;
            await this.loadReport();
        }
    }

    async selectReport(key) {
        this.state.selectedKey = key;
        this.state.currentPage = 1;
        await this.loadReport();
    }

    async onTableSearch(ev) {
        this.state.tableSearch = ev.target.value;
        this.state.currentPage = 1;
        await this.loadReport();
    }

    async goPage(p) {
        if (!this.state.report || p < 1 || p > this.state.report.pagination.total_pages) return;
        this.state.currentPage = p;
        await this.loadReport();
    }

    async loadReport() {
        this.state.loading = true;
        this.state.errorBanner = "";
        try {
            this.state.report = await this.orm.call("pawcare.reports.service.api", "get_detailed_report", [
                this.state.selectedKey, this.state.preset, this.state.dateFrom, this.state.dateTo,
                this.state.tableSearch, this.state.currentPage, this.state.pageSize,
            ]);
        } catch (err) {
            this.state.report = null;
            this.state.errorBanner = err.data?.message || err.message || "Could not load report.";
        } finally {
            this.state.loading = false;
        }
    }

    async exportReport(fmt) {
        this.state.exporting = true;
        try {
            const res = await this.orm.call("pawcare.reports.service.api", "export_report", [
                this.state.selectedKey, fmt, this.state.preset, this.state.dateFrom, this.state.dateTo, this.state.tableSearch,
            ]);
            const bin = atob(res.content_b64);
            const bytes = new Uint8Array(bin.length);
            for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
            const blob = new Blob([bytes], { type: res.mimetype });
            const url = URL.createObjectURL(blob);
            const a = document.createElement("a");
            a.href = url;
            a.download = res.filename;
            a.click();
            URL.revokeObjectURL(url);
            this.notification.add(`Exported ${res.filename}`, { type: "success" });
        } catch (err) {
            this.notification.add(err.data?.message || err.message || "Export failed.", { type: "danger" });
        } finally {
            this.state.exporting = false;
        }
    }

    printReport() {
        window.print();
    }
}

registry.category("actions").add("pawcare_dashboard.reports", PawcareReportsUI);
