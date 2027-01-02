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
    { id: "billing", label: "Billing & Payments", icon: "fa-credit-card", clientAction: "pawcare_dashboard.billing" },
    { id: "enquiries", label: "CRM & Enquiries", icon: "fa-file-text-o", active: true },
    { id: "reports", label: "Reports & Analytics", icon: "fa-bar-chart", clientAction: "pawcare_dashboard.reports" },
    { id: "staff", label: "Staff Management", icon: "fa-users", clientAction: "pawcare_dashboard.staff" },
    { id: "settings", label: "Settings", icon: "fa-cog", clientAction: "pawcare_dashboard.settings" },
];

const EMPTY_ENQ_FORM = () => ({
    id: null,
    contact_name: "",
    phone: "",
    email: "",
    street: "",
    city: "Ahmedabad",
    zip: "",
    pet_name: "",
    species: "dog",
    pet_breed: "",
    pet_age: "",
    service: "consultation",
    package_name: "",
    expected_date: "",
    budget: "",
    source: "whatsapp",
    preferred_contact: "whatsapp",
    preferences: "",
    notes: "",
    stage: "new",
    priority: "1",
    user_id: "",
    next_followup: "",
    lost_reason: "",
});

export class PawcareCrm extends Component {
    static template = "pawcare_dashboard.PawcareCrm";

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");

        this.imgBase = IMG_BASE;
        this.navItems = NAV_ITEMS;

        const initPage = this.props?.action?.params?.page || "pipeline";
        const initLeadId = this.props?.action?.params?.lead_id || null;

        this.state = useState({
            page: initPage, // EXACTLY 2 pages: "pipeline" | "detail"
            loading: true,
            saving: false,
            errorBanner: "",
            todayLabel: new Date().toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric", year: "numeric" }),

            // Page 1: Pipeline
            search: "",
            stageFilter: "all",
            sourceFilter: "all",
            serviceFilter: "all",
            userFilter: "all",
            dateFilter: "",
            kpis: { total: 0, new: 0, followups_today: 0, converted: 0, conversion_rate: 0 },
            columns: [],
            exportRows: [],
            sourceSummary: [],
            recentActivities: [],
            staffUsers: [],
            dragLeadId: null,
            dragOverStage: "",

            // Page 2: Detail
            detail: null,
            commChannel: "WhatsApp",
            commText: "",
            postingComm: false,
            conversionResult: null,
            rescheduleTarget: null,
            rescheduleDate: "",

            // In-page Modals (no extra pages!)
            showEnquiryModal: false,
            enqForm: EMPTY_ENQ_FORM(),
            enqErrors: {},

            showFollowupModal: false,
            fuLeadId: null,
            fuActivityId: null,
            fuForm: { summary: "", date_deadline: "", user_id: "", note: "" },

            showLostModal: false,
            lostLeadId: null,
            lostReasonText: "",

            showConvertModal: false,
            convertLead: null,
            convertCreatePet: true,
        });

        onWillStart(async () => {
            this.navItems = await filterNavForUser(this.orm, NAV_ITEMS);
            if (initPage === "detail" && initLeadId) {
                await this.openDetail(initLeadId);
            } else {
                await this.loadPipeline();
            }
        });
    }

    // ---------- Helpers ----------
    priorityBadgeClass(p) {
        if (p === "3") return "pcrm-prio-urgent";
        if (p === "2") return "pcrm-prio-high";
        if (p === "1") return "pcrm-prio-normal";
        return "pcrm-prio-low";
    }

    stageBadgeClass(s) {
        if (s === "converted") return "pcrm-badge-ok";
        if (s === "lost") return "pcrm-badge-danger";
        if (s === "follow_up" || s === "interested") return "pcrm-badge-warn";
        return "pcrm-badge-orange";
    }

    formatINR(val) {
        return "₹" + Math.round(Number(val || 0)).toLocaleString("en-IN");
    }

    // ---------- Navigation ----------
    onNavClick(item) {
        if (item.id === "enquiries") {
            this.backToPipeline();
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

    openParentProfile(partnerId) {
        if (!partnerId) return;
        this.action.doAction({
            type: "ir.actions.client",
            tag: "pawcare_dashboard.pet_parents",
            name: "Pet Parents",
            params: { page: "detail", parent_id: Number(partnerId) },
        });
    }

    openPetProfile(petId) {
        if (!petId) return;
        this.action.doAction({
            type: "ir.actions.client",
            tag: "pawcare_dashboard.pets",
            name: "Pets",
            params: { page: "detail", pet_id: Number(petId) },
        });
    }

    // ---------- Page 1: Pipeline ----------
    async loadPipeline() {
        this.state.loading = true;
        this.state.errorBanner = "";
        try {
            const res = await this.orm.call("pawcare.crm.service", "get_pipeline_data", [
                this.state.search,
                this.state.stageFilter,
                this.state.sourceFilter,
                this.state.serviceFilter,
                this.state.userFilter,
                this.state.dateFilter,
            ]);
            this.state.kpis = res.kpis;
            this.state.columns = res.columns;
            this.state.exportRows = res.export_rows;
            this.state.sourceSummary = res.source_summary;
            this.state.recentActivities = res.recent_activities;
            this.state.staffUsers = res.staff_users;
        } catch (err) {
            this.state.errorBanner = err.message || "Failed to load enquiries pipeline.";
        } finally {
            this.state.loading = false;
        }
    }

    async onSearchInput(ev) {
        this.state.search = ev.target.value;
        await this.loadPipeline();
    }

    async onFilterChange(key, ev) {
        this.state[key] = ev.target.value;
        await this.loadPipeline();
    }

    async resetFilters() {
        this.state.search = "";
        this.state.stageFilter = "all";
        this.state.sourceFilter = "all";
        this.state.serviceFilter = "all";
        this.state.userFilter = "all";
        this.state.dateFilter = "";
        await this.loadPipeline();
    }

    exportCsv() {
        const rows = this.state.exportRows || [];
        if (!rows.length) {
            this.notification.add("No enquiries to export.", { type: "warning" });
            return;
        }
        const headers = ["Enquiry ID", "Customer", "Phone", "Email", "Pet", "Species", "Service", "Source", "Assigned Staff", "Status", "Priority", "Next Follow-up"];
        const esc = (v) => {
            let s = String(v ?? "");
            if (/^[=+\-@\t\r]/.test(s)) s = "'" + s;
            return `"${s.replace(/"/g, '""')}"`;
        };
        const lines = [headers.join(",")];
        for (const r of rows) {
            lines.push([r.code, r.contact_name, r.phone, r.email, r.pet_name, r.species_label, r.service_label, r.source_label, r.user_name, r.stage_label, r.priority_label, r.next_followup].map(esc).join(","));
        }
        const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `pawcare_enquiries_${new Date().toISOString().slice(0, 10)}.csv`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
        this.notification.add(`Exported ${rows.length} enquiries to CSV.`, { type: "success" });
    }

    // Drag and Drop Kanban
    onDragStart(leadId, ev) {
        this.state.dragLeadId = leadId;
        ev.dataTransfer?.setData("text/plain", String(leadId));
    }

    onDragOver(stageCode, ev) {
        ev.preventDefault();
        this.state.dragOverStage = stageCode;
    }

    onDragLeave() {
        this.state.dragOverStage = "";
    }

    async onDrop(stageCode, ev) {
        ev.preventDefault();
        const leadId = this.state.dragLeadId || Number(ev.dataTransfer?.getData("text/plain") || 0);
        this.state.dragLeadId = null;
        this.state.dragOverStage = "";
        if (!leadId) return;
        await this.changeStage(leadId, stageCode);
    }

    async changeStage(leadId, newStage, lostReason = "") {
        try {
            const res = await this.orm.call("pawcare.crm.service", "update_stage", [leadId, newStage, lostReason]);
            if (res.needs_lost_reason) {
                this.state.lostLeadId = leadId;
                this.state.lostReasonText = "";
                this.state.showLostModal = true;
                return;
            }
            this.notification.add("Enquiry status updated.", { type: "success" });
            if (this.state.page === "detail") {
                await this.openDetail(leadId);
            } else {
                await this.loadPipeline();
            }
        } catch (err) {
            this.notification.add(err.message || "Could not update enquiry status.", { type: "danger" });
        }
    }

    async submitLostReason() {
        if (!this.state.lostReasonText.trim()) {
            this.notification.add("Please provide a lost reason.", { type: "warning" });
            return;
        }
        const lid = this.state.lostLeadId;
        const reason = this.state.lostReasonText.trim();
        this.state.showLostModal = false;
        await this.changeStage(lid, "lost", reason);
    }

    async onAssignStaff(leadId, ev) {
        const uid = Number(ev.target.value || 0);
        if (!uid) return;
        await this.orm.call("pawcare.crm.service", "assign_staff", [leadId, uid]);
        this.notification.add("Assigned staff updated.", { type: "success" });
        if (this.state.page === "detail") {
            await this.openDetail(leadId);
        } else {
            await this.loadPipeline();
        }
    }

    async backToPipeline() {
        this.state.page = "pipeline";
        this.state.conversionResult = null;
        await this.loadPipeline();
    }

    // ---------- New / Edit Enquiry Modal ----------
    openNewEnquiry() {
        this.state.enqForm = EMPTY_ENQ_FORM();
        this.state.enqErrors = {};
        this.state.showEnquiryModal = true;
    }

    openEditEnquiry(lead) {
        this.state.enqForm = {
            id: lead.id,
            contact_name: lead.contact_name || "",
            phone: lead.phone || "",
            email: lead.email || "",
            street: lead.street || "",
            city: lead.city || "",
            zip: lead.zip || "",
            pet_name: lead.pet_name || "",
            species: lead.species || "dog",
            pet_breed: lead.pet_breed || "",
            pet_age: lead.pet_age || "",
            service: lead.service || "consultation",
            package_name: lead.package_name || "",
            expected_date: lead.expected_date || "",
            budget: lead.budget || "",
            source: lead.source || "whatsapp",
            preferred_contact: lead.preferred_contact || "whatsapp",
            preferences: lead.preferences || "",
            notes: lead.notes || "",
            stage: lead.stage || "new",
            priority: String(lead.priority || "1"),
            user_id: lead.user_id ? String(lead.user_id) : "",
            next_followup: lead.next_followup || "",
            lost_reason: lead.lost_reason || "",
        };
        this.state.enqErrors = {};
        this.state.showEnquiryModal = true;
    }

    async submitEnquiryForm() {
        const f = this.state.enqForm;
        const errs = {};
        if (!f.contact_name.trim()) errs.contact_name = "Customer name is required.";
        if (!f.phone.trim() && !f.email.trim()) errs.contact = "Enter at least a phone number or email.";
        if (f.email.trim() && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(f.email.trim())) errs.email = "Invalid email format.";
        this.state.enqErrors = errs;
        if (Object.keys(errs).length) return;

        this.state.saving = true;
        try {
            const res = await this.orm.call("pawcare.crm.service", "save_enquiry", [f, f.id || false]);
            this.state.showEnquiryModal = false;
            this.notification.add(f.id ? "Enquiry updated." : "New enquiry created.", { type: "success" });
            if (this.state.page === "detail") {
                await this.openDetail(res.lead.id);
            } else {
                await this.loadPipeline();
            }
        } catch (err) {
            this.notification.add(err.message || "Could not save enquiry.", { type: "danger" });
        } finally {
            this.state.saving = false;
        }
    }

    // ---------- Follow-up Modal ----------
    openFollowupModal(leadId, activity = null) {
        this.state.fuLeadId = leadId;
        this.state.fuActivityId = activity ? activity.id : null;
        this.state.fuForm = {
            summary: activity ? activity.summary : "",
            date_deadline: activity ? activity.date_deadline : new Date().toISOString().slice(0, 10),
            user_id: activity && activity.user_id ? String(activity.user_id) : "",
            note: activity ? activity.note : "",
        };
        this.state.showFollowupModal = true;
    }

    async submitFollowup() {
        if (!this.state.fuForm.summary.trim() || !this.state.fuForm.date_deadline) {
            this.notification.add("Summary and due date are required.", { type: "warning" });
            return;
        }
        await this.orm.call("pawcare.crm.service", "save_followup", [
            this.state.fuLeadId,
            this.state.fuForm,
            this.state.fuActivityId || false,
        ]);
        this.state.showFollowupModal = false;
        this.notification.add("Follow-up scheduled.", { type: "success" });
        if (this.state.page === "detail") {
            await this.openDetail(this.state.fuLeadId);
        } else {
            await this.loadPipeline();
        }
    }

    async completeFollowup(activityId) {
        await this.orm.call("pawcare.crm.service", "complete_followup", [activityId, "Completed from PawCare CRM"]);
        this.notification.add("Follow-up marked completed.", { type: "success" });
        await this.openDetail(this.state.detail.lead.id);
    }

    // ---------- Convert to Pet Parent Modal ----------
    openConvertModal(lead) {
        this.state.convertLead = lead;
        this.state.convertCreatePet = Boolean(lead.pet_name && lead.species);
        this.state.showConvertModal = true;
    }

    async executeConvert() {
        const lead = this.state.convertLead;
        if (!lead) return;
        this.state.saving = true;
        try {
            const res = await this.orm.call("pawcare.crm.service", "convert_to_pet_parent", [
                lead.id,
                this.state.convertCreatePet,
            ]);
            this.state.showConvertModal = false;
            this.state.conversionResult = res;
            this.notification.add(
                `Converted to Pet Parent: ${res.partner_name}` + (res.reused_partner ? " (existing contact linked)" : ""),
                { type: "success" }
            );
            await this.openDetail(lead.id);
        } catch (err) {
            this.notification.add(err.message || "Conversion failed.", { type: "danger" });
        } finally {
            this.state.saving = false;
        }
    }

    // ---------- Page 2: Details ----------
    async openDetail(leadId) {
        this.state.loading = true;
        this.state.errorBanner = "";
        this.state.page = "detail";
        try {
            this.state.detail = await this.orm.call("pawcare.crm.service", "get_enquiry_detail", [leadId]);
            this.state.staffUsers = this.state.detail.staff_users || [];
        } catch (err) {
            this.state.errorBanner = err.message || "Could not load enquiry details.";
        } finally {
            this.state.loading = false;
        }
    }

    async submitCommunication() {
        const leadId = this.state.detail?.lead?.id;
        if (!leadId || !this.state.commText.trim()) return;
        this.state.postingComm = true;
        try {
            await this.orm.call("pawcare.crm.service", "log_communication", [
                leadId,
                this.state.commChannel,
                this.state.commText,
            ]);
            this.state.commText = "";
            this.notification.add("Communication logged.", { type: "success" });
            await this.openDetail(leadId);
        } finally {
            this.state.postingComm = false;
        }
    }

    async archiveLead(leadId) {
        await this.orm.call("pawcare.crm.service", "archive_enquiry", [leadId]);
        this.notification.add("Enquiry archived.", { type: "success" });
        await this.backToPipeline();
    }
}

registry.category("actions").add("pawcare_dashboard.crm_enquiries", PawcareCrm);
