// Dialog dùng chung cho Điều phối chi nhánh (Order Routing) & Phân giao Shipper trên Desk
(function () {
	const esc = (v) => frappe.utils.escape_html(String(v == null ? "" : v));

	function isDispatcher() {
		const roles = frappe.user_roles || [];
		return (
			frappe.session.user === "Administrator" ||
			roles.includes("System Manager") ||
			roles.includes("Quản lý điểm bán lẻ")
		);
	}

	function openStoreRoutingDialog(salesOrderName, onDone) {
		frappe.call({
			method: "omni_retail.orders.dispatch.suggest_store_for_order",
			args: { sales_order_name: salesOrderName },
			freeze: true,
			freeze_message: "Đang phân tích tồn kho & vị trí các chi nhánh...",
		}).then((r) => {
			const data = r.message || {};
			const stores = data.stores || [];
			const statusBadge = {
				full: '<span class="indicator-pill green">Đủ hàng 100%</span>',
				partial: '<span class="indicator-pill orange">Thiếu một phần</span>',
				empty: '<span class="indicator-pill red">Hết hàng</span>',
			};

			const rowsHtml = stores
				.map((st) => {
					const itemsHtml = (st.items || [])
						.map((it) => {
							const cls = it.sufficient ? "text-success" : "text-danger";
							return `<div class="${cls}" style="font-size:12px;">
								${esc(it.item_code)}: cần <b>${it.required_qty}</b> / khả dụng <b>${it.available_qty}</b>
							</div>`;
						})
						.join("");
					const recBadge = st.is_recommended
						? ' <span class="indicator-pill blue" style="margin-left:4px;">Đề xuất tốt nhất</span>'
						: "";
					const curBadge =
						data.current_store === st.store_name
							? ' <span class="indicator-pill gray" style="margin-left:4px;">Đang gán</span>'
							: "";
					return `<tr>
						<td>
							<b>${esc(st.display_name)}</b>${recBadge}${curBadge}
							<div class="text-muted small">${esc(st.address || st.city || "")}</div>
							<div class="small" style="color:#2874b8;">${esc(st.geo_label)}${st.distance_km != null ? ` (~${st.distance_km} km)` : ""}</div>
						</td>
						<td>
							${statusBadge[st.stock_status] || ""}
							<div style="margin-top:4px;">${itemsHtml}</div>
						</td>
						<td style="text-align:center;"><b>${st.active_orders}</b> đơn</td>
						<td style="text-align:right;vertical-align:middle;">
							<button type="button" class="btn btn-xs ${st.is_recommended ? "btn-primary" : "btn-default"} omni-pick-store"
								data-store="${esc(st.store_name)}"
								data-reason="${esc(st.routing_reason || "")}">
								Chọn chi nhánh
							</button>
						</td>
					</tr>`;
				})
				.join("");

			const html = `
				<div class="mb-3 small text-muted">
					<b>Đơn hàng:</b> <code>${esc(salesOrderName)}</code>
					${data.customer_address ? ` · <b>Địa chỉ khách:</b> ${esc(data.customer_address)}` : ""}
				</div>
				<div style="overflow-x:auto;">
					<table class="table table-bordered table-sm" style="margin-bottom:0;">
						<thead>
							<tr style="background:#f8f9fa;">
								<th>Chi nhánh &amp; Khu vực</th>
								<th>Tồn kho khả dụng</th>
								<th style="text-align:center;">Tải hiện tại</th>
								<th style="text-align:right;">Thao tác</th>
							</tr>
						</thead>
						<tbody>${rowsHtml || '<tr><td colspan="4" class="text-center text-muted">Chưa có chi nhánh đang hoạt động.</td></tr>'}</tbody>
					</table>
				</div>
			`;

			const d = new frappe.ui.Dialog({
				title: `Chia đơn ${salesOrderName} về chi nhánh POS`,
				size: "large",
				fields: [{ fieldname: "store_table", fieldtype: "HTML", options: html }],
			});
			d.show();

			d.$wrapper.on("click", ".omni-pick-store", function () {
				const storeName = $(this).attr("data-store");
				const reason = $(this).attr("data-reason");
				frappe.call({
					method: "omni_retail.orders.dispatch.assign_order_to_store",
					args: {
						sales_order_name: salesOrderName,
						store_name: storeName,
						auto_reserve: 1,
						routing_reason: reason,
					},
					freeze: true,
					freeze_message: `Đang điều phối đơn về ${storeName}...`,
				}).then((res) => {
					d.hide();
					const data = (res && res.message) || {};
					const sd = data.shipper_dispatch || {};
					let msg = `Đã điều phối ${salesOrderName} về ${storeName}.`;
					let indicator = "green";
					if (sd.dispatched) {
						msg = `Đã chia ${salesOrderName} về ${storeName} và tự động giao cho Shipper ${sd.shipper_name || sd.shipper}.`;
					} else if (sd.status === "Chờ điều phối Shipper") {
						msg = `Đã chia ${salesOrderName} về ${storeName}. Đưa vào hàng chờ Shipper thủ công: ${sd.reason || ""}`;
						indicator = "orange";
					}
					frappe.show_alert({ message: msg, indicator });
					if (typeof onDone === "function") onDone();
				});
			});
		});
	}

	function openShipperDispatchDialog(salesOrderName, onDone) {
		frappe.call({
			method: "omni_retail.orders.dispatch.list_shippers_with_load",
			args: { sales_order_name: salesOrderName, include_inactive: 1 },
			freeze: true,
			freeze_message: "Đang tải danh sách Shipper thuộc chi nhánh POS...",
		}).then((r) => {
			const shippers = r.message || [];
			if (!shippers.length) {
				frappe.msgprint(
					"Chi nhánh POS của đơn này chưa có tài khoản Shipper nào được cấu hình trong «POS Shipper»."
				);
				return;
			}
			const rowsHtml = shippers
				.map((s) => {
					const badge = s.is_recommended
						? ' <span class="indicator-pill green">Đề xuất tối ưu</span>'
						: s.is_eligible
							? ' <span class="indicator-pill blue">Sẵn sàng</span>'
							: ' <span class="indicator-pill red">Không khả dụng</span>';
					const cap = s.max_active_orders > 0 ? `${s.active_deliveries} / ${s.max_active_orders}` : `${s.active_deliveries} (không giới hạn)`;
					const reasonHtml = s.ineligible_reason
						? `<div class="text-danger small" style="margin-top:2px;">${esc(s.ineligible_reason)}</div>`
						: "";
					const btnAttr = s.is_eligible
						? `class="btn btn-xs ${s.is_recommended ? "btn-primary" : "btn-default"} omni-pick-shipper" data-user="${esc(s.user)}"`
						: `class="btn btn-xs btn-default" disabled title="${esc(s.ineligible_reason || "Không khả dụng")}"`;
					return `<tr>
						<td>
							<b>${esc(s.full_name)}</b>${badge}
							<div class="text-muted small">${esc(s.user)}${s.mobile_no ? " · " + esc(s.mobile_no) : ""} · POS: <b>${esc(s.retail_store || "Chưa gán")}</b></div>
							${reasonHtml}
						</td>
						<td style="text-align:center;"><b>${esc(cap)}</b><div class="text-muted small">đơn đang giao</div></td>
						<td style="text-align:right;vertical-align:middle;">
							<button type="button" ${btnAttr}>Giao đơn</button>
						</td>
					</tr>`;
				})
				.join("");

			const d = new frappe.ui.Dialog({
				title: `Phân giao Shipper cho đơn ${salesOrderName}`,
				size: "large",
				fields: [
					{
						fieldname: "dispatch_immediately",
						fieldtype: "Check",
						label: "Đẩy thẳng sang trạng thái «Đang giao hàng» (hiện ngay tab Đang giao trên app Shipper)",
						default: 1,
					},
					{
						fieldname: "shipper_table",
						fieldtype: "HTML",
						options: `<table class="table table-bordered table-sm" style="margin-top:8px;margin-bottom:0;">
							<thead><tr style="background:#f8f9fa;"><th>Shipper &amp; Chi nhánh POS</th><th style="text-align:center;">Tải / Giới hạn</th><th style="text-align:right;">Thao tác</th></tr></thead>
							<tbody>${rowsHtml}</tbody>
						</table>`,
					},
				],
			});
			d.show();

			d.$wrapper.on("click", ".omni-pick-shipper", function () {
				const shipperUser = $(this).attr("data-user");
				const immediate = d.get_value("dispatch_immediately") ? 1 : 0;
				frappe.call({
					method: "omni_retail.orders.dispatch.assign_shipper_to_order",
					args: {
						sales_order_name: salesOrderName,
						shipper_user: shipperUser,
						dispatch_immediately: immediate,
					},
					freeze: true,
					freeze_message: "Đang phân giao đơn cho Shipper...",
				}).then((res) => {
					d.hide();
					const msg = res.message || {};
					frappe.show_alert({
						message: `Đã phân giao ${salesOrderName} cho ${msg.shipper_name || shipperUser} (${msg.omni_status || ""}).`,
						indicator: "green",
					});
					if (typeof onDone === "function") onDone();
				});
			});
		});
	}

	function openCreateShipperDialog(onDone) {
		const d = new frappe.ui.Dialog({
			title: "Tạo tài khoản Shipper & Gán chi nhánh POS",
			fields: [
				{ fieldname: "email", fieldtype: "Data", options: "Email", label: "Email đăng nhập", reqd: 1 },
				{ fieldname: "full_name", fieldtype: "Data", label: "Họ và tên Shipper", reqd: 1 },
				{ fieldname: "mobile_no", fieldtype: "Data", label: "Số điện thoại" },
				{ fieldname: "password", fieldtype: "Password", label: "Mật khẩu (bắt buộc nếu tạo mới)", description: "Tối thiểu 6 ký tự" },
				{ fieldname: "cb1", fieldtype: "Column Break" },
				{ fieldname: "retail_store", fieldtype: "Link", options: "Retail Store", label: "Chi nhánh POS phụ trách", reqd: 1 },
				{ fieldname: "max_active_orders", fieldtype: "Int", label: "Giới hạn đơn tối đa", default: 5 },
				{ fieldname: "priority", fieldtype: "Int", label: "Độ ưu tiên (nhỏ ưu tiên hơn)", default: 10 },
				{ fieldname: "vehicle_plate", fieldtype: "Data", label: "Biển số xe" },
				{ fieldname: "is_active", fieldtype: "Check", label: "Đang hoạt động", default: 1 },
				{ fieldname: "can_accept_orders", fieldtype: "Check", label: "Có khả năng nhận đơn", default: 1 },
			],
			primary_action_label: "Lưu Shipper",
			primary_action(values) {
				frappe.call({
					method: "omni_retail.omni_retail.doctype.pos_shipper.pos_shipper.create_pos_shipper",
					args: values,
					freeze: true,
					freeze_message: "Đang tạo tài khoản & phân quyền Shipper...",
				}).then((r) => {
					d.hide();
					const doc = r.message || {};
					frappe.show_alert({
						message: `Đã lưu Shipper ${doc.shipper_name || values.full_name} cho chi nhánh ${doc.retail_store || values.retail_store}.`,
						indicator: "green",
					});
					if (typeof onDone === "function") onDone();
				});
			},
		});
		d.show();
	}

	window.omni_dispatch = {
		isDispatcher,
		openStoreRoutingDialog,
		openShipperDispatchDialog,
		openCreateShipperDialog,
	};
})();
