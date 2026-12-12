frappe.listview_settings["Purchase Plan"] = {
	get_indicator(doc) {
		const color = {
			"Đang chạy": "orange", "Chờ duyệt": "yellow", "Đã tạo PO": "blue",
			"Đã gửi NCC": "green", "Từ chối": "red", "Lỗi": "red",
		}[doc.status] || "gray";
		return [doc.status, color, "status,=," + doc.status];
	},
	onload(listview) {
		listview.page.add_inner_button("Chạy AI dự báo ngay", () => {
			frappe.call({
				method: "omni_retail.forecasting.tasks.get_forecast_dialog_defaults",
			}).then((r) => {
				const cfg = r.message || {};
				const today = cfg.today || frappe.datetime.get_today();
				const defaultFrom = cfg.default_forecast_from || today;
				const defaultTo = cfg.default_forecast_to || frappe.datetime.add_days(today, 37);

				const dialog = new frappe.ui.Dialog({
					title: "Chạy AI dự báo & lập kế hoạch mua hàng",
					fields: [
						{
							fieldname: "forecast_from",
							fieldtype: "Date",
							label: "Dự báo từ ngày",
							reqd: 1,
							default: defaultFrom,
							onchange() {
								updateHorizonHint();
							},
						},
						{
							fieldname: "forecast_to",
							fieldtype: "Date",
							label: "Dự báo đến ngày",
							reqd: 1,
							default: defaultTo,
							onchange() {
								updateHorizonHint();
							},
						},
						{
							fieldname: "horizon_hint",
							fieldtype: "HTML",
						},
						{
							fieldname: "use_ai",
							fieldtype: "Check",
							label: "Dùng AI phân tích mùa vụ & khuyến mãi",
							default: cfg.ai_enabled ? 1 : 0,
						},
					],
					primary_action_label: "Chạy AI dự báo",
					primary_action(values) {
						if (!values.forecast_from || !values.forecast_to || values.forecast_to <= values.forecast_from) {
							frappe.msgprint("Ngày dự báo đến phải lớn hơn ngày dự báo từ.");
							return;
						}
						frappe.call({
							method: "omni_retail.forecasting.tasks.run_now",
							args: {
								forecast_from: values.forecast_from,
								forecast_to: values.forecast_to,
								use_ai: values.use_ai ? 1 : 0,
							},
							freeze: true,
							freeze_message: "Đang khởi tạo kế hoạch dự báo...",
						}).then((res) => {
							dialog.hide();
							const msg = res.message || {};
							const planName = typeof msg === "string" ? null : msg.plan_name;
							listview.refresh();

							if (!planName) {
								frappe.show_alert({
									message: "Đã đưa vào hàng đợi. Kế hoạch sẽ xuất hiện trong danh sách sau ít phút.",
									indicator: "blue",
								}, 8);
								return;
							}

							frappe.show_alert({
								message: `Đang chạy AI dự báo (${planName}) từ ${frappe.datetime.str_to_user(values.forecast_from)} đến ${frappe.datetime.str_to_user(values.forecast_to)}... Hệ thống sẽ tự mở khi xong.`,
								indicator: "blue",
							}, 8);

							let finished = false;
							let pollTimer = null;
							const finishAndOpen = (status) => {
								if (finished) return;
								finished = true;
								if (pollTimer) clearInterval(pollTimer);
								frappe.realtime.off("omni_purchase_plan_done", onRealtimeDone);
								listview.refresh();
								frappe.show_alert({
									message: status === "Lỗi"
										? `Kế hoạch ${planName} gặp lỗi khi chạy.`
										: `Đã lập xong kế hoạch ${planName}!`,
									indicator: status === "Lỗi" ? "red" : "green",
								}, 6);
								frappe.set_route("Form", "Purchase Plan", planName);
							};

							const onRealtimeDone = (payload) => {
								if (payload && payload.name === planName) {
									finishAndOpen(payload.error ? "Lỗi" : "Chờ duyệt");
								}
							};
							frappe.realtime.on("omni_purchase_plan_done", onRealtimeDone);

							let attempts = 0;
							pollTimer = setInterval(() => {
								attempts += 1;
								if (finished || attempts > 90) {
									clearInterval(pollTimer);
									frappe.realtime.off("omni_purchase_plan_done", onRealtimeDone);
									return;
								}
								frappe.db.get_value("Purchase Plan", planName, "status").then((resp) => {
									const st = resp && resp.message && resp.message.status;
									if (st && st !== "Đang chạy") {
										finishAndOpen(st);
									}
								});
							}, 2000);
						});
					},
				});

				function updateHorizonHint() {
					const fromDate = dialog.get_value("forecast_from");
					const toDate = dialog.get_value("forecast_to");
					const $hint = dialog.fields_dict.horizon_hint.$wrapper;
					if (!fromDate || !toDate) {
						$hint.html("");
						return;
					}
					const days = frappe.datetime.get_diff(toDate, fromDate);
					if (days <= 0) {
						$hint.html('<div class="text-danger small mb-2">Ngày dự báo đến phải lớn hơn ngày dự báo từ.</div>');
					} else {
						$hint.html(
							`<div class="text-muted small mb-2">Khoảng dự báo: <strong>${days} ngày</strong> (${frappe.datetime.str_to_user(fromDate)} → ${frappe.datetime.str_to_user(toDate)}).</div>`
						);
					}
				}

				dialog.show();
				updateHorizonHint();
			});
		});
	},
};
