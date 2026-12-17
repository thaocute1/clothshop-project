// Khóa thanh tìm kiếm Awesomebar & tự đưa các vai trò vận hành ra đúng cổng Zero-ERP nếu trượt vào /app
(function () {
	const replenishmentUrl = "/#replenishment";
	document.addEventListener("click", (event) => {
		if (event.target.closest("[data-replenishment]")) window.location.assign(replenishmentUrl);
	});

	function targetPortalForRoles() {
		if (!window.frappe || !frappe.session) return null;
		const user = frappe.session.user;
		if (!user || user === "Guest" || user === "Administrator") return null;
		const roles =
			(frappe.boot && frappe.boot.user && frappe.boot.user.roles) ||
			frappe.user_roles ||
			[];
		if (roles.includes("System Manager")) return null;
		if (roles.includes("Quản lý điểm bán lẻ")) return "/boss";
		if (roles.includes("Quản lý kho")) return "/warehouse-hub";
		if (roles.includes("Nhân viên bán hàng")) return "/pos-hub";
		if (roles.includes("Shipper")) return "/shipper";
		return null;
	}

	function enforceDeskGuard() {
		const target = targetPortalForRoles();
		if (!target) return;
		if (!document.getElementById("cs-desk-guard-style")) {
			const style = document.createElement("style");
			style.id = "cs-desk-guard-style";
			style.textContent = ".search-bar, .navbar-home, .dropdown-help, .standard-sidebar { display: none !important; }";
			document.head.appendChild(style);
		}
		if (window.location.pathname === "/app" || window.location.pathname.startsWith("/app/")) {
			window.location.replace(target);
		}
	}

	if (document.readyState === "loading") {
		document.addEventListener("DOMContentLoaded", enforceDeskGuard);
	} else {
		enforceDeskGuard();
	}
	if (window.jQuery) {
		window.jQuery(document).on("app_ready", enforceDeskGuard);
	} else {
		document.addEventListener("app_ready", enforceDeskGuard);
	}
})();
