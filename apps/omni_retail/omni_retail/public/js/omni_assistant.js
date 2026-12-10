(function () {
	const STORAGE_KEY_PREFIX = "omni_desk_assistant_v1:";

	function escapeHtml(text) {
		return String(text || "")
			.replace(/&/g, "&amp;")
			.replace(/</g, "&lt;")
			.replace(/>/g, "&gt;")
			.replace(/"/g, "&quot;")
			.replace(/'/g, "&#39;");
	}

	function renderMarkdown(md) {
		const lines = escapeHtml(md || "").split(/\r?\n/);
		const html = [];
		let inList = false;

		function formatInline(s) {
			return s
				.replace(/`([^`]+)`/g, "<code>$1</code>")
				.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
				.replace(/\*([^*]+)\*/g, "<em>$1</em>");
		}

		for (let i = 0; i < lines.length; i++) {
			const line = lines[i].trim();
			if (!line) {
				if (inList) {
					html.push("</ul>");
					inList = false;
				}
				continue;
			}
			if (line === "---") {
				if (inList) {
					html.push("</ul>");
					inList = false;
				}
				html.push('<hr class="omni-bot-hr">');
				continue;
			}
			if (line.startsWith("### ")) {
				if (inList) {
					html.push("</ul>");
					inList = false;
				}
				html.push(`<div class="omni-bot-h3">${formatInline(line.slice(4))}</div>`);
				continue;
			}
			if (/^[-*]\s+/.test(line)) {
				if (!inList) {
					html.push('<ul class="omni-bot-list">');
					inList = true;
				}
				html.push(`<li>${formatInline(line.replace(/^[-*]\s+/, ""))}</li>`);
				continue;
			}
			if (/^\d+\.\s+/.test(line)) {
				if (inList) {
					html.push("</ul>");
					inList = false;
				}
				html.push(`<p class="omni-bot-step">${formatInline(line)}</p>`);
				continue;
			}
			if (inList) {
				html.push("</ul>");
				inList = false;
			}
			html.push(`<p>${formatInline(line)}</p>`);
		}
		if (inList) html.push("</ul>");
		return html.join("");
	}

	function currentDeskRoute() {
		try {
			if (window.frappe && typeof frappe.get_route_str === "function") {
				return frappe.get_route_str() || "";
			}
		} catch (e) {
			// ignore
		}
		return window.location.pathname || "";
	}

	class OmniDeskAssistant {
		constructor() {
			this.ctx = null;
			this.isOpen = false;
			this.isSending = false;
			this.showGuides = false;
			this.messages = [];
			this.root = null;
			this.storageKey = STORAGE_KEY_PREFIX + (frappe.session.user || "user");
		}

		init() {
			this.loadHistory();
			this.fetchContext(currentDeskRoute(), (ctx) => {
				if (!ctx || !ctx.enabled) return;
				this.ctx = ctx;
				this.mount();
				this.bindRouter();
			});
		}

		loadHistory() {
			try {
				const raw = sessionStorage.getItem(this.storageKey);
				if (raw) {
					const parsed = JSON.parse(raw);
					if (Array.isArray(parsed)) this.messages = parsed.slice(-30);
				}
			} catch (e) {
				this.messages = [];
			}
		}

		saveHistory() {
			try {
				sessionStorage.setItem(this.storageKey, JSON.stringify(this.messages.slice(-30)));
			} catch (e) {
				// ignore quota errors
			}
		}

		fetchContext(route, cb) {
			frappe.call({
				method: "omni_retail.assistant.api.get_assistant_context",
				args: { route: route || "" },
				silent: true,
				callback: (r) => cb && cb(r && r.message),
				error: () => cb && cb(null),
			});
		}

		bindRouter() {
			if (frappe.router && typeof frappe.router.on === "function") {
				frappe.router.on("change", () => {
					this.fetchContext(currentDeskRoute(), (ctx) => {
						if (!ctx || !ctx.enabled) return;
						this.ctx = ctx;
						this.renderQuickPrompts();
					});
				});
			}
		}

		mount() {
			if (document.getElementById("omni-bot-root")) return;

			const roleText = (this.ctx.role_labels || []).join(" · ");
			const statusLabel = this.ctx.ai_ready ? "AI + Tra cứu trực tiếp" : "Hướng dẫn + Tra cứu trực tiếp";

			const root = document.createElement("div");
			root.id = "omni-bot-root";
			root.className = "omni-bot-root";
			root.innerHTML = `
				<button type="button" class="omni-bot-fab" aria-label="Mở Trợ lý ClothShop" title="Trợ lý bán hàng & kho">
					<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
						<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"></path>
						<path d="M8 10h.01"></path>
						<path d="M12 10h.01"></path>
						<path d="M16 10h.01"></path>
					</svg>
					<span class="omni-bot-fab-label">Trợ lý</span>
				</button>

				<section class="omni-bot-panel" aria-hidden="true">
					<header class="omni-bot-header">
						<div class="omni-bot-header-info">
							<div class="omni-bot-title">Trợ lý ClothShop</div>
							<div class="omni-bot-subtitle">
								<span class="omni-bot-dot ${this.ctx.ai_ready ? "is-ai" : ""}"></span>
								<span>${escapeHtml(roleText)} · ${escapeHtml(statusLabel)}</span>
							</div>
						</div>
						<div class="omni-bot-header-actions">
							<button type="button" class="omni-bot-icon-btn" data-action="toggle-guides" title="Danh mục hướng dẫn">
								<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"></path><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"></path></svg>
							</button>
							<button type="button" class="omni-bot-icon-btn" data-action="clear" title="Xóa lịch sử chat">
								<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="3 6 5 6 21 6"></polyline><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"></path><path d="M10 11v6"></path><path d="M14 11v6"></path></svg>
							</button>
							<button type="button" class="omni-bot-icon-btn" data-action="close" title="Đóng">
								<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="18" y1="6" x2="6" y2="18"></line><line x1="6" y1="6" x2="18" y2="18"></line></svg>
							</button>
						</div>
					</header>

					<div class="omni-bot-guides-drawer" hidden></div>
					<div class="omni-bot-messages"></div>
					<div class="omni-bot-quick"></div>

					<form class="omni-bot-input-bar">
						<textarea class="omni-bot-input" rows="1" placeholder="Hỏi cách bán hàng, nhập kho, tra cứu đơn/tồn kho..."></textarea>
						<button type="submit" class="omni-bot-send" title="Gửi">
							<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="22" y1="2" x2="11" y2="13"></line><polygon points="22 2 15 22 11 13 2 9 22 2"></polygon></svg>
						</button>
					</form>
				</section>
			`;
			document.body.appendChild(root);
			this.root = root;

			this.$fab = root.querySelector(".omni-bot-fab");
			this.$panel = root.querySelector(".omni-bot-panel");
			this.$messages = root.querySelector(".omni-bot-messages");
			this.$quick = root.querySelector(".omni-bot-quick");
			this.$guides = root.querySelector(".omni-bot-guides-drawer");
			this.$form = root.querySelector(".omni-bot-input-bar");
			this.$input = root.querySelector(".omni-bot-input");
			this.$send = root.querySelector(".omni-bot-send");

			this.bindEvents();
			this.renderGuidesMenu();
			this.renderQuickPrompts();
			this.renderMessages();
		}

		bindEvents() {
			this.$fab.addEventListener("click", () => this.toggle());
			this.root.querySelector('[data-action="close"]').addEventListener("click", () => this.toggle(false));
			this.root.querySelector('[data-action="clear"]').addEventListener("click", () => this.clearChat());
			this.root.querySelector('[data-action="toggle-guides"]').addEventListener("click", () => {
				this.showGuides = !this.showGuides;
				this.$guides.hidden = !this.showGuides;
			});

			this.$form.addEventListener("submit", (e) => {
				e.preventDefault();
				const text = this.$input.value.trim();
				if (!text || this.isSending) return;
				this.$input.value = "";
				this.autoResizeInput();
				this.sendMessage({ message: text, displayUserText: text });
			});

			this.$input.addEventListener("keydown", (e) => {
				if (e.key === "Enter" && !e.shiftKey) {
					e.preventDefault();
					this.$form.dispatchEvent(new Event("submit"));
				}
			});

			this.$input.addEventListener("input", () => this.autoResizeInput());
		}

		autoResizeInput() {
			this.$input.style.height = "auto";
			this.$input.style.height = Math.min(this.$input.scrollHeight, 96) + "px";
		}

		toggle(force) {
			this.isOpen = typeof force === "boolean" ? force : !this.isOpen;
			this.root.classList.toggle("is-open", this.isOpen);
			this.$panel.setAttribute("aria-hidden", this.isOpen ? "false" : "true");
			if (this.isOpen) {
				this.scrollToBottom();
				setTimeout(() => this.$input.focus(), 120);
			}
		}

		clearChat() {
			this.messages = [];
			this.saveHistory();
			this.renderMessages();
		}

		renderGuidesMenu() {
			const guides = (this.ctx && this.ctx.guides_menu) || [];
			if (!guides.length) {
				this.$guides.innerHTML = "";
				return;
			}
			const itemsHtml = guides
				.map(
					(g) =>
						`<button type="button" class="omni-bot-guide-item" data-guide-id="${escapeHtml(g.id)}">${escapeHtml(
							g.title
						)}</button>`
				)
				.join("");
			this.$guides.innerHTML = `<div class="omni-bot-guides-title">Chọn quy trình hướng dẫn</div>${itemsHtml}`;
			this.$guides.querySelectorAll(".omni-bot-guide-item").forEach((btn) => {
				btn.addEventListener("click", () => {
					const guideId = btn.getAttribute("data-guide-id");
					const label = btn.textContent.trim();
					this.showGuides = false;
					this.$guides.hidden = true;
					this.sendMessage({ guideId, displayUserText: label });
				});
			});
		}

		renderQuickPrompts() {
			if (!this.$quick) return;
			const prompts = (this.ctx && this.ctx.quick_prompts) || [];
			this.$quick.innerHTML = prompts
				.map((p, idx) => `<button type="button" class="omni-bot-chip" data-idx="${idx}">${escapeHtml(p.label)}</button>`)
				.join("");
			this.$quick.querySelectorAll(".omni-bot-chip").forEach((btn) => {
				btn.addEventListener("click", () => {
					if (this.isSending) return;
					const p = prompts[Number(btn.getAttribute("data-idx"))];
					if (!p) return;
					if (p.guide_id) {
						this.sendMessage({ guideId: p.guide_id, displayUserText: p.label });
					} else if (p.message) {
						this.sendMessage({ message: p.message, displayUserText: p.message });
					}
				});
			});
		}

		renderMessages() {
			const html = [];
			if (!this.messages.length) {
				html.push(`
					<div class="omni-bot-welcome">
						<div class="omni-bot-welcome-title">Xin chào ${escapeHtml(this.ctx.user_name || "bạn")}!</div>
						<p>Mình có thể hướng dẫn từng bước các thao tác <strong>bán hàng POS, xử lý đơn online, nhập hàng AI, chuyển kho</strong> và <strong>tra cứu trực tiếp dữ liệu</strong> trong hệ thống.</p>
						<p class="omni-bot-welcome-hint">Chọn một gợi ý nhanh bên dưới hoặc nhập câu hỏi của bạn.</p>
					</div>
				`);
			}

			for (let i = 0; i < this.messages.length; i++) {
				const m = this.messages[i];
				if (m.role === "user") {
					html.push(`<div class="omni-bot-msg is-user"><div class="omni-bot-bubble">${escapeHtml(m.content)}</div></div>`);
				} else {
					const toolsHtml =
						m.tools_used && m.tools_used.length
							? `<div class="omni-bot-tools">Đã tra cứu: ${m.tools_used
									.map((t) => `<span class="omni-bot-tool-pill">${escapeHtml(t)}</span>`)
									.join("")}</div>`
							: "";
					const actionsHtml =
						m.actions && m.actions.length
							? `<div class="omni-bot-actions">${m.actions
									.map(
										(a, aIdx) =>
											`<button type="button" class="omni-bot-action-btn" data-msg-idx="${i}" data-act-idx="${aIdx}">${escapeHtml(
												a.label
											)} →</button>`
									)
									.join("")}</div>`
							: "";
					html.push(`
						<div class="omni-bot-msg is-bot">
							<div class="omni-bot-bubble">
								${toolsHtml}
								<div class="omni-bot-md">${renderMarkdown(m.content)}</div>
								${actionsHtml}
							</div>
						</div>
					`);
				}
			}

			if (this.isSending) {
				html.push(`
					<div class="omni-bot-msg is-bot">
						<div class="omni-bot-bubble omni-bot-typing">
							<span></span><span></span><span></span>
						</div>
					</div>
				`);
			}

			this.$messages.innerHTML = html.join("");
			this.$messages.querySelectorAll(".omni-bot-action-btn").forEach((btn) => {
				btn.addEventListener("click", () => {
					const mIdx = Number(btn.getAttribute("data-msg-idx"));
					const aIdx = Number(btn.getAttribute("data-act-idx"));
					const msg = this.messages[mIdx];
					const action = msg && msg.actions && msg.actions[aIdx];
					if (action) this.navigateAction(action);
				});
			});
			this.scrollToBottom();
		}

		navigateAction(action) {
			if (action.filters && typeof action.filters === "object") {
				frappe.route_options = Object.assign({}, action.filters);
			}
			if (Array.isArray(action.route) && action.route.length) {
				frappe.set_route(action.route);
			} else if (typeof action.url === "string" && action.url) {
				window.location.href = action.url;
			}
		}

		scrollToBottom() {
			if (this.$messages) {
				this.$messages.scrollTop = this.$messages.scrollHeight;
			}
		}

		sendMessage({ message = "", guideId = "", displayUserText = "" }) {
			if (this.isSending) return;
			const historyPayload = this.messages.slice(-8).map((m) => ({ role: m.role, content: m.content }));

			if (displayUserText) {
				this.messages.push({ role: "user", content: displayUserText });
			}
			this.isSending = true;
			this.$send.disabled = true;
			this.renderMessages();

			frappe.call({
				method: "omni_retail.assistant.api.chat",
				args: {
					message: message || "",
					guide_id: guideId || "",
					route: currentDeskRoute(),
					history: JSON.stringify(historyPayload),
				},
				silent: true,
				callback: (r) => {
					const res = (r && r.message) || {};
					this.messages.push({
						role: "assistant",
						content: res.reply || "Xin lỗi, mình chưa nhận được phản hồi.",
						actions: res.actions || [],
						tools_used: res.tools_used || [],
						mode: res.mode || "",
					});
					this.saveHistory();
				},
				error: () => {
					this.messages.push({
						role: "assistant",
						content: "Không thể kết nối tới Trợ lý lúc này. Vui lòng thử lại sau giây lát.",
						actions: [],
						tools_used: [],
					});
				},
				always: () => {
					this.isSending = false;
					this.$send.disabled = false;
					this.renderMessages();
				},
			});
		}
	}

	function bootAssistant() {
		if (!window.frappe || !frappe.session || !frappe.session.user || frappe.session.user === "Guest") {
			return;
		}
		if (window.__omniDeskAssistant) return;
		window.__omniDeskAssistant = new OmniDeskAssistant();
		window.__omniDeskAssistant.init();
	}

	if (document.readyState === "loading") {
		document.addEventListener("DOMContentLoaded", () => setTimeout(bootAssistant, 400));
	} else {
		setTimeout(bootAssistant, 400);
	}
})();
