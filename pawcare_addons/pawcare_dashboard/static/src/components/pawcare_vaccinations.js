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
    { id: "vaccinations", label: "Vaccinations", icon: "fa-eyedropper", active: true },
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

function localTodayStr() {
    const d = new Date();
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, "0");
    const day = String(d.getDate()).padStart(2, "0");
    return `${y}-${m}-${day}`;
}

function addLocalDays(dateStr, days) {
    const parts = String(dateStr || localTodayStr()).split("-").map(Number);
    const d = new Date(parts[0], parts[1] - 1, parts[2]);
    d.setDate(d.getDate() + Number(days || 0));
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, "0");
    const day = String(d.getDate()).padStart(2, "0");
    return `${y}-${m}-${day}`;
}

const EMPTY_VAC_FORM = (completed = false, today = "") => ({
    id: null,
    pet_id: "",
    schedule_id: "",
    vaccine_name: "",
    dose_number: "Dose 1",
    manufacturer: "",
    dosage: "",
    route: "subcutaneous",
    administration_site: "",
    vet_id: "",
    lot_id: "",
    batch_number: "",
    expiry_date: "",
    date_administered: today || localTodayStr(),
    next_due_date: "",
    is_completed: completed,
    notes: "",
});

export class PawcareVaccinations extends Component {
    static template = "pawcare_dashboard.PawcareVaccinations";

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");

        this.imgBase = IMG_BASE;
        this.navItems = NAV_ITEMS;

        const initPage = this.props?.action?.params?.page || "schedule";

        this.state = useState({
            page: initPage, // EXACTLY 2 pages: "schedule" | "records"
            loading: true,
            saving: false,
            errorBanner: "",
            meta: { today: localTodayStr(), can_administer: false, can_schedule: false, pets: [], vets: [], schedules: [], lots: [] },

            // Shared filters
            search: "",
            dateFrom: "",
            dateTo: "",
            species: "all",
            vaccine: "all",
            vetId: "all",
            stateFilter: "all",
            vaccines: [],

            // Page 1: Schedule
            schedKpis: { upcoming: 0, due_today: 0, overdue: 0, completed_month: 0 },
            schedRows: [],

            // Page 2: Records
            recKpis: { total: 0, completed: 0, pending: 0, overdue: 0 },
            recRows: [],
            exportRows: [],
            sortBy: "next_due_date",
            sortDir: "asc",
            currentPage: 1,
            pageSize: 10,
            pagination: { page: 1, page_size: 10, total_records: 0, total_pages: 1 },
            expandedId: null,

            // Modals (in-page)
            showFormModal: false,
            form: EMPTY_VAC_FORM(false),
            selectedLotExpired: false,
            showRescheduleModal: false,
            reschedId: null,
            reschedDate: "",
            showCancelModal: false,
            cancelId: null,
            cancelReason: "",
        });

        onWillStart(async () => {
            this.navItems = await filterNavForUser(this.orm, NAV_ITEMS);
            await this.loadCurrent();
        });
    }

    petPhoto(row) {
        if (row.pet_has_image && row.pet_id) return `/web/image?model=pawcare.pet&id=${row.pet_id}&field=image_128`;
        return row.pet_species === "cat" ? `${IMG_BASE}/avatar_cat_persian.jpg` : `${IMG_BASE}/avatar_dog_golden.jpg`;
    }

    stateBadgeCls(st) {
        if (st === "completed") return "pf-badge-ok";
        if (st === "overdue") return "pf-badge-danger";
        if (st === "due_today") return "pf-badge-warn";
        if (st === "cancelled") return "pf-badge-muted";
        return "pf-badge-orange";
    }

    onNavClick(item) {
        if (item.id === "vaccinations") {
            this.switchPage("schedule");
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
            domain: item.domain || [],
            context: item.ctx || {},
        });
    }

    openPetProfile(petId) {
        this.action.doAction({ type: "ir.actions.client", tag: "pawcare_dashboard.pets", name: "Pets", params: { page: "detail", pet_id: Number(petId) } });
    }

    scheduleAppointmentForPet(row) {
        this.action.doAction({
            type: "ir.actions.act_window",
            name: "Schedule Vaccination Appointment",
            res_model: "pawcare.appointment",
            views: [[false, "form"]],
            context: { default_pet_id: row.pet_id, default_partner_id: row.partner_id, default_service_type: "vaccination", default_reason: row.vaccine_name },
            target: "current",
        });
    }

    async switchPage(p) {
        this.state.page = p;
        this.state.expandedId = null;
        await this.loadCurrent();
    }

    async loadCurrent() {
        if (this.state.page === "records") await this.loadRecords();
        else await this.loadSchedule();
    }

    async filterByState(st) {
        this.state.stateFilter = st;
        this.state.currentPage = 1;
        await this.loadCurrent();
    }

    async loadSchedule() {
        this.state.loading = true;
        this.state.errorBanner = "";
        try {
            const res = await this.orm.call("pawcare.vaccination.service", "get_schedule_data", [
                this.state.search, this.state.dateFrom, this.state.dateTo,
                this.state.species, this.state.vaccine, this.state.vetId, this.state.stateFilter,
            ]);
            this.state.schedKpis = res.kpis;
            this.state.vaccines = res.vaccines;
            this.state.schedRows = res.rows;
            this.state.meta = res.meta;
        } catch (err) {
            this.state.errorBanner = err.data?.message || err.message || "Could not load vaccination schedule.";
        } finally {
            this.state.loading = false;
        }
    }

    async loadRecords() {
        this.state.loading = true;
        this.state.errorBanner = "";
        try {
            const res = await this.orm.call("pawcare.vaccination.service", "get_records_data", [
                this.state.search, this.state.dateFrom, this.state.dateTo,
                this.state.species, this.state.vaccine, this.state.vetId, this.state.stateFilter,
                this.state.sortBy, this.state.sortDir, this.state.currentPage, this.state.pageSize,
            ]);
            this.state.recKpis = res.kpis;
            this.state.vaccines = res.vaccines;
            this.state.recRows = res.rows;
            this.state.exportRows = res.export_rows;
            this.state.pagination = res.pagination;
            this.state.currentPage = res.pagination.page;
            this.state.meta = res.meta;
        } catch (err) {
            this.state.errorBanner = err.data?.message || err.message || "Could not load vaccination records.";
        } finally {
            this.state.loading = false;
        }
    }

    async onFilter(key, ev) {
        this.state[key] = ev.target.value;
        this.state.currentPage = 1;
        await this.loadCurrent();
    }

    async resetFilters() {
        this.state.search = "";
        this.state.dateFrom = "";
        this.state.dateTo = "";
        this.state.species = "all";
        this.state.vaccine = "all";
        this.state.vetId = "all";
        this.state.stateFilter = "all";
        this.state.currentPage = 1;
        await this.loadCurrent();
    }

    async toggleSort(col) {
        if (this.state.sortBy === col) this.state.sortDir = this.state.sortDir === "asc" ? "desc" : "asc";
        else { this.state.sortBy = col; this.state.sortDir = "asc"; }
        await this.loadRecords();
    }

    async goPage(p) {
        if (p < 1 || p > (this.state.pagination.total_pages || 1)) return;
        this.state.currentPage = p;
        await this.loadRecords();
    }

    toggleExpand(id) {
        this.state.expandedId = this.state.expandedId === id ? null : id;
    }

    // ---------- Modals: Add / Edit / Administer / Reschedule / Cancel ----------
    openAddModal(completed = false) {
        const allowComplete = Boolean(completed && this.state.meta.can_administer);
        this.state.form = EMPTY_VAC_FORM(allowComplete, this.state.meta.today || localTodayStr());
        this.state.selectedLotExpired = false;
        this.state.showFormModal = true;
    }

    openEditModal(row, markCompleted = false) {
        const today = this.state.meta.today || localTodayStr();
        this.state.form = {
            id: row.id,
            pet_id: String(row.pet_id),
            schedule_id: row.schedule_id ? String(row.schedule_id) : "",
            vaccine_name: row.vaccine_name || "",
            dose_number: row.dose_number || "Dose 1",
            manufacturer: row.manufacturer || "",
            dosage: row.dosage || "",
            route: row.route || "subcutaneous",
            administration_site: row.administration_site || "",
            vet_id: row.vet_id ? String(row.vet_id) : "",
            lot_id: row.lot_id ? String(row.lot_id) : "",
            batch_number: row.batch_number || "",
            expiry_date: row.expiry_date || "",
            date_administered: row.date_administered || today,
            next_due_date: row.next_due_date || "",
            is_completed: markCompleted && this.state.meta.can_administer ? true : Boolean(row.is_completed),
            notes: row.notes || "",
        };
        const lot = this.state.meta.lots.find((l) => String(l.id) === this.state.form.lot_id);
        this.state.selectedLotExpired = Boolean(lot && lot.is_expired);
        this.state.showFormModal = true;
    }

    onScheduleSelect(ev) {
        const sid = Number(ev.target.value || 0);
        this.state.form.schedule_id = ev.target.value;
        const sc = this.state.meta.schedules.find((s) => s.id === sid);
        if (sc) {
            this.state.form.vaccine_name = sc.name;
            if (this.state.form.date_administered && sc.interval > 0) {
                this.state.form.next_due_date = addLocalDays(this.state.form.date_administered, sc.interval);
            }
        }
    }

    onLotSelect(ev) {
        const lid = Number(ev.target.value || 0);
        this.state.form.lot_id = ev.target.value;
        const lot = this.state.meta.lots.find((l) => l.id === lid);
        if (lot) {
            this.state.form.batch_number = lot.name;
            if (lot.expiry) this.state.form.expiry_date = lot.expiry;
            this.state.selectedLotExpired = Boolean(lot.is_expired);
        } else {
            this.state.selectedLotExpired = false;
        }
    }

    async submitForm() {
        if (this.state.saving) return;
        if (!this.state.form.pet_id) {
            this.notification.add("Please select a pet.", { type: "warning" });
            return;
        }
        if (!String(this.state.form.vaccine_name || "").trim() && !this.state.form.schedule_id) {
            this.notification.add("Vaccine name or protocol is required.", { type: "warning" });
            return;
        }
        this.state.saving = true;
        try {
            await this.orm.call("pawcare.vaccination.service", "save_vaccination", [
                this.state.form,
                this.state.form.id || false,
            ]);
            this.state.showFormModal = false;
            this.notification.add(this.state.form.id ? "Vaccination record updated." : "Vaccination record saved.", { type: "success" });
            await this.loadCurrent();
        } catch (err) {
            this.notification.add(err.data?.message || err.message || "Validation error.", { type: "danger" });
        } finally {
            this.state.saving = false;
        }
    }

    openReschedule(row) {
        this.state.reschedId = row.id;
        this.state.reschedDate = row.next_due_date || this.state.meta.today || localTodayStr();
        this.state.showRescheduleModal = true;
    }

    async submitReschedule() {
        if (this.state.saving || !this.state.reschedDate) return;
        this.state.saving = true;
        try {
            await this.orm.call("pawcare.vaccination.service", "reschedule_due_date", [this.state.reschedId, this.state.reschedDate]);
            this.state.showRescheduleModal = false;
            this.notification.add("Due date rescheduled.", { type: "success" });
            await this.loadCurrent();
        } catch (err) {
            this.notification.add(err.data?.message || err.message || "Could not reschedule due date.", { type: "danger" });
        } finally {
            this.state.saving = false;
        }
    }

    openCancel(row) {
        this.state.cancelId = row.id;
        this.state.cancelReason = "";
        this.state.showCancelModal = true;
    }

    async submitCancel() {
        if (this.state.saving || !this.state.cancelId) return;
        this.state.saving = true;
        try {
            await this.orm.call("pawcare.vaccination.service", "cancel_vaccination", [this.state.cancelId, this.state.cancelReason || ""]);
            this.state.showCancelModal = false;
            this.notification.add("Vaccination schedule cancelled.", { type: "success" });
            await this.loadCurrent();
        } catch (err) {
            this.notification.add(err.data?.message || err.message || "Could not cancel vaccination.", { type: "danger" });
        } finally {
            this.state.saving = false;
        }
    }

    async sendReminder(row) {
        if (this.state.saving) return;
        this.state.saving = true;
        try {
            const res = await this.orm.call("pawcare.vaccination.service", "send_reminder", [row.id]);
            this.notification.add(res.message, { type: res.ok ? "success" : "warning" });
            await this.loadCurrent();
        } catch (err) {
            this.notification.add(err.data?.message || err.message || "Could not send reminder.", { type: "danger" });
        } finally {
            this.state.saving = false;
        }
    }

    exportCsv() {
        const rows = this.state.page === "records" ? this.state.exportRows : this.state.schedRows;
        if (!rows.length) {
            this.notification.add("No vaccination records to export.", { type: "warning" });
            return;
        }
        const headers = ["Record ID", "Pet", "Species", "Parent", "Vaccine", "Dose", "Administered", "Next Due", "Batch", "Expiry", "Vet", "Status"];
        const esc = (v) => {
            let s = String(v ?? "");
            if (/^[=+\-@\t\r]/.test(s)) {
                s = `'${s}`;
            }
            return `"${s.replace(/"/g, '""')}"`;
        };
        const lines = [headers.map(esc).join(",")];
        for (const r of rows) {
            lines.push([r.name, r.pet_name, r.pet_species, r.partner_name, r.vaccine_name, r.dose_number, r.date_administered, r.next_due_date, r.batch_number, r.expiry_date, r.vet_name, r.state_label].map(esc).join(","));
        }
        const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `pawcare_vaccinations_${localTodayStr()}.csv`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
        this.notification.add(`Exported ${rows.length} vaccination records.`, { type: "success" });
    }
}

registry.category("actions").add("pawcare_dashboard.vaccinations", PawcareVaccinations);
