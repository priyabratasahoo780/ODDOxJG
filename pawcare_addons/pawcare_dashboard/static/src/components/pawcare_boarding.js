/** @odoo-module */

import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { Component, useState, onWillStart } from "@odoo/owl";

const IMG_BASE = "/pawcare_dashboard/static/src/img";

const NAV_ITEMS = [
    { id: "dashboard", label: "Dashboard", icon: "fa-home", clientAction: "pawcare_dashboard.main_dashboard" },
    { id: "parents", label: "Pet Parents", icon: "fa-users", clientAction: "pawcare_dashboard.pet_parents" },
    { id: "pets", label: "Pet Profiles", icon: "fa-paw", clientAction: "pawcare_dashboard.pets" },
    { id: "appointments", label: "Appointments", icon: "fa-calendar", clientAction: "pawcare_dashboard.appointments" },
    { id: "consultations", label: "Veterinary & Consultation", icon: "fa-stethoscope", clientAction: "pawcare_dashboard.vet_consultation" },
    { id: "vaccinations", label: "Vaccination Management", icon: "fa-medkit", clientAction: "pawcare_dashboard.vaccinations" },
    { id: "grooming", label: "Grooming Management", icon: "fa-scissors", clientAction: "pawcare_dashboard.grooming" },
    { id: "boarding", label: "Boarding & Kennels", icon: "fa-bed", active: true },
    { id: "pharmacy", label: "Pharmacy & Inventory", icon: "fa-shopping-bag", clientAction: "pawcare_dashboard.pharmacy" },
    { id: "memberships", label: "Packages & Memberships", icon: "fa-id-card-o", clientAction: "pawcare_dashboard.memberships" },
    { id: "billing", label: "Billing & Payments", icon: "fa-credit-card", clientAction: "pawcare_dashboard.billing" },
    { id: "enquiries", label: "CRM & Enquiries", icon: "fa-comments", clientAction: "pawcare_dashboard.crm_enquiries" },
    { id: "reports", label: "Reports & Analytics", icon: "fa-bar-chart", clientAction: "pawcare_dashboard.reports" },
    { id: "staff", label: "Staff Management", icon: "fa-user-md", model: "pawcare.staff" },
    { id: "settings", label: "Settings", icon: "fa-cog", model: "res.config.settings", viewModes: [[false, "form"]], ctx: { module: "pawcare_core" } },
];

const EMPTY_BOOKING = (kennelId = "", rate = 900) => {
    const today = new Date();
    const out = new Date(today.getTime() + 2 * 86400000);
    return {
        id: null,
        pet_id: "",
        kennel_id: kennelId ? String(kennelId) : "",
        caretaker_id: "",
        check_in_date: today.toISOString().slice(0, 10),
        check_out_date: out.toISOString().slice(0, 10),
        nightly_rate: rate,
        special_diet: "",
        medication_instructions: "",
        emergency_contact: "",
        notes: "",
        advance_override: false,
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
            meta: { nightly_rate: 900, is_manager: false, can_manage_billing: true, pets: [], kennels: [], caretakers: [] },

            // Page 1: Kennel Board
            kFilterType: "all",
            kFilterStatus: "all",
            kSearchPet: "",
            boardKpis: { total: 0, occupied: 0, available: 0, reserved: 0, cleaning: 0, occupancy_pct: 0 },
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
        const diff = Math.max(0, Math.round((new Date(f.check_out_date) - new Date(f.check_in_date)) / 86400000));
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
        this.action.doAction({ type: "ir.actions.client", tag: "pawcare_dashboard.pets", name: "Pet Profiles", params: { page: "detail", pet_id: Number(petId) } });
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
            this.state.errorBanner = err.message || "Failed to load kennel board.";
        } finally {
            this.state.loading = false;
        }
    }

    async setKennelStatus(kennelId, status) {
        try {
            await this.orm.call("pawcare.boarding.service.api", "set_kennel_status", [kennelId, status]);
            this.notification.add(`Kennel marked ${status}.`, { type: "success" });
            await this.loadBoard();
        } catch (err) {
            this.notification.add(err.message || "Could not update kennel.", { type: "danger" });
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
            this.state.errorBanner = err.message || "Failed to load bookings.";
        } finally {
            this.state.loading = false;
        }
    }

    async onBFilter(key, ev) {
        this.state[key] = ev.target.value;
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
        this.state.form = EMPTY_BOOKING(kennelId, this.state.meta.nightly_rate || 900);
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
            state: row.state,
        };
        this.state.showBookingModal = true;
    }

    async submitBooking() {
        this.state.saving = true;
        try {
            const res = await this.orm.call("pawcare.boarding.service.api", "save_booking", [this.state.form, this.state.form.id || false]);
            this.state.showBookingModal = false;
            this.notification.add(this.state.form.id ? "Booking updated." : "Boarding reservation created.", { type: "success" });
            await this.openDetail(res.booking.id);
        } catch (err) {
            this.notification.add(err.message || "Booking conflict or validation error.", { type: "danger" });
        } finally {
            this.state.saving = false;
        }
    }

    async doTransition(bookingId, actionName, reloadDetail = false) {
        try {
            await this.orm.call("pawcare.boarding.service.api", "transition_booking", [bookingId, actionName]);
            this.notification.add(`Booking updated (${actionName}).`, { type: "success" });
            if (reloadDetail) await this.openDetail(bookingId);
            else await this.loadBookings();
        } catch (err) {
            this.notification.add(err.message || "Transition blocked.", { type: "danger" });
        }
    }

    exportCsv() {
        const rows = this.state.exportRows || [];
        if (!rows.length) return;
        const headers = ["Booking ID", "Pet", "Parent", "Species", "Kennel", "Check-in", "Check-out", "Nights", "Total", "Advance", "Status"];
        const esc = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
        const lines = [headers.join(",")];
        for (const r of rows) {
            lines.push([r.name, r.pet_name, r.partner_name, r.pet_species, r.kennel_name, r.check_in_date, r.check_out_date, r.nights, r.total_amount, r.advance_required, r.state_label].map(esc).join(","));
        }
        const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `pawcare_boarding_${new Date().toISOString().slice(0, 10)}.csv`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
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
            this.state.errorBanner = err.message || "Could not load boarding details.";
        } finally {
            this.state.loading = false;
        }
    }

    async toggleTask(task, field) {
        await this.orm.call("pawcare.boarding.service.api", "update_task_field", [task.id, field, !task[field]]);
        await this.openDetail(this.state.detail.id);
    }

    async submitHealthLog() {
        await this.orm.call("pawcare.boarding.service.api", "add_health_log", [this.state.detail.id, this.state.healthForm]);
        this.state.healthForm = { appetite: "normal", activity_level: "active", behaviour: "", symptoms: "", escalated_to_vet: false };
        this.notification.add("Health update recorded.", { type: "success" });
        await this.openDetail(this.state.detail.id);
    }

    async onPhotoUpload(ev) {
        const file = ev.target.files?.[0];
        if (!file || !this.state.detail) return;
        const reader = new FileReader();
        reader.onload = async () => {
            await this.orm.call("pawcare.boarding.service.api", "upload_daily_photo", [this.state.detail.id, this.state.photoCaption, reader.result]);
            this.state.photoCaption = "";
            this.notification.add("Daily photo uploaded.", { type: "success" });
            await this.openDetail(this.state.detail.id);
        };
        reader.readAsDataURL(file);
    }

    async applyChangeKennel() {
        if (!this.state.newKennelId || Number(this.state.newKennelId) === this.state.detail.kennel_id) return;
        try {
            await this.orm.call("pawcare.boarding.service.api", "change_kennel", [this.state.detail.id, Number(this.state.newKennelId)]);
            this.notification.add("Kennel changed successfully.", { type: "success" });
            await this.openDetail(this.state.detail.id);
        } catch (err) {
            this.notification.add(err.message || "Kennel change blocked.", { type: "danger" });
        }
    }

    async generateInvoice() {
        try {
            const act = await this.orm.call("pawcare.boarding.service.api", "create_invoice", [this.state.detail.id]);
            this.action.doAction(act);
        } catch (err) {
            this.notification.add(err.message || "Invoice generation failed.", { type: "danger" });
        }
    }
}

registry.category("actions").add("pawcare_dashboard.boarding", PawcareBoardingUI);
