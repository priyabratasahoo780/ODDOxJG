/** @odoo-module */

import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { Component, useState, onWillStart } from "@odoo/owl";
import { filterNavForUser } from "./pawcare_rbac";

const IMG_BASE = "/pawcare_dashboard/static/src/img";
const ALLOWED_IMAGE_TYPES = ["image/jpeg", "image/png", "image/gif", "image/webp"];
const MAX_IMAGE_BYTES = 5 * 1024 * 1024;

const NAV_ITEMS = [
    { id: "dashboard", label: "Dashboard", icon: "fa-th-large", clientAction: "pawcare_dashboard.main_dashboard" },
    { id: "parents", label: "Pet Parents", icon: "fa-users", clientAction: "pawcare_dashboard.pet_parents" },
    { id: "pets", label: "Pets", icon: "fa-paw", clientAction: "pawcare_dashboard.pets" },
    { id: "appointments", label: "Appointments", icon: "fa-calendar", clientAction: "pawcare_dashboard.appointments" },
    { id: "consultations", label: "Consultations", icon: "fa-stethoscope", clientAction: "pawcare_dashboard.vet_consultation" },
    { id: "vaccinations", label: "Vaccinations", icon: "fa-eyedropper", clientAction: "pawcare_dashboard.vaccinations" },
    { id: "grooming", label: "Grooming", icon: "fa-scissors", clientAction: "pawcare_dashboard.grooming" },
    { id: "boarding", label: "Boarding & Kennels", icon: "fa-home", active: true },
    { id: "pharmacy", label: "Pharmacy & Inventory", icon: "fa-medkit", clientAction: "pawcare_dashboard.pharmacy" },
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

function addLocalDays(dateStr, days) {
    const parts = String(dateStr || localDateStr()).split("-").map(Number);
    const d = new Date(parts[0], parts[1] - 1, parts[2] || 1);
    d.setDate(d.getDate() + Number(days || 0));
    return localDateStr(d);
}

const EMPTY_BOOKING = (kennelId = "", rate = 900, today = "") => {
    const ci = today || localDateStr();
    return {
        id: null,
        pet_id: "",
        kennel_id: kennelId ? String(kennelId) : "",
        caretaker_id: "",
        check_in_date: ci,
        check_out_date: addLocalDays(ci, 2),
        nightly_rate: rate,
        special_diet: "",
        medication_instructions: "",
        emergency_contact: "",
        notes: "",
        advance_override: false,
        advance_override_reason: "",
        state: "reserved",
    };
};

export class PawcareBoardingUI extends Component {
    static template = "pawcare_dashboard.PawcareBoardingUI";

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");

        this.imgBase = IMG_BASE;
        this.navItems = NAV_ITEMS;

        this.state = useState({
            page: "board", // EXACTLY 3 pages: "board" | "bookings" | "detail"
            loading: true,
            saving: false,
            errorBanner: "",
            meta: {
                today: localDateStr(),
                nightly_rate: 900,
                is_manager: false,
                can_manage_billing: false,
                can_care: false,
                can_health_log: false,
                can_update_kennel: false,
                pets: [],
                kennels: [],
                caretakers: [],
            },

            // Page 1: Kennel Board
            kFilterType: "all",
            kFilterStatus: "all",
            kSearchPet: "",
            boardKpis: { total: 0, occupied: 0, available: 0, reserved: 0, cleaning: 0, maintenance: 0, occupancy_pct: 0 },
            dogKennels: [],
            catKennels: [],
            upcomingCheckouts: [],

            // Page 2: Bookings
            search: "",
            bState: "all",
            bKennelType: "all",
            bSpecies: "all",
            bPayStatus: "all",
            bFrom: "",
            bTo: "",
            sortBy: "check_in_date",
            sortDir: "desc",
            currentPage: 1,
            pageSize: 10,
            bookKpis: { total: 0, boarding: 0, arrivals_today: 0, checkouts_today: 0, upcoming: 0 },
            bookRows: [],
            exportRows: [],
            pagination: { page: 1, page_size: 10, total_records: 0, total_pages: 1 },

            // Page 3: Detail & Care
            detail: null,
            detailTab: "overview", // overview | checklist | feeding | health | photos | timeline
            tasks: [],
            healthLogs: [],
            photos: [],
            timeline: [],
            healthForm: { appetite: "normal", activity_level: "active", behaviour: "", symptoms: "", escalated_to_vet: false },
            photoCaption: "",
            newKennelId: "",

            // Modal
            showBookingModal: false,
            form: EMPTY_BOOKING(),
        });

        onWillStart(async () => {
            this.navItems = await filterNavForUser(this.orm, NAV_ITEMS);
            await this.loadBoard();
        });
    }

    formatINR(v) {
        return "₹" + Math.round(Number(v || 0)).toLocaleString("en-IN");
    }

    petPhoto(row) {
        if (row.pet_has_image && row.pet_id) return `/web/image?model=pawcare.pet&id=${row.pet_id}&field=image_128`;
        return row.pet_species === "cat" || row.kennel_type === "cat" ? `${IMG_BASE}/avatar_cat_persian.jpg` : `${IMG_BASE}/avatar_dog_golden.jpg`;
    }

    boardingPhotoUrl(pid) {
        return `/web/image?model=pawcare.boarding.photo&id=${pid}&field=image`;
    }

    kennelBadgeCls(st) {
        if (st === "available") return "pf-badge-ok";
        if (st === "occupied") return "pf-badge-orange";
        if (st === "reserved") return "pf-badge-warn";
        if (st === "maintenance") return "pf-badge-danger";
        return "pf-badge-muted";
    }

    get estimatedCharges() {
        const f = this.state.form;
        if (!f.check_in_date || !f.check_out_date) return { nights: 0, total: 0, advance: 0 };
        const diff = Math.max(0, Math.round((new Date(f.check_out_date + "T00:00:00") - new Date(f.check_in_date + "T00:00:00")) / 86400000));
        const total = diff * Number(f.nightly_rate || 900);
        return { nights: diff, total, advance: Math.round(total * 0.5) };
    }

    onNavClick(item) {
        if (item.id === "boarding") { this.loadBoard(); return; }
        if (item.clientAction) {
            this.action.doAction({ type: "ir.actions.client", tag: item.clientAction, name: item.label });
            return;
        }
        this.action.doAction({
            type: "ir.actions.act_window", name: item.label, res_model: item.model,
            views: item.viewModes || [[false, "list"], [false, "form"]], domain: item.domain || [], context: item.ctx || {},
        });
    }

    openPetProfile(petId) {
        this.action.doAction({ type: "ir.actions.client", tag: "pawcare_dashboard.pets", name: "Pets", params: { page: "detail", pet_id: Number(petId) } });
    }

    async switchPage(p) {
        if (p === "bookings") await this.loadBookings();
        else await this.loadBoard();
    }

    // ---------- Page 1: Kennel Board ----------
    async loadBoard() {
        this.state.loading = true;
        this.state.errorBanner = "";
        this.state.page = "board";
        try {
            const res = await this.orm.call("pawcare.boarding.service.api", "get_kennel_board", [
                this.state.kFilterType, this.state.kFilterStatus, this.state.kSearchPet,
            ]);
            this.state.boardKpis = res.kpis;
            this.state.dogKennels = res.dog_kennels;
            this.state.catKennels = res.cat_kennels;
            this.state.upcomingCheckouts = res.upcoming_checkouts;
            this.state.meta = res.meta;
        } catch (err) {
            this.state.errorBanner = err.data?.message || err.message || "Failed to load kennel board.";
        } finally {
            this.state.loading = false;
        }
    }

    async setKennelStatus(kennelId, status) {
        if (this.state.saving) return;
        this.state.saving = true;
        try {
            await this.orm.call("pawcare.boarding.service.api", "set_kennel_status", [kennelId, status]);
            this.notification.add(`Kennel marked ${status}.`, { type: "success" });
            await this.loadBoard();
        } catch (err) {
            this.notification.add(err.data?.message || err.message || "Could not update kennel.", { type: "danger" });
        } finally {
            this.state.saving = false;
        }
    }

    // ---------- Page 2: Boarding Bookings ----------
    async loadBookings() {
        this.state.loading = true;
        this.state.errorBanner = "";
        this.state.page = "bookings";
        try {
            const res = await this.orm.call("pawcare.boarding.service.api", "get_bookings_list", [
                this.state.search, this.state.bState, this.state.bKennelType, this.state.bSpecies,
                this.state.bPayStatus, this.state.bFrom, this.state.bTo,
                this.state.sortBy, this.state.sortDir, this.state.currentPage, this.state.pageSize,
            ]);
            this.state.bookKpis = res.kpis;
            this.state.bookRows = res.rows;
            this.state.exportRows = res.export_rows;
            this.state.pagination = res.pagination;
            this.state.currentPage = res.pagination.page;
            this.state.meta = res.meta;
        } catch (err) {
            this.state.errorBanner = err.data?.message || err.message || "Failed to load bookings.";
        } finally {
            this.state.loading = false;
        }
    }

    async onBFilter(key, ev) {
        this.state[key] = ev.target.value;
        this.state.currentPage = 1;
        await this.loadBookings();
    }

    async resetBookingFilters() {
        this.state.search = "";
        this.state.bState = "all";
        this.state.bKennelType = "all";
        this.state.bSpecies = "all";
        this.state.bPayStatus = "all";
        this.state.bFrom = "";
        this.state.bTo = "";
        this.state.currentPage = 1;
        await this.loadBookings();
    }

    async toggleSort(col) {
        if (this.state.sortBy === col) this.state.sortDir = this.state.sortDir === "asc" ? "desc" : "asc";
        else { this.state.sortBy = col; this.state.sortDir = "asc"; }
        await this.loadBookings();
    }

    async goPage(p) {
        if (p < 1 || p > (this.state.pagination.total_pages || 1)) return;
        this.state.currentPage = p;
        await this.loadBookings();
    }

    openNewBooking(kennelId = "") {
        this.state.form = EMPTY_BOOKING(kennelId, this.state.meta.nightly_rate || 900, this.state.meta.today || localDateStr());
        this.state.showBookingModal = true;
    }

    openEditBooking(row) {
        this.state.form = {
            id: row.id,
            pet_id: String(row.pet_id),
            kennel_id: String(row.kennel_id),
            caretaker_id: row.caretaker_id ? String(row.caretaker_id) : "",
            check_in_date: row.check_in_date,
            check_out_date: row.check_out_date,
            nightly_rate: row.nightly_rate,
            special_diet: row.special_diet || "",
            medication_instructions: row.medication_instructions || "",
            emergency_contact: row.emergency_contact || "",
            notes: row.notes || "",
            advance_override: Boolean(row.advance_override),
            advance_override_reason: row.advance_override_reason || "",
            state: row.state,
        };
        this.state.showBookingModal = true;
    }

    async submitBooking() {
        if (this.state.saving) return;
        if (!this.state.form.pet_id || !this.state.form.kennel_id) {
            this.notification.add("Please select a pet and compatible kennel.", { type: "warning" });
            return;
        }
        this.state.saving = true;
        try {
            const res = await this.orm.call("pawcare.boarding.service.api", "save_booking", [this.state.form, this.state.form.id || false]);
            this.state.showBookingModal = false;
            this.notification.add(this.state.form.id ? "Booking updated." : "Boarding reservation created.", { type: "success" });
            await this.openDetail(res.booking.id);
        } catch (err) {
            this.notification.add(err.data?.message || err.message || "Booking conflict or validation error.", { type: "danger" });
        } finally {
            this.state.saving = false;
        }
    }

    async doTransition(bookingId, actionName, reloadDetail = false) {
        if (this.state.saving) return;
        this.state.saving = true;
        try {
            await this.orm.call("pawcare.boarding.service.api", "transition_booking", [bookingId, actionName]);
            this.notification.add(`Booking updated (${actionName.replace("_", " ")}).`, { type: "success" });
            if (reloadDetail) await this.openDetail(bookingId);
            else await this.loadBookings();
        } catch (err) {
            this.notification.add(err.data?.message || err.message || "Transition blocked.", { type: "danger" });
        } finally {
            this.state.saving = false;
        }
    }

    exportCsv() {
        const rows = this.state.exportRows || [];
        if (!rows.length) {
            this.notification.add("No boarding bookings to export.", { type: "warning" });
            return;
        }
        const headers = ["Booking ID", "Pet", "Parent", "Species", "Kennel", "Check-in", "Check-out", "Nights", "Total", "Advance", "Status"];
        const esc = (v) => {
            let s = String(v ?? "");
            if (/^[=+\-@\t\r]/.test(s)) {
                s = `'${s}`;
            }
            return `"${s.replace(/"/g, '""')}"`;
        };
        const lines = [headers.map(esc).join(",")];
        for (const r of rows) {
            lines.push([r.name, r.pet_name, r.partner_name, r.pet_species, r.kennel_name, r.check_in_date, r.check_out_date, r.nights, r.total_amount, r.advance_required, r.state_label].map(esc).join(","));
        }
        const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `pawcare_boarding_${localDateStr()}.csv`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
        this.notification.add(`Exported ${rows.length} boarding bookings.`, { type: "success" });
    }

    // ---------- Page 3: Boarding Details & Care ----------
    async openDetail(bookingId) {
        this.state.loading = true;
        this.state.errorBanner = "";
        this.state.page = "detail";
        try {
            const res = await this.orm.call("pawcare.boarding.service.api", "get_detail_data", [bookingId]);
            this.state.detail = res.booking;
            this.state.tasks = res.tasks;
            this.state.healthLogs = res.health_logs;
            this.state.photos = res.photos;
            this.state.timeline = res.timeline;
            this.state.meta = res.meta;
            this.state.newKennelId = String(res.booking.kennel_id);
        } catch (err) {
            this.state.errorBanner = err.data?.message || err.message || "Could not load boarding details.";
        } finally {
            this.state.loading = false;
        }
    }

    async toggleTask(task, field) {
        if (this.state.saving || !this.state.meta.can_care) return;
        this.state.saving = true;
        try {
            await this.orm.call("pawcare.boarding.service.api", "update_task_field", [task.id, field, !task[field]]);
            await this.openDetail(this.state.detail.id);
        } catch (err) {
            this.notification.add(err.data?.message || err.message || "Could not update care task.", { type: "danger" });
        } finally {
            this.state.saving = false;
        }
    }

    async submitHealthLog() {
        if (this.state.saving || !this.state.detail) return;
        this.state.saving = true;
        try {
            await this.orm.call("pawcare.boarding.service.api", "add_health_log", [this.state.detail.id, this.state.healthForm]);
            this.state.healthForm = { appetite: "normal", activity_level: "active", behaviour: "", symptoms: "", escalated_to_vet: false };
            this.notification.add("Health update recorded.", { type: "success" });
            await this.openDetail(this.state.detail.id);
        } catch (err) {
            this.notification.add(err.data?.message || err.message || "Could not log health update.", { type: "danger" });
        } finally {
            this.state.saving = false;
        }
    }

    async onPhotoUpload(ev) {
        const input = ev.target;
        const file = input.files?.[0];
        if (!file || !this.state.detail) return;
        if (!ALLOWED_IMAGE_TYPES.includes(file.type)) {
            this.notification.add("Only JPEG, PNG, GIF, or WEBP images are allowed.", { type: "danger" });
            input.value = "";
            return;
        }
        if (file.size > MAX_IMAGE_BYTES) {
            this.notification.add("Photo must be under 5 MB.", { type: "danger" });
            input.value = "";
            return;
        }
        const reader = new FileReader();
        reader.onload = async () => {
            this.state.saving = true;
            try {
                await this.orm.call("pawcare.boarding.service.api", "upload_daily_photo", [this.state.detail.id, this.state.photoCaption, reader.result]);
                this.state.photoCaption = "";
                this.notification.add("Daily photo uploaded.", { type: "success" });
                await this.openDetail(this.state.detail.id);
            } catch (err) {
                this.notification.add(err.data?.message || err.message || "Photo upload failed.", { type: "danger" });
            } finally {
                this.state.saving = false;
                input.value = "";
            }
        };
        reader.onerror = () => {
            this.notification.add("Could not read selected file.", { type: "danger" });
            input.value = "";
        };
        reader.readAsDataURL(file);
    }

    async applyChangeKennel() {
        if (this.state.saving || !this.state.newKennelId || Number(this.state.newKennelId) === this.state.detail.kennel_id) return;
        this.state.saving = true;
        try {
            await this.orm.call("pawcare.boarding.service.api", "change_kennel", [this.state.detail.id, Number(this.state.newKennelId)]);
            this.notification.add("Kennel changed successfully.", { type: "success" });
            await this.openDetail(this.state.detail.id);
        } catch (err) {
            this.notification.add(err.data?.message || err.message || "Kennel change blocked.", { type: "danger" });
        } finally {
            this.state.saving = false;
        }
    }

    async generateInvoice() {
        if (this.state.saving || !this.state.detail) return;
        this.state.saving = true;
        try {
            const act = await this.orm.call("pawcare.boarding.service.api", "create_invoice", [this.state.detail.id]);
            this.action.doAction(act);
        } catch (err) {
            this.notification.add(err.data?.message || err.message || "Invoice generation failed.", { type: "danger" });
        } finally {
            this.state.saving = false;
        }
    }
}

registry.category("actions").add("pawcare_dashboard.boarding", PawcareBoardingUI);
