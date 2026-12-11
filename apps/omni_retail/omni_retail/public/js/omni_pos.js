(function () {
	const COLOR_SWATCHES = {
		"đen": "#1f2937",
		"den": "#1f2937",
		"trắng": "#ffffff",
		"trang": "#ffffff",
		"xanh navy": "#1e3a5f",
		"navy": "#1e3a5f",
		"xanh dương": "#2563eb",
		"xanh": "#2563eb",
		"be": "#d9cbb8",
		"kem": "#efe7d6",
		"xám": "#8b95a1",
		"xam": "#8b95a1",
		"đỏ": "#c83e3b",
		"do": "#c83e3b",
		"đỏ đô": "#7f1d1d",
		"nâu": "#7c5339",
		"xanh rêu": "#4a5d43",
		"hồng": "#e78fa3",
		"vàng": "#eab308",
	};

	function swatchHex(colorName) {
		const key = String(colorName || "").trim().toLowerCase();
		return COLOR_SWATCHES[key] || "#94a3b8";
	}

	function escapeHtml(val) {
		return frappe.utils.escape_html(String(val == null ? "" : val));
	}

	function formatVnd(amount, currency) {
		const num = Math.round(flt(amount || 0));
		if (!currency || currency === "VND") {
			return num.toLocaleString("vi-VN") + " ₫";
		}
		return format_currency(amount, currency, 0);
	}

	function cleanAttr(val) {
		return val === undefined || val === null || val === "undefined" || val === "null" ? undefined : val;
	}

	function openSizePickerModal(group, onConfirm) {
		// Remove any existing modal
		$(".omni-size-modal-backdrop").remove();

		const variants = group.variants || [];
		const firstInStock = variants.find((v) => !v.is_stock_item || flt(v.actual_qty) > 0) || variants[0];
		let selectedCode = firstInStock ? firstInStock.item_code : "";
		let qty = 1;

		const colorBadge = group.color
			? `<span class="omni-pos-color-pill">
					<span class="omni-pos-swatch" style="background:${swatchHex(group.color)}"></span>
					${escapeHtml(group.color)}
			   </span>`
			: "";

		const sizeCardsHtml = variants
			.map((v) => {
				const outOfStock = v.is_stock_item && flt(v.actual_qty) <= 0;
				const stockLabel = v.is_stock_item
					? outOfStock
						? "Hết hàng"
						: `Còn ${Math.floor(flt(v.actual_qty))}`
					: "Sẵn có";
				const isSelected = v.item_code === selectedCode;
				return `
					<button type="button"
						class="omni-size-option ${isSelected ? "is-selected" : ""} ${outOfStock ? "is-out" : ""}"
						data-code="${escapeHtml(v.item_code)}"
						${outOfStock ? 'data-out="1"' : ""}>
						<span class="omni-size-option-label">${escapeHtml(v.size)}</span>
						<span class="omni-size-option-stock">${escapeHtml(stockLabel)}</span>
						<span class="omni-size-option-sku">${escapeHtml(v.item_code)}</span>
					</button>
				`;
			})
			.join("");

		const $backdrop = $(`
			<div class="omni-size-modal-backdrop" role="dialog" aria-modal="true">
				<div class="omni-size-modal">
					<button type="button" class="omni-size-modal-close" aria-label="Đóng">&times;</button>
					<div class="omni-size-modal-head">
						<div class="omni-size-modal-thumb">
							${
								group.item_image
									? `<img src="${escapeHtml(group.item_image)}" alt="${escapeHtml(group.item_name)}">`
									: `<div class="omni-size-modal-abbr">${escapeHtml(frappe.get_abbr(group.item_name))}</div>`
							}
						</div>
						<div class="omni-size-modal-meta">
							<div class="omni-size-modal-group">${escapeHtml(group.item_group || "")}</div>
							<h4 class="omni-size-modal-title">${escapeHtml(group.item_name)}</h4>
							<div class="omni-size-modal-sub">
								${colorBadge}
								<span class="omni-size-modal-price">${formatVnd(group.min_rate, group.currency)}</span>
							</div>
						</div>
					</div>

					<div class="omni-size-modal-body">
						<div class="omni-size-section-label">Chọn kích cỡ <span class="omni-size-hint">(nhấp đúp để thêm nhanh 1 cái)</span></div>
						<div class="omni-size-grid">${sizeCardsHtml}</div>
					</div>

					<div class="omni-size-modal-foot">
						<div class="omni-qty-stepper">
							<button type="button" class="omni-qty-btn" data-delta="-1">−</button>
							<input type="number" class="omni-qty-input" value="1" min="1" max="999">
							<button type="button" class="omni-qty-btn" data-delta="1">+</button>
						</div>
						<button type="button" class="omni-size-add-btn">Thêm vào giỏ hàng</button>
					</div>
				</div>
			</div>
		`);

		function getSelectedVariant() {
			return variants.find((v) => v.item_code === selectedCode) || variants[0];
		}

		function updatePriceAndButton() {
			const v = getSelectedVariant();
			if (!v) return;
			$backdrop.find(".omni-size-modal-price").text(formatVnd(v.price_list_rate, v.currency));
			const $btn = $backdrop.find(".omni-size-add-btn");
			$btn.text(`Thêm Size ${v.size} (×${qty}) — ${formatVnd(flt(v.price_list_rate) * qty, v.currency)}`);
		}

		function closeModal() {
			$(document).off("keydown.omniSizeModal");
			$backdrop.remove();
		}

		function confirmSelection(overrideQty) {
			const v = getSelectedVariant();
			if (!v) return;
			const finalQty = Math.max(1, cint(overrideQty || qty) || 1);
			closeModal();
			onConfirm(v, finalQty);
		}

		$backdrop.on("click", ".omni-size-modal-close", closeModal);
		$backdrop.on("click", function (e) {
			if (e.target === $backdrop[0]) closeModal();
		});

		$backdrop.on("click", ".omni-size-option", function () {
			selectedCode = $(this).attr("data-code");
			$backdrop.find(".omni-size-option").removeClass("is-selected");
			$(this).addClass("is-selected");
			updatePriceAndButton();
		});

		$backdrop.on("dblclick", ".omni-size-option", function () {
			selectedCode = $(this).attr("data-code");
			confirmSelection(1);
		});

		$backdrop.on("click", ".omni-qty-btn", function () {
			const delta = cint($(this).attr("data-delta"));
			qty = Math.max(1, qty + delta);
			$backdrop.find(".omni-qty-input").val(qty);
			updatePriceAndButton();
		});

		$backdrop.on("input", ".omni-qty-input", function () {
			qty = Math.max(1, cint($(this).val()) || 1);
			updatePriceAndButton();
		});

		$backdrop.on("click", ".omni-size-add-btn", () => confirmSelection());

		$(document).on("keydown.omniSizeModal", (e) => {
			if (e.key === "Escape") closeModal();
			if (e.key === "Enter") {
				e.preventDefault();
				confirmSelection();
			}
		});

		$("body").append($backdrop);
		updatePriceAndButton();
	}

	function patchItemSelector() {
		if (!window.erpnext || !erpnext.PointOfSale || !erpnext.PointOfSale.ItemSelector) {
			return false;
		}
		const proto = erpnext.PointOfSale.ItemSelector.prototype;
		if (proto.__omni_pos_patched) {
			return true;
		}
		proto.__omni_pos_patched = true;

		const origPrepareDom = proto.prepare_dom;
		proto.prepare_dom = function () {
			origPrepareDom.call(this);
			this.$component.addClass("omni-pos-selector");
			// Đổi nhãn tiêu đề tiếng Việt gọn đẹp & thêm thanh lọc nhanh theo nhóm hàng
			this.$component.find(".filter-section .label").text("Danh mục sản phẩm");
			if (!this.$component.find(".omni-pos-categories").length) {
				this.$component.find(".filter-section").after('<div class="omni-pos-categories"></div>');
			}
			this.$categories_bar = this.$component.find(".omni-pos-categories");
		};

		proto.render_category_pills = function (groups) {
			if (!this.$categories_bar || !this.$categories_bar.length) {
				if (!this.$component.find(".omni-pos-categories").length) {
					this.$component.find(".filter-section").after('<div class="omni-pos-categories"></div>');
				}
				this.$categories_bar = this.$component.find(".omni-pos-categories");
			}
			if (!Array.isArray(groups) || !groups.length) return;
			this._omni_all_groups = groups;
			const active = this.item_group && this.item_group !== this.parent_item_group ? this.item_group : "";

			const pills = [
				`<button type="button" class="omni-pos-cat-pill ${!active ? "is-active" : ""}" data-group="">Tất cả</button>`,
			];
			groups.forEach((g) => {
				pills.push(
					`<button type="button" class="omni-pos-cat-pill ${active === g ? "is-active" : ""}" data-group="${escapeHtml(
						g
					)}">${escapeHtml(g)}</button>`
				);
			});
			this.$categories_bar.html(pills.join(""));
		};

		proto.get_items = function ({ start = 0, page_length = 120, search_term = "" } = {}) {
			const doc = this.events.get_frm().doc;
			const price_list = (doc && doc.selling_price_list) || this.price_list;
			let { item_group, pos_profile } = this;
			if (!item_group) item_group = this.parent_item_group;

			return frappe
				.call({
					method: "omni_retail.pos.get_grouped_items",
					freeze: false,
					args: {
						start,
						page_length: Math.max(page_length || 120, 120),
						price_list,
						item_group,
						search_term: search_term || "",
						pos_profile,
					},
				})
				.then((r) => {
					const msg = (r && r.message) || {};
					if (msg.item_groups) {
						this.render_category_pills(msg.item_groups);
					}
					return r;
				});
		};

		proto.render_item_list = function (items) {
			this.$items_container.html("");
			this._omni_groups_by_key = {};
			this.items = items || [];

			// Cập nhật số lượng mẫu sản phẩm trên thanh tiêu đề
			this.$component
				.find(".filter-section .label")
				.html(`Sản phẩm tại quầy <span class="omni-pos-count-badge">${this.items.length} mẫu</span>`);

			if (!this.items.length) {
				this.$items_container.html(`
					<div class="omni-pos-empty">
						<div class="omni-pos-empty-title">Không tìm thấy sản phẩm phù hợp</div>
						<div class="omni-pos-empty-sub">Thử đổi từ khóa tìm kiếm hoặc chọn nhóm sản phẩm khác.</div>
					</div>
				`);
				return;
			}

			this.items.forEach((group) => {
				const key = group.group_key || group.item_code;
				this._omni_groups_by_key[key] = group;
				this.$items_container.append(this.get_item_html(group));
			});
		};

		proto.get_item_html = function (group) {
			const key = group.group_key || group.item_code;
			const qty = Math.floor(flt(group.actual_qty || 0));
			const stockClass = !group.is_stock_item
				? "is-ok"
				: qty <= 0
				? "is-out"
				: qty <= 5
				? "is-low"
				: "is-ok";
			const stockText = !group.is_stock_item ? "Sẵn có" : qty <= 0 ? "Hết hàng" : `Còn ${qty}`;

			const colorPill = group.color
				? `<span class="omni-pos-color-pill">
						<span class="omni-pos-swatch" style="background:${swatchHex(group.color)}"></span>
						<span>${escapeHtml(group.color)}</span>
				   </span>`
				: "";

			const variants = group.variants || [];
			const sizesHtml =
				variants.length > 1
					? `<div class="omni-pos-size-strip">
							${variants
								.map((v) => {
									const out = v.is_stock_item && flt(v.actual_qty) <= 0;
									return `<span class="omni-pos-size-chip ${out ? "is-out" : ""}">${escapeHtml(v.size)}</span>`;
								})
								.join("")}
					   </div>`
					: "";

			const priceText =
				group.max_rate && group.max_rate > group.min_rate
					? `${formatVnd(group.min_rate, group.currency)} – ${formatVnd(group.max_rate, group.currency)}`
					: formatVnd(group.min_rate || group.price_list_rate, group.currency);

			const imageHtml =
				!this.hide_images && group.item_image
					? `<img
							onerror="cur_pos.item_selector.handle_broken_image(this)"
							class="omni-pos-card-img"
							src="${escapeHtml(group.item_image)}"
							alt="${escapeHtml(frappe.get_abbr(group.item_name))}"
							loading="lazy"
					   >`
					: `<div class="omni-pos-card-abbr">${escapeHtml(frappe.get_abbr(group.item_name))}</div>`;

			return `
				<div class="item-wrapper omni-pos-card ${qty <= 0 && group.is_stock_item ? "is-out-of-stock" : ""}"
					data-group-key="${escapeHtml(key)}"
					data-item-code="${escapeHtml(group.item_code)}"
					title="${escapeHtml(group.item_name + (group.color ? " - " + group.color : ""))}">
					<div class="omni-pos-card-media">
						${imageHtml}
						<span class="omni-pos-stock-badge ${stockClass}">${stockText}</span>
						${colorPill}
					</div>
					<div class="omni-pos-card-body">
						<div class="omni-pos-card-title">${escapeHtml(group.item_name)}</div>
						<div class="omni-pos-card-price-row">
							<div class="omni-pos-card-price">${priceText}</div>
							<span class="omni-pos-pick-hint">${variants.length > 1 ? "+ Chọn size" : "+ Thêm"}</span>
						</div>
						${sizesHtml}
					</div>
				</div>
			`;
		};

		const origBindEvents = proto.bind_events;
		proto.bind_events = function () {
			origBindEvents.call(this);
			const me = this;

			// Thay thế click mặc định của .item-wrapper bằng luồng chọn Size
			this.$component.off("click", ".item-wrapper");
			this.$component.on("click", ".item-wrapper", function () {
				const key = $(this).attr("data-group-key") || $(this).attr("data-item-code");
				const group = (me._omni_groups_by_key && me._omni_groups_by_key[key]) || null;
				if (!group) return;

				const variants = group.variants || [];
				// Nếu quét barcode / tìm chính xác 1 mã SKU, hoặc sản phẩm chỉ có 1 biến thể -> thêm thẳng
				if (group.exact_match_code) {
					const matched = variants.find((v) => v.item_code === group.exact_match_code);
					if (matched) {
						me._omni_add_variant_to_cart(matched, 1);
						return;
					}
				}
				if (variants.length <= 1) {
					const single = variants[0] || group;
					me._omni_add_variant_to_cart(single, 1);
					return;
				}

				openSizePickerModal(group, (variant, qty) => {
					me._omni_add_variant_to_cart(variant, qty);
				});
			});

			// Click pill lọc nhanh theo nhóm hàng
			this.$component.off("click", ".omni-pos-cat-pill");
			this.$component.on("click", ".omni-pos-cat-pill", function () {
				const grp = $(this).attr("data-group") || "";
				me.item_group = grp || me.parent_item_group;
				if (me.item_group_field) {
					me.item_group_field.set_value(grp);
				}
				me.$categories_bar.find(".omni-pos-cat-pill").removeClass("is-active");
				$(this).addClass("is-active");
				me.filter_items({ search_term: me.search_field ? me.search_field.get_value() : "" });
			});
		};

		proto._omni_add_variant_to_cart = function (variant, qty) {
			const count = Math.max(1, cint(qty) || 1);
			this.events.item_selected({
				field: "qty",
				value: "+" + count,
				item: {
					item_code: variant.item_code,
					batch_no: cleanAttr(variant.batch_no),
					serial_no: cleanAttr(variant.serial_no),
					uom: cleanAttr(variant.uom),
					rate: cleanAttr(variant.price_list_rate),
					stock_uom: cleanAttr(variant.stock_uom),
				},
			});
			frappe.show_alert(
				{
					message: `Đã thêm ${escapeHtml(variant.item_name || variant.item_code)}${
						variant.size && variant.size !== "Free" ? ` (Size ${escapeHtml(variant.size)})` : ""
					} ×${count}`,
					indicator: "green",
				},
				2
			);
			if (this.search_field) {
				this.search_field.set_focus();
			}
		};

		return true;
	}

	function patchCartLoyaltyRefresh() {
		if (!window.erpnext || !erpnext.PointOfSale || !erpnext.PointOfSale.ItemCart) {
			return;
		}
		const cartProto = erpnext.PointOfSale.ItemCart.prototype;
		if (cartProto.__omni_loyalty_patched) return;
		cartProto.__omni_loyalty_patched = true;

		// Luôn làm mới điểm trung thành từ server mỗi khi mở bảng Chi tiết Liên hệ khách hàng
		const origToggleProfile = cartProto.toggle_customer_info;
		if (typeof origToggleProfile === "function") {
			cartProto.toggle_customer_info = function (show) {
				if (show && this.customer_info && this.customer_info.customer && typeof this.fetch_customer_details === "function") {
					this.fetch_customer_details(this.customer_info.customer).then(() => {
						if (typeof this.update_customer_section === "function") {
							this.update_customer_section();
						}
						if (typeof this.render_customer_fields === "function") {
							this.render_customer_fields();
						}
					});
				}
				return origToggleProfile.call(this, show);
			};
		}
	}

	function watchForPosPage() {
		const route = window.frappe && typeof frappe.get_route_str === "function" ? frappe.get_route_str() : "";
		if (route !== "point-of-sale") return;

		let attempts = 0;
		const timer = setInterval(() => {
			attempts += 1;
			if (patchItemSelector()) {
				patchCartLoyaltyRefresh();
				clearInterval(timer);
				// Nếu ItemSelector đã được tạo trước khi patch chạy, load lại dữ liệu đã gom theo màu
				if (window.cur_pos && cur_pos.item_selector && !cur_pos.item_selector._omni_reloaded) {
					cur_pos.item_selector._omni_reloaded = true;
					cur_pos.item_selector.$component.addClass("omni-pos-selector");
					cur_pos.item_selector.$component.find(".filter-section .label").text("Danh mục sản phẩm");
					cur_pos.item_selector.bind_events();
					cur_pos.item_selector.load_items_data();
				}
			} else if (attempts > 60) {
				clearInterval(timer);
			}
		}, 150);
	}

	function init() {
		if (!window.frappe) return;
		watchForPosPage();
		if (frappe.router && typeof frappe.router.on === "function") {
			frappe.router.on("change", watchForPosPage);
		}
	}

	if (document.readyState === "loading") {
		document.addEventListener("DOMContentLoaded", () => setTimeout(init, 200));
	} else {
		setTimeout(init, 200);
	}
})();
