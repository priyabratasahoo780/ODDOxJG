/** @odoo-module */

import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { Component, useState, onWillStart } from "@odoo/owl";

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
            { id: "parents", label: "Pet Parents", icon: "fa-users", model: "res.partner", domain: [["is_pet_parent", "=", true]], ctx: { default_is_pet_parent: true, default_customer_rank: 1 } },
            { id: "pets", label: "Pets", icon: "fa-paw", model: "pawcare.pet" },
            { id: "appointments", label: "Appointments", icon: "fa-calendar", model: "pawcare.appointment", viewModes: [[false, "calendar"], [false, "list"], [false, "form"]] },
            { id: "consultations", label: "Consultations", icon: "fa-stethoscope", model: "pawcare.consultation" },
            { id: "vaccinations", label: "Vaccinations", icon: "fa-medkit", model: "pawcare.vaccination" },
            { id: "grooming", label: "Grooming", icon: "fa-scissors", model: "pawcare.grooming" },
            { id: "boarding", label: "Boarding & Kennels", icon: "fa-bed", model: "pawcare.boarding.booking" },
            { id: "pharmacy", label: "Pharmacy & Inventory", icon: "fa-shopping-bag", model: "product.template", domain: [["is_pharmacy_product", "=", true]] },
            { id: "memberships", label: "Packages & Memberships", icon: "fa-id-card-o", model: "pawcare.membership" },
            { id: "billing", label: "Billing & Payments", icon: "fa-credit-card", model: "account.move", domain: [["move_type", "=", "out_invoice"]] },
            { id: "enquiries", label: "CRM & Enquiries", icon: "fa-comments", model: "pawcare.enquiry" },
            { id: "reports", label: "Reports & Analytics", icon: "fa-bar-chart", model: "account.move", domain: [["move_type", "=", "out_invoice"], ["state", "=", "posted"]], viewModes: [[false, "pivot"], [false, "graph"], [false, "list"]] },
            { id: "staff", label: "Staff Management", icon: "fa-user-md", model: "pawcare.staff" },
            { id: "settings", label: "Settings", icon: "fa-cog", model: "res.config.settings", viewModes: [[false, "form"]], ctx: { module: "pawcare_core" } },
        ];

        this.state = useState({
            loading: true,
            period: "this_month",
            searchQuery: "",
            searchResults: [],
            showSearch: false,
            data: null,
        });

        onWillStart(async () => {
            await this.loadData();
        });
    }

    async loadData(period = this.state.period) {
        this.state.period = period;
        this.state.loading = true;
        try {
            this.state.data = await this.orm.call(
                "pawcare.dashboard.service",
                "get_dashboard_data",
                [period]
            );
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
        this.state.searchResults = await this.orm.call(
            "pawcare.dashboard.service",
            "global_search",
            [q]
        );
        this.state.showSearch = this.state.searchResults.length > 0;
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

    onNavClick(item) {
        if (item.id === "dashboard") {
            this.loadData();
            return;
        }
        this.openAction(item.model, item.label, item.domain || [], item.viewModes || [[false, "list"], [false, "form"]], item.ctx || {});
    }

    openAction(resModel, name, domain = [], views = [[false, "list"], [false, "form"]], context = {}) {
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

    openRecord(resModel, resId) {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: resModel,
            res_id: resId,
            views: [[false, "form"]],
            target: "current",
        });
    }

    openCreate(resModel, name, context = {}) {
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
