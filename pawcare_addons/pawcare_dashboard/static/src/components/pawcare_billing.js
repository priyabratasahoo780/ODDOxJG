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
    { id: "billing", label: "Billing & Payments", icon: "fa-credit-card", active: true },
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

const EMPTY_LINE = () => ({ product_id: "", description: "", quantity: 1, price_unit: 0, discount: 0, tax_id: "" });

const EMPTY_INV = (today = "") => {
    const dt = today || localDateStr();
    return {
        id: null,
        partner_id: "",
        pet_id: "",
        service_type: "consultation",
        source_ref: "",
        invoice_date: dt,
        due_date: dt,
        notes: "",
        lines: [EMPTY_LINE()],
    };
};

export class PawcareBillingUI extends Component {
    static template = "pawcare_dashboard.PawcareBillingUI";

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

            // Page 1 filters & state
            period: "monthly",
            search: "",
            statusFilter: "all",
            methodFilter: "all",
            dateFrom: "",
            dateTo: "",
            sortBy: "invoice_date",
            sortDir: "desc",
            currentPage: 1,
            pageSize: 10,
            dash: null,

            // Page 2 detail state
            selectedMoveId: false,
            detail: null,

            // Lookups
            lookups: null,

            // Modals
            showInvModal: false,
            invForm: EMPTY_INV(),

            showPayModal: false,
            payTargetMove: null,
            payForm: { amount: 0, payment_date: localDateStr(), journal_id: "", method: "upi", tx_ref: "", notes: "" },

            showRefundModal: false,
            refundReason: "",
        });

        onWillStart(async () => {
            this.navItems = await filterNavForUser(this.orm, NAV_ITEMS);
            await this.loadDashboard();
        });
    }

    formatINR(v) {
        return "₹" + Math.round(Number(v || 0)).toLocaleString("en-IN");
    }

    statusBadgeCls(st) {
        if (st === "paid") return "pf-badge-ok";
        if (st === "partial" || st === "draft" || st === "posted") return "pf-badge-warn";
        if (st === "overdue" || st === "cancelled" || st === "credit_note") return "pf-badge-danger";
        return "pf-badge-muted";
    }

    get filteredPets() {
        if (!this.state.lookups) return [];
        const pid = Number(this.state.invForm.partner_id || 0);
        if (!pid) return this.state.lookups.pets;
        return this.state.lookups.pets.filter((p) => p.parent_id === pid);
    }

    onNavClick(item) {
        if (item.id === "billing") { this.loadDashboard(); return; }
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
            this.state.lookups = await this.orm.call("pawcare.billing.service.api", "get_form_lookups", []);
        }
    }

    async loadDashboard() {
        this.state.page = "dashboard";
        this.state.loading = true;
        this.state.errorBanner = "";
        try {
            this.state.dash = await this.orm.call("pawcare.billing.service.api", "get_dashboard_data", [
                this.state.period, this.state.search, this.state.statusFilter,
                this.state.methodFilter, this.state.dateFrom, this.state.dateTo,
                this.state.sortBy, this.state.sortDir, this.state.currentPage, this.state.pageSize,
            ]);
        } catch (err) {
            this.state.errorBanner = err.data?.message || err.message || "Could not load billing dashboard.";
        } finally {
            this.state.loading = false;
        }
    }

    async setPeriod(p) {
        this.state.period = p;
        await this.loadDashboard();
    }

    async onDashFilter(key, ev) {
        this.state[key] = ev.target.value;
        this.state.currentPage = 1;
        await this.loadDashboard();
    }

    async resetDashFilters() {
        this.state.search = "";
        this.state.statusFilter = "all";
        this.state.methodFilter = "all";
        this.state.dateFrom = "";
        this.state.dateTo = "";
        this.state.currentPage = 1;
        await this.loadDashboard();
    }

    async viewOverdueOnly() {
        this.state.statusFilter = "overdue";
        this.state.currentPage = 1;
        await this.loadDashboard();
    }

    async toggleSort(col) {
        if (this.state.sortBy === col) this.state.sortDir = this.state.sortDir === "asc" ? "desc" : "asc";
        else { this.state.sortBy = col; this.state.sortDir = "asc"; }
        await this.loadDashboard();
    }

    async goPage(p) {
        if (!this.state.dash || p < 1 || p > this.state.dash.pagination.total_pages) return;
        this.state.currentPage = p;
        await this.loadDashboard();
    }

    async downloadReport() {
        try {
            const csvText = await this.orm.call("pawcare.billing.service.api", "export_report_csv", [
                this.state.dateFrom, this.state.dateTo, this.state.statusFilter,
            ]);
            const blob = new Blob([csvText], { type: "text/csv;charset=utf-8;" });
            const url = URL.createObjectURL(blob);
            const a = document.createElement("a");
            a.href = url;
            a.download = `pawcare_billing_report_${localDateStr()}.csv`;
            a.click();
            URL.revokeObjectURL(url);
            this.notification.add("Billing CSV report downloaded.", { type: "success" });
        } catch (err) {
            this.notification.add(err.data?.message || err.message || "Export failed.", { type: "danger" });
        }
    }

    // ---------- Page 2: Details ----------
    async openInvoiceDetail(moveId = false) {
        this.state.page = "details";
        if (moveId !== false) this.state.selectedMoveId = moveId;
        this.state.loading = true;
        this.state.errorBanner = "";
        try {
            this.state.detail = await this.orm.call("pawcare.billing.service.api", "get_invoice_details", [
                this.state.selectedMoveId || false,
            ]);
            if (this.state.detail.invoice) this.state.selectedMoveId = this.state.detail.invoice.id;
        } catch (err) {
            this.state.errorBanner = err.message || "Could not load invoice details.";
        } finally {
            this.state.loading = false;
        }
    }

    async onSelectInvoiceDropdown(ev) {
        const id = Number(ev.target.value || 0);
        if (id) await this.openInvoiceDetail(id);
    }

    // ---------- Create / Edit Draft Invoice Modal ----------
    async openCreateInvoice() {
        try {
            await this.ensureLookups();
        } catch (err) {
            this.notification.add(err.data?.message || err.message || "Permission denied.", { type: "danger" });
            return;
        }
        this.state.invForm = EMPTY_INV(this.state.dash?.today || this.state.detail?.today || localDateStr());
        this.state.showInvModal = true;
    }

    async openEditDraft() {
        if (!this.state.detail || !this.state.detail.invoice) return;
        await this.ensureLookups();
        const inv = this.state.detail.invoice;
        this.state.invForm = {
            id: inv.id,
            partner_id: String(inv.partner_id || ""),
            pet_id: inv.pet_id ? String(inv.pet_id) : "",
            service_type: inv.service_type || "other",
            source_ref: inv.source_ref || "",
            invoice_date: inv.invoice_date,
            due_date: inv.due_date,
            notes: inv.notes || "",
            lines: this.state.detail.lines.map((l) => ({
                product_id: l.product_id ? String(l.product_id) : "",
                description: l.description,
                quantity: l.quantity,
                price_unit: l.price_unit,
                discount: l.discount,
                tax_id: l.tax_ids && l.tax_ids.length ? String(l.tax_ids[0]) : "",
            })),
        };
        if (!this.state.invForm.lines.length) this.state.invForm.lines = [EMPTY_LINE()];
        this.state.showInvModal = true;
    }

    onLineProductChange(ln, ev) {
        const pid = Number(ev.target.value || 0);
        ln.product_id = ev.target.value;
        const found = (this.state.lookups?.products || []).find((p) => p.id === pid);
        if (found) {
            ln.description = found.name;
            ln.price_unit = found.price;
            ln.tax_id = found.tax_ids && found.tax_ids.length ? String(found.tax_ids[0]) : "";
        }
    }

    addInvoiceLine() {
        this.state.invForm.lines.push(EMPTY_LINE());
    }

    removeInvoiceLine(idx) {
        if (this.state.invForm.lines.length > 1) this.state.invForm.lines.splice(idx, 1);
    }

    async submitInvoice() {
        if (this.state.saving) return;
        this.state.saving = true;
        try {
            const res = await this.orm.call("pawcare.billing.service.api", "save_invoice", [
                this.state.invForm, this.state.invForm.id || false,
            ]);
            this.state.showInvModal = false;
            this.notification.add(this.state.invForm.id ? "Draft invoice updated." : "Draft invoice created.", { type: "success" });
            await this.openInvoiceDetail(res.move_id);
        } catch (err) {
            this.notification.add(err.data?.message || err.message || "Could not save invoice.", { type: "danger" });
        } finally {
            this.state.saving = false;
        }
    }

    async postInvoice(moveId) {
        if (this.state.saving) return;
        this.state.saving = true;
        try {
            const res = await this.orm.call("pawcare.billing.service.api", "post_invoice", [moveId]);
            this.notification.add(`Invoice ${res.name} posted.`, { type: "success" });
            if (this.state.page === "details") await this.openInvoiceDetail(moveId);
            else await this.loadDashboard();
        } catch (err) {
            this.notification.add(err.data?.message || err.message || "Could not post invoice.", { type: "danger" });
        } finally {
            this.state.saving = false;
        }
    }

    async cancelInvoice(moveId) {
        if (this.state.saving) return;
        this.state.saving = true;
        try {
            await this.orm.call("pawcare.billing.service.api", "cancel_invoice", [moveId]);
            this.notification.add("Invoice cancelled.", { type: "success" });
            await this.openInvoiceDetail(moveId);
        } catch (err) {
            this.notification.add(err.data?.message || err.message || "Could not cancel invoice.", { type: "danger" });
        } finally {
            this.state.saving = false;
        }
    }

    // ---------- Payment Modal ----------
    async openPayModal(inv = null) {
        try {
            await this.ensureLookups();
        } catch (err) {
            this.notification.add(err.data?.message || err.message || "Permission denied.", { type: "danger" });
            return;
        }
        const target = inv || (this.state.detail ? this.state.detail.invoice : null);
        if (!target || target.state !== "posted" || target.amount_residual <= 0) {
            this.notification.add("Select a posted invoice with an open balance to record payment.", { type: "warning" });
            return;
        }
        const defaultJ = (this.state.lookups?.journals || [])[0];
        this.state.payTargetMove = target;
        this.state.payForm = {
            amount: target.amount_residual,
            payment_date: this.state.dash?.today || this.state.detail?.today || localDateStr(),
            journal_id: defaultJ ? String(defaultJ.id) : "",
            method: defaultJ && defaultJ.type === "cash" ? "cash" : "upi",
            tx_ref: "",
            notes: "",
        };
        this.state.showPayModal = true;
    }

    async submitPayment() {
        if (this.state.saving) return;
        this.state.saving = true;
        try {
            await this.orm.call("pawcare.billing.service.api", "record_payment", [
                this.state.payTargetMove.id, this.state.payForm,
            ]);
            this.state.showPayModal = false;
            this.notification.add("Payment recorded and reconciled.", { type: "success" });
            if (this.state.page === "details") await this.openInvoiceDetail(this.state.payTargetMove.id);
            else await this.loadDashboard();
        } catch (err) {
            this.notification.add(err.data?.message || err.message || "Payment failed.", { type: "danger" });
        } finally {
            this.state.saving = false;
        }
    }

    // ---------- Credit Note / Refund Modal ----------
    openRefundModal() {
        this.state.refundReason = "";
        this.state.showRefundModal = true;
    }

    async submitRefund() {
        if (this.state.saving || !this.state.detail || !this.state.detail.invoice) return;
        this.state.saving = true;
        try {
            const res = await this.orm.call("pawcare.billing.service.api", "create_credit_note", [
                this.state.detail.invoice.id, this.state.refundReason,
            ]);
            this.state.showRefundModal = false;
            this.notification.add(`Credit note ${res.refund_name} created.`, { type: "success" });
            await this.openInvoiceDetail(this.state.detail.invoice.id);
        } catch (err) {
            this.notification.add(err.data?.message || err.message || "Could not create credit note.", { type: "danger" });
        } finally {
            this.state.saving = false;
        }
    }

    async printPdf(moveId) {
        try {
            const act = await this.orm.call("pawcare.billing.service.api", "get_pdf_action", [moveId]);
            this.action.doAction(act);
        } catch (err) {
            this.notification.add(err.data?.message || err.message || "Could not generate invoice PDF.", { type: "danger" });
        }
    }

    async sendInvoice(moveId) {
        try {
            const act = await this.orm.call("pawcare.billing.service.api", "send_invoice_action", [moveId]);
            this.action.doAction(act);
        } catch (err) {
            this.notification.add(err.data?.message || err.message || "Could not open email composer.", { type: "danger" });
        }
    }
}

registry.category("actions").add("pawcare_dashboard.billing", PawcareBillingUI);
