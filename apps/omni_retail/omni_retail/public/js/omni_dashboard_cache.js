// Desk Pages are cached in localStorage by Frappe outside developer mode.
// Bump this version when the Omni Dashboard page controller changes so clients
// fetch the updated Page script once instead of keeping an older copy.
(() => {
	const pageCacheKey = "_page:omni-dashboard";
	const versionKey = "_omni-dashboard-client-version";
	const version = "dashboard-reference-sidebar-v2";

	try {
		if (window.localStorage.getItem(versionKey) !== version) {
			window.localStorage.removeItem(pageCacheKey);
			window.localStorage.setItem(versionKey, version);
		}
	} catch (error) {
		// Storage may be disabled by the browser; the page can still load normally.
	}
})();
