/** @odoo-module */

import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { Component, useState, onWillStart } from "@odoo/owl";

export const DOC_SECTIONS = [
    { id: "overview", label: "Documentation Overview", icon: "fa-home" },
    { id: "project", label: "Project Overview", icon: "fa-info-circle" },
    { id: "tech_stack", label: "Technology Stack", icon: "fa-cubes" },
    { id: "folders", label: "Folder Structure", icon: "fa-folder-open-o" },
    { id: "architecture", label: "System Architecture", icon: "fa-sitemap" },
    { id: "modules", label: "Modules Documentation", icon: "fa-th-large" },
    { id: "roles", label: "Roles & Permissions", icon: "fa-users" },
    { id: "workflows", label: "Business Workflows", icon: "fa-random" },
    { id: "database", label: "Database Design", icon: "fa-database" },
    { id: "api", label: "API Documentation", icon: "fa-exchange" },
    { id: "security", label: "Authentication & Security", icon: "fa-lock" },
    { id: "rules", label: "Business Rules", icon: "fa-gavel" },
    { id: "design_system", label: "UI/UX Design System", icon: "fa-paint-brush" },
    { id: "installation", label: "Installation & Setup", icon: "fa-terminal" },
    { id: "testing", label: "Testing & QA", icon: "fa-check-square-o" },
    { id: "deployment", label: "Deployment Guide", icon: "fa-cloud-upload" },
    { id: "roadmap", label: "Project Roadmap", icon: "fa-road" },
];

const ER_NODES = [
    { id: "res.users", x: 30, y: 30, w: 150, label: "res.users", sub: "Auth & Roles" },
    { id: "pawcare.staff", x: 230, y: 30, w: 150, label: "pawcare.staff", sub: "Clinic Staff" },
    { id: "res.partner", x: 30, y: 155, w: 150, label: "res.partner", sub: "Pet Parents" },
    { id: "pawcare.enquiry", x: 230, y: 155, w: 155, label: "pawcare.enquiry", sub: "CRM Leads" },
    { id: "pawcare.pet", x: 440, y: 155, w: 150, label: "pawcare.pet", sub: "Pet Profiles" },
    { id: "pawcare.appointment", x: 660, y: 30, w: 185, label: "pawcare.appointment", sub: "Bookings" },
    { id: "pawcare.consultation", x: 660, y: 120, w: 185, label: "pawcare.consultation", sub: "Medical Visits" },
    { id: "pawcare.vaccination", x: 660, y: 210, w: 185, label: "pawcare.vaccination", sub: "Vaccines & Lots" },
    { id: "pawcare.grooming", x: 660, y: 300, w: 185, label: "pawcare.grooming", sub: "Grooming" },
    { id: "pawcare.boarding.booking", x: 425, y: 300, w: 190, label: "boarding.booking", sub: "Kennel Stays" },
    { id: "pawcare.kennel", x: 215, y: 300, w: 165, label: "pawcare.kennel", sub: "8 Dog / 4 Cat" },
    { id: "pawcare.membership", x: 30, y: 300, w: 155, label: "pawcare.membership", sub: "Plans & Credits" },
    { id: "account.move", x: 30, y: 405, w: 155, label: "account.move", sub: "GST Invoices" },
    { id: "stock.lot", x: 660, y: 405, w: 185, label: "stock.lot", sub: "Medicine Batches" },
];

const ER_EDGES = [
    ["res.users", "pawcare.staff"],
    ["res.partner", "pawcare.enquiry"],
    ["res.partner", "pawcare.pet"],
    ["res.partner", "pawcare.membership"],
    ["res.partner", "account.move"],
    ["pawcare.pet", "pawcare.appointment"],
    ["pawcare.pet", "pawcare.consultation"],
    ["pawcare.pet", "pawcare.vaccination"],
    ["pawcare.pet", "pawcare.grooming"],
    ["pawcare.pet", "pawcare.boarding.booking"],
    ["pawcare.kennel", "pawcare.boarding.booking"],
    ["stock.lot", "pawcare.vaccination"],
];

export class PawcareDocsUI extends Component {
    static template = "pawcare_dashboard.PawcareDocsUI";

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");

        this.sections = DOC_SECTIONS;
        this.erNodes = ER_NODES;

        this.state = useState({
            loading: true,
            error: "",
            data: null,
            activeSection: "overview",
            globalQuery: "",
            showGlobalResults: false,
            // Folder explorer
            folderSearch: "",
            expandedFolders: { pawcare_auth: true, pawcare_core: true, pawcare_dashboard: true },
            selectedNode: null,
            // Architecture diagram controls
            archZoom: 1,
            archFullscreen: false,
            activeLayerId: "users",
            // Modules modal
            selectedModule: null,
            moduleSearch: "",
            // Roles matrix filters
            roleSearch: "",
            roleModuleFilter: "",
            selectedRole: null,
            // Workflows
            activeWfId: "wf1",
            wfZoom: 1,
            // Database & ER
            modelSearch: "",
            selectedModel: null,
            erZoom: 1,
            erPanX: 0,
            erPanY: 0,
            // API filters
            apiSearch: "",
            apiMethod: "ALL",
            // Business rules filter
            ruleSearch: "",
        });

        onWillStart(async () => {
            await this.loadDocs();
        });
    }

    async loadDocs() {
        this.state.loading = true;
        this.state.error = "";
        try {
            const res = await this.orm.call("pawcare.docs.service.api", "get_documentation_data", []);
            this.state.data = res;
            if (res.db_models?.length && !this.state.selectedModel) {
                this.state.selectedModel = res.db_models[0];
            }
            if (res.roles?.length && !this.state.selectedRole) {
                this.state.selectedRole = res.roles[0];
            }
        } catch (err) {
            this.state.error = err?.data?.message || err?.message || "Could not load project documentation.";
        } finally {
            this.state.loading = false;
        }
    }

    goSection(id) {
        this.state.activeSection = id;
        this.state.showGlobalResults = false;
    }

    backToDashboard() {
        this.action.doAction({
            type: "ir.actions.client",
            tag: "pawcare_dashboard.main_dashboard",
        });
    }

    get activeSectionLabel() {
        return this.sections.find((s) => s.id === this.state.activeSection)?.label || "Documentation Overview";
    }

    get globalHits() {
        const q = (this.state.globalQuery || "").trim().toLowerCase();
        if (q.length < 2 || !this.state.data) return [];
        const hits = [];
        for (const s of this.sections) {
            if (s.label.toLowerCase().includes(q)) hits.push({ type: "Section", title: s.label, section: s.id });
        }
        for (const m of this.state.data.modules) {
            if (m.name.toLowerCase().includes(q) || m.desc.toLowerCase().includes(q)) {
                hits.push({ type: "Module", title: `${m.num}. ${m.name}`, section: "modules" });
            }
        }
        for (const w of this.state.data.workflows) {
            if (w.title.toLowerCase().includes(q)) hits.push({ type: "Workflow", title: w.title, section: "workflows" });
        }
        for (const r of this.state.data.routes) {
            if (r.endpoint.toLowerCase().includes(q) || r.purpose.toLowerCase().includes(q)) {
                hits.push({ type: "Route", title: `${r.method} ${r.endpoint}`, section: "api" });
            }
        }
        for (const b of this.state.data.business_rules) {
            if (b.rule.toLowerCase().includes(q) || b.desc.toLowerCase().includes(q)) {
                hits.push({ type: "Rule", title: `${b.id}: ${b.rule}`, section: "rules" });
            }
        }
        for (const dm of this.state.data.db_models) {
            if (dm.model.toLowerCase().includes(q) || dm.name.toLowerCase().includes(q)) {
                hits.push({ type: "Model", title: dm.model, section: "database" });
            }
        }
        return hits.slice(0, 18);
    }

    onGlobalInput(ev) {
        this.state.globalQuery = ev.target.value;
        this.state.showGlobalResults = this.state.globalQuery.trim().length >= 2;
    }

    async copyText(text, label = "Copied to clipboard") {
        try {
            await navigator.clipboard.writeText(String(text || ""));
            this.notification.add(label, { type: "success" });
        } catch {
            this.notification.add("Copy failed — select and copy manually.", { type: "warning" });
        }
    }

    printDocs() {
        window.print();
    }

    // Folder explorer flattening for crisp QWeb recursion-free rendering
    get flatFolderRows() {
        const q = (this.state.folderSearch || "").trim().toLowerCase();
        const out = [];
        const walk = (nodes, depth) => {
            for (const n of nodes || []) {
                const matchSelf = !q || n.name.toLowerCase().includes(q) || n.path.toLowerCase().includes(q);
                if (n.type === "folder") {
                    const isOpen = Boolean(q) || Boolean(this.state.expandedFolders[n.id]);
                    if (matchSelf || (q && JSON.stringify(n.children || []).toLowerCase().includes(q))) {
                        out.push({ node: n, depth, isOpen });
                        if (isOpen) walk(n.children, depth + 1);
                    }
                } else if (matchSelf) {
                    out.push({ node: n, depth, isOpen: false });
                }
            }
        };
        walk(this.state.data?.folders || [], 0);
        return out;
    }

    onRowClick(node) {
        this.state.selectedNode = node;
        if (node.type === "folder") {
            this.state.expandedFolders[node.id] = !this.state.expandedFolders[node.id];
        }
    }

    get filteredModules() {
        const q = (this.state.moduleSearch || "").trim().toLowerCase();
        const list = this.state.data?.modules || [];
        if (!q) return list;
        return list.filter((m) => m.name.toLowerCase().includes(q) || m.desc.toLowerCase().includes(q) || m.addon.toLowerCase().includes(q));
    }

    get filteredPermRows() {
        const mq = (this.state.roleModuleFilter || "").trim().toLowerCase();
        const list = this.state.data?.permission_matrix || [];
        if (!mq) return list;
        return list.filter((r) => r.module.toLowerCase().includes(mq));
    }

    get filteredRoles() {
        const rq = (this.state.roleSearch || "").trim().toLowerCase();
        const list = this.state.data?.roles || [];
        if (!rq) return list;
        return list.filter((r) => r.name.toLowerCase().includes(rq) || r.desc.toLowerCase().includes(rq));
    }

    permBadgeClass(perm) {
        if (perm === "Full Access") return "pdoc-pill pdoc-pill-ok";
        if (perm === "Create / Edit") return "pdoc-pill";
        if (perm === "View Only") return "pdoc-pill pdoc-pill-muted";
        if (perm === "Restricted") return "pdoc-pill pdoc-pill-warn";
        return "pdoc-pill pdoc-pill-bad";
    }

    get activeLayer() {
        return (this.state.data?.architecture_layers || []).find((l) => l.id === this.state.activeLayerId) || null;
    }

    get activeWorkflow() {
        return (this.state.data?.workflows || []).find((w) => w.id === this.state.activeWfId) || this.state.data?.workflows?.[0] || null;
    }

    get erEdgesCoords() {
        const map = {};
        for (const n of this.erNodes) map[n.id] = n;
        return ER_EDGES.map(([a, b]) => {
            const n1 = map[a];
            const n2 = map[b];
            return {
                x1: n1.x + n1.w / 2,
                y1: n1.y + 28,
                x2: n2.x + n2.w / 2,
                y2: n2.y + 28,
            };
        });
    }

    get filteredModels() {
        const q = (this.state.modelSearch || "").trim().toLowerCase();
        const list = this.state.data?.db_models || [];
        if (!q) return list;
        return list.filter((m) => m.model.toLowerCase().includes(q) || m.name.toLowerCase().includes(q));
    }

    get filteredRoutes() {
        const q = (this.state.apiSearch || "").trim().toLowerCase();
        const meth = this.state.apiMethod;
        return (this.state.data?.routes || []).filter((r) => {
            if (meth !== "ALL" && !r.method.includes(meth)) return false;
            if (!q) return true;
            return r.endpoint.toLowerCase().includes(q) || r.purpose.toLowerCase().includes(q) || r.handler.toLowerCase().includes(q);
        });
    }

    get filteredRules() {
        const q = (this.state.ruleSearch || "").trim().toLowerCase();
        const list = this.state.data?.business_rules || [];
        if (!q) return list;
        return list.filter((r) => r.rule.toLowerCase().includes(q) || r.module.toLowerCase().includes(q) || r.desc.toLowerCase().includes(q));
    }

    statusPillClass(st) {
        if (st === "Passed" || st === "Verified" || st === "Active" || st === "Implemented") return "pdoc-pill pdoc-pill-ok";
        if (st === "Failed") return "pdoc-pill pdoc-pill-bad";
        if (st === "Blocked" || st === "In Progress" || st === "Configurable" || st === "Pending Prod") return "pdoc-pill pdoc-pill-warn";
        return "pdoc-pill pdoc-pill-muted";
    }

    downloadSvg(elementId, filename) {
        const el = document.getElementById(elementId);
        if (!el) return;
        const xml = new XMLSerializer().serializeToString(el);
        const blob = new Blob([xml], { type: "image/svg+xml;charset=utf-8" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = filename;
        a.click();
        URL.revokeObjectURL(url);
        this.notification.add(`Downloaded ${filename}`, { type: "success" });
    }
}

registry.category("actions").add("pawcare_dashboard.docs", PawcareDocsUI);
