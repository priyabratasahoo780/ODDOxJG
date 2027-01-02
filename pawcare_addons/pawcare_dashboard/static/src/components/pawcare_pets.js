/** @odoo-module */

import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { Component, useState, onWillStart } from "@odoo/owl";
import { filterNavForUser } from "./pawcare_rbac";

const IMG_BASE = "/pawcare_dashboard/static/src/img";

const NAV_ITEMS = [
    { id: "dashboard", label: "Dashboard", icon: "fa-th-large", clientAction: "pawcare_dashboard.main_dashboard" },
    { id: "parents", label: "Pet Parents", icon: "fa-users", clientAction: "pawcare_dashboard.pet_parents" },
    { id: "pets", label: "Pets", icon: "fa-paw", active: true },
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
    { id: "settings", label: "Settings", icon: "fa-cog", clientAction: "pawcare_dashboard.settings" },
];

const EMPTY_PET_FORM = () => ({
    id: null,
    name: "",
    species: "dog",
    breed: "",
    gender: "male",
    date_of_birth: "",
    color: "",
    weight: "",
    microchip_number: "",
    partner_id: "",
    blood_group: "",
    health_status: "healthy",
    temperament: "calm",
    is_neutered: false,
    allergies: "",
    medical_conditions: "",
    special_care_instructions: "",
    dietary_requirements: "",
    last_vaccination_date: "",
    next_vaccination_due_date: "",
    registration_date: new Date().toISOString().slice(0, 10),
    notes: "",
    active: true,
    image_1920: null,
    preview_url: "",
    clear_image: false,
});

export class PawcarePets extends Component {
    static template = "pawcare_dashboard.PawcarePets";

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");

        this.imgBase = IMG_BASE;
        this.navItems = NAV_ITEMS;

        const initPage = this.props?.action?.params?.page || "list";
        const initPetId = this.props?.action?.params?.pet_id || null;
        const initPartnerId = this.props?.action?.params?.partner_id || null;

        this.state = useState({
            page: initPage, // EXACTLY 3 pages: "list" | "form" | "detail"
            loading: true,
            saving: false,
            errorBanner: "",

            // Topbar user
            mobileMenuOpen: false,
            userLabel: "Clinic Staff",
            todayLabel: new Date().toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric", year: "numeric" }),

            // Page 1: List
            search: "",
            speciesFilter: "all",
            breedFilter: "all",
            genderFilter: "all",
            ageFilter: "all",
            healthFilter: "all",
            activeFilter: "active",
            sortBy: "name",
            sortDir: "asc",
            currentPage: 1,
            pageSize: 10,
            kpis: { total_pets: 0, dogs: 0, cats: 0, other_pets: 0 },
            breeds: [],
            rows: [],
            exportRows: [],
            pagination: { page: 1, page_size: 10, total_records: 0, total_pages: 1 },
            archiveTarget: null,

            // Page 2: Form
            form: EMPTY_PET_FORM(),
            parentOptions: [],
            parentSearch: "",
            showParentDropdown: false,
            formErrors: {},
            chipDuplicateMsg: "",
            returnPage: "list",

            // Page 3: Detail
            detail: null,
            detailTab: "overview", // overview | medical | vaccinations | appointments | prescriptions | grooming
        });

        onWillStart(async () => {
            this.navItems = await filterNavForUser(this.orm, NAV_ITEMS);
            if (initPage === "detail" && initPetId) {
                await this.openDetail(initPetId);
            } else if (initPage === "form") {
                await this.openAddForm(initPartnerId);
            } else {
                await this.loadList();
            }
        });
    }

    // ---------- Helpers ----------
    petPhotoUrl(pet) {
        if (pet.has_image && pet.id) {
            return `/web/image?model=pawcare.pet&id=${pet.id}&field=image_128`;
        }
        const breed = (pet.breed || "").toLowerCase();
        if (pet.species === "cat") return `${IMG_BASE}/avatar_cat_persian.jpg`;
        if (breed.includes("german")) return `${IMG_BASE}/avatar_dog_gsd.jpg`;
        if (breed.includes("beagle")) return `${IMG_BASE}/avatar_dog_beagle.jpg`;
        return `${IMG_BASE}/avatar_dog_golden.jpg`;
    }

    get selectedParentInfo() {
        const pid = Number(this.state.form.partner_id || 0);
        return this.state.parentOptions.find((p) => p.id === pid) || null;
    }

    get computedAgePreview() {
        const dobStr = this.state.form.date_of_birth;
        if (!dobStr) return "Enter DOB";
        const dob = new Date(dobStr);
        const today = new Date();
        if (isNaN(dob.getTime()) || dob > today) return "Invalid date";
        const days = Math.floor((today - dob) / (1000 * 60 * 60 * 24));
        if (days < 30) return `${days} days`;
        if (days < 365) return `${Math.floor(days / 30)} mo`;
        const yrs = Math.floor(days / 365);
        const mos = Math.floor((days % 365) / 30);
        return mos ? `${yrs} yr ${mos} mo` : `${yrs} yr`;
    }

    get computedVaccinationBadge() {
        const dueStr = this.state.form.next_vaccination_due_date;
        const lastStr = this.state.form.last_vaccination_date;
        if (dueStr) {
            const due = new Date(dueStr);
            const today = new Date();
            today.setHours(0, 0, 0, 0);
            const soon = new Date(today.getTime() + 30 * 86400000);
            if (due < today) return { label: "Overdue", cls: "pf-badge-danger" };
            if (due <= soon) return { label: "Due Soon", cls: "pf-badge-warn" };
            return { label: "Up to Date", cls: "pf-badge-ok" };
        }
        if (lastStr) return { label: "Up to Date", cls: "pf-badge-ok" };
        return { label: "Not Recorded", cls: "pf-badge-muted" };
    }

    healthBadgeClass(status) {
        if (status === "healthy") return "pf-badge-ok";
        if (status === "follow_up") return "pf-badge-warn";
        if (status === "under_treatment") return "pf-badge-orange";
        if (status === "critical") return "pf-badge-danger";
        return "pf-badge-muted";
    }

    // ---------- Sidebar Navigation ----------
    onNavClick(item) {
        if (item.id === "pets") {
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

    openParentProfile(partnerId) {
        if (!partnerId) return;
        this.action.doAction({
            type: "ir.actions.client",
            tag: "pawcare_dashboard.pet_parents",
            name: "Pet Parents",
            params: { page: "detail", parent_id: Number(partnerId) },
        });
    }

    // ---------- Page 1: List ----------
    async loadList() {
        this.state.loading = true;
        this.state.errorBanner = "";
        try {
            const res = await this.orm.call("pawcare.pets.service", "get_pets_list", [
                this.state.search,
                this.state.speciesFilter,
                this.state.breedFilter,
                this.state.genderFilter,
                this.state.ageFilter,
                this.state.healthFilter,
                this.state.activeFilter,
                this.state.sortBy,
                this.state.sortDir,
                this.state.currentPage,
                this.state.pageSize,
            ]);
            this.state.kpis = res.kpis;
            this.state.breeds = res.breeds;
            if (res.user_label) this.state.userLabel = res.user_label;
            this.state.rows = res.rows;
            this.state.exportRows = res.export_rows;
            this.state.pagination = res.pagination;
            this.state.currentPage = res.pagination.page;
        } catch (err) {
            this.state.errorBanner = err.message || "Failed to load pet profiles.";
        } finally {
            this.state.loading = false;
        }
    }

    async onSearchInput(ev) {
        this.state.search = ev.target.value;
        this.state.currentPage = 1;
        await this.loadList();
    }

    async onFilterChange(field, ev) {
        this.state[field] = ev.target.value;
        this.state.currentPage = 1;
        await this.loadList();
    }

    async filterByKpi(species) {
        this.state.speciesFilter = species;
        this.state.activeFilter = "active";
        this.state.currentPage = 1;
        await this.loadList();
    }

    async resetFilters() {
        this.state.search = "";
        this.state.speciesFilter = "all";
        this.state.breedFilter = "all";
        this.state.genderFilter = "all";
        this.state.ageFilter = "all";
        this.state.healthFilter = "all";
        this.state.activeFilter = "active";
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

    exportCsv() {
        const rows = this.state.exportRows || [];
        if (!rows.length) {
            this.notification.add("No pet records to export.", { type: "warning" });
            return;
        }
        const headers = ["Pet ID", "Pet Name", "Species", "Breed", "Gender", "Age", "Weight (kg)", "Microchip", "Pet Parent", "Phone", "Last Visit", "Health Status", "Vaccination Status"];
        const esc = (v) => {
            let s = String(v ?? "");
            if (/^[=+\-@\t\r]/.test(s)) s = "'" + s;
            return `"${s.replace(/"/g, '""')}"`;
        };
        const lines = [headers.join(",")];
        for (const r of rows) {
            lines.push([
                r.code, r.name, r.species_label, r.breed, r.gender_label, r.age_display,
                r.weight, r.microchip_number, r.partner_name, r.partner_phone,
                r.last_visit_date, r.health_status_label, r.vaccination_status_label,
            ].map(esc).join(","));
        }
        const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `pawcare_pets_${new Date().toISOString().slice(0, 10)}.csv`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
        this.notification.add(`Exported ${rows.length} pet profiles to CSV.`, { type: "success" });
    }

    confirmArchive(row) {
        this.state.archiveTarget = row;
    }

    cancelArchive() {
        this.state.archiveTarget = null;
    }

    async executeArchive() {
        const target = this.state.archiveTarget;
        if (!target) return;
        this.state.archiveTarget = null;
        try {
            const res = await this.orm.call("pawcare.pets.service", "toggle_archive_pet", [target.id]);
            this.notification.add(res.message, { type: "success" });
            await this.loadList();
        } catch (err) {
            this.notification.add(err.message || "Could not update pet status.", { type: "danger" });
        }
    }

    async backToList() {
        this.state.page = "list";
        this.state.errorBanner = "";
        await this.loadList();
    }

    // ---------- Page 2: Add / Edit ----------
    async loadParentOptions(search = "") {
        this.state.parentOptions = await this.orm.call("pawcare.pets.service", "get_parent_options", [search]);
    }

    async onParentSearchInput(ev) {
        this.state.parentSearch = ev.target.value;
        this.state.showParentDropdown = true;
        await this.loadParentOptions(this.state.parentSearch);
    }

    openParentDropdown() {
        this.state.showParentDropdown = true;
    }

    closeParentDropdown() {
        setTimeout(() => {
            this.state.showParentDropdown = false;
        }, 180);
    }

    selectParent(parent) {
        this.state.form.partner_id = String(parent.id);
        this.state.parentSearch = parent.name;
        this.state.showParentDropdown = false;
        delete this.state.formErrors.partner_id;
    }

    clearSelectedParent() {
        this.state.form.partner_id = "";
        this.state.parentSearch = "";
        this.state.showParentDropdown = true;
        this.loadParentOptions("");
    }

    async openAddForm(defaultPartnerId = null) {
        await this.loadParentOptions("");
        const form = EMPTY_PET_FORM();
        this.state.parentSearch = "";
        this.state.showParentDropdown = false;
        if (defaultPartnerId) {
            form.partner_id = String(defaultPartnerId);
            const match = this.state.parentOptions.find((p) => p.id === Number(defaultPartnerId));
            if (match) this.state.parentSearch = match.name;
        }
        this.state.form = form;
        this.state.formErrors = {};
        this.state.chipDuplicateMsg = "";
        this.state.errorBanner = "";
        this.state.returnPage = "list";
        this.state.page = "form";
    }

    async openEditForm(row, returnTo = "list") {
        await this.loadParentOptions("");
        this.state.parentSearch = row.partner_name || "";
        this.state.showParentDropdown = false;
        this.state.form = {
            id: row.id,
            name: row.name || "",
            species: row.species || "dog",
            breed: row.breed || "",
            gender: row.gender || "unknown",
            date_of_birth: row.date_of_birth || "",
            color: row.color || "",
            weight: row.weight || "",
            microchip_number: row.microchip_number || "",
            partner_id: row.partner_id ? String(row.partner_id) : "",
            blood_group: row.blood_group || "",
            health_status: row.health_status || "healthy",
            temperament: row.temperament || "calm",
            is_neutered: Boolean(row.is_neutered),
            allergies: row.allergies || "",
            medical_conditions: row.medical_conditions || "",
            special_care_instructions: row.special_care_instructions || "",
            dietary_requirements: row.dietary_requirements || "",
            last_vaccination_date: row.last_vaccination_date || "",
            next_vaccination_due_date: row.next_vaccination_due_date || "",
            registration_date: row.registration_date || new Date().toISOString().slice(0, 10),
            notes: row.notes || "",
            active: row.active !== false,
            image_1920: null,
            preview_url: row.has_image ? `/web/image?model=pawcare.pet&id=${row.id}&field=image_128` : "",
            clear_image: false,
        };
        this.state.formErrors = {};
        this.state.chipDuplicateMsg = "";
        this.state.errorBanner = "";
        this.state.returnPage = returnTo;
        this.state.page = "form";
    }

    onPhotoChange(ev) {
        const file = ev.target.files?.[0];
        if (!file) return;
        const allowed = ["image/jpeg", "image/png", "image/webp", "image/gif"];
        if (!allowed.includes(file.type)) {
            this.state.formErrors.image = "Allowed image formats: JPG, PNG, WebP, or GIF.";
            return;
        }
        if (file.size > 4 * 1024 * 1024) {
            this.state.formErrors.image = "Photo must be smaller than 4 MB.";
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

    async onCheckMicrochip() {
        const chip = (this.state.form.microchip_number || "").trim();
        if (!chip) {
            this.state.chipDuplicateMsg = "";
            return;
        }
        const res = await this.orm.call("pawcare.pets.service", "check_microchip_duplicate", [
            chip,
            this.state.form.id || false,
        ]);
        this.state.chipDuplicateMsg = res.duplicate ? res.message : "";
    }

    validateForm() {
        const errs = {};
        const f = this.state.form;
        const today = new Date().toISOString().slice(0, 10);

        if (!f.name.trim()) errs.name = "Pet name is required.";
        if (!f.species) errs.species = "Species is required.";
        if (!f.partner_id) errs.partner_id = "Please select a Pet Parent.";
        if (f.weight !== "" && (isNaN(Number(f.weight)) || Number(f.weight) <= 0)) {
            errs.weight = "Weight must be a positive number greater than 0.";
        }
        if (f.date_of_birth && f.date_of_birth > today) errs.date_of_birth = "Date of birth cannot be in the future.";
        if (f.last_vaccination_date && f.last_vaccination_date > today) errs.last_vaccination_date = "Last vaccination date cannot be in the future.";
        if (f.last_vaccination_date && f.next_vaccination_due_date && f.next_vaccination_due_date < f.last_vaccination_date) {
            errs.next_vaccination_due_date = "Next due date cannot be earlier than last vaccination date.";
        }
        if (this.state.chipDuplicateMsg) errs.microchip_number = this.state.chipDuplicateMsg;

        this.state.formErrors = errs;
        return Object.keys(errs).length === 0;
    }

    async submitPet() {
        await this.onCheckMicrochip();
        if (!this.validateForm()) return;
        this.state.saving = true;
        this.state.errorBanner = "";
        try {
            const res = await this.orm.call("pawcare.pets.service", "save_pet", [
                this.state.form,
                this.state.form.id || false,
            ]);
            this.notification.add(
                this.state.form.id ? "Pet profile updated successfully." : "New pet registered successfully.",
                { type: "success" }
            );
            await this.openDetail(res.pet.id);
        } catch (err) {
            this.state.errorBanner = err.message || "Could not save pet profile.";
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
    async openDetail(petId) {
        this.state.loading = true;
        this.state.errorBanner = "";
        this.state.page = "detail";
        this.state.detailTab = "overview";
        try {
            this.state.detail = await this.orm.call("pawcare.pets.service", "get_pet_detail", [petId]);
        } catch (err) {
            this.state.errorBanner = err.message || "Failed to load pet profile details.";
        } finally {
            this.state.loading = false;
        }
    }

    bookAppointmentForPet() {
        const pet = this.state.detail?.pet;
        if (!pet) return;
        this.action.doAction({
            type: "ir.actions.act_window",
            name: "Book Appointment",
            res_model: "pawcare.appointment",
            views: [[false, "form"]],
            context: { default_pet_id: pet.id, default_partner_id: pet.partner_id },
            target: "current",
        });
    }

    addMedicalRecordForPet() {
        const pet = this.state.detail?.pet;
        if (!pet) return;
        this.action.doAction({
            type: "ir.actions.act_window",
            name: "Add Medical Record",
            res_model: "pawcare.consultation",
            views: [[false, "form"]],
            context: { default_pet_id: pet.id, default_partner_id: pet.partner_id },
            target: "current",
        });
    }

    openRecord(resModel, resId) {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: resModel,
            res_id: resId,
            views: [[false, "form"]],
            target: "current",
        });
    }
}

registry.category("actions").add("pawcare_dashboard.pets", PawcarePets);
