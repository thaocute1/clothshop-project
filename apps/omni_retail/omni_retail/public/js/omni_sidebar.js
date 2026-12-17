(function () {
	const sidebarMarkup = `
		<aside id="omni-global-sidebar" aria-label="ClothShop navigation">
			<div class="omni-sidebar">
				<div class="omni-sidebar-brand"><span class="omni-sidebar-logo">C</span><span><b>Clothshop</b><small>BÁN LẺ ĐA KÊNH</small></span></div>
				<a class="omni-stock-brand" href="/boss" style="display:none">
					<img src="/assets/omni_retail/images/modaura-logo.jpg" alt="">
					<span><b>MODAURA</b><small>Hệ thống ERP</small></span>
				</a>
				<a class="omni-stock-back" href="/boss#stock-entry" style="display:none">
					<i class="fa fa-arrow-left" aria-hidden="true"></i> Yêu cầu chuyển hàng
				</a>
				<nav class="omni-sidebar-nav">
					<div class="omni-sidebar-group"><span>ĐIỀU HÀNH</span>
						<button type="button" data-dashboard-route="omni-dashboard"><i class="fa fa-home"></i>Tổng quan</button>
						<button type="button" data-home-route="point-of-sale"><i class="fa fa-shopping-cart"></i>Bán hàng POS</button>
						<button type="button" data-open-doctype="Sales Order"><i class="fa fa-list"></i>Đơn hàng</button>
						<button type="button" data-open-doctype="Return Request"><i class="fa fa-undo"></i>Trả hàng &amp; hoàn tiền</button>
					</div>
					<div class="omni-sidebar-group"><span>HÀNG HÓA &amp; KHO</span>
						<button type="button" data-open-doctype="Item"><i class="fa fa-cube"></i>Sản phẩm &amp; lô hàng</button>
						<button type="button" data-open-doctype="Retail Store"><i class="fa fa-map-marker"></i>Kho &amp; điểm bán</button>
						<button type="button" data-dashboard-route="query-report/Stock Balance"><i class="fa fa-cubes"></i>Tồn kho</button>
						<button type="button" data-open-doctype="Transfer Plan"><i class="fa fa-exchange"></i>Kế hoạch chuyển hàng</button>
						<button type="button" data-stock-entry><i class="fa fa-truck"></i>Yêu cầu chuyển hàng</button>
						<button type="button" data-open-doctype="Lot Receipt"><i class="fa fa-archive"></i>Nhập hàng theo lô</button>
					</div>
					<div class="omni-sidebar-group"><span>KINH DOANH ĐA KÊNH</span>
						<button type="button" data-open-doctype="Pricing Rule"><i class="fa fa-tags"></i>Khuyến mãi &amp; coupon</button>
						<button type="button" data-open-doctype="Customer"><i class="fa fa-users"></i>Khách hàng</button>
						<button type="button" data-dashboard-route="website-settings"><i class="fa fa-globe"></i>Cửa hàng trực tuyến</button>
					</div>
					<div class="omni-sidebar-group"><span>VẬN HÀNH &amp; PHÂN TÍCH</span>
						<button type="button" data-replenishment><i class="fa fa-shopping-bag"></i>Kế hoạch mua hàng AI</button>
						<button type="button" data-open-doctype="COD Remittance"><i class="fa fa-truck"></i>Shipper &amp; đối soát COD</button>
						<button type="button" data-dashboard-route="query-report/COD Remittance by Shipper"><i class="fa fa-bar-chart"></i>Báo cáo &amp; phân tích</button>
					</div>
					<div class="omni-sidebar-group"><span>QUẢN TRỊ</span>
						<button type="button" data-open-doctype="User"><i class="fa fa-user"></i>Người dùng &amp; phân quyền</button>
					</div>
				</nav>
			</div>
		</aside>`;

	function currentRoute() {
		return (frappe.get_route() || []).map(String);
	}

	function updateActive() {
		const sidebar = document.getElementById("omni-global-sidebar");
		if (!sidebar || !window.frappe || !frappe.get_route) return;
		const route = currentRoute();
		sidebar.querySelectorAll("button").forEach((button) => {
			const doctype = button.getAttribute("data-open-doctype");
			const dashboardRoute = button.getAttribute("data-dashboard-route");
			const homeRoute = button.getAttribute("data-home-route");
			let active = false;
			if (button.hasAttribute("data-stock-entry")) active = route[1] === "Stock Entry";
			else if (doctype) active = (route[0] === "List" && route[1] === doctype) || (route[0] === "Form" && route[1] === doctype);
			else if (dashboardRoute) active = route.join("/") === dashboardRoute;
			else if (homeRoute) active = route[0] === homeRoute;
			button.classList.toggle("is-active", active);
		});
	}

	function mount() {
		if (!window.frappe || !document.body) return;
		if (!document.getElementById("omni-global-sidebar")) {
			document.body.insertAdjacentHTML("afterbegin", sidebarMarkup);
			document.body.classList.add("omni-global-sidebar-enabled");
		}
		updateActive();
	}

	if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", mount, { once: true });
	else mount();

	document.addEventListener("click", (event) => {
		const button = event.target.closest("#omni-global-sidebar button");
		if (!button || !window.frappe) return;
		const doctype = button.getAttribute("data-open-doctype");
		const homeRoute = button.getAttribute("data-home-route");
		const route = button.getAttribute("data-dashboard-route");
		if (button.hasAttribute("data-stock-entry")) window.location.assign("/boss#stock-entry");
		else if (doctype) frappe.set_route("List", doctype);
		else if (homeRoute) frappe.set_route(homeRoute);
		else if (route) frappe.set_route(...route.split("/"));
	});

	if (window.frappe && frappe.router && frappe.router.on) frappe.router.on("change", updateActive);
})();
