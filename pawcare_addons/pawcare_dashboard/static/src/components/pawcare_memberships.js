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
    { id: "memberships", label: "Packages & Memberships", icon: "fa-briefcase", active: true },
    { id: "billing", label: "Billing & Payments", icon: "fa-credit-card", clientAction: "pawcare_dashboard.billing" },
    { id: "enquiries", label: "CRM & Enquiries", icon: "fa-file-text-o", clientAction: "pawcare_dashboard.crm_enquiries" },
    { id: "reports", label: "Reports & Analytics", icon: "fa-bar-chart", clientAction: "pawcare_dashboard.reports" },
    { id: "staff", label: "Staff Management", icon: "fa-users", clientAction: "pawcare_dashboard.staff" },
    { id: "settings", label: "Settings", icon: "fa-cog", clientAction: "pawcare_dashboard.settings" },
];

function localDateStr(d = new Date()) {
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, "0");
    const day = String(d.getDate()).padStart(2, "0");
    return `${y}-${m}-${day}`;
}

const EMPTY_PKG = () => ({
    id: null,
    name: "",
    category: "combined",
    billing_type: "fixed",
    price: 4500,
    duration_days: 180,
    included_consultations: 2,
    included_vaccinations: 0,
    included_deworming: 0,
    included_grooming: 0,
    included_boarding_nights: 0,
    pharmacy_discount_pct: 0,
    allow_duplicate_active: false,
    allow_pause: true,
    max_pause_days: 30,
    usage_limits_note: "",
    terms_conditions: "",
    description: "",
    active: true,
});

export class PawcareMembershipsUI extends Component {
    static template = "pawcare_dashboard.PawcareMembershipsUI";

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");

        this.imgBase = IMG_BASE;
        this.navItems = NAV_ITEMS;

        this.state = useState({
            page: "dashboard", // EXACTLY 2 pages: "dashboard" | "details"
            loading: true,
            saving: false,
            errorBanner: "",

            // Page 1 filters & data
            catFilter: "all",
            statusFilter: "all",
            dateFrom: "",
            dateTo: "",
            dash: null,

            // Page 2 workspace
            selectedPkgId: false,
            search: "",
            wsStatusFilter: "all",
            sortBy: "purchase_date",
            sortDir: "desc",
            currentPage: 1,
            pageSize: 10,
            selectedMemId: false,
            ws: null,

            // Lookups
            lookups: null,

            // Modals
            showPkgModal: false,
            pkgForm: EMPTY_PKG(),

            showAssignModal: false,
            assignForm: { partner_id: "", pet_id: "", package_id: "", start_date: localDateStr(), total_price: "", activate_now: true, create_invoice: true },

            showRedeemModal: false,
            redeemForm: { membership_id: null, membership_ref: "", service_type: "consultation", pet_id: "", staff_name: "", service_date: localDateStr(), notes: "", override: false, override_reason: "" },

            showReasonModal: false,
            reasonMode: "cancel", // "cancel" | "pause" | "renew"
            reasonMemId: null,
            reasonMemRef: "",
            reasonText: "",
            renewStartDate: localDateStr(),
        });

        onWillStart(async () => {
            this.navItems = await filterNavForUser(this.orm, NAV_ITEMS);
            await this.loadDashboard();
        });
    }

    formatINR(v) {
        return "₹" + Math.round(Number(v || 0)).toLocaleString("en-IN");
    }

    catIcon(cat) {
        const m = {
            veterinary: "fa-stethoscope",
            vaccination: "fa-medkit",
            grooming: "fa-scissors",
            wellness: "fa-heartbeat",
            combined: "fa-gift",
        };
        return m[cat] || "fa-id-card-o";
    }

    statusCls(st) {
        if (st === "active" || st === "paid") return "pf-badge-ok";
        if (st === "draft" || st === "paused" || st === "partial" || st === "renewal_due") return "pf-badge-warn";
        if (st === "expired" || st === "cancelled" || st === "unpaid") return "pf-badge-danger";
        return "pf-badge-muted";
    }

    get filteredPets() {
        if (!this.state.lookups) return [];
        const pid = Number(this.state.assignForm.partner_id || 0);
        if (!pid) return this.state.lookups.pets;
        return this.state.lookups.pets.filter((p) => p.parent_id === pid);
    }

    onNavClick(item) {
        if (item.id === "memberships") { this.loadDashboard(); return; }
        if (item.clientAction) {
            this.action.doAction({ type: "ir.actions.client", tag: item.clientAction, name: item.label });
            return;
        }
        this.action.doAction({
            type: "ir.actions.act_window", name: item.label, res_model: item.model,
            views: item.viewModes || [[false, "list"], [false, "form"]], domain: item.domain || [], context: item.ctx || {},
        });
    }

    async ensureLookups() {
        if (!this.state.lookups) {
            this.state.lookups = await this.orm.call("pawcare.membership.service.api", "get_form_lookups", []);
        }
    }

    async loadDashboard() {
        this.state.page = "dashboard";
        this.state.loading = true;
        this.state.errorBanner = "";
        try {
            this.state.dash = await this.orm.call("pawcare.membership.service.api", "get_dashboard_data", [
                this.state.catFilter, this.state.statusFilter, this.state.dateFrom, this.state.dateTo,
            ]);
        } catch (err) {
            this.state.errorBanner = err.data?.message || err.message || "Could not load packages dashboard.";
        } finally {
            this.state.loading = false;
        }
    }

    async onDashFilter(key, ev) {
        this.state[key] = ev.target.value;
        await this.loadDashboard();
    }

    async resetDashFilters() {
        this.state.catFilter = "all";
        this.state.statusFilter = "all";
        this.state.dateFrom = "";
        this.state.dateTo = "";
        await this.loadDashboard();
    }

    async openWorkspace(pkgId = false, memId = false) {
        this.state.page = "details";
        if (pkgId !== false) this.state.selectedPkgId = pkgId;
        if (memId !== false) this.state.selectedMemId = memId;
        this.state.currentPage = 1;
        await this.loadWorkspace();
    }

    async loadWorkspace() {
        this.state.loading = true;
        this.state.errorBanner = "";
        try {
            const res = await this.orm.call("pawcare.membership.service.api", "get_package_workspace", [
                this.state.selectedPkgId || false,
                this.state.search,
                this.state.wsStatusFilter,
                this.state.sortBy,
                this.state.sortDir,
                this.state.currentPage,
                this.state.pageSize,
                this.state.selectedMemId || false,
            ]);
            this.state.ws = res;
            if (res.selected_package) this.state.selectedPkgId = res.selected_package.id;
            if (res.selected_membership) this.state.selectedMemId = res.selected_membership.id;
        } catch (err) {
            this.state.errorBanner = err.data?.message || err.message || "Could not load package details.";
        } finally {
            this.state.loading = false;
        }
    }

    async selectPackagePill(pkgId) {
        this.state.selectedPkgId = pkgId;
        this.state.selectedMemId = false;
        this.state.currentPage = 1;
        await this.loadWorkspace();
    }

    async onWsFilter(key, ev) {
        this.state[key] = ev.target.value;
        this.state.currentPage = 1;
        await this.loadWorkspace();
    }

    async setWsStatus(st) {
        this.state.wsStatusFilter = st;
        this.state.currentPage = 1;
        await this.loadWorkspace();
    }

    async toggleSort(col) {
        if (this.state.sortBy === col) this.state.sortDir = this.state.sortDir === "asc" ? "desc" : "asc";
        else { this.state.sortBy = col; this.state.sortDir = "asc"; }
        await this.loadWorkspace();
    }

    async goPage(p) {
        if (!this.state.ws || p < 1 || p > this.state.ws.pagination.total_pages) return;
        this.state.currentPage = p;
        await this.loadWorkspace();
    }

    async selectMembershipRow(memId) {
        this.state.selectedMemId = memId;
        await this.loadWorkspace();
    }

    // ---------- Package Modal ----------
    openCreatePackage() {
        this.state.pkgForm = EMPTY_PKG();
        this.state.showPkgModal = true;
    }

    openEditPackage(pkg) {
        this.state.pkgForm = {
            id: pkg.id,
            name: pkg.name,
            category: pkg.category,
            billing_type: pkg.billing_type,
            price: pkg.price,
            duration_days: pkg.duration_days,
            included_consultations: pkg.included_consultations,
            included_vaccinations: pkg.included_vaccinations,
            included_deworming: pkg.included_deworming,
            included_grooming: pkg.included_grooming,
            included_boarding_nights: pkg.included_boarding_nights,
            pharmacy_discount_pct: pkg.pharmacy_discount_pct,
            allow_duplicate_active: Boolean(pkg.allow_duplicate_active),
            allow_pause: Boolean(pkg.allow_pause),
            max_pause_days: pkg.max_pause_days,
            usage_limits_note: pkg.usage_limits_note,
            terms_conditions: pkg.terms_conditions,
            description: pkg.description,
            active: Boolean(pkg.active),
        };
        this.state.showPkgModal = true;
    }

    async submitPackage() {
        if (this.state.saving) return;
        if (!String(this.state.pkgForm.name || "").trim()) {
            this.notification.add("Package name is required.", { type: "warning" });
            return;
        }
        this.state.saving = true;
        try {
            const res = await this.orm.call("pawcare.membership.service.api", "save_package", [
                this.state.pkgForm, this.state.pkgForm.id || false,
            ]);
            this.state.showPkgModal = false;
            this.state.lookups = null;
            this.notification.add(this.state.pkgForm.id ? "Package updated." : "Package created.", { type: "success" });
            if (this.state.page === "details") {
                this.state.selectedPkgId = res.package_id;
                await this.loadWorkspace();
            } else {
                await this.loadDashboard();
            }
        } catch (err) {
            this.notification.add(err.data?.message || err.message || "Could not save package.", { type: "danger" });
        } finally {
            this.state.saving = false;
        }
    }

    async togglePackageActive(pkgId) {
        if (this.state.saving) return;
        this.state.saving = true;
        try {
            await this.orm.call("pawcare.membership.service.api", "toggle_package_active", [pkgId]);
            this.state.lookups = null;
            this.notification.add("Package status updated.", { type: "success" });
            if (this.state.page === "details") await this.loadWorkspace();
            else await this.loadDashboard();
        } catch (err) {
            this.notification.add(err.data?.message || err.message || "Permission denied.", { type: "danger" });
        } finally {
            this.state.saving = false;
        }
    }

    // ---------- Assign Membership Modal ----------
    async openAssignModal(pkg = null) {
        try {
            await this.ensureLookups();
        } catch (err) {
            this.notification.add(err.data?.message || err.message || "Permission denied.", { type: "danger" });
            return;
        }
        this.state.assignForm = {
            partner_id: "",
            pet_id: "",
            package_id: pkg ? String(pkg.id) : (this.state.selectedPkgId ? String(this.state.selectedPkgId) : ""),
            start_date: this.state.dash?.today || this.state.ws?.today || localDateStr(),
            total_price: pkg ? pkg.price : "",
            activate_now: true,
            create_invoice: true,
        };
        this.state.showAssignModal = true;
    }

    onAssignPkgChange(ev) {
        const pid = Number(ev.target.value || 0);
        this.state.assignForm.package_id = ev.target.value;
        const found = (this.state.lookups?.packages || []).find((p) => p.id === pid);
        if (found) this.state.assignForm.total_price = found.price;
    }

    async submitAssign() {
        if (this.state.saving) return;
        this.state.saving = true;
        try {
            const res = await this.orm.call("pawcare.membership.service.api", "assign_membership", [this.state.assignForm]);
            this.state.showAssignModal = false;
            this.notification.add(`Membership ${res.name} assigned.`, { type: "success" });
            if (res.invoice_action) {
                this.action.doAction(res.invoice_action);
            } else if (this.state.page === "details") {
                this.state.selectedMemId = res.membership_id;
                await this.loadWorkspace();
            } else {
                await this.loadDashboard();
            }
        } catch (err) {
            this.notification.add(err.data?.message || err.message || "Could not assign membership.", { type: "danger" });
        } finally {
            this.state.saving = false;
        }
    }

    // ---------- Redeem Credit Modal ----------
    openRedeemModal(mem) {
        this.state.redeemForm = {
            membership_id: mem.id,
            membership_ref: mem.name,
            service_type: "consultation",
            pet_id: mem.pet_id ? String(mem.pet_id) : "",
            staff_name: "",
            service_date: this.state.ws?.today || localDateStr(),
            notes: "",
            override: false,
            override_reason: "",
        };
        this.state.showRedeemModal = true;
    }

    async submitRedeem() {
        if (this.state.saving) return;
        this.state.saving = true;
        try {
            await this.orm.call("pawcare.membership.service.api", "redeem_benefit", [
                this.state.redeemForm.membership_id,
                this.state.redeemForm.service_type,
                this.state.redeemForm.pet_id || false,
                this.state.redeemForm.staff_name,
                this.state.redeemForm.notes,
                this.state.redeemForm.override,
                this.state.redeemForm.override_reason,
                this.state.redeemForm.service_date,
            ]);
            this.state.showRedeemModal = false;
            this.notification.add("Service credit redeemed.", { type: "success" });
            await this.loadWorkspace();
        } catch (err) {
            this.notification.add(err.data?.message || err.message || "Redemption blocked.", { type: "danger" });
        } finally {
            this.state.saving = false;
        }
    }

    // ---------- Pause / Cancel / Renew Modal ----------
    openReasonModal(mode, mem) {
        this.state.reasonMode = mode;
        this.state.reasonMemId = mem.id;
        this.state.reasonMemRef = mem.name;
        this.state.reasonText = "";
        this.state.renewStartDate = this.state.ws?.today || this.state.dash?.today || localDateStr();
        this.state.showReasonModal = true;
    }

    async submitReasonAction() {
        if (this.state.saving) return;
        if (this.state.reasonMode === "cancel" && !String(this.state.reasonText || "").trim()) {
            this.notification.add("Please provide a cancellation reason.", { type: "warning" });
            return;
        }
        this.state.saving = true;
        try {
            if (this.state.reasonMode === "pause") {
                await this.orm.call("pawcare.membership.service.api", "pause_membership", [this.state.reasonMemId, this.state.reasonText]);
                this.notification.add("Membership paused.", { type: "success" });
            } else if (this.state.reasonMode === "cancel") {
                await this.orm.call("pawcare.membership.service.api", "cancel_membership", [this.state.reasonMemId, this.state.reasonText]);
                this.notification.add("Membership cancelled.", { type: "success" });
            } else {
                const res = await this.orm.call("pawcare.membership.service.api", "renew_membership", [this.state.reasonMemId, this.state.renewStartDate]);
                this.notification.add(`Renewed into ${res.new_ref}.`, { type: "success" });
                this.state.selectedMemId = res.new_membership_id;
            }
            this.state.showReasonModal = false;
            if (this.state.page === "details") await this.loadWorkspace();
            else await this.loadDashboard();
        } catch (err) {
            this.notification.add(err.data?.message || err.message || "Action failed.", { type: "danger" });
        } finally {
            this.state.saving = false;
        }
    }

    async resumeMembership(memId) {
        if (this.state.saving) return;
        this.state.saving = true;
        try {
            await this.orm.call("pawcare.membership.service.api", "resume_membership", [memId]);
            this.notification.add("Membership resumed.", { type: "success" });
            await this.loadWorkspace();
        } catch (err) {
            this.notification.add(err.data?.message || err.message || "Could not resume.", { type: "danger" });
        } finally {
            this.state.saving = false;
        }
    }

    async openInvoice(memId) {
        if (this.state.saving) return;
        this.state.saving = true;
        try {
            const act = await this.orm.call("pawcare.membership.service.api", "create_or_open_invoice", [memId]);
            this.action.doAction(act);
        } catch (err) {
            this.notification.add(err.data?.message || err.message || "Invoice action failed.", { type: "danger" });
        } finally {
            this.state.saving = false;
        }
    }
}

registry.category("actions").add("pawcare_dashboard.memberships", PawcareMembershipsUI);
