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
    { id: "consultations", label: "Consultations", icon: "fa-stethoscope", active: true },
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

const COMPLAINT_TAGS = ["Fever", "Vomiting", "Skin Problem", "Loss of Appetite", "Injury", "Routine Checkup"];

const EMPTY_RX_LINE = () => ({ product_id: "", dosage: "", frequency: "", duration: "", route: "oral", instructions: "" });

const toLocalISO = (d = new Date()) => {
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, "0");
    const day = String(d.getDate()).padStart(2, "0");
    return `${y}-${m}-${day}`;
};

export class PawcareVet extends Component {
    static template = "pawcare_dashboard.PawcareVet";

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");

        this.imgBase = IMG_BASE;
        this.navItems = NAV_ITEMS;
        this.complaintTags = COMPLAINT_TAGS;

        const initPage = this.props?.action?.params?.page || "queue";
        const initConsId = this.props?.action?.params?.consultation_id || null;
        const initPetId = this.props?.action?.params?.pet_id || null;

        this.state = useState({
            page: initPage, // EXACTLY 3 pages: "queue" | "workspace" | "history"
            loading: true,
            saving: false,
            errorBanner: "",
            canEditClinical: true,
            mobileMenuOpen: false,
            openMenuId: null,
            todayLabel: "",
            unreadAlerts: 0,
            user: { id: null, full_name: "Clinic Manager", role_label: "Clinic Manager" },

            // Page 1: Consultation Queue
            qDate: toLocalISO(),
            qSearch: "",
            qVet: "all",
            qState: "all",
            qPriority: "all",
            kpis: { total_today: 0, waiting: 0, in_consultation: 0, completed: 0, emergency: 0 },
            queueRows: [],
            rooms: [],
            vets: [],

            // Page 2: Consultation Workspace
            ws: null,
            wsForm: {
                symptoms: "",
                weight: 0,
                temperature: 0,
                heart_rate: 0,
                respiratory_rate: 0,
                physical_exam: "",
                observations: "",
                diagnosis: "",
                treatment_plan: "",
                advice: "",
                follow_up_date: "",
                notes: "",
                diagnoses: [],
            },
            showFinalizeModal: false,

            // Page 3: Prescription & Medical History
            hist: null,
            histTab: "consultations",
            hSearch: "",
            hFrom: "",
            hTo: "",
            showRxModal: false,
            rxEditId: null,
            rxForm: { consultation_id: "", notes: "", state: "active", lines: [EMPTY_RX_LINE()] },
            medQuery: "",
        });

        onWillStart(async () => {
            this.navItems = await filterNavForUser(this.orm, NAV_ITEMS);
            if (initPage === "workspace" && initConsId) await this.openWorkspace(initConsId);
            else if (initPage === "history" && initPetId) await this.openHistory(initPetId, initConsId);
            else await this.loadQueue();
        });
    }

    petPhoto(row) {
        const has = row.pet_has_image || row.has_image;
        const pid = row.pet_id || row.id;
        if (has && pid) return `/web/image?model=pawcare.pet&id=${pid}&field=image_128`;
        const sp = row.pet_species || row.species;
        return sp === "cat" ? `${IMG_BASE}/avatar_cat_persian.jpg` : `${IMG_BASE}/avatar_dog_golden.jpg`;
    }

    stateBadgeCls(st) {
        if (st === "completed" || st === "done" || st === "active") return "pf-badge-ok";
        if (st === "cancelled" || st === "no_show") return "pf-badge-danger";
        if (st === "pending" || st === "checked_in" || st === "draft") return "pf-badge-warn";
        return "pf-badge-orange";
    }

    onNavClick(item) {
        if (item.id === "consultations") {
            this.loadQueue();
            this.state.page = "queue";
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

    openParentProfile(partnerId) {
        this.action.doAction({ type: "ir.actions.client", tag: "pawcare_dashboard.pet_parents", name: "Pet Parents", params: { page: "detail", parent_id: Number(partnerId) } });
    }

    // ---------- Page 1: Consultation Queue ----------
    async loadQueue() {
        this.state.loading = true;
        this.state.errorBanner = "";
        this.state.openMenuId = null;
        this.state.page = "queue";
        try {
            const res = await this.orm.call("pawcare.vet.service", "get_queue_data", [
                this.state.qDate,
                this.state.qVet,
                this.state.qState,
                this.state.qPriority,
                this.state.qSearch,
            ]);
            this.state.canEditClinical = res.can_edit_clinical;
            this.state.kpis = res.kpis;
            this.state.queueRows = res.rows;
            this.state.rooms = res.rooms;
            this.state.vets = res.vets;
            if (res.today_label) this.state.todayLabel = res.today_label;
            if (typeof res.unread_alerts === "number") this.state.unreadAlerts = res.unread_alerts;
            if (res.user) this.state.user = res.user;
        } catch (err) {
            this.state.errorBanner = err?.data?.message || err?.message || "Failed to load consultation queue.";
        } finally {
            this.state.loading = false;
        }
    }

    async onQFilter(key, ev) {
        this.state[key] = ev.target.value;
        await this.loadQueue();
    }

    async clearQueueFilters() {
        this.state.qSearch = "";
        this.state.qVet = "all";
        this.state.qState = "all";
        this.state.qPriority = "all";
        this.state.qDate = toLocalISO();
        await this.loadQueue();
    }

    toggleRowMenu(id) {
        this.state.openMenuId = this.state.openMenuId === id ? null : id;
    }

    newConsultation() {
        this.action.doAction({
            type: "ir.actions.act_window",
            name: "New Consultation",
            res_model: "pawcare.appointment",
            views: [[false, "form"]],
            context: { default_service_type: "consultation" },
            target: "current",
        });
    }

    toggleComplaintTag(tag) {
        const cur = (this.state.wsForm.symptoms || "").trim();
        if (!cur) {
            this.state.wsForm.symptoms = tag;
        } else if (!cur.toLowerCase().includes(tag.toLowerCase())) {
            this.state.wsForm.symptoms = `${cur}, ${tag}`;
        }
    }

    statusLabel(st) {
        const map = {
            pending: "Waiting",
            confirmed: "Waiting",
            checked_in: "Checked In",
            in_progress: "In Consultation",
            completed: "Completed",
            done: "Completed",
            cancelled: "Cancelled",
            no_show: "No Show",
            active: "Active",
            dispensed: "Dispensed",
        };
        return map[st] || st;
    }

    statusPillClass(st) {
        if (st === "completed" || st === "done" || st === "active") return "pp-pill-green";
        if (st === "in_progress") return "pvet-pill-solid-orange";
        if (st === "checked_in") return "pp-pill-amber";
        if (st === "cancelled" || st === "no_show") return "pp-pill-muted";
        return "pvet-pill-soft-orange";
    }

    async doQueueAction(apptId, actionType, vetId = false) {
        try {
            const res = await this.orm.call("pawcare.vet.service", "queue_action", [apptId, actionType, vetId]);
            if (actionType === "start" && res.consultation_id) {
                await this.openWorkspace(res.consultation_id);
                return;
            }
            this.notification.add("Queue status updated.", { type: "success" });
            await this.loadQueue();
        } catch (err) {
            this.notification.add(err?.data?.message || err?.message || "Action not allowed.", { type: "danger" });
        }
    }

    // ---------- Page 2: Consultation Workspace ----------
    async openWorkspace(consId) {
        this.state.loading = true;
        this.state.errorBanner = "";
        this.state.page = "workspace";
        try {
            const res = await this.orm.call("pawcare.vet.service", "get_workspace_data", [consId]);
            this.state.ws = res;
            this.state.canEditClinical = res.can_edit_clinical;
            const c = res.consultation;
            this.state.wsForm = {
                symptoms: c.symptoms || "",
                weight: c.weight || 0,
                temperature: c.temperature || 0,
                heart_rate: c.heart_rate || 0,
                respiratory_rate: c.respiratory_rate || 0,
                physical_exam: c.physical_exam || "",
                observations: c.observations || "",
                diagnosis: c.diagnosis || "",
                treatment_plan: c.treatment_plan || "",
                advice: c.advice || "",
                follow_up_date: c.follow_up_date || "",
                notes: c.notes || "",
                diagnoses: (c.diagnoses || []).map((d) => ({ ...d })),
            };
        } catch (err) {
            this.state.errorBanner = err?.data?.message || err?.message || "Could not load consultation workspace.";
        } finally {
            this.state.loading = false;
        }
    }

    addDiagnosisRow() {
        this.state.wsForm.diagnoses.push({ name: "", severity: "mild", notes: "" });
    }

    removeDiagnosisRow(idx) {
        this.state.wsForm.diagnoses.splice(idx, 1);
    }

    async onAttachmentUpload(ev) {
        const file = ev.target.files?.[0];
        if (!file || !this.state.ws) return;
        if (file.size > 5 * 1024 * 1024) {
            this.notification.add("Attachment must be under 5 MB.", { type: "warning" });
            return;
        }
        const reader = new FileReader();
        reader.onload = async () => {
            try {
                await this.orm.call("pawcare.vet.service", "upload_attachment", [
                    this.state.ws.consultation.id,
                    file.name,
                    reader.result,
                ]);
                this.notification.add(`Attached ${file.name}.`, { type: "success" });
                await this.openWorkspace(this.state.ws.consultation.id);
            } catch (err) {
                this.notification.add(err?.data?.message || err?.message || "Upload failed.", { type: "danger" });
            }
        };
        reader.readAsDataURL(file);
    }

    async saveWorkspace(finalize = false) {
        if (!this.state.ws) return;
        this.state.showFinalizeModal = false;
        this.state.saving = true;
        this.state.errorBanner = "";
        try {
            await this.orm.call("pawcare.vet.service", "save_consultation", [
                this.state.ws.consultation.id,
                this.state.wsForm,
                finalize,
            ]);
            this.notification.add(finalize ? "Consultation completed and locked." : "Consultation draft saved.", { type: "success" });
            await this.openWorkspace(this.state.ws.consultation.id);
        } catch (err) {
            this.state.errorBanner = err?.data?.message || err?.message || "Could not save consultation.";
        } finally {
            this.state.saving = false;
        }
    }

    scheduleFollowUp() {
        const pet = this.state.ws?.pet;
        if (!pet) return;
        this.action.doAction({
            type: "ir.actions.act_window",
            name: "Schedule Follow-up",
            res_model: "pawcare.appointment",
            views: [[false, "form"]],
            context: { default_pet_id: pet.id, default_partner_id: pet.partner_id, default_service_type: "follow_up" },
            target: "current",
        });
    }

    // ---------- Page 3: Prescription & Medical History ----------
    async openHistory(petId, consId = false) {
        this.state.loading = true;
        this.state.errorBanner = "";
        this.state.page = "history";
        this.state.currentConsId = consId || false;
        try {
            const res = await this.orm.call("pawcare.vet.service", "get_history_and_rx", [
                petId,
                this.state.hSearch,
                this.state.hFrom,
                this.state.hTo,
                false,
            ]);
            this.state.hist = res;
            this.state.canEditClinical = res.can_edit_clinical;
            if (res.today_label) this.state.todayLabel = res.today_label;
            if (typeof res.unread_alerts === "number") this.state.unreadAlerts = res.unread_alerts;
            if (res.user) this.state.user = res.user;
        } catch (err) {
            this.state.errorBanner = err?.data?.message || err?.message || "Could not load medical history.";
        } finally {
            this.state.loading = false;
        }
    }

    async refreshHistory() {
        if (!this.state.hist?.pet?.id) return;
        await this.openHistory(this.state.hist.pet.id, this.state.currentConsId);
    }

    openNewRx(consId = "") {
        this.state.rxEditId = null;
        this.state.rxForm = {
            consultation_id: consId ? String(consId) : (this.state.currentConsId ? String(this.state.currentConsId) : ""),
            notes: "",
            state: "active",
            lines: [EMPTY_RX_LINE()],
        };
        this.state.showRxModal = true;
    }

    openEditRx(rx) {
        this.state.rxEditId = rx.id;
        this.state.rxForm = {
            consultation_id: rx.consultation_id ? String(rx.consultation_id) : "",
            notes: rx.notes || "",
            state: rx.state || "active",
            lines: (rx.lines || []).map((l) => ({
                product_id: String(l.product_id),
                dosage: l.dosage,
                frequency: l.frequency,
                duration: l.duration,
                route: l.route || "oral",
                instructions: l.instructions || "",
            })),
        };
        this.state.showRxModal = true;
    }

    addRxLine() {
        this.state.rxForm.lines.push(EMPTY_RX_LINE());
    }

    removeRxLine(idx) {
        this.state.rxForm.lines.splice(idx, 1);
    }

    async submitRx() {
        try {
            await this.orm.call("pawcare.vet.service", "save_prescription", [
                this.state.hist.pet.id,
                this.state.rxForm,
                this.state.rxEditId || false,
            ]);
            this.state.showRxModal = false;
            this.notification.add(this.state.rxEditId ? "Prescription updated." : "Prescription created.", { type: "success" });
            await this.refreshHistory();
        } catch (err) {
            this.notification.add(err?.data?.message || err?.message || "Could not save prescription.", { type: "danger" });
        }
    }

    printConsultationReport(consId) {
        this.action.doAction({
            type: "ir.actions.report",
            report_type: "qweb-pdf",
            report_name: "pawcare_medical.report_consultation_template",
            data: {},
            context: { active_ids: [consId], active_model: "pawcare.consultation" },
        });
    }
}

registry.category("actions").add("pawcare_dashboard.vet_consultation", PawcareVet);
