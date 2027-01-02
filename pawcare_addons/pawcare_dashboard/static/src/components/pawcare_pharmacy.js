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
    { id: "pharmacy", label: "Pharmacy & Inventory", icon: "fa-medkit", active: true },
    { id: "memberships", label: "Packages & Memberships", icon: "fa-briefcase", clientAction: "pawcare_dashboard.memberships" },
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

const EMPTY_PROD = () => ({
    id: null,
    name: "",
    sku: "",
    barcode: "",
    category: "medicine",
    list_price: "",
    standard_price: "",
    reorder_level: 5,
    tracking: "lot",
    use_expiry: true,
    requires_prescription: false,
    manufacturer: "",
    composition: "",
    storage_instructions: "",
    description: "",
    active: true,
});

export class PawcarePharmacyUI extends Component {
    static template = "pawcare_dashboard.PawcarePharmacyUI";

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");

        this.imgBase = IMG_BASE;
        this.navItems = NAV_ITEMS;

        this.state = useState({
            page: "overview", // EXACTLY 3 pages: "overview" | "products" | "stock"
            loading: true,
            saving: false,
            errorBanner: "",
            canManageStock: false,

            // Page 1: Dashboard
            dash: null,

            // Page 2: Products
            search: "",
            catFilter: "all",
            statusFilter: "active",
            sortBy: "name",
            sortDir: "asc",
            currentPage: 1,
            pageSize: 10,
            prodRows: [],
            pagination: { page: 1, page_size: 10, total_records: 0, total_pages: 1 },

            // Page 3: Stock & PO
            stockTab: "batches", // batches | moves | po | expiry
            stockData: null,

            // Modals
            showProdModal: false,
            prodForm: EMPTY_PROD(),
            showAdjModal: false,
            adjForm: { product_id: "", new_qty: 0, lot_name: "", expiry_date: "", reason: "" },
            showPoModal: false,
            poForm: { supplier_id: "", date_planned: localDateStr(), lines: [{ product_id: "", qty: 10, price: "" }] },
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
        if (st === "in_stock" || st === "done" || st === "purchase") return "pf-badge-ok";
        if (st === "out_of_stock" || st === "expired" || st === "cancel") return "pf-badge-danger";
        if (st === "low_stock" || st === "expiring" || st === "draft") return "pf-badge-warn";
        return "pf-badge-muted";
    }

    get expiryAlertsRows() {
        return (this.state.stockData?.stock_rows || []).filter((x) => x.exp_status !== "ok");
    }

    onNavClick(item) {
        if (item.id === "pharmacy") { this.loadDashboard(); return; }
        if (item.clientAction) {
            this.action.doAction({ type: "ir.actions.client", tag: item.clientAction, name: item.label });
            return;
        }
        this.action.doAction({
            type: "ir.actions.act_window", name: item.label, res_model: item.model,
            views: item.viewModes || [[false, "list"], [false, "form"]], domain: item.domain || [], context: item.ctx || {},
        });
    }

    async switchPage(p, subTab = null) {
        this.state.page = p;
        if (subTab) this.state.stockTab = subTab;
        if (p === "products") await this.loadProducts();
        else if (p === "stock") await this.loadStock();
        else await this.loadDashboard();
    }

    async loadDashboard() {
        this.state.loading = true;
        this.state.errorBanner = "";
        this.state.page = "overview";
        try {
            const res = await this.orm.call("pawcare.pharmacy.service.api", "get_dashboard_data", []);
            this.state.dash = res;
            this.state.canManageStock = Boolean(res.can_manage_stock);
        } catch (err) {
            this.state.errorBanner = err.data?.message || err.message || "Could not load pharmacy overview.";
        } finally {
            this.state.loading = false;
        }
    }

    async loadProducts() {
        this.state.loading = true;
        this.state.errorBanner = "";
        try {
            const res = await this.orm.call("pawcare.pharmacy.service.api", "get_products_list", [
                this.state.search, this.state.catFilter, this.state.statusFilter,
                this.state.sortBy, this.state.sortDir, this.state.currentPage, this.state.pageSize,
            ]);
            this.state.prodRows = res.rows;
            this.state.pagination = res.pagination;
            this.state.currentPage = res.pagination.page;
            this.state.canManageStock = Boolean(res.can_manage_stock);
        } catch (err) {
            this.state.errorBanner = err.data?.message || err.message || "Could not load products.";
        } finally {
            this.state.loading = false;
        }
    }

    async onProdFilter(key, ev) {
        this.state[key] = ev.target.value;
        this.state.currentPage = 1;
        await this.loadProducts();
    }

    async resetProdFilters() {
        this.state.search = "";
        this.state.catFilter = "all";
        this.state.statusFilter = "active";
        this.state.currentPage = 1;
        await this.loadProducts();
    }

    async toggleSort(col) {
        if (this.state.sortBy === col) this.state.sortDir = this.state.sortDir === "asc" ? "desc" : "asc";
        else { this.state.sortBy = col; this.state.sortDir = "asc"; }
        await this.loadProducts();
    }

    async goPage(p) {
        if (p < 1 || p > (this.state.pagination.total_pages || 1)) return;
        this.state.currentPage = p;
        await this.loadProducts();
    }

    openAddProduct() {
        this.state.prodForm = EMPTY_PROD();
        this.state.showProdModal = true;
    }

    openEditProduct(row) {
        this.state.prodForm = {
            id: row.id,
            name: row.name,
            sku: row.sku,
            barcode: row.barcode,
            category: row.category,
            list_price: row.list_price,
            standard_price: row.standard_price,
            reorder_level: row.reorder_level,
            tracking: row.tracking,
            use_expiry: Boolean(row.use_expiry),
            requires_prescription: Boolean(row.requires_prescription),
            manufacturer: row.manufacturer,
            composition: row.composition,
            storage_instructions: row.storage_instructions,
            description: row.description,
            active: Boolean(row.active),
        };
        this.state.showProdModal = true;
    }

    async submitProduct() {
        if (this.state.saving) return;
        if (!String(this.state.prodForm.name || "").trim()) {
            this.notification.add("Product name is required.", { type: "warning" });
            return;
        }
        this.state.saving = true;
        try {
            await this.orm.call("pawcare.pharmacy.service.api", "save_product", [this.state.prodForm, this.state.prodForm.id || false]);
            this.state.showProdModal = false;
            this.notification.add(this.state.prodForm.id ? "Product updated." : "Product created.", { type: "success" });
            if (this.state.page === "products") await this.loadProducts();
            else await this.loadDashboard();
        } catch (err) {
            this.notification.add(err.data?.message || err.message || "Validation error.", { type: "danger" });
        } finally {
            this.state.saving = false;
        }
    }

    async toggleArchive(id) {
        if (this.state.saving) return;
        this.state.saving = true;
        try {
            await this.orm.call("pawcare.pharmacy.service.api", "toggle_archive_product", [id]);
            this.notification.add("Product status updated.", { type: "success" });
            await this.loadProducts();
        } catch (err) {
            this.notification.add(err.data?.message || err.message || "Could not update product status.", { type: "danger" });
        } finally {
            this.state.saving = false;
        }
    }

    async loadStock() {
        this.state.loading = true;
        this.state.errorBanner = "";
        try {
            const res = await this.orm.call("pawcare.pharmacy.service.api", "get_stock_and_po_data", []);
            this.state.stockData = res;
            this.state.canManageStock = Boolean(res.can_manage_stock);
        } catch (err) {
            this.state.errorBanner = err.data?.message || err.message || "Could not load stock data.";
        } finally {
            this.state.loading = false;
        }
    }

    async openStockAdj() {
        if (!this.state.stockData) await this.loadStock();
        this.state.adjForm = { product_id: "", new_qty: 0, lot_name: "", expiry_date: "", reason: "" };
        this.state.showAdjModal = true;
    }

    async submitStockAdj() {
        if (this.state.saving) return;
        if (!this.state.adjForm.product_id || !String(this.state.adjForm.reason || "").trim()) {
            this.notification.add("Select a product and enter an adjustment reason.", { type: "warning" });
            return;
        }
        this.state.saving = true;
        try {
            await this.orm.call("pawcare.pharmacy.service.api", "adjust_stock", [
                this.state.adjForm.product_id, this.state.adjForm.new_qty,
                this.state.adjForm.reason, this.state.adjForm.lot_name, this.state.adjForm.expiry_date,
            ]);
            this.state.showAdjModal = false;
            this.notification.add("Stock adjusted successfully.", { type: "success" });
            await this.switchPage("stock", "batches");
        } catch (err) {
            this.notification.add(err.data?.message || err.message || "Stock adjustment failed.", { type: "danger" });
        } finally {
            this.state.saving = false;
        }
    }

    async openPoModal() {
        if (!this.state.stockData) await this.loadStock();
        this.state.poForm = { supplier_id: "", date_planned: localDateStr(), lines: [{ product_id: "", qty: 10, price: "" }] };
        this.state.showPoModal = true;
    }

    addPoLine() {
        this.state.poForm.lines.push({ product_id: "", qty: 5, price: "" });
    }

    removePoLine(idx) {
        if (this.state.poForm.lines.length <= 1) return;
        this.state.poForm.lines.splice(idx, 1);
    }

    async submitPo() {
        if (this.state.saving) return;
        this.state.saving = true;
        try {
            const res = await this.orm.call("pawcare.pharmacy.service.api", "create_purchase_order", [this.state.poForm]);
            this.state.showPoModal = false;
            this.notification.add(`Purchase Order ${res.po_name} created.`, { type: "success" });
            await this.switchPage("stock", "po");
        } catch (err) {
            this.notification.add(err.data?.message || err.message || "Could not create purchase order.", { type: "danger" });
        } finally {
            this.state.saving = false;
        }
    }

    async confirmPo(poId) {
        if (this.state.saving) return;
        this.state.saving = true;
        try {
            await this.orm.call("pawcare.pharmacy.service.api", "confirm_po", [poId]);
            this.notification.add("Purchase Order confirmed.", { type: "success" });
            await this.loadStock();
        } catch (err) {
            this.notification.add(err.data?.message || err.message || "Could not confirm purchase order.", { type: "danger" });
        } finally {
            this.state.saving = false;
        }
    }

    openPoRecord(poId) {
        this.action.doAction({ type: "ir.actions.act_window", res_model: "purchase.order", res_id: poId, views: [[false, "form"]], target: "current" });
    }
}

registry.category("actions").add("pawcare_dashboard.pharmacy", PawcarePharmacyUI);
