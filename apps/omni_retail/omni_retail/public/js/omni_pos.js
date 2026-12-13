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

		proto._omni_load_promo_strip = function () {
			if (!this.$component || !this.$component.length) return;
			let $strip = this.$component.find(".omni-pos-promo-strip");
			if (!$strip.length) {
				const $anchor = this.$component.find(".omni-pos-categories");
				$strip = $('<div class="omni-pos-promo-strip" style="display:none"></div>');
				if ($anchor.length) {
					$anchor.after($strip);
				} else {
					this.$component.find(".filter-section").after($strip);
				}
			}
			frappe
				.call({
					method: "omni_retail.pos.get_pos_promotions",
					freeze: false,
				})
				.then((r) => {
					const promos = (r && r.message && r.message.auto_promos) || [];
					if (!promos.length) {
						$strip.hide();
						return;
					}
					const pills = promos
						.map((p) => {
							const badge = p.is_free_item ? "🎁" : "🏷️";
							return `<span class="omni-promo-tag ${p.is_free_item ? "is-gift" : ""}">${badge} ${escapeHtml(
								p.title
							)}</span>`;
						})
						.join("");
					$strip.html(`<span class="omni-promo-label">KM tự động:</span>${pills}`).show();
				});
		};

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
			this._omni_load_promo_strip();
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
					data-rate="${escapeHtml(group.min_rate || group.price_list_rate || 0)}"
					data-uom="${escapeHtml(group.uom || "Nos")}"
					data-stock-uom="${escapeHtml(group.stock_uom || "Nos")}"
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

		proto._omni_bind_custom_events = function () {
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

		const origBindEvents = proto.bind_events;
		proto.bind_events = function () {
			try {
				origBindEvents.call(this);
			} catch (e) {
				// Tránh lỗi onScan.attachTo đã gắn sẵn trên document làm bỏ qua phần bind sự kiện bên dưới
			}
			this._omni_bind_custom_events();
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

	function openQuickMemberModal(initialPhone, onCreated) {
		$(".omni-member-modal-backdrop").remove();
		const $backdrop = $(`
			<div class="omni-size-modal-backdrop omni-member-modal-backdrop" role="dialog" aria-modal="true">
				<div class="omni-size-modal omni-member-modal">
					<button type="button" class="omni-size-modal-close" aria-label="Đóng">&times;</button>
					<div class="omni-member-modal-head">
						<h4>Tạo nhanh thẻ thành viên tích điểm</h4>
						<p>Chưa có khách hàng với SĐT này — nhập họ tên để lưu và tích điểm ngay từ đơn này.</p>
					</div>
					<div class="omni-member-modal-body">
						<div class="omni-member-field">
							<label>Số điện thoại *</label>
							<input type="tel" class="omni-m-phone" value="${escapeHtml(initialPhone || "")}" placeholder="09xxxxxxxx" required>
						</div>
						<div class="omni-member-field">
							<label>Họ và tên khách hàng *</label>
							<input type="text" class="omni-m-name" placeholder="VD: Nguyễn Văn An" required>
						</div>
						<div class="omni-member-field">
							<label>Email (không bắt buộc)</label>
							<input type="email" class="omni-m-email" placeholder="email@example.com">
						</div>
					</div>
					<div class="omni-size-modal-foot">
						<button type="button" class="omni-member-cancel-btn">Hủy</button>
						<button type="button" class="omni-size-add-btn omni-member-save-btn">Lưu &amp; Gắn tích điểm</button>
					</div>
				</div>
			</div>
		`);

		function close() {
			$(document).off("keydown.omniMemberModal");
			$backdrop.remove();
		}

		async function submit() {
			const phone = String($backdrop.find(".omni-m-phone").val() || "").trim();
			const name = String($backdrop.find(".omni-m-name").val() || "").trim();
			const email = String($backdrop.find(".omni-m-email").val() || "").trim();
			if (!phone || !name) {
				frappe.show_alert({ message: "Vui lòng nhập đầy đủ Số điện thoại và Họ tên.", indicator: "orange" }, 3);
				return;
			}
			const $btn = $backdrop.find(".omni-member-save-btn");
			$btn.prop("disabled", true).text("Đang lưu...");
			try {
				const r = await frappe.call({
					method: "omni_retail.pos.create_pos_member_customer",
					freeze: false,
					args: { mobile_no: phone, customer_name: name, email_id: email || null },
				});
				const data = (r && r.message) || {};
				if (data.found && data.customer) {
					close();
					onCreated && onCreated(data);
				}
			} finally {
				$btn.prop("disabled", false).text("Lưu & Gắn tích điểm");
			}
		}

		$backdrop.on("click", ".omni-size-modal-close, .omni-member-cancel-btn", close);
		$backdrop.on("click", (e) => {
			if (e.target === $backdrop[0]) close();
		});
		$backdrop.on("click", ".omni-member-save-btn", submit);
		$backdrop.on("keydown", "input", (e) => {
			if (e.key === "Enter") {
				e.preventDefault();
				submit();
			}
		});
		$(document).on("keydown.omniMemberModal", (e) => {
			if (e.key === "Escape") close();
		});
		$("body").append($backdrop);
		setTimeout(() => $backdrop.find(".omni-m-name").focus(), 40);
	}

	function patchCartLoyaltyRefresh() {
		if (!window.erpnext || !erpnext.PointOfSale || !erpnext.PointOfSale.ItemCart) {
			return;
		}
		const cartProto = erpnext.PointOfSale.ItemCart.prototype;
		if (cartProto.__omni_loyalty_patched) return;
		cartProto.__omni_loyalty_patched = true;

		cartProto._omni_attach_member_to_cart = async function (member) {
			if (!member || !member.customer) return;
			const frm = this.events && this.events.get_frm ? this.events.get_frm() : window.cur_pos && cur_pos.frm;
			if (frm) {
				await frm.set_value("customer", member.customer);
			}
			if (this.customer_field && typeof this.customer_field.set_value === "function") {
				this.customer_field.set_value(member.customer);
			}
			if (typeof this.fetch_customer_details === "function") {
				await this.fetch_customer_details(member.customer);
				if (typeof this.update_customer_section === "function") {
					this.update_customer_section();
				}
			}
			this._omni_render_phone_member_badge(member);
			frappe.show_alert(
				{
					message: member.created
						? `✓ Đã tạo & gắn thành viên ${escapeHtml(member.customer_name)} (Hạng ${escapeHtml(member.tier_name)})`
						: `✓ Thành viên ${escapeHtml(member.customer_name)} · Hạng ${escapeHtml(member.tier_name)} · ${cint(member.loyalty_points).toLocaleString("vi-VN")} điểm`,
					indicator: "green",
				},
				4
			);
		};

		cartProto._omni_render_phone_member_badge = function (member) {
			const $badge = this.$component && this.$component.find(".omni-phone-member-badge");
			if (!$badge || !$badge.length) return;
			if (!member || !member.found) {
				$badge.hide().empty();
				return;
			}
			$badge
				.html(
					`<span>⭐ <b>${escapeHtml(member.customer_name)}</b> (${escapeHtml(member.mobile_no)})</span>
					 <span class="omni-member-tier-pill">Hạng ${escapeHtml(member.tier_name || "Bạc")} · ${cint(
						member.loyalty_points
					).toLocaleString("vi-VN")} điểm</span>`
				)
				.show();
		};

		cartProto._omni_ensure_phone_bar = function () {
			if (!this.$component || !this.$component.length) return;
			if (this.$component.find(".omni-phone-member-bar").length) return;
			const $anchor = this.$component.find(".customer-section");
			if (!$anchor.length) return;

			const me = this;
			const $bar = $(`
				<div class="omni-phone-member-bar">
					<div class="omni-phone-row">
						<input type="tel" class="omni-phone-input" placeholder="Nhập SĐT khách để tích điểm..." autocomplete="off">
						<button type="button" class="omni-phone-find-btn">Tìm SĐT</button>
					</div>
					<div class="omni-phone-member-badge" style="display:none"></div>
				</div>
			`);
			$anchor.after($bar);

			async function doLookup() {
				const rawPhone = String($bar.find(".omni-phone-input").val() || "").trim();
				if (!rawPhone) {
					frappe.show_alert({ message: "Nhập số điện thoại khách hàng để tra cứu hoặc tạo nhanh.", indicator: "orange" }, 3);
					return;
				}
				const $btn = $bar.find(".omni-phone-find-btn");
				$btn.prop("disabled", true).text("Đang tìm...");
				try {
					const r = await frappe.call({
						method: "omni_retail.pos.lookup_pos_customer_by_phone",
						freeze: false,
						args: { mobile_no: rawPhone },
					});
					const res = (r && r.message) || {};
					if (res.message && !res.found) {
						frappe.show_alert({ message: res.message, indicator: "orange" }, 3);
						return;
					}
					if (res.found) {
						await me._omni_attach_member_to_cart(res);
					} else {
						openQuickMemberModal(res.mobile_no || rawPhone, async (created) => {
							await me._omni_attach_member_to_cart(created);
						});
					}
				} finally {
					$btn.prop("disabled", false).text("Tìm SĐT");
				}
			}

			$bar.on("click", ".omni-phone-find-btn", doLookup);
			$bar.on("keydown", ".omni-phone-input", (e) => {
				if (e.key === "Enter") {
					e.preventDefault();
					doLookup();
				}
			});
		};

		const origMakeCustomer = cartProto.make_customer_selector;
		if (typeof origMakeCustomer === "function") {
			cartProto.make_customer_selector = function () {
				origMakeCustomer.call(this);
				this._omni_ensure_phone_bar();
				this._omni_bind_cart_remove_event();
			};
		}

		cartProto._omni_enhance_cart_row = function (item_data) {
			if (!item_data || !item_data.name) return;
			const $row = this.get_cart_item(item_data);
			if (!$row || !$row.length) return;

			// Chỉ hiển thị số lượng thuần (VD: "1" thay vì "1 Nos")
			const qtyNum = flt(item_data.qty || 0);
			const qtyText = Number.isInteger(qtyNum) ? String(qtyNum) : String(qtyNum);
			$row.find(".item-qty span").text(qtyText);

			// Thêm nút xóa nhanh từng sản phẩm khỏi giỏ hàng
			if (!$row.find(".omni-cart-remove-btn").length) {
				$row.append(
					`<button type="button" class="omni-cart-remove-btn" data-row-name="${escapeHtml(
						item_data.name
					)}" title="Xóa khỏi giỏ hàng" aria-label="Xóa khỏi giỏ hàng">&times;</button>`
				);
			}
		};

		cartProto._omni_enhance_existing_cart_items = function () {
			const frm = this.events && this.events.get_frm ? this.events.get_frm() : window.cur_pos && cur_pos.frm;
			if (!frm || !frm.doc || !Array.isArray(frm.doc.items)) return;
			frm.doc.items.forEach((row) => this._omni_enhance_cart_row(row));
		};

		cartProto._omni_bind_cart_remove_event = function () {
			if (!this.$component || !this.$component.length) return;
			const me = this;
			this.$component.off("click.omniRemove", ".omni-cart-remove-btn");
			this.$component.on("click.omniRemove", ".omni-cart-remove-btn", async function (e) {
				e.preventDefault();
				e.stopPropagation();

				const rowName =
					$(this).attr("data-row-name") || $(this).closest(".cart-item-wrapper").attr("data-row-name");
				if (!rowName) return;

				const frm = me.events && me.events.get_frm ? me.events.get_frm() : window.cur_pos && cur_pos.frm;
				if (!frm || !frm.doc || !Array.isArray(frm.doc.items)) return;

				const row = frm.doc.items.find((i) => i.name === rowName);
				if (!row) return;

				frappe.dom.freeze();
				try {
					await frappe.model.set_value(row.doctype, row.name, "qty", 0);
					frappe.model.clear_doc(row.doctype, row.name);
					if (window.cur_pos && typeof cur_pos.update_cart_html === "function") {
						cur_pos.update_cart_html(row, true);
					} else {
						me.update_item_html(row, true);
						me.update_totals_section(frm);
					}
					if (
						window.cur_pos &&
						cur_pos.item_details &&
						cur_pos.item_details.name === row.name &&
						typeof cur_pos.item_details.toggle_item_details_section === "function"
					) {
						cur_pos.item_details.toggle_item_details_section(null);
					}
				} catch (err) {
					console.error(err);
				} finally {
					frappe.dom.unfreeze();
				}
			});
		};

		const origRenderCartItem = cartProto.render_cart_item;
		if (typeof origRenderCartItem === "function") {
			cartProto.render_cart_item = function (item_data, $item_to_update) {
				const res = origRenderCartItem.call(this, item_data, $item_to_update);
				this._omni_bind_cart_remove_event();
				this._omni_enhance_cart_row(item_data);
				return res;
			};
		}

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

	function patchPayment() {
		if (!window.erpnext || !erpnext.PointOfSale || !erpnext.PointOfSale.Payment) {
			return false;
		}
		const proto = erpnext.PointOfSale.Payment.prototype;
		if (proto.__omni_payment_patched) {
			return true;
		}
		proto.__omni_payment_patched = true;

		const ICON_CASH = `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="6" width="20" height="12" rx="2"/><circle cx="12" cy="12" r="2.5"/><path d="M6 12h.01M18 12h.01"/></svg>`;
		const ICON_QR = `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><path d="M14 14h3v3h-3zM20 14v3h-2M14 20h3M20 20h.01"/></svg>`;
		const ICON_LOYALTY = `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/></svg>`;

		function getGrandTotal(doc) {
			if (!doc) return 0;
			const useGrand = cint(frappe.sys_defaults && frappe.sys_defaults.disable_rounded_total);
			return flt(useGrand ? doc.grand_total : doc.rounded_total) || flt(doc.grand_total);
		}

		function isTransferPaymentRow(p) {
			if (!p) return false;
			const ptype = String(p.type || "").toLowerCase();
			const label = String(p.mode_of_payment || "").toLowerCase();
			return (
				ptype === "bank" ||
				label.includes("chuyển khoản") ||
				label.includes("chuyen khoan") ||
				label.includes("bank") ||
				label.includes("qr")
			);
		}

		function getEffectivePaid(doc) {
			if (!doc) return 0;
			const sumRows = ((doc.payments || []).reduce((acc, p) => acc + flt(p.amount), 0));
			const loyaltyAmt = cint(doc.redeem_loyalty_points) ? flt(doc.loyalty_amount) : 0;
			return Math.max(flt(doc.paid_amount), sumRows + loyaltyAmt);
		}

		function getCashSuggestions(grandTotal) {
			const base = Math.max(0, Math.round(flt(grandTotal)));
			if (base <= 0) return [];
			const bills = [10000, 20000, 50000, 100000, 200000, 500000, 1000000, 2000000];
			const out = [];
			for (const b of bills) {
				if (b > base && !out.includes(b)) {
					out.push(b);
				}
				if (out.length >= 4) break;
			}
			// Nếu đơn lớn hơn 500k, gợi ý làm tròn lên bội số 100k / 500k tiếp theo
			for (const step of [50000, 100000, 500000]) {
				const next = Math.ceil((base + 1) / step) * step;
				if (next > base && !out.includes(next)) {
					out.push(next);
				}
			}
			return out.sort((a, b) => a - b).slice(0, 4);
		}

		proto._omni_qr_cache = {};
		proto._omni_completed_codes = {};

		proto._omni_stop_payos_watch = function () {
			if (this._omni_payos_timer) {
				clearInterval(this._omni_payos_timer);
				this._omni_payos_timer = null;
			}
			this._omni_polling_inflight = false;
			this._omni_watching_order_code = null;
			this._omni_watching_invoice = null;
		};

		proto._omni_auto_submit_paid_invoice = async function (orderCode) {
			const frm = this.events && this.events.get_frm ? this.events.get_frm() : null;
			if (!frm || !frm.doc || cint(frm.doc.docstatus) !== 0) return;
			if (typeof this.validate_reqd_invoice_fields === "function" && !this.validate_reqd_invoice_fields()) {
				if (orderCode) delete this._omni_completed_codes[String(orderCode)];
				return;
			}

			const $submitBtn = this.$component ? this.$component.find(".omni-pay-submit-btn") : $();
			const restoreBtn = () => {
				if ($submitBtn.length) {
					$submitBtn.prop("disabled", false).text("Hoàn tất đơn hàng");
				}
			};
			if ($submitBtn.length) {
				$submitBtn.prop("disabled", true).text("Đang hoàn tất đơn hàng...");
			}

			// Đảm bảo dòng Chuyển khoản có đủ số tiền trước khi Submit
			const payments = frm.doc.payments || [];
			const transferRow = payments.find((p) => isTransferPaymentRow(p));
			const loyaltyAmt = cint(frm.doc.redeem_loyalty_points) ? flt(frm.doc.loyalty_amount) : 0;
			const targetAmt = Math.max(0, getGrandTotal(frm.doc) - loyaltyAmt);
			if (transferRow && Math.round(flt(transferRow.amount)) !== Math.round(targetAmt)) {
				this._omni_switching = true;
				try {
					for (const p of payments) {
						const val = p.name === transferRow.name ? targetAmt : 0;
						await frappe.model.set_value(p.doctype, p.name, "amount", val);
					}
					if (frm.cscript && typeof frm.cscript.calculate_outstanding_amount === "function") {
						frm.cscript.calculate_outstanding_amount();
					}
				} finally {
					this._omni_switching = false;
				}
			}

			const onFail = () => {
				if (orderCode) delete this._omni_completed_codes[String(orderCode)];
				restoreBtn();
			};

			// Tự động Submit thẳng không bật hộp thoại hỏi "Có / Không" khi PayOS đã xác nhận PAID
			frappe.validated = true;
			frm.script_manager.trigger("before_submit").then(() => {
				if (!frappe.validated) {
					onFail();
					return;
				}
				frm.save(
					"Submit",
					(r) => {
						restoreBtn();
						if (r && !r.exc) {
							if (frappe.utils && typeof frappe.utils.play_sound === "function") {
								frappe.utils.play_sound("submit");
							}
							frm.script_manager.trigger("on_submit");
							if (window.cur_pos && cur_pos.order_summary) {
								cur_pos.toggle_components(false);
								cur_pos.order_summary.toggle_component(true);
								cur_pos.order_summary.load_summary_of(frm.doc, true);
							}
							const invName =
								(frm.doc && frm.doc.name) ||
								(r.docs && r.docs[0] && r.docs[0].name) ||
								"";
							frappe.show_alert(
								{
									indicator: "green",
									message: `✓ Đã tự động hoàn tất hóa đơn ${invName}!`,
								},
								5
							);
						} else {
							onFail();
						}
					},
					null,
					onFail
				);
			});
		};

		proto._omni_on_payos_paid = function (orderCode, paidAmount) {
			const code = String(orderCode || "");
			if (!code || this._omni_completed_codes[code]) return;
			if (this._omni_watching_order_code !== code) return;
			if (!this.$component || !this.$component.is(":visible")) return;

			const doc = this.events && this.events.get_frm ? this.events.get_frm().doc : null;
			if (!doc || (this._omni_watching_invoice && doc.name !== this._omni_watching_invoice)) {
				return;
			}

			this._omni_completed_codes[code] = true;
			this._omni_stop_payos_watch();

			// Xóa cache link cũ để đơn sau tạo mã mới sạch sẽ
			Object.keys(this._omni_qr_cache || {}).forEach((k) => {
				if (this._omni_qr_cache[k] && String(this._omni_qr_cache[k].order_code) === code) {
					delete this._omni_qr_cache[k];
				}
			});

			const $live = this.$component.find(".omni-qr-live-bar");
			if ($live.length) {
				$live
					.removeClass("is-waiting")
					.addClass("is-paid")
					.html(
						`<span>✓ Đã nhận chuyển khoản ${formatVnd(
							paidAmount || getGrandTotal(doc),
							doc.currency
						)} — Đang hoàn tất đơn hàng...</span>`
					);
			}

			frappe.show_alert(
				{
					message: `✓ Đã nhận chuyển khoản PayOS (${formatVnd(
						paidAmount || getGrandTotal(doc),
						doc.currency
					)}). Tự động hoàn tất đơn hàng!`,
					indicator: "green",
				},
				5
			);
			if (frappe.utils && typeof frappe.utils.play_sound === "function") {
				frappe.utils.play_sound("submit");
			}

			setTimeout(() => {
				if (this.$component && this.$component.is(":visible")) {
					this._omni_auto_submit_paid_invoice(code);
				}
			}, 300);
		};

		proto._omni_check_payos_once = function (manual = false) {
			const code = this._omni_watching_order_code;
			if (!code || this._omni_completed_codes[code]) return;
			if (!this.$component || !this.$component.is(":visible")) {
				this._omni_stop_payos_watch();
				return;
			}
			if (this._omni_polling_inflight) return;
			this._omni_polling_inflight = true;

			const $checkBtn = this.$component.find(".omni-qr-check-btn");
			if (manual && $checkBtn.length) {
				$checkBtn.prop("disabled", true).text("Đang kiểm tra...");
			}

			frappe.call({
				method: "omni_retail.pos.check_pos_payos_status",
				freeze: false,
				args: { order_code: code },
				callback: (r) => {
					const res = (r && r.message) || {};
					if (res.paid) {
						this._omni_on_payos_paid(code, res.amount);
					} else if (manual) {
						frappe.show_alert(
							{
								message: "Chưa ghi nhận giao dịch chuyển khoản. Hệ thống vẫn đang tự động theo dõi...",
								indicator: "blue",
							},
							3
						);
					}
				},
				always: () => {
					this._omni_polling_inflight = false;
					if (manual && $checkBtn.length) {
						$checkBtn.prop("disabled", false).text("Kiểm tra ngay");
					}
				},
			});
		};

		proto._omni_start_payos_watch = function (orderCode, invoiceName) {
			this._omni_stop_payos_watch();
			const code = String(orderCode || "").trim();
			if (!code || this._omni_completed_codes[code]) return;

			this._omni_watching_order_code = code;
			this._omni_watching_invoice = invoiceName || null;

			if (!this._omni_realtime_bound && frappe.realtime && typeof frappe.realtime.on === "function") {
				this._omni_realtime_bound = true;
				frappe.realtime.on("omni_pos_payos_paid", (payload) => {
					if (payload && String(payload.order_code) === this._omni_watching_order_code) {
						this._omni_on_payos_paid(payload.order_code, payload.amount);
					}
				});
			}

			this._omni_payos_timer = setInterval(() => {
				this._omni_check_payos_once(false);
			}, 2000);
		};

		proto._omni_ensure_shell = function () {
			if (!this.$component || !this.$component.length) return $();
			this.$component.addClass("omni-pay-enhanced");
			let $shell = this.$component.find(".omni-pay-shell");
			if (!$shell.length) {
				$shell = $(`
					<div class="omni-pay-shell">
						<div class="omni-pay-header">
							<div>
								<h3 class="omni-pay-title">Thanh toán đơn hàng</h3>
								<p class="omni-pay-subtitle">Chọn 1 phương thức thanh toán cho hóa đơn tại quầy</p>
							</div>
							<button type="button" class="omni-pay-back-btn">← Quay lại giỏ hàng</button>
						</div>
						<div class="omni-pay-methods" role="radiogroup" aria-label="Phương thức thanh toán"></div>
						<div class="omni-pay-coupon-bar"></div>
						<div class="omni-pay-loyalty-tick"></div>
						<div class="omni-pay-body"></div>
						<div class="omni-pay-footer">
							<div class="omni-pay-summary"></div>
							<button type="button" class="omni-pay-submit-btn">Hoàn tất đơn hàng</button>
						</div>
					</div>
				`);
				this.$component.append($shell);
				this._omni_bind_shell_events($shell);
				this._omni_fetch_pos_coupons();
			}
			return $shell;
		};

		proto._omni_fetch_pos_coupons = function () {
			frappe
				.call({
					method: "omni_retail.pos.get_pos_promotions",
					freeze: false,
				})
				.then((r) => {
					this._omni_available_coupons = (r && r.message && r.message.coupons) || [];
					if (this.$component && this.$component.is(":visible")) {
						this._omni_render_coupon_bar();
					}
				});
		};

		proto._omni_render_coupon_bar = function () {
			const $shell = this.$component && this.$component.find(".omni-pay-shell");
			if (!$shell || !$shell.length) return;
			const $bar = $shell.find(".omni-pay-coupon-bar");
			const frm = this.events && this.events.get_frm ? this.events.get_frm() : null;
			const doc = frm && frm.doc;
			if (!doc) return;

			const promoLabel = doc.omni_applied_promo_label || "";
			const promoSave = Math.round(flt(doc.omni_promo_discount_amount || doc.discount_amount));
			const appliedCoupon = doc.omni_applied_coupon_code || "";

			const bestOfferBanner = promoLabel
				? `<div class="omni-best-offer-banner">
						<div class="omni-best-offer-left">
							<span>🏆 Ưu đãi tốt nhất đang áp dụng: <strong>${escapeHtml(promoLabel)}</strong></span>
							${promoSave > 0 ? `<span class="omni-best-offer-save">Tiết kiệm ${formatVnd(promoSave, doc.currency)}</span>` : ""}
						</div>
						${
							appliedCoupon
								? `<button type="button" class="omni-coupon-remove-btn">× Gỡ mã</button>`
								: `<span class="omni-best-offer-note">Không cộng dồn nhiều KM</span>`
						}
				   </div>`
				: "";

			if (appliedCoupon) {
				$bar.html(bestOfferBanner);
				return;
			}

			const chips = (this._omni_available_coupons || [])
				.map((c) => {
					const minHint =
						c.min_amt > 0 ? `Đơn từ ${formatVnd(c.min_amt, doc.currency)}` : "Mọi đơn hàng";
					return `<button type="button" class="omni-coupon-chip" data-code="${escapeHtml(
						c.coupon_code
					)}" title="${escapeHtml(c.title + " · " + minHint)}">
						<b>${escapeHtml(c.coupon_code)}</b> <span>${escapeHtml(c.short_label)}</span>
					</button>`;
				})
				.join("");

			$bar.html(`
				${bestOfferBanner}
				<div class="omni-coupon-row">
					<div class="omni-coupon-input-wrap">
						<span class="omni-coupon-icon">🎟️</span>
						<input type="text" class="omni-coupon-input" placeholder="Nhập mã giảm giá để so sánh ưu đãi tốt nhất (VD: GIAM10...)" autocomplete="off">
						<button type="button" class="omni-coupon-apply-btn">Áp dụng</button>
					</div>
					${chips ? `<div class="omni-coupon-chips">${chips}</div>` : ""}
				</div>
			`);
		};

		proto._omni_render_loyalty_tick = function () {
			const $shell = this.$component && this.$component.find(".omni-pay-shell");
			if (!$shell || !$shell.length) return;
			const $box = $shell.find(".omni-pay-loyalty-tick");
			const frm = this.events && this.events.get_frm ? this.events.get_frm() : null;
			const doc = frm && frm.doc;
			if (!doc) return;

			const details = (this.events.get_customer_details && this.events.get_customer_details()) || {};
			if (!details.loyalty_program) {
				$box.hide().empty();
				return;
			}

			const pts = cint(details.loyalty_points);
			const conv = flt(details.conversion_factor) || 100;
			const grandTotal = getGrandTotal(doc);
			const maxAmt = Math.min(Math.round(pts * conv), Math.round(grandTotal));
			const isChecked = Boolean(cint(doc.redeem_loyalty_points) && flt(doc.loyalty_points) > 0);
			const usedPts = cint(doc.loyalty_points);
			const usedAmt = Math.round(flt(doc.loyalty_amount) || usedPts * conv);

			if (pts <= 0) {
				$box
					.html(
						`<label class="omni-loyalty-tick-label is-disabled">
							<input type="checkbox" class="omni-loyalty-checkbox" disabled>
							<span>⭐ Thành viên <b>${escapeHtml(doc.customer_name || doc.customer)}</b> hiện có 0 điểm — Đơn này sẽ tự tích điểm sau khi thanh toán</span>
						</label>`
					)
					.show();
				return;
			}

			$box
				.html(
					`<label class="omni-loyalty-tick-label ${isChecked ? "is-checked" : ""}">
						<input type="checkbox" class="omni-loyalty-checkbox" ${isChecked ? "checked" : ""}>
						<span class="omni-loyalty-tick-text">
							⭐ Dùng điểm tích lũy thành viên
							<small>(Có <b>${pts.toLocaleString("vi-VN")} điểm</b> · giảm thêm tối đa <b>${formatVnd(
						maxAmt,
						doc.currency
					)}</b>)</small>
						</span>
						${
							isChecked && usedAmt > 0
								? `<span class="omni-loyalty-applied-pill">-${formatVnd(usedAmt, doc.currency)} (${usedPts.toLocaleString("vi-VN")}đ)</span>`
								: ""
						}
					</label>`
				)
				.show();
		};

		proto._omni_run_best_offer = async function (opts = {}) {
			const frm = this.events.get_frm();
			const doc = frm && frm.doc;
			if (!doc || !doc.name) return { ok: true };

			const r = await frappe.call({
				method: "omni_retail.pos.evaluate_and_apply_best_pos_promotion",
				freeze: false,
				args: {
					invoice_name: doc.name,
					coupon_code: opts.coupon_code || null,
					clear_coupon: opts.clear_coupon ? 1 : 0,
				},
			});
			const res = (r && r.message) || {};
			if (!res.ok) {
				return res;
			}

			await frm.reload_doc();
			if (window.cur_pos && cur_pos.cart) {
				if (typeof cur_pos.cart.load_invoice === "function") {
					cur_pos.cart.load_invoice();
				} else if (typeof cur_pos.cart.update_totals_section === "function") {
					cur_pos.cart.update_totals_section(frm);
				}
			}
			this._omni_qr_cache = {};
			return res;
		};

		proto._omni_apply_coupon = async function (rawCode) {
			const code = String(rawCode || "").trim();
			if (!code) {
				frappe.show_alert({ message: "Vui lòng nhập mã giảm giá.", indicator: "orange" }, 3);
				return;
			}
			const $btn = this.$component.find(".omni-coupon-apply-btn");
			$btn.prop("disabled", true).text("Đang kiểm tra...");

			try {
				const res = await this._omni_run_best_offer({ coupon_code: code });
				if (!res.ok) {
					frappe.show_alert({ message: res.message || "Mã giảm giá không hợp lệ.", indicator: "orange" }, 4);
					return;
				}
				await this._omni_select_exclusive_mode(this._omni_active_mode);
				if (res.notice) {
					frappe.show_alert({ message: res.notice, indicator: "orange" }, 6);
				} else if (res.winner) {
					frappe.show_alert(
						{
							message: `✓ Đã áp dụng ${escapeHtml(res.winner.title)} — Tiết kiệm ${formatVnd(res.winner.savings)}!`,
							indicator: "green",
						},
						4
					);
				}
			} finally {
				$btn.prop("disabled", false).text("Áp dụng");
			}
		};

		proto._omni_remove_coupon = async function () {
			const res = await this._omni_run_best_offer({ clear_coupon: 1 });
			await this._omni_select_exclusive_mode(this._omni_active_mode);
			frappe.show_alert(
				{
					message: res.winner
						? `Đã gỡ mã Coupon. Áp dụng lại ưu đãi tốt nhất: ${escapeHtml(res.winner.title)}.`
						: "Đã gỡ mã giảm giá khỏi hóa đơn.",
					indicator: "blue",
				},
				4
			);
		};

		proto._omni_toggle_loyalty_checkbox = async function (checked) {
			const frm = this.events.get_frm();
			const doc = frm && frm.doc;
			if (!doc) return;
			const details = (this.events.get_customer_details && this.events.get_customer_details()) || {};
			const ptsAvail = cint(details.loyalty_points);
			const conv = flt(details.conversion_factor) || 100;
			const grandTotal = getGrandTotal(doc);

			this._omni_switching = true;
			try {
				if (checked && ptsAvail > 0 && conv > 0) {
					const ptsToUse = Math.min(ptsAvail, Math.floor(grandTotal / conv));
					await frm.set_value("redeem_loyalty_points", ptsToUse > 0 ? 1 : 0);
					await frm.set_value("loyalty_points", ptsToUse);
				} else {
					await frm.set_value("redeem_loyalty_points", 0);
					await frm.set_value("loyalty_points", 0);
				}
			} finally {
				this._omni_switching = false;
			}

			// Cập nhật lại số tiền cần thu của Tiền mặt / PayOS QR = Tổng sau ưu đãi - Tiền đổi điểm
			this._omni_qr_cache = {};
			await this._omni_select_exclusive_mode(this._omni_active_mode);
		};

		proto._omni_bind_shell_events = function ($shell) {
			const me = this;

			// Quay lại màn hình chọn sản phẩm
			$shell.on("click", ".omni-pay-back-btn", function () {
				me._omni_stop_payos_watch();
				const $editBtn = $(".customer-cart-container .edit-cart-btn");
				if ($editBtn.length) {
					$editBtn.trigger("click");
				} else {
					me.edit_cart();
				}
			});

			// Kiểm tra thủ công trạng thái PayOS ngay lập tức
			$shell.on("click", ".omni-qr-check-btn", function () {
				me._omni_check_payos_once(true);
			});

			// Áp dụng / gỡ mã giảm giá Coupon tại quầy
			$shell.on("click", ".omni-coupon-apply-btn", function () {
				const code = $shell.find(".omni-coupon-input").val();
				me._omni_apply_coupon(code);
			});

			$shell.on("keydown", ".omni-coupon-input", function (e) {
				if (e.key === "Enter") {
					e.preventDefault();
					me._omni_apply_coupon($(this).val());
				}
			});

			$shell.on("click", ".omni-coupon-chip", function () {
				const code = $(this).attr("data-code");
				me._omni_apply_coupon(code);
			});

			$shell.on("click", ".omni-coupon-remove-btn", function () {
				me._omni_remove_coupon();
			});

			// Tick chọn sử dụng điểm tích lũy thành viên (tùy chọn kèm ưu đãi & phương thức thanh toán)
			$shell.on("change", ".omni-loyalty-checkbox", function () {
				me._omni_toggle_loyalty_checkbox($(this).is(":checked"));
			});

			// Chọn độc quyền 1 trong 3 phương thức thanh toán
			$shell.on("click", ".omni-pay-method-card", function () {
				if ($(this).hasClass("is-disabled")) {
					const reason = $(this).attr("data-disabled-reason");
					if (reason) {
						frappe.show_alert({ message: reason, indicator: "orange" }, 3);
					}
					return;
				}
				const mode = $(this).attr("data-mode");
				if (!mode || me._omni_active_mode === mode) return;
				me._omni_select_exclusive_mode(mode);
			});

			// Chọn nhanh mệnh giá tiền mặt
			$shell.on("click", ".omni-cash-chip", function () {
				const val = flt($(this).attr("data-amount"));
				me._omni_typed_buffer = "";
				me._omni_set_active_amount(val);
			});

			// Nhập trực tiếp ô tiền khách đưa
			$shell.on("input", ".omni-cash-input", function () {
				const raw = String($(this).val() || "").replace(/[^\d]/g, "");
				const num = raw ? parseInt(raw, 10) : 0;
				me._omni_typed_buffer = raw;
				me._omni_set_active_amount(num, { skipInputRewrite: true });
			});

			$shell.on("blur", ".omni-cash-input", function () {
				me._omni_render_footer();
				const doc = me.events.get_frm().doc;
				const row = (doc.payments || []).find(
					(p) => me.sanitize_mode_of_payment(p.mode_of_payment) === me._omni_active_mode
				);
				$(this).val(Math.round(flt(row ? row.amount : 0)).toLocaleString("vi-VN"));
			});

			// Bàn phím số cho Tiền mặt
			$shell.on("click", ".omni-keypad-btn", function () {
				const key = $(this).attr("data-key");
				const doc = me.events.get_frm().doc;
				const grandTotal = Math.round(getGrandTotal(doc));

				if (key === "exact") {
					me._omni_typed_buffer = "";
					me._omni_set_active_amount(grandTotal);
					return;
				}
				if (key === "back") {
					if (!me._omni_typed_buffer) {
						const row = (doc.payments || []).find(
							(p) => me.sanitize_mode_of_payment(p.mode_of_payment) === me._omni_active_mode
						);
						me._omni_typed_buffer = String(Math.round(flt(row ? row.amount : 0)));
					}
					me._omni_typed_buffer = me._omni_typed_buffer.slice(0, -1);
					const nextVal = me._omni_typed_buffer ? parseInt(me._omni_typed_buffer, 10) : 0;
					me._omni_set_active_amount(nextVal);
					return;
				}
				// Khi vừa chuyển sang Tiền mặt, bấm phím số đầu tiên sẽ nhập số mới thay vì nối vào số mặc định
				const nextBuf = (me._omni_typed_buffer || "") + key;
				if (nextBuf.length > 11) return;
				me._omni_typed_buffer = nextBuf.replace(/^0+/, "") || "0";
				me._omni_set_active_amount(parseInt(me._omni_typed_buffer, 10) || 0);
			});

			// Quy đổi điểm thưởng: nút Dùng tối đa / Đặt về 0 / nhập tay
			$shell.on("click", ".omni-loyalty-max-btn", function () {
				const maxAmt = flt($(this).attr("data-max"));
				me._omni_set_loyalty_amount(maxAmt);
			});

			$shell.on("input", ".omni-loyalty-input", function () {
				const raw = String($(this).val() || "").replace(/[^\d]/g, "");
				const num = raw ? parseInt(raw, 10) : 0;
				me._omni_set_loyalty_amount(num, { skipInputRewrite: true });
			});

			// Hoàn tất đơn hàng -> gọi nút chuẩn của ERPNext
			$shell.on("click", ".omni-pay-submit-btn", function () {
				me.$component.find(".submit-order-btn").trigger("click");
			});
		};

		proto._omni_set_active_amount = async function (amount, opts = {}) {
			const frm = this.events.get_frm();
			const doc = frm.doc;
			const activeMode = this._omni_active_mode;
			if (!doc || !activeMode || activeMode === "loyalty-amount") return;

			this._omni_switching = true;
			try {
				for (const p of doc.payments || []) {
					const m = this.sanitize_mode_of_payment(p.mode_of_payment);
					const target = m === activeMode ? Math.max(0, flt(amount)) : 0;
					if (flt(p.amount) !== target) {
						await frappe.model.set_value(p.doctype, p.name, "amount", target);
					}
					if (this[`${m}_control`]) {
						this[`${m}_control`].set_value(target);
					}
				}
			} finally {
				this._omni_switching = false;
			}

			if (!opts.skipInputRewrite) {
				this.$component
					.find(".omni-cash-input")
					.val(Math.round(flt(amount)).toLocaleString("vi-VN"));
			}
			this._omni_update_cash_callout();
			this._omni_render_method_amounts();
			this._omni_render_footer();
		};

		proto._omni_set_loyalty_amount = async function (requestedAmt, opts = {}) {
			const frm = this.events.get_frm();
			const doc = frm.doc;
			const details = (this.events.get_customer_details && this.events.get_customer_details()) || {};
			const ptsAvail = cint(details.loyalty_points);
			const conv = flt(details.conversion_factor) || 0;
			if (!doc || !ptsAvail || conv <= 0) return;

			const grandTotal = getGrandTotal(doc);
			const maxRedeem = Math.min(flt(ptsAvail * conv), grandTotal);
			const clampedAmt = Math.max(0, Math.min(flt(requestedAmt), maxRedeem));
			const pointsToUse = Math.min(ptsAvail, Math.floor(clampedAmt / conv));

			this._omni_switching = true;
			try {
				await frappe.model.set_value(doc.doctype, doc.name, "redeem_loyalty_points", pointsToUse > 0 ? 1 : 0);
				await frappe.model.set_value(doc.doctype, doc.name, "loyalty_points", pointsToUse);
			} finally {
				this._omni_switching = false;
			}

			const actualAmt = Math.round(pointsToUse * conv);
			if (!opts.skipInputRewrite) {
				this.$component.find(".omni-loyalty-input").val(actualAmt.toLocaleString("vi-VN"));
			}
			this.$component.find(".omni-loyalty-used-pts").text(`${pointsToUse.toLocaleString("vi-VN")} điểm`);
			this._omni_render_method_amounts();
			this._omni_render_footer();
		};

		proto._omni_select_exclusive_mode = async function (mode) {
			const frm = this.events.get_frm();
			const doc = frm && frm.doc;
			if (!doc || !mode) return;

			this._omni_active_mode = mode;
			this._omni_typed_buffer = "";
			const grandTotal = getGrandTotal(doc);
			const loyaltyAmt = cint(doc.redeem_loyalty_points) ? flt(doc.loyalty_amount) : 0;
			const payableNet = Math.max(0, Math.round(grandTotal - loyaltyAmt));

			this._omni_switching = true;
			try {
				// Chỉ giữ số tiền cần thu (sau khi trừ điểm tích lũy nếu có tick) cho đúng 1 phương thức đang chọn
				for (const p of doc.payments || []) {
					const m = this.sanitize_mode_of_payment(p.mode_of_payment);
					const targetAmt = m === mode ? payableNet : 0;
					if (flt(p.amount) !== flt(targetAmt)) {
						await frappe.model.set_value(p.doctype, p.name, "amount", targetAmt);
					}
					if (this[`${m}_control`]) {
						this[`${m}_control`].set_value(targetAmt);
					}
				}
			} finally {
				this._omni_switching = false;
			}

			this.selected_mode = this[`${mode}_control`] || null;
			this._omni_render_shell();
		};

		proto._omni_render_method_amounts = function () {
			const $shell = this.$component && this.$component.find(".omni-pay-shell");
			if (!$shell || !$shell.length) return;
			const doc = this.events.get_frm().doc;
			const activeMode = this._omni_active_mode;

			$shell.find(".omni-pay-method-card").each((_, el) => {
				const $el = $(el);
				const m = $el.attr("data-mode");
				const isActive = m === activeMode;
				$el.toggleClass("is-active", isActive).attr("aria-checked", isActive ? "true" : "false");

				let amt = 0;
				if (m === "loyalty-amount") {
					amt = cint(doc.redeem_loyalty_points) ? flt(doc.loyalty_amount) : 0;
				} else {
					const row = (doc.payments || []).find(
						(p) => this.sanitize_mode_of_payment(p.mode_of_payment) === m
					);
					amt = row ? flt(row.amount) : 0;
				}
				const $badge = $el.find(".omni-method-amount");
				if (isActive && amt > 0) {
					$badge.text(formatVnd(amt, doc.currency)).show();
				} else {
					$badge.text("").hide();
				}
			});
		};

		proto._omni_update_cash_callout = function () {
			const $callout = this.$component.find(".omni-cash-callout");
			if (!$callout.length) return;
			const doc = this.events.get_frm().doc;
			const grandTotal = getGrandTotal(doc);
			const loyaltyAmt = cint(doc.redeem_loyalty_points) ? flt(doc.loyalty_amount) : 0;
			const afterDiscount = Math.max(0, Math.round(grandTotal - loyaltyAmt));
			const cashGiven = Math.round((doc.payments || []).reduce((acc, p) => acc + flt(p.amount), 0));
			const diff = cashGiven - afterDiscount;

			if (diff >= 0) {
				$callout
					.removeClass("is-short")
					.addClass("is-ok")
					.html(`<span>Tiền thừa trả lại khách</span><strong>${formatVnd(diff, doc.currency)}</strong>`);
			} else {
				$callout
					.removeClass("is-ok")
					.addClass("is-short")
					.html(`<span>Khách đưa còn thiếu</span><strong>${formatVnd(Math.abs(diff), doc.currency)}</strong>`);
			}
		};

		proto._omni_render_footer = function () {
			const $shell = this.$component && this.$component.find(".omni-pay-shell");
			if (!$shell || !$shell.length) return;
			const doc = this.events.get_frm().doc;
			const grandTotal = getGrandTotal(doc);
			const baseTotal = Math.round(
				(doc.items || [])
					.filter((it) => !cint(it.is_free_item))
					.reduce((acc, it) => acc + flt(it.qty) * (flt(it.price_list_rate) || flt(it.rate)), 0) ||
					grandTotal
			);
			const promoSave = Math.round(flt(doc.omni_promo_discount_amount || doc.discount_amount));
			const loyaltyAmt = cint(doc.redeem_loyalty_points) ? Math.round(flt(doc.loyalty_amount)) : 0;
			const afterDiscount = Math.max(0, Math.round(grandTotal - loyaltyAmt));
			const customerGiven = Math.round((doc.payments || []).reduce((acc, p) => acc + flt(p.amount), 0));
			const diff = customerGiven - afterDiscount;

			const promoLabel = doc.omni_applied_coupon_code
				? `${doc.omni_applied_coupon_code}${
						doc.omni_applied_promo_label ? ` (${doc.omni_applied_promo_label})` : ""
				  }`
				: doc.omni_applied_promo_label || "Không áp dụng";

			const fourthLabel = diff >= 0 ? "Tiền thừa trả khách" : "Khách đưa còn thiếu";
			const fourthClass = diff > 0 ? "is-change" : diff < 0 ? "is-short" : "";

			$shell.find(".omni-pay-summary").html(`
				<div class="omni-sum-meta">
					<span>Mã giảm áp dụng: <strong>${escapeHtml(promoLabel)}</strong>${
				promoSave > 0 ? ` <b class="omni-sum-discount">(-${formatVnd(promoSave, doc.currency)})</b>` : ""
			}${loyaltyAmt > 0 ? ` <b class="omni-sum-discount">(Điểm: -${formatVnd(loyaltyAmt, doc.currency)})</b>` : ""}</span>
					<span class="omni-sum-thanks">ClothShop xin cảm ơn!</span>
				</div>
				<div class="omni-sum-grid">
					<div class="omni-sum-item">
						<span class="omni-sum-label">Tiền gốc trước giảm</span>
						<strong class="omni-sum-value">${formatVnd(baseTotal, doc.currency)}</strong>
					</div>
					<div class="omni-sum-divider"></div>
					<div class="omni-sum-item">
						<span class="omni-sum-label">Tiền sau giảm</span>
						<strong class="omni-sum-value is-total">${formatVnd(afterDiscount, doc.currency)}</strong>
					</div>
					<div class="omni-sum-divider"></div>
					<div class="omni-sum-item">
						<span class="omni-sum-label">Tiền khách đưa</span>
						<strong class="omni-sum-value">${formatVnd(customerGiven, doc.currency)}</strong>
					</div>
					<div class="omni-sum-divider"></div>
					<div class="omni-sum-item ${fourthClass}">
						<span class="omni-sum-label">${fourthLabel}</span>
						<strong class="omni-sum-value">${formatVnd(Math.abs(diff), doc.currency)}</strong>
					</div>
				</div>
			`);
		};

		proto._omni_render_shell = function () {
			const $shell = this._omni_ensure_shell();
			if (!$shell.length) return;
			const doc = this.events.get_frm().doc;
			if (!doc) return;

			const payments = doc.payments || [];
			const grandTotal = getGrandTotal(doc);
			const details = (this.events.get_customer_details && this.events.get_customer_details()) || {};
			const hasLoyaltyProgram = Boolean(details.loyalty_program);
			const loyaltyPoints = cint(details.loyalty_points);
			const convFactor = flt(details.conversion_factor) || 0;
			const maxLoyaltyAmt = hasLoyaltyProgram && loyaltyPoints > 0 ? flt(loyaltyPoints * convFactor) : 0;

			if (!this._omni_active_mode) {
				const defRow = payments.find((p) => cint(p.default)) || payments[0];
				if (defRow) {
					this._omni_active_mode = this.sanitize_mode_of_payment(defRow.mode_of_payment);
				}
			}
			const activeMode = this._omni_active_mode;

			// 1. Render 3 thẻ chọn phương thức thanh toán
			const methodCards = payments.map((p) => {
				const m = this.sanitize_mode_of_payment(p.mode_of_payment);
				const isTransfer = isTransferPaymentRow(p);
				const isActive = m === activeMode;
				const icon = isTransfer ? ICON_QR : ICON_CASH;
				const desc = isTransfer ? "Quét mã QR đúng số tiền" : "Thu tiền trực tiếp tại quầy";
				const amt = isActive && flt(p.amount) > 0 ? formatVnd(p.amount, doc.currency) : "";

				return `
					<button type="button" role="radio" aria-checked="${isActive ? "true" : "false"}"
						class="omni-pay-method-card ${isActive ? "is-active" : ""}"
						data-mode="${escapeHtml(m)}">
						<div class="omni-method-top">
							<span class="omni-method-radio"></span>
							<span class="omni-method-icon">${icon}</span>
							<span class="omni-method-name">${escapeHtml(p.mode_of_payment)}</span>
						</div>
						<div class="omni-method-bottom">
							<span class="omni-method-desc">${desc}</span>
							<span class="omni-method-amount" style="${amt ? "" : "display:none"}">${amt}</span>
						</div>
					</button>
				`;
			});

			$shell.find(".omni-pay-methods").html(methodCards.join(""));
			this._omni_render_coupon_bar();
			this._omni_render_loyalty_tick();

			// 2. Render khung nội dung theo đúng phương thức đang chọn
			const $body = $shell.find(".omni-pay-body");
			const activePaymentRow = payments.find(
				(p) => this.sanitize_mode_of_payment(p.mode_of_payment) === activeMode
			);

			if (activeMode !== "loyalty-amount" && !isTransferPaymentRow(activePaymentRow)) {
				this._omni_stop_payos_watch();
			}
			if (activeMode === "loyalty-amount") {
				this._omni_stop_payos_watch();
				const capAmt = Math.min(maxLoyaltyAmt, grandTotal);
				const currentLoyaltyAmt = cint(doc.redeem_loyalty_points) ? Math.round(flt(doc.loyalty_amount)) : 0;
				const usedPts = cint(doc.loyalty_points);

				$body.html(`
					<div class="omni-loyalty-workspace">
						<div class="omni-loyalty-stats">
							<div class="omni-loyalty-stat">
								<span>Chương trình</span>
								<strong>${escapeHtml(details.loyalty_program || "Thành viên")}</strong>
							</div>
							<div class="omni-loyalty-stat">
								<span>Điểm hiện có</span>
								<strong>${loyaltyPoints.toLocaleString("vi-VN")} điểm</strong>
							</div>
							<div class="omni-loyalty-stat">
								<span>Quy đổi tối đa</span>
								<strong>${formatVnd(capAmt, doc.currency)}</strong>
							</div>
						</div>
						<div class="omni-loyalty-input-row">
							<div class="omni-input-group">
								<label>Số tiền quy đổi từ điểm</label>
								<div class="omni-currency-field">
									<input type="text" inputmode="numeric" class="omni-loyalty-input"
										value="${currentLoyaltyAmt.toLocaleString("vi-VN")}">
									<span class="omni-currency-unit">₫</span>
								</div>
								<small>Tương ứng: <b class="omni-loyalty-used-pts">${usedPts.toLocaleString("vi-VN")} điểm</b></small>
							</div>
							<button type="button" class="omni-loyalty-max-btn" data-max="${capAmt}">
								Dùng tối đa (${formatVnd(capAmt, doc.currency)})
							</button>
						</div>
						${
							maxLoyaltyAmt < grandTotal
								? `<div class="omni-loyalty-note">Lưu ý: Điểm tích lũy tối đa hiện nhỏ hơn tổng đơn hàng (${formatVnd(
										grandTotal,
										doc.currency
								  )}). Vui lòng chọn Tiền mặt hoặc Chuyển khoản nếu khách thanh toán toàn bộ đơn.</div>`
								: ""
						}
					</div>
				`);
			} else if (isTransferPaymentRow(activePaymentRow)) {
				this._omni_render_transfer_workspace($body, doc, activePaymentRow);
			} else {
				const currentCash = Math.round(flt(activePaymentRow ? activePaymentRow.amount : grandTotal));
				const suggestions = getCashSuggestions(grandTotal);
				const chipsHtml = [
					`<button type="button" class="omni-cash-chip is-exact" data-amount="${Math.round(
						grandTotal
					)}">Đúng tiền (${formatVnd(grandTotal, doc.currency)})</button>`,
					...suggestions.map(
						(s) =>
							`<button type="button" class="omni-cash-chip" data-amount="${s}">${formatVnd(
								s,
								doc.currency
							)}</button>`
					),
				].join("");

				$body.html(`
					<div class="omni-cash-workspace">
						<div class="omni-cash-left">
							<div class="omni-input-group">
								<label>Số tiền khách đưa</label>
								<div class="omni-currency-field">
									<input type="text" inputmode="numeric" class="omni-cash-input"
										value="${currentCash.toLocaleString("vi-VN")}">
									<span class="omni-currency-unit">₫</span>
								</div>
							</div>
							<div class="omni-cash-Quick">
								<span class="omni-quick-label">Mệnh giá gợi ý</span>
								<div class="omni-cash-chips">${chipsHtml}</div>
							</div>
							<div class="omni-cash-callout is-ok"></div>
						</div>
						<div class="omni-cash-right">
							<div class="omni-keypad">
								<button type="button" class="omni-keypad-btn" data-key="1">1</button>
								<button type="button" class="omni-keypad-btn" data-key="2">2</button>
								<button type="button" class="omni-keypad-btn" data-key="3">3</button>
								<button type="button" class="omni-keypad-btn" data-key="4">4</button>
								<button type="button" class="omni-keypad-btn" data-key="5">5</button>
								<button type="button" class="omni-keypad-btn" data-key="6">6</button>
								<button type="button" class="omni-keypad-btn" data-key="7">7</button>
								<button type="button" class="omni-keypad-btn" data-key="8">8</button>
								<button type="button" class="omni-keypad-btn" data-key="9">9</button>
								<button type="button" class="omni-keypad-btn is-fn" data-key="000">000</button>
								<button type="button" class="omni-keypad-btn" data-key="0">0</button>
								<button type="button" class="omni-keypad-btn is-fn" data-key="back">⌫ Xóa</button>
							</div>
						</div>
					</div>
				`);
				this._omni_update_cash_callout();
			}

			// 3. Render thanh tổng kết dưới cùng
			this._omni_render_footer();
		};

		proto._omni_render_transfer_workspace = function ($body, doc, transferRow) {
			const grandTotal = getGrandTotal(doc);
			const amount = Math.round(flt((transferRow && transferRow.amount) || grandTotal));
			const cacheKey = `${doc.name || ""}:${amount}`;
			this._omni_last_qr_key = cacheKey;

			const renderCard = (data) => {
				if (!data || !data.configured) {
					this._omni_stop_payos_watch();
					$body.html(`
						<div class="omni-qr-status is-warn">
							${escapeHtml((data && data.message) || "Chưa cấu hình tài khoản ngân hàng trong Omni Retail Settings.")}
						</div>
					`);
					return;
				}
				if (!data.qr_url || amount <= 0) {
					this._omni_stop_payos_watch();
					$body.html('<div class="omni-qr-status">Tổng tiền hóa đơn bằng 0 — không cần quét mã QR.</div>');
					return;
				}

				const isPayos = data.provider === "payos" && data.auto_complete && data.order_code;
				const statusBarHtml = isPayos
					? `<div class="omni-qr-live-bar is-waiting">
							<span class="omni-qr-pulse"></span>
							<span class="omni-qr-live-text">Đang chờ khách quét QR PayOS — Tự động hoàn tất đơn khi nhận tiền</span>
							<button type="button" class="omni-qr-check-btn">Kiểm tra ngay</button>
					   </div>`
					: `<div class="omni-qr-tip">✓ Số tiền và nội dung thanh toán đã được tích hợp sẵn trong mã QR.</div>`;

				$body.html(`
					<div class="omni-qr-workspace">
						<div class="omni-qr-left">
							<div class="omni-qr-frame">
								<img class="omni-qr-image" src="${escapeHtml(data.qr_url)}" alt="Mã QR chuyển khoản">
							</div>
							<span class="omni-qr-caption">${isPayos ? "Mã QR động PayOS" : "Quét mã bằng App Ngân hàng"}</span>
						</div>
						<div class="omni-qr-right">
							<div class="omni-qr-amount-box">
								<span>Số tiền chuyển khoản chính xác</span>
								<strong>${formatVnd(data.amount, doc.currency)}</strong>
							</div>
							<div class="omni-qr-details">
								<div class="omni-qr-row"><span>Ngân hàng thụ hưởng</span><strong>${escapeHtml(data.bank_id)}</strong></div>
								<div class="omni-qr-row"><span>Số tài khoản</span><strong>${escapeHtml(data.account_no)}</strong></div>
								<div class="omni-qr-row"><span>Chủ tài khoản</span><strong>${escapeHtml(data.account_name)}</strong></div>
								<div class="omni-qr-row"><span>Nội dung chuyển khoản</span><strong>${escapeHtml(data.memo)}</strong></div>
							</div>
							${statusBarHtml}
						</div>
					</div>
				`);

				if (isPayos) {
					if (data.paid) {
						this._omni_watching_order_code = String(data.order_code || "").trim();
						this._omni_watching_invoice = doc.name || null;
						this._omni_on_payos_paid(data.order_code, data.amount);
					} else {
						this._omni_start_payos_watch(data.order_code, doc.name);
					}
				} else {
					this._omni_stop_payos_watch();
				}
			};

			if (this._omni_qr_cache[cacheKey]) {
				renderCard(this._omni_qr_cache[cacheKey]);
				return;
			}

			this._omni_stop_payos_watch();
			$body.html('<div class="omni-qr-status">Đang kết nối PayOS tạo mã QR chuyển khoản...</div>');
			frappe
				.call({
					method: "omni_retail.pos.get_pos_transfer_qr",
					freeze: false,
					args: {
						amount,
						invoice_name: doc.name,
						customer_name: doc.customer_name || doc.customer,
					},
				})
				.then((r) => {
					if (this._omni_last_qr_key !== cacheKey) return;
					const data = (r && r.message) || {};
					if (data.configured && data.qr_url && !data.paid) {
						this._omni_qr_cache[cacheKey] = data;
					}
					renderCard(data);
				})
				.catch(() => {
					if (this._omni_last_qr_key !== cacheKey) return;
					$body.html('<div class="omni-qr-status is-warn">Không thể tải mã QR chuyển khoản. Vui lòng thử lại.</div>');
				});
		};

		const origToggleComponent = proto.toggle_component;
		proto.toggle_component = function (show) {
			if (!show) {
				this._omni_stop_payos_watch();
			}
			return origToggleComponent.call(this, show);
		};

		const origPrepareDom = proto.prepare_dom;
		proto.prepare_dom = function () {
			origPrepareDom.call(this);
			this._omni_ensure_shell();
		};

		const origCheckout = proto.checkout;
		proto.checkout = async function () {
			origCheckout.call(this);
			this._omni_ensure_shell();
			await this._omni_run_best_offer();
			const doc = this.events.get_frm().doc;
			const payments = (doc && doc.payments) || [];
			const defaultRow = payments.find((p) => cint(p.default)) || payments[0];
			if (defaultRow) {
				const mode = this.sanitize_mode_of_payment(defaultRow.mode_of_payment);
				await this._omni_select_exclusive_mode(mode);
			} else {
				this._omni_render_shell();
			}
		};

		const origUpdateTotals = proto.update_totals_section;
		proto.update_totals_section = function (doc) {
			origUpdateTotals.call(this, doc);
			if (!this._omni_switching && this.$component && this.$component.is(":visible")) {
				this._omni_render_footer();
				this._omni_render_method_amounts();
			}
		};

		const origRenderLoyalty = proto.render_loyalty_points_payment_mode;
		proto.render_loyalty_points_payment_mode = function () {
			origRenderLoyalty.call(this);
			if (!this._omni_switching && this.$component && this.$component.is(":visible")) {
				this._omni_render_shell();
			}
		};

		// Tắt focus_on_default_mop & auto_set_remaining_amount mặc định để không tự cộng dồn tiền
		proto.focus_on_default_mop = function () {};
		proto.auto_set_remaining_amount = function () {};

		return true;
	}

	function watchForPosPage() {
		const route = window.frappe && typeof frappe.get_route_str === "function" ? frappe.get_route_str() : "";
		if (route !== "point-of-sale") return;

		let attempts = 0;
		const timer = setInterval(() => {
			attempts += 1;
			if (patchItemSelector()) {
				patchCartLoyaltyRefresh();
				patchPayment();
				clearInterval(timer);
				// Nếu ItemSelector đã được tạo trước khi patch chạy, load lại dữ liệu đã gom theo màu
				if (window.cur_pos && cur_pos.item_selector && !cur_pos.item_selector._omni_reloaded) {
					cur_pos.item_selector._omni_reloaded = true;
					cur_pos.item_selector.$component.addClass("omni-pos-selector");
					cur_pos.item_selector.$component.find(".filter-section .label").text("Danh mục sản phẩm");
					cur_pos.item_selector._omni_bind_custom_events();
					cur_pos.item_selector._omni_load_promo_strip();
					cur_pos.item_selector.load_items_data();
				}
				// Nếu Cart đã được tạo trước khi patch chạy, gắn ngay thanh tìm khách theo SĐT & nút xóa giỏ hàng
				if (window.cur_pos && cur_pos.cart) {
					if (typeof cur_pos.cart._omni_ensure_phone_bar === "function") {
						cur_pos.cart._omni_ensure_phone_bar();
					}
					if (typeof cur_pos.cart._omni_bind_cart_remove_event === "function") {
						cur_pos.cart._omni_bind_cart_remove_event();
					}
					if (typeof cur_pos.cart._omni_enhance_existing_cart_items === "function") {
						cur_pos.cart._omni_enhance_existing_cart_items();
					}
				}
				// Nếu Payment đã được tạo trước khi patch chạy, khởi tạo luôn giao diện form mới
				if (window.cur_pos && cur_pos.payment && !cur_pos.payment._omni_rebound) {
					cur_pos.payment._omni_rebound = true;
					cur_pos.payment._omni_ensure_shell();
					if (cur_pos.payment.$component && cur_pos.payment.$component.is(":visible")) {
						const doc = cur_pos.payment.events.get_frm().doc;
						const payments = (doc && doc.payments) || [];
						const defaultRow = payments.find((p) => cint(p.default)) || payments[0];
						if (defaultRow) {
							cur_pos.payment._omni_select_exclusive_mode(
								cur_pos.payment.sanitize_mode_of_payment(defaultRow.mode_of_payment)
							);
						} else {
							cur_pos.payment._omni_render_shell();
						}
					}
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
