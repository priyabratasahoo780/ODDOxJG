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
    { id: "grooming", label: "Grooming Management", icon: "fa-scissors", active: true },
    { id: "boarding", label: "Boarding & Kennels", icon: "fa-bed", clientAction: "pawcare_dashboard.boarding" },
    { id: "pharmacy", label: "Pharmacy & Inventory", icon: "fa-shopping-bag", clientAction: "pawcare_dashboard.pharmacy" },
    { id: "memberships", label: "Packages & Memberships", icon: "fa-id-card-o", clientAction: "pawcare_dashboard.memberships" },
    { id: "billing", label: "Billing & Payments", icon: "fa-credit-card", clientAction: "pawcare_dashboard.billing" },
    { id: "enquiries", label: "CRM & Enquiries", icon: "fa-comments", clientAction: "pawcare_dashboard.crm_enquiries" },
    { id: "reports", label: "Reports & Analytics", icon: "fa-bar-chart", clientAction: "pawcare_dashboard.reports" },
    { id: "staff", label: "Staff Management", icon: "fa-user-md", model: "pawcare.staff" },
    { id: "settings", label: "Settings", icon: "fa-cog", model: "res.config.settings", viewModes: [[false, "form"]], ctx: { module: "pawcare_core" } },
];

const EMPTY_FORM = () => ({
    id: null,
    pet_id: "",
    groomer_id: "",
    bay_id: "",
    date_str: new Date().toISOString().slice(0, 10),
    start_time: "10:00",
    priority: "normal",
    booking_source: "phone",
    service_ids: [],
    special_instructions: "",
    notes: "",
    next_recommended_date: "",
});

export class PawcareGroomingUI extends Component {
    static template = "pawcare_dashboard.PawcareGroomingUI";

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");

        this.imgBase = IMG_BASE;
        this.navItems = NAV_ITEMS;
        this.stages = [
            { code: "scheduled", label: "Scheduled" },
            { code: "checked_in", label: "Checked In" },
            { code: "in_progress", label: "In Progress" },
            { code: "waiting_owner", label: "Waiting for Owner" },
            { code: "completed", label: "Completed" },
        ];

        this.state = useState({
            page: "schedule", // EXACTLY 2 pages: "schedule" | "detail"
            loading: true,
            saving: false,
            errorBanner: "",
            viewMode: "list", // "list" | "month"
            anchorDate: new Date().toISOString().slice(0, 10),
            meta: { can_complete: true, pets: [], groomers: [], bays: [], catalog: [] },

            // Filters
            search: "",
            dateFrom: "",
            dateTo: "",
            groomerFilter: "all",
            serviceFilter: "all",
            stateFilter: "all",
            priorityFilter: "all",

            // Page 1 data
            kpis: { total: 0, today: 0, in_progress: 0, completed: 0 },
            rows: [],
            groomerAvail: [],
            bayAvail: [],

            // Page 2 detail data
            detail: null,
            editForm: EMPTY_FORM(),
            checklist: [],

            // Modal
            showNewModal: false,
            newForm: EMPTY_FORM(),
        });

        onWillStart(async () => {
            await this.loadSchedule();
        });
    }

    petPhoto(row) {
        if (row.pet_has_image && row.pet_id) return `/web/image?model=pawcare.pet&id=${row.pet_id}&field=image_128`;
        return row.pet_species === "cat" ? `${IMG_BASE}/avatar_cat_persian.jpg` : `${IMG_BASE}/avatar_dog_golden.jpg`;
    }

    photoUrl(id, field) {
        return `/web/image?model=pawcare.grooming&id=${id}&field=${field}&unique=${Date.now()}`;
    }

    stateBadgeCls(st) {
        if (st === "completed") return "pf-badge-ok";
        if (st === "cancelled") return "pf-badge-danger";
        if (st === "waiting_owner" || st === "checked_in") return "pf-badge-warn";
        return "pf-badge-orange";
    }

    get monthCells() {
        const anchor = new Date(this.state.anchorDate + "T00:00:00");
        const first = new Date(anchor.getFullYear(), anchor.getMonth(), 1);
        const startOffset = (first.getDay() + 6) % 7;
        const cells = [];
        const cursor = new Date(first);
        cursor.setDate(first.getDate() - startOffset);
        for (let i = 0; i < 35; i++) {
            const iso = cursor.toISOString().slice(0, 10);
            cells.push({
                iso,
                dayNum: cursor.getDate(),
                inMonth: cursor.getMonth() === anchor.getMonth(),
                events: this.state.rows.filter((r) => r.date_str === iso),
            });
            cursor.setDate(cursor.getDate() + 1);
        }
        return cells;
    }

    get selectedServicesTotals() {
        const ids = this.state.editForm.service_ids || [];
        const items = this.state.meta.catalog.filter((c) => ids.includes(c.id));
        return {
            price: items.reduce((a, b) => a + b.price, 0),
            duration: items.reduce((a, b) => a + b.duration, 0),
        };
    }

    onNavClick(item) {
        if (item.id === "grooming") {
            this.loadSchedule();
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
        this.action.doAction({ type: "ir.actions.client", tag: "pawcare_dashboard.pets", name: "Pet Profiles", params: { page: "detail", pet_id: Number(petId) } });
    }

    async loadSchedule() {
        this.state.loading = true;
        this.state.errorBanner = "";
        this.state.page = "schedule";
        try {
            const res = await this.orm.call("pawcare.grooming.service.api", "get_schedule_data", [
                this.state.anchorDate, this.state.viewMode, this.state.search,
                this.state.dateFrom, this.state.dateTo, this.state.groomerFilter,
                this.state.serviceFilter, this.state.stateFilter, this.state.priorityFilter,
            ]);
            this.state.kpis = res.kpis;
            this.state.rows = res.rows;
            this.state.groomerAvail = res.groomer_avail;
            this.state.bayAvail = res.bay_avail;
            this.state.meta = res.meta;
        } catch (err) {
            this.state.errorBanner = err.message || "Could not load grooming schedule.";
        } finally {
            this.state.loading = false;
        }
    }

    async onFilter(key, ev) {
        this.state[key] = ev.target.value;
        await this.loadSchedule();
    }

    openNewBooking() {
        this.state.newForm = EMPTY_FORM();
        if (this.state.meta.bays.length) this.state.newForm.bay_id = String(this.state.meta.bays[0].id);
        this.state.showNewModal = true;
    }

    toggleNewService(sid) {
        const list = this.state.newForm.service_ids;
        const idx = list.indexOf(sid);
        if (idx >= 0) list.splice(idx, 1);
        else list.push(sid);
    }

    async submitNewBooking() {
        this.state.saving = true;
        try {
            const res = await this.orm.call("pawcare.grooming.service.api", "save_booking", [this.state.newForm, false]);
            this.state.showNewModal = false;
            this.notification.add("Grooming booking created.", { type: "success" });
            await this.openDetail(res.booking.id);
        } catch (err) {
            this.notification.add(err.message || "Booking conflict or validation error.", { type: "danger" });
        } finally {
            this.state.saving = false;
        }
    }

    async openDetail(id) {
        this.state.loading = true;
        this.state.errorBanner = "";
        this.state.page = "detail";
        try {
            const res = await this.orm.call("pawcare.grooming.service.api", "get_detail_data", [id]);
            this.state.detail = res.booking;
            this.state.checklist = res.checklist;
            this.state.meta = res.meta;
            this.state.editForm = {
                id: res.booking.id,
                pet_id: String(res.booking.pet_id),
                groomer_id: String(res.booking.groomer_id),
                bay_id: String(res.booking.bay_id),
                date_str: res.booking.date_str,
                start_time: res.booking.start_time,
                priority: res.booking.priority,
                booking_source: res.booking.booking_source,
                service_ids: [...(res.booking.service_ids || [])],
                special_instructions: res.booking.special_instructions || "",
                notes: res.booking.notes || "",
                next_recommended_date: res.booking.next_recommended_date || "",
            };
        } catch (err) {
            this.state.errorBanner = err.message || "Could not load grooming booking.";
        } finally {
            this.state.loading = false;
        }
    }

    toggleEditService(sid) {
        const list = this.state.editForm.service_ids;
        const idx = list.indexOf(sid);
        if (idx >= 0) list.splice(idx, 1);
        else list.push(sid);
    }

    async saveDetail() {
        this.state.saving = true;
        try {
            await this.orm.call("pawcare.grooming.service.api", "save_booking", [this.state.editForm, this.state.detail.id]);
            this.notification.add("Grooming booking updated.", { type: "success" });
            await this.openDetail(this.state.detail.id);
        } catch (err) {
            this.notification.add(err.message || "Could not save changes.", { type: "danger" });
        } finally {
            this.state.saving = false;
        }
    }

    async toggleChecklist(item) {
        const nextDone = !item.is_done;
        await this.orm.call("pawcare.grooming.service.api", "toggle_checklist_item", [item.id, nextDone, item.notes || ""]);
        await this.openDetail(this.state.detail.id);
    }

    async onPhotoUpload(slot, ev) {
        const file = ev.target.files?.[0];
        if (!file || !this.state.detail) return;
        const reader = new FileReader();
        reader.onload = async () => {
            try {
                await this.orm.call("pawcare.grooming.service.api", "upload_photo", [this.state.detail.id, slot, reader.result]);
                this.notification.add(`${slot === "before" ? "Before" : "After"} photo uploaded.`, { type: "success" });
                await this.openDetail(this.state.detail.id);
            } catch (err) {
                this.notification.add(err.message || "Photo upload failed.", { type: "danger" });
            }
        };
        reader.readAsDataURL(file);
    }

    async setBookingState(id, targetState, reloadDetail = true) {
        try {
            await this.orm.call("pawcare.grooming.service.api", "transition_state", [id, targetState]);
            this.notification.add(`Grooming status updated to ${targetState}.`, { type: "success" });
            if (reloadDetail) await this.openDetail(id);
            else await this.loadSchedule();
        } catch (err) {
            this.notification.add(err.message || "Could not update status.", { type: "danger" });
        }
    }

    async generateInvoice() {
        try {
            const act = await this.orm.call("pawcare.grooming.service.api", "create_invoice", [this.state.detail.id]);
            this.action.doAction(act);
        } catch (err) {
            this.notification.add(err.message || "Invoice generation failed.", { type: "danger" });
        }
    }

    exportCsv() {
        const rows = this.state.rows || [];
        if (!rows.length) return;
        const headers = ["Booking ID", "Pet", "Parent", "Services", "Date", "Time", "Duration", "Groomer", "Bay", "Total INR", "Status"];
        const esc = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
        const lines = [headers.join(",")];
        for (const r of rows) {
            lines.push([r.name, r.pet_name, r.partner_name, r.service_summary, r.date_str, r.time_label, r.duration_minutes, r.groomer_name, r.bay_name, r.price, r.state_label].map(esc).join(","));
        }
        const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `pawcare_grooming_${new Date().toISOString().slice(0, 10)}.csv`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
    }
}

registry.category("actions").add("pawcare_dashboard.grooming", PawcareGroomingUI);
