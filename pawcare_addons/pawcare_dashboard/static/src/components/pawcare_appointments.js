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
    { id: "appointments", label: "Appointments", icon: "fa-calendar", active: true },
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

const toLocalISO = (d = new Date()) => {
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, "0");
    const day = String(d.getDate()).padStart(2, "0");
    return `${y}-${m}-${day}`;
};

const HOURS = Array.from({ length: 12 }, (_, i) => String(i + 9).padStart(2, "0") + ":00");

const EMPTY_BOOKING = (dateStr = "", startTime = "10:00") => ({
    id: null,
    name: "New Booking",
    pet_id: "",
    service_type: "consultation",
    staff_id: "",
    room_id: "",
    date_str: dateStr || toLocalISO(),
    start_time: startTime,
    duration_minutes: 20,
    priority: "normal",
    booking_source: "phone",
    state: "confirmed",
    reason: "",
    special_instructions: "",
    notes: "",
    manager_override: false,
});

export class PawcareAppointments extends Component {
    static template = "pawcare_dashboard.PawcareAppointments";

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");

        this.imgBase = IMG_BASE;
        this.navItems = NAV_ITEMS;
        this.hours = HOURS;

        const todayStr = toLocalISO();
        const initPage = this.props?.action?.params?.page || "calendar";
        const initApptId = this.props?.action?.params?.appt_id || null;

        this.state = useState({
            page: initPage, // EXACTLY 3 pages: "calendar" | "list" | "booking"
            loading: true,
            saving: false,
            errorBanner: "",
            resources: { staff: [], rooms: [], pets: [] },

            // Page 1: Calendar
            calView: "week", // "day" | "week" | "month"
            anchorDate: todayStr,
            calEvents: [],
            dailySummary: { total: 0, confirmed: 0, pending: 0, completed: 0, cancelled: 0 },
            calFilters: { service: "all", staff: "all", room: "all", state: "all" },

            // Page 2: List
            search: "",
            listFilters: { dateFrom: "", dateTo: "", service: "all", staff: "all", room: "all", state: "all", priority: "all" },
            sortBy: "start_datetime",
            sortDir: "desc",
            currentPage: 1,
            pageSize: 10,
            kpis: { total: 0, today: 0, confirmed: 0, pending: 0, completed: 0 },
            rows: [],
            exportRows: [],
            pagination: { page: 1, page_size: 10, total_records: 0, total_pages: 1 },

            // Page 3: Booking Details / Form
            form: EMPTY_BOOKING(todayStr),
            messages: [],
            availability: { ok: true, conflicts: [], alternatives: [] },
            returnPage: "calendar",
            formErrors: {},
        });

        onWillStart(async () => {
            this.navItems = await filterNavForUser(this.orm, NAV_ITEMS);
            if (initPage === "booking" && initApptId) {
                await this.openBookingDetail(initApptId);
            } else if (initPage === "booking") {
                await this.openNewBooking(todayStr, "10:00", "calendar");
            } else if (initPage === "list") {
                await this.loadList();
            } else {
                await this.loadCalendar();
            }
        });
    }

    // ---------- Helpers ----------
    petPhotoUrl(row) {
        if (row.pet_has_image && row.pet_id) {
            return `/web/image?model=pawcare.pet&id=${row.pet_id}&field=image_128`;
        }
        return row.pet_species === "cat" ? `${IMG_BASE}/avatar_cat_persian.jpg` : `${IMG_BASE}/avatar_dog_golden.jpg`;
    }

    stateBadgeCls(st) {
        if (st === "completed") return "pf-badge-ok";
        if (st === "cancelled" || st === "no_show") return "pf-badge-danger";
        if (st === "pending") return "pf-badge-warn";
        return "pf-badge-orange";
    }

    get selectedPet() {
        const pid = Number(this.state.form.pet_id || 0);
        return (this.state.resources.pets || []).find((p) => p.id === pid) || null;
    }

    get computedEndTime() {
        const t = this.state.form.start_time || "09:00";
        const [h, m] = t.split(":").map(Number);
        const total = h * 60 + m + Number(this.state.form.duration_minutes || 20);
        const eh = Math.floor(total / 60) % 24;
        const em = total % 60;
        return `${String(eh).padStart(2, "0")}:${String(em).padStart(2, "0")}`;
    }

    get weekDays() {
        const anchor = new Date(this.state.anchorDate + "T00:00:00");
        const dayIdx = (anchor.getDay() + 6) % 7; // Mon=0
        const start = new Date(anchor);
        start.setDate(anchor.getDate() - dayIdx);
        const todayIso = toLocalISO();
        return Array.from({ length: 7 }, (_, i) => {
            const d = new Date(start);
            d.setDate(start.getDate() + i);
            const iso = toLocalISO(d);
            return {
                iso,
                label: d.toLocaleDateString("en-US", { weekday: "short", day: "numeric" }),
                isToday: iso === todayIso,
            };
        });
    }

    get anchorRangeLabel() {
        const anchor = new Date(this.state.anchorDate + "T00:00:00");
        if (this.state.calView === "day") {
            return anchor.toLocaleDateString("en-US", { weekday: "short", day: "numeric", month: "short", year: "numeric" });
        }
        if (this.state.calView === "month") {
            return anchor.toLocaleDateString("en-US", { month: "long", year: "numeric" });
        }
        const days = this.weekDays;
        return `${days[0].label} – ${days[6].label}, ${anchor.getFullYear()}`;
    }

    get monthCells() {
        const anchor = new Date(this.state.anchorDate + "T00:00:00");
        const first = new Date(anchor.getFullYear(), anchor.getMonth(), 1);
        const startOffset = (first.getDay() + 6) % 7;
        const cells = [];
        const cursor = new Date(first);
        cursor.setDate(first.getDate() - startOffset);
        for (let i = 0; i < 35; i++) {
            const iso = toLocalISO(cursor);
            cells.push({
                iso,
                dayNum: cursor.getDate(),
                inMonth: cursor.getMonth() === anchor.getMonth(),
                events: this.state.calEvents.filter((e) => e.date_str === iso),
            });
            cursor.setDate(cursor.getDate() + 1);
        }
        return cells;
    }

    eventsForSlot(isoDate, hourStr) {
        const hh = hourStr.slice(0, 2);
        return this.state.calEvents.filter((e) => e.date_str === isoDate && (e.start_time || "").slice(0, 2) === hh);
    }

    // ---------- Navigation ----------
    onNavClick(item) {
        if (item.id === "appointments") {
            this.switchPage("calendar");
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
        if (!petId) return;
        this.action.doAction({ type: "ir.actions.client", tag: "pawcare_dashboard.pets", name: "Pets", params: { page: "detail", pet_id: Number(petId) } });
    }

    openParentProfile(partnerId) {
        if (!partnerId) return;
        this.action.doAction({ type: "ir.actions.client", tag: "pawcare_dashboard.pet_parents", name: "Pet Parents", params: { page: "detail", parent_id: Number(partnerId) } });
    }

    async switchPage(target) {
        this.state.page = target;
        this.state.errorBanner = "";
        if (target === "calendar") await this.loadCalendar();
        else if (target === "list") await this.loadList();
    }

    // ---------- Page 1: Calendar ----------
    async loadCalendar() {
        this.state.loading = true;
        this.state.errorBanner = "";
        try {
            const res = await this.orm.call("pawcare.appointments.service", "get_calendar_data", [
                this.state.anchorDate,
                this.state.calView,
                this.state.calFilters.service,
                this.state.calFilters.staff,
                this.state.calFilters.room,
                this.state.calFilters.state,
            ]);
            this.state.calEvents = res.events;
            this.state.dailySummary = res.daily_summary;
            this.state.resources = res.resources;
        } catch (err) {
            this.state.errorBanner = err?.data?.message || err?.message || "Could not load calendar.";
        } finally {
            this.state.loading = false;
        }
    }

    async shiftAnchor(dir) {
        const d = new Date(this.state.anchorDate + "T00:00:00");
        if (this.state.calView === "day") d.setDate(d.getDate() + dir);
        else if (this.state.calView === "month") d.setMonth(d.getMonth() + dir);
        else d.setDate(d.getDate() + dir * 7);
        this.state.anchorDate = toLocalISO(d);
        await this.loadCalendar();
    }

    async goToday() {
        this.state.anchorDate = toLocalISO();
        await this.loadCalendar();
    }

    async clearCalFilters() {
        this.state.calFilters = { service: "all", staff: "all", room: "all", state: "all" };
        await this.loadCalendar();
    }

    async clearListFilters() {
        this.state.search = "";
        this.state.listFilters = { dateFrom: "", dateTo: "", service: "all", staff: "all", room: "all", state: "all", priority: "all" };
        this.state.currentPage = 1;
        await this.loadList();
    }

    async setCalView(mode) {
        this.state.calView = mode;
        await this.loadCalendar();
    }

    async onCalFilterChange(key, ev) {
        this.state.calFilters[key] = ev.target.value;
        await this.loadCalendar();
    }

    async onAnchorInput(ev) {
        this.state.anchorDate = ev.target.value;
        await this.loadCalendar();
    }

    // ---------- Page 2: List ----------
    async loadList() {
        this.state.loading = true;
        this.state.errorBanner = "";
        try {
            const res = await this.orm.call("pawcare.appointments.service", "get_appointments_list", [
                this.state.search,
                this.state.listFilters.dateFrom,
                this.state.listFilters.dateTo,
                this.state.listFilters.service,
                this.state.listFilters.staff,
                this.state.listFilters.room,
                this.state.listFilters.state,
                this.state.listFilters.priority,
                this.state.sortBy,
                this.state.sortDir,
                this.state.currentPage,
                this.state.pageSize,
            ]);
            this.state.kpis = res.kpis;
            this.state.rows = res.rows;
            this.state.exportRows = res.export_rows;
            this.state.pagination = res.pagination;
            this.state.currentPage = res.pagination.page;
            this.state.resources = res.resources;
        } catch (err) {
            this.state.errorBanner = err?.data?.message || err?.message || "Failed to load appointments.";
        } finally {
            this.state.loading = false;
        }
    }

    async onListSearch(ev) {
        this.state.search = ev.target.value;
        this.state.currentPage = 1;
        await this.loadList();
    }

    async onListFilter(key, ev) {
        this.state.listFilters[key] = ev.target.value;
        this.state.currentPage = 1;
        await this.loadList();
    }

    async toggleSort(col) {
        if (this.state.sortBy === col) this.state.sortDir = this.state.sortDir === "asc" ? "desc" : "asc";
        else { this.state.sortBy = col; this.state.sortDir = "asc"; }
        await this.loadList();
    }

    async goPage(p) {
        if (p < 1 || p > (this.state.pagination.total_pages || 1)) return;
        this.state.currentPage = p;
        await this.loadList();
    }

    exportCsv() {
        const rows = this.state.exportRows || [];
        if (!rows.length) {
            this.notification.add("No appointments to export.", { type: "warning" });
            return;
        }
        const headers = ["Appointment ID", "Pet", "Pet Parent", "Service", "Date", "Start", "End", "Staff", "Room", "Priority", "Status"];
        const esc = (v) => {
            let s = String(v ?? "");
            if (/^[=+\-@\t\r]/.test(s)) s = "'" + s;
            return `"${s.replace(/"/g, '""')}"`;
        };
        const lines = [headers.join(",")];
        for (const r of rows) {
            lines.push([r.name, r.pet_name, r.partner_name, r.service_label, r.date_str, r.time_label, r.end_label, r.staff_name, r.room_name, r.priority_label, r.state_label].map(esc).join(","));
        }
        const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `pawcare_appointments_${toLocalISO()}.csv`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
        this.notification.add(`Exported ${rows.length} appointments to CSV.`, { type: "success" });
    }

    autoAssignDefaults(serviceType) {
        const isGroom = serviceType === "grooming";
        const targetRole = isGroom ? "groomer" : "vet";
        const targetRoom = isGroom ? "grooming" : "consultation";
        const stf = (this.state.resources.staff || []).find((s) => s.role === targetRole);
        const rm = (this.state.resources.rooms || []).find((r) => r.room_type === targetRoom);
        if (stf) this.state.form.staff_id = String(stf.id);
        if (rm) this.state.form.room_id = String(rm.id);
    }

    // ---------- Page 3: Booking Details / Form ----------
    async openNewBooking(dateStr = "", startTime = "10:00", returnTo = this.state.page) {
        try {
            if (!this.state.resources.pets.length || !this.state.resources.staff.length) {
                this.state.resources = await this.orm.call("pawcare.appointments.service", "get_resources", []);
            }
        } catch (err) {
            this.state.errorBanner = err?.data?.message || err?.message || "Could not load booking resources.";
        }
        this.state.form = EMPTY_BOOKING(dateStr || this.state.anchorDate, startTime);
        this.autoAssignDefaults(this.state.form.service_type);
        this.state.messages = [];
        this.state.formErrors = {};
        this.state.returnPage = returnTo === "booking" ? "calendar" : returnTo;
        this.state.page = "booking";
        await this.refreshAvailability();
    }

    async openBookingDetail(apptId, returnTo = this.state.page) {
        this.state.loading = true;
        this.state.errorBanner = "";
        this.state.returnPage = returnTo === "booking" ? "calendar" : returnTo;
        this.state.page = "booking";
        try {
            const res = await this.orm.call("pawcare.appointments.service", "get_booking_detail", [apptId]);
            this.state.form = { ...res.appt };
            this.state.messages = res.messages;
            this.state.resources = res.resources;
            this.state.formErrors = {};
            await this.refreshAvailability();
        } catch (err) {
            this.state.errorBanner = err?.data?.message || err?.message || "Could not load booking details.";
        } finally {
            this.state.loading = false;
        }
    }

    async onServiceChange(ev) {
        this.state.form.service_type = ev.target.value;
        this.state.form.duration_minutes = ev.target.value === "grooming" ? 60 : 20;
        if (ev.target.value === "emergency") this.state.form.priority = "emergency";
        this.autoAssignDefaults(ev.target.value);
        await this.refreshAvailability();
    }

    async refreshAvailability() {
        const f = this.state.form;
        if (!f.date_str || !f.start_time) return;
        try {
            this.state.availability = await this.orm.call("pawcare.appointments.service", "check_availability", [
                f.date_str,
                f.start_time,
                Number(f.duration_minutes || 20),
                f.service_type,
                f.staff_id ? Number(f.staff_id) : false,
                f.room_id ? Number(f.room_id) : false,
                f.id || false,
            ]);
        } catch (err) {
            this.state.availability = { ok: true, conflicts: [], alternatives: [] };
        }
    }

    async pickAlternativeSlot(slot) {
        const dt = slot.start_utc || "";
        // slot.label is e.g. "10:00 AM" — convert to 24h HH:MM
        const m = (slot.label || "").match(/^(\d{2}):(\d{2})\s(AM|PM)$/);
        if (m) {
            let hh = Number(m[1]);
            if (m[3] === "PM" && hh < 12) hh += 12;
            if (m[3] === "AM" && hh === 12) hh = 0;
            this.state.form.start_time = `${String(hh).padStart(2, "0")}:${m[2]}`;
        }
        if (slot.staff_id) this.state.form.staff_id = String(slot.staff_id);
        if (slot.room_id) this.state.form.room_id = String(slot.room_id);
        await this.refreshAvailability();
    }

    async saveBooking() {
        const f = this.state.form;
        const errs = {};
        if (!f.pet_id) errs.pet_id = "Please select a pet.";
        if (!f.staff_id) errs.staff_id = "Please assign a staff member.";
        if (!f.room_id) errs.room_id = "Please assign a room or bay.";
        if (!f.date_str) errs.date_str = "Date is required.";
        if (!f.start_time) errs.start_time = "Start time is required.";
        if (!Number(f.duration_minutes) || Number(f.duration_minutes) <= 0) errs.duration_minutes = "Duration must be positive.";
        this.state.formErrors = errs;
        if (Object.keys(errs).length) return;

        this.state.saving = true;
        this.state.errorBanner = "";
        try {
            const res = await this.orm.call("pawcare.appointments.service", "save_appointment", [f, f.id || false]);
            this.notification.add(f.id ? "Appointment updated." : "Appointment booked!", { type: "success" });
            await this.openBookingDetail(res.appt.id, this.state.returnPage);
        } catch (err) {
            this.state.errorBanner = err?.data?.message || err?.message || "Booking conflict or validation error.";
        } finally {
            this.state.saving = false;
        }
    }

    async changeApptState(apptId, targetState, reloadFrom = this.state.page) {
        try {
            await this.orm.call("pawcare.appointments.service", "transition_state", [apptId, targetState]);
            this.notification.add(`Appointment marked as ${targetState}.`, { type: "success" });
            if (reloadFrom === "booking") await this.openBookingDetail(apptId, this.state.returnPage);
            else if (reloadFrom === "list") await this.loadList();
            else await this.loadCalendar();
        } catch (err) {
            this.notification.add(err?.data?.message || err?.message || "Could not update appointment.", { type: "danger" });
        }
    }
}

registry.category("actions").add("pawcare_dashboard.appointments", PawcareAppointments);
