/** @odoo-module */

import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { Component, useState, onWillStart } from "@odoo/owl";

const IMG_BASE = "/pawcare_dashboard/static/src/img";

const NAV_ITEMS = [
    { id: "dashboard", label: "Dashboard", icon: "fa-th-large", clientAction: "pawcare_dashboard.main_dashboard" },
    { id: "parents", label: "Pet Parents", icon: "fa-users", active: true },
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
    { id: "staff", label: "Staff Management", icon: "fa-users", model: "pawcare.staff" },
    { id: "settings", label: "Settings", icon: "fa-cog", model: "res.config.settings", viewModes: [[false, "form"]], ctx: { module: "pawcare_core" } },
];

const EMPTY_FORM = () => ({
    id: null,
    name: "",
    email: "",
    phone: "",
    street: "",
    city: "",
    zip: "",
    emergency_contact_name: "",
    emergency_contact_phone: "",
    pet_parent_notes: "",
    image_1920: null,
    preview_url: "",
    clear_image: false,
});

export class PawcarePetParents extends Component {
    static template = "pawcare_dashboard.PawcarePetParents";

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");

        this.imgBase = IMG_BASE;
        this.navItems = NAV_ITEMS;

        const initPage = this.props?.action?.params?.page || "list";
        const initParentId = this.props?.action?.params?.parent_id || null;

        this.state = useState({
            page: initPage, // "list" | "form" | "detail"
            loading: true,
            saving: false,
            errorMessage: "",

            // Page 1: List
            search: "",
            globalSearch: "",
            filterKey: "all",
            cityFilter: "",
            regDateFrom: "",
            regDateTo: "",
            showDatePop: false,
            cities: [],
            sortBy: "name",
            sortDir: "asc",
            currentPage: 1,
            pageSize: 10,
            selectedIds: [],
            openMenuId: null,
            mobileMenuOpen: false,
            todayLabel: "",
            unreadAlerts: 0,
            user: { id: null, full_name: "Clinic Manager", role_label: "Clinic Manager" },
            kpis: { total_parents: 0, active_parents: 0, active_pct: 0, new_registrations: 0, new_delta_pct: null, total_pets: 0, avg_pets: 0 },
            rows: [],
            pagination: { page: 1, page_size: 10, total_records: 0, total_pages: 1 },
            deleteTarget: null,

            // Page 2: Add / Edit Form
            form: EMPTY_FORM(),
            formErrors: {},
            duplicates: [],
            returnPage: "list",

            // Page 3: Detail View
            detail: null,
            detailTab: "pets", // "pets" | "appointments" | "billing" | "medical" | "communication"
            noteText: "",
            postingNote: false,
        });

        onWillStart(async () => {
            if (initPage === "detail" && initParentId) {
                await this.openDetail(initParentId);
            } else {
                await this.loadList();
            }
        });
    }

    // ---------- Helpers ----------
    formatINR(value) {
        return "₹" + Math.round(Number(value || 0)).toLocaleString("en-IN");
    }

    initials(name) {
        const parts = (name || "P").trim().split(/\s+/);
        return (parts[0][0] + (parts[1]?.[0] || "")).toUpperCase();
    }

    parentAvatarUrl(p) {
        return p.has_image ? `/web/image?model=res.partner&id=${p.id}&field=image_128` : "";
    }

    petAvatarUrl(pet) {
        if (pet.has_image) {
            return `/web/image?model=pawcare.pet&id=${pet.id}&field=image_128`;
        }
        return pet.species === "cat"
            ? `${IMG_BASE}/avatar_cat_persian.jpg`
            : `${IMG_BASE}/avatar_dog_golden.jpg`;
    }

    // ---------- Sidebar Navigation ----------
    onNavClick(item) {
        if (item.id === "parents") {
            this.backToList();
            return;
        }
        if (item.clientAction) {
            this.action.doAction({
                type: "ir.actions.client",
                tag: item.clientAction,
                name: item.label,
            });
            return;
        }
        this.action.doAction({
            type: "ir.actions.act_window",
            name: item.label,
            res_model: item.model,
            views: item.viewModes || [[false, "list"], [false, "form"]],
            domain: item.domain || [],
            context: item.ctx || {},
        });
    }

    // ---------- Page 1: List ----------
    async loadList() {
        this.state.loading = true;
        this.state.errorMessage = "";
        this.state.openMenuId = null;
        try {
            const res = await this.orm.call("pawcare.parents.service", "get_parents_list", [
                this.state.search,
                this.state.filterKey,
                this.state.sortBy,
                this.state.sortDir,
                this.state.currentPage,
                this.state.pageSize,
                this.state.cityFilter,
                this.state.regDateFrom,
                this.state.regDateTo,
            ]);
            this.state.kpis = res.kpis;
            this.state.rows = res.rows;
            this.state.cities = res.cities || [];
            this.state.todayLabel = res.today_label || "";
            this.state.unreadAlerts = res.unread_alerts || 0;
            if (res.user) this.state.user = res.user;
            this.state.pagination = res.pagination;
            this.state.currentPage = res.pagination.page;
            this.state.selectedIds = [];
        } catch (err) {
            this.state.errorMessage = err?.data?.message || err?.message || "Unable to load pet parents.";
        } finally {
            this.state.loading = false;
        }
    }

    get rangeStart() {
        if (!this.state.pagination.total_records) return 0;
        return (this.state.pagination.page - 1) * this.state.pagination.page_size + 1;
    }

    get rangeEnd() {
        return Math.min(this.state.pagination.page * this.state.pagination.page_size, this.state.pagination.total_records);
    }

    get pageNumbers() {
        const cur = this.state.pagination.page || 1;
        const total = this.state.pagination.total_pages || 1;
        if (total <= 5) return Array.from({ length: total }, (_, i) => i + 1);
        const pages = [1];
        for (let p = Math.max(2, cur - 1); p <= Math.min(total - 1, cur + 1); p++) pages.push(p);
        if (total > 1) pages.push(total);
        return [...new Set(pages)];
    }

    get allSelected() {
        return this.state.rows.length > 0 && this.state.selectedIds.length === this.state.rows.length;
    }

    toggleSelectAll() {
        if (this.allSelected) {
            this.state.selectedIds = [];
        } else {
            this.state.selectedIds = this.state.rows.map((r) => r.id);
        }
    }

    toggleSelectRow(id) {
        if (this.state.selectedIds.includes(id)) {
            this.state.selectedIds = this.state.selectedIds.filter((x) => x !== id);
        } else {
            this.state.selectedIds = [...this.state.selectedIds, id];
        }
    }

    toggleRowMenu(id) {
        this.state.openMenuId = this.state.openMenuId === id ? null : id;
    }

    async onStatusChange(ev) {
        this.state.filterKey = ev.target.value;
        this.state.currentPage = 1;
        await this.loadList();
    }

    async onCityChange(ev) {
        this.state.cityFilter = ev.target.value;
        this.state.currentPage = 1;
        await this.loadList();
    }

    async onPageSizeChange(ev) {
        this.state.pageSize = Number(ev.target.value || 10);
        this.state.currentPage = 1;
        await this.loadList();
    }

    async applyDateFilter() {
        this.state.showDatePop = false;
        this.state.currentPage = 1;
        await this.loadList();
    }

    async clearFilters() {
        this.state.search = "";
        this.state.filterKey = "all";
        this.state.cityFilter = "";
        this.state.regDateFrom = "";
        this.state.regDateTo = "";
        this.state.showDatePop = false;
        this.state.currentPage = 1;
        await this.loadList();
    }

    onGlobalSearchEnter(ev) {
        if (ev.key === "Enter") {
            this.state.search = this.state.globalSearch;
            this.state.currentPage = 1;
            this.loadList();
        }
    }

    async restoreParent(row) {
        try {
            const res = await this.orm.call("pawcare.parents.service", "restore_parent", [row.id]);
            this.notification.add(res.message, { type: "success" });
            if (this.state.page === "detail") {
                await this.openDetail(row.id);
            } else {
                await this.loadList();
            }
        } catch (err) {
            this.notification.add(err?.data?.message || err?.message || "Could not restore pet parent.", { type: "danger" });
        }
    }

    async onSearchInput(ev) {
        this.state.search = ev.target.value;
        this.state.currentPage = 1;
        await this.loadList();
    }

    async setFilter(key) {
        this.state.filterKey = key;
        this.state.currentPage = 1;
        await this.loadList();
    }

    async toggleSort(col) {
        if (this.state.sortBy === col) {
            this.state.sortDir = this.state.sortDir === "asc" ? "desc" : "asc";
        } else {
            this.state.sortBy = col;
            this.state.sortDir = "asc";
        }
        await this.loadList();
    }

    async goPage(p) {
        const maxP = this.state.pagination.total_pages || 1;
        if (p < 1 || p > maxP) return;
        this.state.currentPage = p;
        await this.loadList();
    }

    async backToList() {
        this.state.page = "list";
        this.state.deleteTarget = null;
        await this.loadList();
    }

    confirmDelete(row) {
        this.state.deleteTarget = row;
    }

    cancelDelete() {
        this.state.deleteTarget = null;
    }

    async executeDelete() {
        const target = this.state.deleteTarget;
        if (!target) return;
        this.state.deleteTarget = null;
        const res = await this.orm.call("pawcare.parents.service", "delete_parent", [target.id]);
        this.notification.add(res.message, { type: res.archived ? "warning" : "success" });
        await this.loadList();
    }

    // ---------- Page 2: Add / Edit ----------
    openAddForm() {
        this.state.form = EMPTY_FORM();
        this.state.formErrors = {};
        this.state.duplicates = [];
        this.state.returnPage = "list";
        this.state.page = "form";
    }

    openEditForm(row, returnTo = "list") {
        this.state.form = {
            id: row.id,
            name: row.name || "",
            email: row.email || "",
            phone: row.phone || "",
            street: row.street || "",
            city: row.city || "",
            zip: row.zip || "",
            emergency_contact_name: row.emergency_contact_name || "",
            emergency_contact_phone: row.emergency_contact_phone || "",
            pet_parent_notes: row.pet_parent_notes || "",
            image_1920: null,
            preview_url: row.has_image ? `/web/image?model=res.partner&id=${row.id}&field=image_128` : "",
            clear_image: false,
        };
        this.state.formErrors = {};
        this.state.duplicates = [];
        this.state.returnPage = returnTo;
        this.state.page = "form";
    }

    onFileChange(ev) {
        const file = ev.target.files?.[0];
        if (!file) return;
        if (file.size > 4 * 1024 * 1024) {
            this.state.formErrors.image = "Photo must be under 4 MB.";
            return;
        }
        const reader = new FileReader();
        reader.onload = () => {
            this.state.form.image_1920 = reader.result;
            this.state.form.preview_url = reader.result;
            this.state.form.clear_image = false;
            delete this.state.formErrors.image;
        };
        reader.readAsDataURL(file);
    }

    clearPhoto() {
        this.state.form.image_1920 = null;
        this.state.form.preview_url = "";
        this.state.form.clear_image = true;
    }

    validateForm() {
        const errs = {};
        const f = this.state.form;
        if (!f.name.trim()) {
            errs.name = "Full name is required.";
        }
        if (f.email.trim() && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(f.email.trim())) {
            errs.email = "Enter a valid email address.";
        }
        if (f.phone.trim()) {
            const digits = f.phone.replace(/\D/g, "");
            if (digits.length < 7 || digits.length > 15) {
                errs.phone = "Phone must contain 7 to 15 digits.";
            }
        }
        this.state.formErrors = errs;
        return Object.keys(errs).length === 0;
    }

    async onCheckDuplicate() {
        const f = this.state.form;
        if (!f.email.trim() && !f.phone.trim()) {
            this.state.duplicates = [];
            return;
        }
        this.state.duplicates = await this.orm.call("pawcare.parents.service", "check_duplicate", [
            f.email,
            f.phone,
            f.id || false,
        ]);
    }

    async submitForm(allowDuplicate = false) {
        if (!this.validateForm()) return;
        this.state.saving = true;
        try {
            const payload = { ...this.state.form, allow_duplicate: allowDuplicate };
            const res = await this.orm.call("pawcare.parents.service", "save_parent", [
                payload,
                this.state.form.id || false,
            ]);
            if (!res.ok) {
                this.state.duplicates = res.duplicates || [];
                return;
            }
            this.notification.add(
                this.state.form.id ? "Pet parent updated successfully." : "Pet parent registered successfully.",
                { type: "success" }
            );
            await this.openDetail(res.parent.id);
        } catch (err) {
            this.notification.add(err.message || "Could not save pet parent.", { type: "danger" });
        } finally {
            this.state.saving = false;
        }
    }

    async cancelForm() {
        if (this.state.returnPage === "detail" && this.state.form.id) {
            await this.openDetail(this.state.form.id);
        } else {
            await this.backToList();
        }
    }

    // ---------- Page 3: Detail ----------
    async openDetail(parentId) {
        this.state.loading = true;
        this.state.errorMessage = "";
        this.state.page = "detail";
        this.state.detailTab = "pets";
        try {
            this.state.detail = await this.orm.call("pawcare.parents.service", "get_parent_detail", [parentId]);
        } catch (err) {
            this.state.detail = null;
            this.state.errorMessage = err?.data?.message || err?.message || "Unable to load pet parent details.";
        } finally {
            this.state.loading = false;
        }
    }

    addPetForParent() {
        const parent = this.state.detail?.parent;
        if (!parent) return;
        this.action.doAction({
            type: "ir.actions.client",
            tag: "pawcare_dashboard.pets",
            name: "Add New Pet",
            params: { page: "form", partner_id: parent.id },
        });
    }

    openRecord(resModel, resId) {
        if (resModel === "pawcare.pet") {
            this.action.doAction({
                type: "ir.actions.client",
                tag: "pawcare_dashboard.pets",
                name: "Pet Profiles",
                params: { page: "detail", pet_id: resId },
            });
            return;
        }
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: resModel,
            res_id: resId,
            views: [[false, "form"]],
            target: "current",
        });
    }

    async submitNote() {
        const parentId = this.state.detail?.parent?.id;
        if (!parentId || !this.state.noteText.trim()) return;
        this.state.postingNote = true;
        try {
            await this.orm.call("pawcare.parents.service", "post_parent_note", [parentId, this.state.noteText]);
            this.state.noteText = "";
            this.notification.add("Communication note saved.", { type: "success" });
            this.state.detail = await this.orm.call("pawcare.parents.service", "get_parent_detail", [parentId]);
        } finally {
            this.state.postingNote = false;
        }
    }
}

registry.category("actions").add("pawcare_dashboard.pet_parents", PawcarePetParents);
