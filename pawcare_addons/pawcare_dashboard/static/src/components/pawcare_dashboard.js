/** @odoo-module */

import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { Component, useState, onWillStart } from "@odoo/owl";
import { filterNavForUser } from "./pawcare_rbac";

const IMG_BASE = "/pawcare_dashboard/static/src/img";

const AVATAR_FALLBACKS = [
    `${IMG_BASE}/avatar_dog_golden.jpg`,
    `${IMG_BASE}/avatar_cat_persian.jpg`,
    `${IMG_BASE}/avatar_dog_gsd.jpg`,
    `${IMG_BASE}/avatar_dog_beagle.jpg`,
];

export class PawcareDashboard extends Component {
    static template = "pawcare_dashboard.PawcareDashboard";

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");

        this.imgBase = IMG_BASE;
        this.navItems = [
            { id: "dashboard", label: "Dashboard", icon: "fa-home", active: true },
            { id: "parents", label: "Pet Parents", icon: "fa-users", clientAction: "pawcare_dashboard.pet_parents" },
            { id: "pets", label: "Pets", icon: "fa-paw", clientAction: "pawcare_dashboard.pets" },
            { id: "appointments", label: "Appointments", icon: "fa-calendar", clientAction: "pawcare_dashboard.appointments" },
            { id: "consultations", label: "Consultations", icon: "fa-stethoscope", clientAction: "pawcare_dashboard.vet_consultation" },
            { id: "vaccinations", label: "Vaccinations", icon: "fa-medkit", clientAction: "pawcare_dashboard.vaccinations" },
            { id: "grooming", label: "Grooming", icon: "fa-scissors", clientAction: "pawcare_dashboard.grooming" },
            { id: "boarding", label: "Boarding & Kennels", icon: "fa-home", clientAction: "pawcare_dashboard.boarding" },
            { id: "pharmacy", label: "Pharmacy & Inventory", icon: "fa-briefcase", clientAction: "pawcare_dashboard.pharmacy" },
            { id: "memberships", label: "Packages & Memberships", icon: "fa-calendar-check-o", clientAction: "pawcare_dashboard.memberships" },
            { id: "billing", label: "Billing & Payments", icon: "fa-credit-card", clientAction: "pawcare_dashboard.billing" },
            { id: "enquiries", label: "CRM & Enquiries", icon: "fa-commenting", clientAction: "pawcare_dashboard.crm_enquiries" },
            { id: "reports", label: "Reports & Analytics", icon: "fa-bar-chart", clientAction: "pawcare_dashboard.reports" },
            { id: "staff", label: "Staff Management", icon: "fa-users", clientAction: "pawcare_dashboard.staff" },
            { id: "settings", label: "Settings", icon: "fa-cog", clientAction: "pawcare_dashboard.settings" },
            { id: "docs", label: "Documentation", icon: "fa-book", clientAction: "pawcare_dashboard.docs" },
        ];

        this.state = useState({
            loading: true,
            errorMessage: "",
            period: "this_month",
            searchQuery: "",
            searchResults: [],
            showSearch: false,
            showAlerts: false,
            showProfileMenu: false,
            mobileMenuOpen: false,
            data: null,
        });

        onWillStart(async () => {
            this.navItems = await filterNavForUser(this.orm, this.navItems);
            await this.loadData();
        });
    }

    async loadData(period = this.state.period) {
        this.state.period = period;
        this.state.loading = true;
        this.state.errorMessage = "";
        try {
            this.state.data = await this.orm.call(
                "pawcare.dashboard.service",
                "get_dashboard_data",
                [period]
            );
        } catch (err) {
            this.state.errorMessage = err?.data?.message || err?.message || "Unable to load PawCare dashboard data. Please try again.";
        } finally {
            this.state.loading = false;
        }
    }

    async onSearchInput(ev) {
        const q = ev.target.value;
        this.state.searchQuery = q;
        if (q.trim().length < 2) {
            this.state.searchResults = [];
            this.state.showSearch = false;
            return;
        }
        try {
            this.state.searchResults = await this.orm.call(
                "pawcare.dashboard.service",
                "global_search",
                [q]
            );
            this.state.showSearch = this.state.searchResults.length > 0;
        } catch {
            this.state.searchResults = [];
            this.state.showSearch = false;
        }
    }

    closeSearch() {
        setTimeout(() => {
            this.state.showSearch = false;
        }, 180);
    }

    formatINR(value) {
        const num = Math.round(Number(value || 0));
        return "₹" + num.toLocaleString("en-IN");
    }

    getPetAvatar(appt) {
        if (appt.has_image && appt.pet_id) {
            return `/web/image?model=pawcare.pet&id=${appt.pet_id}&field=image_128`;
        }
        if (appt.species === "cat") {
            return `${IMG_BASE}/avatar_cat_persian.jpg`;
        }
        return AVATAR_FALLBACKS[appt.avatar_slot % AVATAR_FALLBACKS.length];
    }

    getUserAvatarUrl() {
        const uid = this.state.data?.user?.id;
        return uid ? `/web/image?model=res.users&id=${uid}&field=avatar_128` : "";
    }

    // Build smooth SVG cubic-bezier area chart from live series
    get revenueChart() {
        const series = this.state.data?.revenue_overview?.series || [];
        const W = 460;
        const H = 165;
        const padL = 44;
        const padR = 14;
        const padT = 14;
        const padB = 26;
        const innerW = W - padL - padR;
        const innerH = H - padT - padB;

        const maxVal = Math.max(...series.map((s) => s.amount), 1000);
        const niceMax = Math.ceil(maxVal / 50000) * 50000 || 50000;

        const fmtTick = (v) => {
            if (v === 0) return "0K";
            if (v >= 100000) return `${(v / 100000).toFixed(v % 100000 === 0 ? 0 : 1)}L`;
            return `${Math.round(v / 1000)}K`;
        };

        const yTicks = [0, 0.25, 0.5, 0.75, 1].map((t) => ({
            y: padT + innerH * (1 - t),
            label: fmtTick(niceMax * t),
        }));

        const pts = series.map((s, idx) => {
            const x = series.length > 1 ? padL + (innerW * idx) / (series.length - 1) : padL + innerW / 2;
            const y = padT + innerH * (1 - Math.min(s.amount / niceMax, 1));
            return { x: Number(x.toFixed(1)), y: Number(y.toFixed(1)), label: s.label, amount: s.amount };
        });

        let linePath = "";
        let areaPath = "";
        if (pts.length > 0) {
            linePath = `M ${pts[0].x} ${pts[0].y}`;
            for (let i = 1; i < pts.length; i++) {
                const prev = pts[i - 1];
                const curr = pts[i];
                const cx = ((prev.x + curr.x) / 2).toFixed(1);
                linePath += ` C ${cx} ${prev.y}, ${cx} ${curr.y}, ${curr.x} ${curr.y}`;
            }
            const baseY = padT + innerH;
            areaPath = `${linePath} L ${pts[pts.length - 1].x} ${baseY} L ${pts[0].x} ${baseY} Z`;
        }

        return { W, H, padL, padR: W - padR, yTicks, pts, linePath, areaPath };
    }

    // Donut geometry helper for Kennel Overview (r=42, circumference=263.89)
    get kennelDonut() {
        const pct = Math.max(0, Math.min(100, this.state.data?.kennel_overview?.occupancy_pct || 0));
        const r = 42;
        const c = 2 * Math.PI * r;
        const occupiedDash = (pct / 100) * c;
        const availDash = c - occupiedDash;
        return {
            occupiedStyle: `stroke-dasharray: ${occupiedDash.toFixed(1)} ${c.toFixed(1)}; stroke-dashoffset: 0;`,
            availStyle: `stroke-dasharray: ${availDash.toFixed(1)} ${c.toFixed(1)}; stroke-dashoffset: -${occupiedDash.toFixed(1)};`,
        };
    }

    // Multi-segment donut geometry for Service Performance
    get serviceDonutSegments() {
        const items = this.state.data?.service_performance || [];
        const r = 40;
        const c = 2 * Math.PI * r;
        let offset = 0;
        const totalPct = items.reduce((acc, it) => acc + (it.pct || 0), 0) || 100;
        return items.map((it) => {
            const frac = (it.pct || 0) / totalPct;
            const len = frac * c;
            const seg = {
                ...it,
                dashArray: `${len.toFixed(1)} ${c.toFixed(1)}`,
                dashOffset: `-${offset.toFixed(1)}`,
            };
            offset += len;
            return seg;
        });
    }

    toggleAlerts() {
        this.state.showAlerts = !this.state.showAlerts;
        this.state.showProfileMenu = false;
    }

    toggleProfileMenu() {
        this.state.showProfileMenu = !this.state.showProfileMenu;
        this.state.showAlerts = false;
    }

    toggleMobileMenu() {
        this.state.mobileMenuOpen = !this.state.mobileMenuOpen;
    }

    closePopovers() {
        this.state.showAlerts = false;
        this.state.showProfileMenu = false;
    }

    onNavClick(item) {
        this.state.mobileMenuOpen = false;
        if (item.id === "dashboard") {
            this.loadData();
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
        this.openAction(item.model, item.label, item.domain || [], item.viewModes || [[false, "list"], [false, "form"]], item.ctx || {});
    }

    openAction(resModel, name, domain = [], views = [[false, "list"], [false, "form"]], context = {}) {
        const tagMap = {
            "pawcare.pet": "pawcare_dashboard.pets",
            "pawcare.enquiry": "pawcare_dashboard.crm_enquiries",
            "pawcare.appointment": "pawcare_dashboard.appointments",
            "pawcare.kennel": "pawcare_dashboard.boarding",
            "pawcare.vaccination": "pawcare_dashboard.vaccinations",
            "product.template": "pawcare_dashboard.pharmacy",
            "stock.lot": "pawcare_dashboard.pharmacy",
            "account.move": "pawcare_dashboard.billing",
        };
        if (tagMap[resModel]) {
            this.action.doAction({
                type: "ir.actions.client",
                tag: tagMap[resModel],
                name: name || "PawCare",
            });
            return;
        }
        this.action.doAction({
            type: "ir.actions.act_window",
            name,
            res_model: resModel,
            view_mode: views.map((v) => v[1]).join(","),
            views,
            domain,
            context,
        });
    }

    openClientTag(tag, name = "") {
        this.action.doAction({
            type: "ir.actions.client",
            tag,
            name: name || "PawCare",
        });
    }

    openRecord(resModel, resId) {
        if (resModel === "res.partner") {
            this.action.doAction({
                type: "ir.actions.client",
                tag: "pawcare_dashboard.pet_parents",
                name: "Pet Parents",
                params: { page: "detail", parent_id: resId },
            });
            return;
        }
        if (resModel === "pawcare.pet") {
            this.action.doAction({
                type: "ir.actions.client",
                tag: "pawcare_dashboard.pets",
                name: "Pet Profiles",
                params: { page: "detail", pet_id: resId },
            });
            return;
        }
        if (resModel === "pawcare.appointment") {
            this.action.doAction({
                type: "ir.actions.client",
                tag: "pawcare_dashboard.appointments",
                name: "Appointment Management",
                params: { page: "booking", appt_id: resId },
            });
            return;
        }
        if (resModel === "account.move") {
            this.action.doAction({
                type: "ir.actions.client",
                tag: "pawcare_dashboard.billing",
                name: "Billing & Payments",
            });
            return;
        }
        if (resModel === "pawcare.vaccination") {
            this.action.doAction({
                type: "ir.actions.client",
                tag: "pawcare_dashboard.vaccinations",
                name: "Vaccination Management",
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

    openCreate(resModel, name, context = {}) {
        if (resModel === "pawcare.pet") {
            this.action.doAction({
                type: "ir.actions.client",
                tag: "pawcare_dashboard.pets",
                name: "Add New Pet",
                params: { page: "form" },
            });
            return;
        }
        if (resModel === "pawcare.appointment") {
            this.action.doAction({
                type: "ir.actions.client",
                tag: "pawcare_dashboard.appointments",
                name: "Book Appointment",
                params: { page: "booking" },
            });
            return;
        }
        if (resModel === "account.move") {
            this.action.doAction({
                type: "ir.actions.client",
                tag: "pawcare_dashboard.billing",
                name: "Billing & Payments",
            });
            return;
        }
        this.action.doAction({
            type: "ir.actions.act_window",
            name,
            res_model: resModel,
            views: [[false, "form"]],
            context,
            target: "current",
        });
    }
}

registry.category("actions").add("pawcare_dashboard.main_dashboard", PawcareDashboard);
