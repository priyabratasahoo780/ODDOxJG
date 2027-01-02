/** @odoo-module */

let _cachedAllowedNav = null;
let _cachedMeta = null;

export async function getPawcarePermissions(orm, forceRefresh = false) {
    if (_cachedMeta && !forceRefresh) {
        return _cachedMeta;
    }
    try {
        const res = await orm.call("pawcare.dashboard.service", "get_nav_permissions", []);
        _cachedMeta = res;
        _cachedAllowedNav = Array.isArray(res?.allowed_nav) ? res.allowed_nav : null;
        return res;
    } catch {
        return null;
    }
}

export async function filterNavForUser(orm, navItems) {
    const meta = await getPawcarePermissions(orm);
    if (!meta || !Array.isArray(meta.allowed_nav)) {
        return navItems.filter((i) => i.id === "dashboard");
    }
    const allowed = new Set(meta.allowed_nav);
    return navItems.filter((i) => allowed.has(i.id));
}

export function clearPawcarePermissionsCache() {
    _cachedAllowedNav = null;
    _cachedMeta = null;
}
