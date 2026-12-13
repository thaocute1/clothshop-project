# Kịch bản Thuyết trình, Thuật ngữ & Công thức Ra quyết định — ClothShop SmartOmnichannel (14 Slide Canva)

> [!NOTE]
> Tài liệu này bám sát 100% bộ **14 slide đã lưu trên Canva** (`design_id`: `DAHdgcr139g` — *CSHTTT - Nhóm 04 - ClothShop SmartOmnichannel*) và đối chiếu trực tiếp với mã nguồn thực tế trong `d:\clothshop`. Mọi công thức, hệ số, ngưỡng chặn và tên hàm đều trích xuất từ code đang chạy.

---

## Phần 1 — Đánh giá độ chuẩn của bộ 14 slide dưới góc nhìn giảng viên

### 1.1. Chấm điểm tổng quan: **~9,0 / 10 — Rất thuyết phục về chiều sâu hệ thống**

So với mặt bằng chung các đồ án quản lý bán hàng (thường chỉ dừng ở CRUD giỏ hàng, thêm/sửa/xóa sản phẩm và báo cáo tổng hợp đơn giản), bộ slide hiện tại **đã đạt chuẩn để thuyết phục giảng viên bộ môn CSHTTT** vì 4 lý do cốt lõi:

1. **Tư duy kiến trúc chuẩn doanh nghiệp (Slide 3):** Thay vì tự viết lại sổ kho, sổ cái dễ sai lệch, nhóm kế thừa lõi kế toán kép (`GL Entry`) và sổ kho (`Stock Ledger Entry`) của **ERPNext v15 / Frappe**, đóng gói toàn bộ logic đa kênh vào app độc lập `omni_retail` (**9 DocType chính + 4 bảng con**, **27 Custom Field**, **2 Portal riêng**, không sửa một dòng code lõi).
2. **Có 4 điểm mới định lượng & thuật toán rõ ràng (Slide 4–7):** Không nói chung chung "ứng dụng AI" hay "tối ưu kho", mà có công thức cụ thể: Dự báo AI + Thống kê có `Fallback = 1.0` & lọc $\text{Nhu cầu thuần} \le 0$; Phân bổ kho đa tiêu chí GPS `50% / 35% / 15%` + cắt lô **Batch FIFO**; Khóa tồn tức thời `Stock Reservation Entry`; Bảo mật ẩn PII trên Mobile Shipper trước khi Claim.
3. **Khép kín dòng tiền & hậu mãi chuẩn kế toán (Slide 8–9):** Xử lý cả bài toán hóc búa nhất của bán lẻ đa kênh là chữ ký `HMAC-SHA256`, `Idempotency` webhook PayOS, hợp nhất 3 dòng tiền về 1 Sổ cái, và **BORIS** tự sinh đủ 3 chứng từ đối ứng.
4. **Có thực chứng kỹ thuật (Slide 10–12):** Ảnh chụp trực tiếp từ `Omni Dashboard` chạy thật (`http://localhost:8080/app/omni-dashboard`), kịch bản Live Demo 4 bước và **17 bộ kiểm thử tự động (123 test cases)**.

### 1.2. 3 điểm nhóm CẦN CHỦ ĐỘNG XỬ LÝ khi trình bày để không bị giảng viên bắt bẻ

1. **Chủ động giải thích số liệu demo trên Slide 10 (`Omni Dashboard`):**
   - Trên ảnh chụp Dashboard đang hiển thị: `Tổng doanh thu thuần: 642,6tr đ`, `Tổng đơn hàng: 15`, `AOV: 42,84tr đ`, `Đơn hủy / hoàn trả: 4 đơn (2,04tr đ)`.
   - *Rủi ro nếu không nói rõ:* Giảng viên tinh ý sẽ hỏi *"Sao bán quần áo mà AOV lên tới 42,8 triệu/đơn?"* (do dữ liệu seed có hóa đơn sỉ/test giá trị lớn).
   - *Cách xử lý:* Nói thẳng ngay khi chiếu Slide 10: *"Số liệu trên ảnh là dữ liệu kiểm thử được seed để test tải; điểm nhóm muốn chứng minh là **cơ chế tách bạch 3 dòng tiền**, **cách tính Giá vốn COGS lấy từ Stock Ledger Entry (300,2tr)** và **không cộng trùng COD shipper đang giữ**."*
2. **Làm rõ phạm vi của BORIS ở Slide 13:**
   - Slide 13 ghi *"BORIS chưa hỗ trợ trả hàng một phần (Partial Return)"*. Khi thuyết trình, hãy nhấn mạnh: **BORIS (trả tại chi nhánh) đã chạy trọn vẹn quy trình 3 chứng từ đối ứng cho trả toàn bộ đơn** (đã chứng minh ở Slide 9); hạn chế hiện tại chỉ là chưa tách dòng trả lẻ từng SKU trong một đơn nhiều món. Tránh để thầy hiểu nhầm là hệ thống chưa có BORIS.
3. **Kiểm tra dữ liệu trước giờ Live Demo (Slide 11):**
   - Kiểm tra biến `OPENROUTER_API_KEY` nếu muốn demo gọi AI trực tiếp; nếu mạng phòng bảo vệ chặn hoặc hết quota, hãy chủ động biến nó thành điểm cộng bằng cách giải thích cơ chế **Fallback `ai_factor = 1.0`** vẫn xuất được `Purchase Plan` hoàn chỉnh.
   - Đảm bảo trước giờ demo có ít nhất 1 SKU tại chi nhánh có tồn thấp hơn định mức mục tiêu để nút tạo `Transfer Plan` sinh dòng đề xuất trực tiếp.

### 1.3. Phân bổ thời gian (~14 phút thuyết trình + phần Live Demo riêng) & Chia vai

| Nhóm Slide | Nội dung | Thời lượng | Người trình bày gợi ý |
|---|---|---|---|
| **Slide 1–3** | Bối cảnh chuỗi, 4 nỗi đau & Kiến trúc *Mượn lõi ERPNext + 9 DocType* | **2,5 phút** | Thành viên 1 (Phương Thảo) |
| **Slide 4–7** | Điểm mới công nghệ: Dự báo AI, Kho Lô GPS, BOPIS/Routing, Bảo mật Shipper | **5,5 phút** | Thành viên 2 (Đình Như) |
| **Slide 8–9** | Khép kín dòng tiền: PayOS HMAC + 3 dòng tiền + Hậu mãi BORIS | **2,5 phút** | Thành viên 1 / 3 |
| **Slide 10–14** | Thực chứng `Omni Dashboard`, Kịch bản Demo 4 bước, 123 Tests & Kết luận | **3,5 phút** | Thành viên 3 (Phước Thành) |

---

## Phần 2 — Kịch bản Thuyết trình Chi tiết từng Slide (Slide 1 – Slide 14)

---

### SLIDE 1 — Trang bìa & Câu chuyện dự án

**Mục tiêu & Thời lượng:** Định vị rõ bài toán chuỗi bán lẻ hợp kênh và kiến trúc hợp nhất ngay trong 20 giây đầu (**0,3 phút**).

**Lời thoại mẫu:**
> "Em chào thầy và các bạn. Nhóm 04 gồm Phương Thảo, Đình Như và Phước Thành xin trình bày đồ án môn Cơ sở Hệ thống Thông tin: **ClothShop SmartOmnichannel** — hệ thống quản trị chuỗi cung ứng và bán lẻ đa kênh thông minh trên nền tảng **ERPNext v15**.
> Thay vì chỉ làm một website bán quần áo đơn lẻ, nhóm giải quyết bài toán vận hành thực tế cho một chuỗi thời trang gồm **1 Kho trung tâm** đóng vai trò Hub điều phối, **3 chi nhánh bán lẻ POS** tại 3 miền (Quận 1 – TP.HCM, Hải Châu – Đà Nẵng, Cầu Giấy – Hà Nội) và **1 kênh Webshop** — hợp nhất toàn bộ đơn hàng, tồn kho và dòng tiền về một nguồn dữ liệu duy nhất."

**Chú thích thuật ngữ:**

| Thuật ngữ | Giải thích | Thực thi trong ClothShop |
|---|---|---|
| **Omnichannel Retail** (Bán lẻ hợp kênh) | Khách hàng di chuyển xuyên suốt giữa online và cửa hàng vật lý trên cùng dữ liệu tồn kho, giá, khuyến mãi và lịch sử đơn. | Webshop + 3 quầy POS dùng chung `Item`, `Item Price`, `Pricing Rule`, `Coupon Code`, `Customer`, hỗ trợ BOPIS & BORIS. |
| **Hub-and-Spoke** | Mô hình 1 kho tổng (Hub) nhập hàng từ nhà cung cấp rồi phân bổ ra các chi nhánh vệ tinh (Spoke). | `Kho trung tâm - CS` là Hub; 3 kho gắn `Retail Store` (`Quận 1`, `Hải Châu`, `Cầu Giấy`) là Spoke. |

**Con số hệ thống:**
- **1** Kho trung tâm + **3** Chi nhánh POS + **1** Webshop = **5 điểm vận hành**.
- Danh mục thời trang: **16 mẫu gốc** × biến thể Màu sắc & Kích cỡ (`S, M, L, XL`) = **128 SKU biến thể** (**144 Item** tổng cộng).

---

### SLIDE 2 — 4 "Nỗi đau" thực tế của bán lẻ đa kênh rời rạc

**Mục tiêu & Thời lượng:** Cho giảng viên thấy rõ vì sao giải pháp thông thường (bán hàng rời rạc bằng Excel hoặc app web tách khỏi ERP) thất bại (**1,0 phút**).

**Lời thoại mẫu:**
> "Khi chuỗi vận hành Webshop, 3 quầy POS và Kho tổng trên các sổ sách rời rạc, doanh nghiệp đối mặt trực tiếp với **4 điểm nghẽn chí mạng**:
> Thứ nhất là **Bán trùng hàng (Overselling)**: khách online và khách tại quầy cùng chốt món hàng cuối cùng vì không có cơ chế khóa tồn tức thời, dẫn đến phải hủy đơn.
> Thứ hai là **Nhập hàng cảm tính**: đặt hàng theo kinh nghiệm, bỏ qua chu kỳ mùa vụ và lễ Tết, khiến mã bán chạy thì đứt size ngay cao điểm, còn mã đang dư tồn lại tiếp tục nhập về gây chôn vốn lưu động.
> Thứ ba là **Chia kho thủ công**: đẩy hàng từ kho tổng ra 3 miền theo ước lượng, không xét đồng thời mức thiếu hụt, tốc độ bán tại từng quầy và khoảng cách địa lý, khiến nơi thừa tồn, nơi thiếu hàng giao BOPIS.
> Thứ tư là **Lệch sổ đối soát tiền**: 3 dòng tiền gồm tiền mặt tại POS, tiền thu hộ COD của shipper và tiền chuyển khoản tách rời nhau; rất dễ cộng nhầm tiền shipper đang giữ vào thực thu hoặc lúng túng khi khách mua online mang ra cửa hàng trả lại (BORIS).
> Bốn điểm nghẽn này là lý do nhóm xây dựng kiến trúc **SmartOmnichannel** trình bày ngay ở Slide 3."

**Chú thích thuật ngữ:**

| Thuật ngữ | Giải thích | Thực thi trong ClothShop |
|---|---|---|
| **Overselling** | Nhận đơn vượt quá số lượng hàng thực sự có thể bán tại thời điểm đặt. | Chống bằng kiểm tồn khả dụng (`actual - reserved`) và `Stock Reservation Entry`. |
| **Working Capital** (Vốn lưu động) | Dòng tiền bị giam trong hàng tồn kho chậm bán hoặc nhập dư. | Chống bằng quy tắc $\text{Nhu cầu thuần} \le 0 \Rightarrow \text{Đề xuất} = 0$. |
| **Reconciliation** (Đối soát) | Khớp số tiền giữa đơn hàng, hóa đơn, phiếu thu ngân hàng/COD và sổ kế toán. | Hợp nhất PayOS, `POS Closing Entry` và `COD Remittance` về `GL Entry`. |
| **BORIS** | *Buy Online, Return In-Store*: Mua trên web nhưng mang hàng ra bất kỳ chi nhánh nào để trả. | Xử lý qua `Return Request` sinh đủ 3 chứng từ đối ứng. |

---

### SLIDE 3 — Kiến trúc: Mượn lõi ERPNext + Mở rộng 9 DocType chuyên biệt

**Mục tiêu & Thời lượng:** Thể hiện tư duy kiến trúc phần mềm chuyên nghiệp: kế thừa cái chuẩn, chỉ code phần đặc thù (**1,2 phút**).

**Lời thoại mẫu:**
> "Để giải quyết bài toán này, nhóm chọn nguyên tắc kiến trúc: **Không viết lại kế toán kép hay sổ kho từ đầu**, mà mượn toàn bộ lõi **ERPNext v15** làm nền tảng **Single Source of Truth (SSOT)** trên **MariaDB 10.6** và **Redis**, đóng gói trên **10 container Docker Compose**.
> Toàn bộ nghiệp vụ đặc thù của chuỗi thời trang đa kênh được nhóm đóng gói vào một app độc lập là **`omni_retail`**, tuyệt đối **không sửa một dòng code lõi ERPNext** để đảm bảo nâng cấp phiên bản an toàn.
> Bên trong `omni_retail`, nhóm thiết kế **9 DocType chuyên biệt** (kèm **4 bảng con chi tiết**), gắn **27 Custom Field** vào các chứng từ chuẩn như `Sales Order`, `Item`, `Warehouse` (tọa độ GPS), `Purchase Order`; xây dựng **2 Portal tách biệt** trên nền web cho Khách hàng và Mobile Shipper; kết nối qua hệ thống API `@frappe.whitelist`, Webhook PayOS chuẩn `HMAC-SHA256`, `hooks.py` và các **job tự động chạy nền hằng ngày**."

**Chú thích thuật ngữ:**

| Thuật ngữ | Giải thích | Thực thi trong ClothShop |
|---|---|---|
| **Frappe Framework** | Nền tảng low-code/metadata bằng Python & JS mà ERPNext chạy trên đó; cung cấp ORM, REST API, RBAC, Queue, Scheduler. | Chạy site `clothshop.localhost`, app `omni_retail` cài song song với `erpnext`, `webshop`, `payments`. |
| **DocType** | Thực thể nghiệp vụ trong Frappe (vừa định nghĩa schema bảng DB `tab<Tên>`, vừa sinh Form/API/Quyền). | **9 DocType chính:** `Purchase Plan`, `Lot Receipt`, `Transfer Plan`, `Retail Store`, `Return Request`, `COD Remittance`, `Seasonal Event`, `Order Status Log`, `Omni Retail Settings` + **4 bảng con** (`Purchase Plan Item`, `Transfer Plan Item`, `Lot Receipt Item`, `COD Remittance Item`). |
| **SSOT** (*Single Source of Truth*) | Một nguồn dữ liệu chuẩn duy nhất cho mọi kênh, mọi bảng điều hành đều đọc từ đó. | MariaDB 10.6 lưu chung `Item`, `Bin`, `Sales Order`, `POS Invoice`, `Stock Ledger Entry`, `GL Entry`. |
| **Custom Field & `hooks.py`** | Cơ chế mở rộng trường dữ liệu và bắt sự kiện vòng đời chứng từ của app ngoài mà không chạm code lõi. | **27 Custom Field** (`omni_*`, GPS `latitude`/`longitude`); `hooks.py` gắn `doc_events`, `scheduler_events`, `permission_query_conditions`. |
| **SoD** (*Separation of Duties*) | Phân tách nhiệm vụ: người lập/giao dịch không thể tự phê duyệt hoặc vượt phạm vi quyền. | 6 vai trò tách biệt; `desk_access = 0` chặn Shipper vào `/app`. |

**Con số & Ngưỡng kỹ thuật (Nguồn: [docker-compose.yml](file:///d:/clothshop/docker-compose.yml), [hooks.py](file:///d:/clothshop/apps/omni_retail/omni_retail/hooks.py), [install.py](file:///d:/clothshop/apps/omni_retail/omni_retail/setup/install.py)):**
- **10 Docker services:** `frontend` (Nginx `:8080`), `backend` (Gunicorn/Frappe), `websocket` (Socket.IO `:9000`), `queue-short`, `queue-long`, `scheduler`, `db` (MariaDB 10.6), `redis-cache`, `redis-queue`, `mailpit` (`:8025`) (+ `configurator` & `create-site` chạy một lần khi khởi tạo).
- **3 job định kỳ hằng ngày (`scheduler_events["daily"]`):**
  1. `expire_pickup_orders` — tự hủy đơn BOPIS quá hạn giữ 5 ngày.
  2. `forecasting.tasks.scheduled_run` — chạy kế hoạch mua hàng tuần (thứ Hai).
  3. `forecasting.mape.update_expired_plans` — tự động đo sai số dự báo `MAPE` cho các kế hoạch đã hết kỳ.
  *(Ngoài ra có `send_cod_remittance_reminders` nhắc Shipper & Quản lý đối soát COD lúc `20:30` trước hạn `21:00`).*

---

### SLIDE 4 — Dự báo nhu cầu thông minh (AI + Thống kê) & Tối ưu vốn lưu động

**Mục tiêu & Thời lượng:** Chứng minh sự khác biệt hoàn toàn về hàm lượng thuật toán và quản trị vốn lưu động (**1,5 phút**).

**Lời thoại mẫu:**
> "Đây là điểm mới đầu tiên của đồ án. Thay vì dùng ngưỡng tồn tối thiểu cố định của ERPNext hay giao phó hoàn toàn cho AI — vốn rất dễ bị 'ảo giác' con số — nhóm thiết kế kiến trúc lai **Thống kê + Sự kiện mùa vụ + OpenRouter AI**.
> Ở tầng 1, hệ thống trích xuất **78 tuần (18 tháng)** doanh số thực tế, tính tốc độ bán trung bình có trọng số của **8 tuần gần nhất** — tuần mới hơn mang trọng số cao hơn — rồi nhân với **hệ số mùa vụ cùng kỳ năm trước** (kẹp biên an toàn `0,5 – 2,5`) ở cấp **sản phẩm mẫu** để tránh nhiễu khi tách nhỏ từng size/màu.
> Ở tầng 2, hệ thống gửi chuỗi dữ liệu này cùng danh sách **Sự kiện mùa vụ (`Seasonal Event`)** và **Khuyến mãi** đang chạy lên OpenRouter (`deepseek/deepseek-chat`). AI trả về hệ số điều chỉnh `factor` kèm lý do giải thích cho từng mẫu, và hệ thống kẹp chặt hệ số này trong biên **`[0,3 – 3,0]`**. Đặc biệt, nếu mất kết nối API hoặc chưa có key, hệ thống tự động **Fallback về `1.0`** dùng dự báo thống kê thuần túy, hoàn toàn không đứt luồng vận hành; đồng thời hằng ngày tự động tính sai số **MAPE** đối chiếu với số bán thực tế.
> Ở tầng 3 — **bảo vệ vốn lưu động**: nếu $\text{Nhu cầu thuần} \le 0$ (tức mã đang dư tồn hoặc đã có hàng đang về đủ phủ kỳ tới), hệ thống **gán Đề xuất = 0 và loại thẳng khỏi bảng mua**; chỉ những mã thực sự thiếu mới được làm tròn lên theo **bội số đóng gói MOQ** và chuyển thành `Purchase Plan` nháp chờ Quản lý kho phê duyệt mới sinh `Purchase Order`."

**Chú thích thuật ngữ:**

| Thuật ngữ | Giải thích | Thực thi trong ClothShop |
|---|---|---|
| **Weighted Moving Rate** | Trung bình có trọng số theo thời gian (tuần gần nhất ảnh hưởng lớn nhất). | `recent_daily_rate()` gán trọng số $1 \to 8$ cho 8 tuần cuối. |
| **Seasonal-Naive Factor** | Tỷ lệ tăng/giảm doanh số của cùng kỳ năm trước so với giai đoạn ngay trước đó. | `seasonal_factor()` so sánh 8 tuần trước `pivot = len - 52` với `horizon_weeks` sau `pivot`. |
| **Fallback = 1.0** | Cơ chế dự phòng an toàn khi dịch vụ AI ngoài gặp sự cố hoặc không có API key. | `planner.py`: `factor = flt(adj.get("factor")) or 1.0` → chạy tiếp bằng dự báo thống kê. |
| **MOQ & Rounding Step** | Số lượng đặt tối thiểu (`min_order_qty`) và bội số quy cách đóng gói thùng/lô (`omni_moq_step`). | Mặc định `omni_moq_step = 5`; chỉ làm tròn khi $\text{Nhu cầu thuần} > 0$. |
| **MAPE** (*Mean Absolute Percentage Error*) | Sai số phần trăm tuyệt đối trung bình dùng để kiểm chứng AI có thực sự dự báo tốt hơn thống kê nền hay không. | `mape.py` tự tính sau khi `forecast_to < today`. |

**Công thức, con số & ngưỡng ra quyết định (Nguồn: [baseline.py](file:///d:/clothshop/apps/omni_retail/omni_retail/forecasting/baseline.py), [planner.py](file:///d:/clothshop/apps/omni_retail/omni_retail/forecasting/planner.py), [llm.py](file:///d:/clothshop/apps/omni_retail/omni_retail/forecasting/llm.py), [mape.py](file:///d:/clothshop/apps/omni_retail/omni_retail/forecasting/mape.py)):**

1. **Tốc độ bán/ngày từ 8 tuần gần nhất (`RECENT_WEEKS = 8`):**
   $$\text{daily\_rate} = \frac{\sum_{i=1}^{n} i \cdot q_i}{\left(\sum_{i=1}^{n} i\right) \times 7} \quad \text{với } n = 8 \Rightarrow \sum_{i=1}^{8} i = 36$$
2. **Hệ số mùa vụ thống kê (`WEEKS_PER_YEAR = 52`, `min_base_qty = 8`):**
   $$S = \text{clamp}\left(\frac{\text{forward\_rate}}{\text{base\_rate}},\, 0.5,\, 2.5\right)$$
   *(Nếu lịch sử chưa đủ $52 + 8$ tuần hoặc tổng bán giai đoạn nền $< 8$, tự đặt $S = 1.0$).*
3. **Hệ số điều chỉnh AI (`deepseek/deepseek-chat`, `temperature = 0.2`, `CHUNK = 25` mẫu/lần gọi):**
   $$F_{\text{AI}} = \text{clamp}(\text{factor}_{\text{AI}},\, 0.3,\, 3.0) \quad (\text{Lỗi / thiếu key} \Rightarrow F_{\text{AI}} = 1.0)$$
4. **Nhu cầu thuần & Đề xuất nhập (`cover_days = 30`, `default_lead_time = 7`, `safety_days = 7` $\Rightarrow$ tổng `44 ngày`):**
   $$R_{\text{adj}} = \text{daily\_rate} \times S \times F_{\text{AI}}$$
   $$\text{Nhu cầu thuần} = R_{\text{adj}} \times (\text{cover\_days} + \text{lead\_time} + \text{safety\_days}) - \text{Tồn hiện tại} - \text{Hàng đang về}$$
   $$\text{Đề xuất} = \begin{cases} 0 & \text{nếu } \text{Nhu cầu thuần} \le 0 \\ \max\left(\left\lceil \frac{\text{Nhu cầu thuần}}{\text{MOQ}} \right\rceil \times \text{MOQ},\; \left\lceil \frac{\text{min\_order\_qty}}{\text{MOQ}} \right\rceil \times \text{MOQ}\right) & \text{nếu } \text{Nhu cầu thuần} > 0 \end{cases}$$
5. **Đo lường độ chính xác MAPE (bỏ qua SKU có `actual <= 0`):**
   $$\text{MAPE} = \frac{1}{N}\sum_{k=1}^{N} \frac{|\text{Actual}_k - \text{Forecast}_k|}{\text{Actual}_k} \times 100\%$$

- **Ví dụ minh họa số thực tế:** Giả sử `AKH02-M-DO` có $\text{daily\_rate} \times S$ cho dự báo nền 37 ngày = `85,98`, AI nhân $F_{\text{AI}} = 1{,}3$ (mùa đông + Black Friday) $\Rightarrow$ nhu cầu điều chỉnh 37 ngày = $85{,}98 \times 1{,}3 = 111{,}77$ (tương ứng $R_{\text{adj}} \approx 3{,}02\text{ cái/ngày}$). Tổng nhu cầu 44 ngày + lead time cộng trừ tồn đang có `25` ra nhu cầu thuần $\approx 129{,}1$ → làm tròn theo bội số `MOQ = 5` thành **130 cái**.

---

### SLIDE 5 — Quản trị Kho theo Lô (Batch FIFO) & Phân bổ Đa tiêu chí theo GPS (`Transfer Plan`)

**Mục tiêu & Thời lượng:** Giải thích cách hàng từ Kho tổng được chia tự động, minh bạch ra 3 chi nhánh thay vì chia cảm tính (**1,3 phút**).

**Lời thoại mẫu:**
> "Sau khi hàng về Kho trung tâm, thay vì nhập thủ công từng mã biến thể, Quản lý kho dùng phiếu **`Lot Receipt`** để tải nhanh toàn bộ các biến thể màu/size của mẫu sản phẩm. Khi Submit, hệ thống tự tạo `Purchase Receipt` chuẩn ERPNext và hook `before_submit` tự động sinh mã **Batch** riêng cho từng SKU.
> Tiếp theo, để giải quyết bài toán chia hàng ra 3 chi nhánh Quận 1, Hải Châu và Cầu Giấy theo mô hình **Hub-and-Spoke**, thuật toán trong `Transfer Plan` chấm điểm ưu tiên cho từng cửa hàng dựa trên **3 trọng số định lượng**: **50%** mức độ thiếu hụt tồn kho so với tồn mục tiêu (tính từ sức bán tại quầy cộng tồn an toàn tối thiểu), **35%** tốc độ bán thực tế (Sales Velocity) để ưu tiên chi nhánh xoay vòng vốn nhanh, và **15%** điểm gần địa lý tính bằng công thức **Haversine GPS** (km) từ tọa độ kho tổng tới chi nhánh.
> Khi xuất hàng, hệ thống kiểm tra tồn khả dụng thực tại Kho tổng và **tự động cắt hàng từ các lô nhập cũ nhất trước (Batch FIFO)**, đến khi Quản lý kho bấm Submit sẽ tự động ghi sổ `Stock Entry` loại `Material Transfer`."

**Chú thích thuật ngữ:**

| Thuật ngữ | Giải thích | Thực thi trong ClothShop |
|---|---|---|
| **Lot Receipt** | Chứng từ nhập kho nhanh theo mẫu sản phẩm & lô nhà cung cấp. | Tự sinh `Purchase Receipt` và giữ liên kết ngược để hủy đồng bộ. |
| **Batch FIFO** (*First-In, First-Out*) | Xuất kho ưu tiên các lô nhập trước (`received_on` nhỏ nhất) trước khi chạm tới lô mới. | `transfer_plan.py` sắp `batch_rows` theo `(received_on, batch_no)` tăng dần. |
| **Sales Velocity** | Tốc độ tiêu thụ trung bình mỗi ngày của một SKU tại từng cửa hàng cụ thể. | $v = \text{sold\_qty} / \text{history\_days}$ từ hóa đơn POS & Online đã submit. |
| **Haversine (km)** | Công thức tính khoảng cách đường chim bay giữa 2 cặp tọa độ `(latitude, longitude)` trên mặt cầu Trái Đất. | Kho tổng `(10.7769, 106.7009)` → Quận 1 `~0,5 km`, Hải Châu `~604 km`, Cầu Giấy `~1.139 km`. |

**Công thức, con số & ngưỡng ra quyết định (Nguồn: [transfer_plan.py](file:///d:/clothshop/apps/omni_retail/omni_retail/omni_retail/doctype/transfer_plan/transfer_plan.py), [install.py](file:///d:/clothshop/apps/omni_retail/omni_retail/setup/install.py)):**

1. **Tồn mục tiêu & Thiếu hụt tại từng chi nhánh (`min_stock = 5` mặc định, `coverage_days = 30`, `history_days = 78 × 7 = 546`):**
   $$v = \frac{\text{sold\_qty}}{\text{history\_days}}, \qquad T = v \times \text{coverage\_days} + \text{min\_stock}, \qquad \Delta = \max(T - \text{current\_qty},\; 0)$$
   *(Nếu $\Delta \le 0$ cho tất cả chi nhánh, hệ thống chặn không tạo phiếu thừa: `"Tồn kho các điểm bán đã đạt tồn mục tiêu trong kỳ này."`)*
2. **Khoảng cách Haversine ($R = 6371\text{ km}$):**
   $$d = 2R \arcsin\!\left(\sqrt{\sin^2\frac{\Delta\phi}{2} + \cos\phi_1\cos\phi_2\sin^2\frac{\Delta\lambda}{2}}\right)$$
3. **Điểm ưu tiên phân bổ (`priority_score`):**
   $$\text{Priority Score} = 0.50 \times \frac{\Delta}{\max(T, 1)} + 0.35 \times \frac{v}{v_{\max}} + 0.15 \times \left(1 - \frac{d}{d_{\max}}\right)$$
   - Sắp xếp chi nhánh ưu tiên theo `(-priority_score, distance_km, warehouse)`.
4. **Giới hạn cắt tồn Kho trung tâm (tính theo tồn khả dụng thực):**
   $$\text{Central Available} = \max(\text{Bin.actual\_qty} - \text{Bin.reserved\_qty},\; 0)$$

---

### SLIDE 6 — Điều phối Đơn hàng Đa kênh & Giữ tồn kho Thời gian thực (BOPIS & Routing)

**Mục tiêu & Thời lượng:** Giải thích cơ chế kỹ thuật chống bán trùng hàng (Overselling) và cách hệ thống chia đơn online thông minh (**1,2 phút**).

**Lời thoại mẫu:**
> "Để triệt tiêu hoàn toàn rủi ro bán trùng món hàng cuối cùng giữa Web và POS, hệ thống áp dụng cơ chế kép:
> Thứ nhất, với kịch bản **BOPIS** — khách đặt trên web và chọn đến lấy tại 1 trong 3 cửa hàng — ngay tại thời điểm checkout, hệ thống kiểm tra **tồn khả dụng thực (`actual_qty - reserved_qty`)** của đúng chi nhánh đó và kích hoạt **`Stock Reservation Entry`** khóa cứng số lượng hàng cho đơn trong **0 giây**. Nếu khách không đến nhận quá **5 ngày**, job nền `expire_pickup_orders` tự động hủy đơn và giải phóng lượng tồn bị giữ về lại quầy.
> Thứ hai, với đơn giao tận nhà, Quản lý điểm bán lẻ sử dụng **thuật toán định tuyến `rank_stores()`** để phân đơn về chi nhánh tối ưu dựa trên 2 lớp điều kiện: **Điều kiện cần** là chi nhánh phải **đủ 100% tồn khả dụng** cho toàn bộ giỏ hàng; sau đó mới xét **Điều kiện tối ưu** theo thứ tự ưu tiên: cùng Quận/Thành phố, khoảng cách **Haversine** gần địa chỉ khách nhất, và cuối cùng là **cân bằng tải** — ưu tiên cửa hàng đang có ít đơn xử lý tồn đọng nhất."

**Chú thích thuật ngữ:**

| Thuật ngữ | Giải thích | Thực thi trong ClothShop |
|---|---|---|
| **BOPIS** (*Buy Online, Pick Up In-Store*) | Khách đặt hàng & thanh toán trên web, chọn chi nhánh để tới nhận trực tiếp. | Chọn `Nhận tại điểm bán` ở `/checkout`; giữ tồn tại kho chi nhánh đó. |
| **Stock Reservation Entry** | Chứng từ giữ chỗ tồn kho gốc của ERPNext v15; tăng `reserved_qty` trên `Bin` mà chưa xuất kho vật lý. | Bật sẵn `enable_stock_reservation = 1`, `allow_negative_stock = 0` trong `Stock Settings`. |
| **Order Routing** | Thuật toán đề xuất hoặc tự động gán đơn online về chi nhánh phù hợp nhất. | `suggest_store_for_order()`, `assign_order_to_store()`, `auto_route_pending_orders()` trong `dispatch.py`. |

**Công thức, con số & ngưỡng ra quyết định (Nguồn: [dispatch.py](file:///d:/clothshop/apps/omni_retail/omni_retail/orders/dispatch.py), [tasks.py](file:///d:/clothshop/apps/omni_retail/omni_retail/orders/tasks.py), [install.py](file:///d:/clothshop/apps/omni_retail/omni_retail/setup/install.py)):**
- **Tồn khả dụng thực:** $\text{Available} = \max(\text{actual\_qty} - \text{reserved\_qty},\; 0)$.
- **Thời hạn giữ hàng BOPIS:** `pickup_expiry_days = 5` ngày (tính từ `omni_ready_at`).
- **Khóa sắp xếp 5 tầng trong `rank_stores()`:**
  1. `stock_tier`: `0` = Đủ 100% tất cả SKU | `1` = Thiếu một phần | `2` = Hết hàng *(chỉ `stock_tier == 0` mới được gán `is_recommended = True` và auto-route)*.
  2. `geo_tier`: `0` = Cùng Quận & TP | `1` = Cùng Thành phố | `2` = Khác khu vực.
  3. `distance_km`: Khoảng cách Haversine (km) giữa tọa độ khách & cửa hàng.
  4. `active_orders`: Số đơn đang xử lý tại cửa hàng (`Chờ xác nhận`, `Đang xử lý`, `Sẵn sàng giao`, `Đang giao`) → cân bằng tải.
  5. `store_name`: Thứ tự bảng chữ cái để kết quả tất định.

---

### SLIDE 7 — Giao vận chặng cuối (Last-Mile) & Bảo mật Tối thiểu đặc quyền

**Mục tiêu & Thời lượng:** Nhấn mạnh tính kiểm soát vận hành thực chiến và thiết kế bảo mật dữ liệu khách hàng (**1,2 phút**).

**Lời thoại mẫu:**
> "Ở khâu giao vận chặng cuối, mọi đơn hàng online đều đi qua **State Machine 9 trạng thái** với **14 cạnh chuyển tiếp hợp lệ** được kiểm soát chặt chẽ theo từng vai trò trong `state_machine.py` — ngăn tuyệt đối nhân viên hay shipper sửa nhảy cóc trạng thái, và mọi thao tác đều ghi vết vào `Order Status Log`.
> Điểm nhấn bảo mật thực tế mà nhóm tự hào là áp dụng triệt để nguyên tắc **Tối thiểu đặc quyền (Least Privilege)** trên cổng **Mobile Shipper (`/shipper`)**:
> - Tài khoản Shipper bị **khóa hoàn toàn quyền truy cập ERPNext Desk (`desk_access = 0`)**.
> - Tại danh sách đơn chờ nhận, hàm `_order_card` bật cờ `details_hidden = True`, **che 100% tên thật, số điện thoại và địa chỉ khách hàng** để tránh shipper chưa nhận đơn nhưng thu thập trái phép thông tin khách. Chỉ khi Shipper bấm **Nhận đơn (Claim)**, hệ thống mới mở PII và cấp quyền upload ảnh bằng chứng giao hàng cho duy nhất đơn đó.
> - Đồng thời, hệ thống tự động **khóa quyền nhận đơn mới** nếu shipper đang giữ tiền thu hộ **COD ≥ 5.000.000 đ** hoặc có đơn **quá hạn nộp > 1 ngày**."

**Chú thích thuật ngữ:**

| Thuật ngữ | Giải thích | Thực thi trong ClothShop |
|---|---|---|
| **State Machine** | Máy trạng thái hữu hạn quy định rõ từ trạng thái A chỉ được chuyển sang B nếu đúng `actor` và đúng `delivery_method`. | 9 trạng thái: `Chờ xác nhận`, `Đang xử lý`, `Sẵn sàng giao hàng`, `Sẵn sàng nhận tại điểm bán`, `Đang giao hàng`, `Thành công`, `Giao thất bại`, `Đã hủy`, `Đã trả hàng`. |
| **Least Privilege & PII Redaction** | Chỉ cấp đúng dữ liệu tối thiểu để làm việc; ẩn thông tin định danh cá nhân (Tên, SĐT, Địa chỉ) khi chưa cần thiết. | `_order_card(include_details=False)` che PII trước khi Claim; `customer_query_conditions` khóa SQL để Khách chỉ đọc được hồ sơ của chính mình. |
| **Lock-for-Update** | Khóa bản ghi cấp cơ sở dữ liệu trong transaction để tránh 2 shipper cùng nhận 1 đơn hoặc chuyển trạng thái đồng thời. | `frappe.get_doc("Sales Order", so_name, for_update=True)`. |

**Con số & Ngưỡng ra quyết định (Nguồn: [state_machine.py](file:///d:/clothshop/apps/omni_retail/omni_retail/orders/state_machine.py), [api.py](file:///d:/clothshop/apps/omni_retail/omni_retail/orders/api.py), [permissions.py](file:///d:/clothshop/apps/omni_retail/omni_retail/permissions.py)):**
- **9 trạng thái · 14 cạnh chuyển · 4 Actor:** `staff`, `shipper`, `customer`, `system`.
- **Giới hạn giao lại:** `max_delivery_attempts = 3` (thất bại lần thứ 4 hệ thống tự hủy & hoàn tồn).
- **Ngưỡng khóa Shipper (`get_shipper_cod_status`):**
  - Hạn mức giữ COD: `cod_hold_limit = 5.000.000 đ` (cảnh báo sớm `near_limit` từ **80% = 4.000.000 đ**).
  - Quá hạn nộp đối soát: `cod_overdue_days = 1` ngày.
  - Nhắc nộp tự động qua email/notification lúc **`20:30`** hằng ngày (trước mốc chốt sổ `21:00`).

---

### SLIDE 8 — Thanh toán Tự động PayOS & Đối soát Dòng tiền Đa kênh

**Mục tiêu & Thời lượng:** Khẳng định độ an toàn giao dịch tài chính và cách hợp nhất 3 dòng tiền về 1 Sổ cái (**1,1 phút**).

**Lời thoại mẫu:**
> "Ở nhóm giải pháp khép kín dòng tiền, hệ thống tích hợp cổng thanh toán **PayOS v2** hỗ trợ sinh mã QR động và đường dẫn thanh toán tức thời.
> Khi PayOS bắn Webhook về hệ thống, endpoint `payment_webhook()` thực hiện 3 lớp bảo vệ: (1) xác thực chữ ký điện tử **HMAC-SHA256** bằng hàm so sánh hằng thời gian `hmac.compare_digest`, (2) khóa dòng đơn hàng bằng `SELECT ... FOR UPDATE` và đối chiếu đủ số tiền, (3) kiểm tra cờ `omni_payment_confirmed` để đảm bảo **Idempotency** — dù Webhook có bắn lặp nhiều lần vẫn trả về `already_confirmed` và tuyệt đối không ghi trùng phiếu thu.
> Nhờ đó, **cả 3 dòng tiền** — Online qua PayOS tự gạch nợ, Tiền mặt/chuyển khoản tại quầy qua `POS Closing Entry`, và Tiền thu hộ giao hàng qua `COD Remittance` — đều hội tụ về **1 Sổ cái duy nhất (`GL Entry`)**. Đặc biệt, hệ thống tách bạch rõ tiền shipper đang giữ chưa nộp với tiền công ty thực nhận, và bắt buộc giải trình khi tiền thực nộp có chênh lệch."

**Chú thích thuật ngữ:**

| Thuật ngữ | Giải thích | Thực thi trong ClothShop |
|---|---|---|
| **HMAC-SHA256** | Mã xác thực thông điệp băm bằng khóa bí mật `checksum_key` để chứng minh payload thực sự đến từ PayOS và không bị sửa dọc đường. | `sign_webhook_data()` sắp khóa theo thứ tự bảng chữ cái `key=val&...`; so sánh bằng `hmac.compare_digest()`. |
| **Idempotency** | Tính chất một yêu cầu dù gọi lại nhiều lần do lỗi mạng/retry vẫn chỉ tạo ra hiệu ứng của đúng 1 lần duy nhất. | Kiểm tra `if cint(so.omni_payment_confirmed): return 200 already_confirmed` dưới khóa `for_update=True`. |
| **COD Remittance** | Chứng từ Shipper bàn giao tiền thu hộ cuối ngày, làm cầu nối sinh `Payment Entry` tiền mặt cho từng hóa đơn. | Kiểm tra 7 điều kiện hợp lệ (đã `DONE`, đúng `PAY_COD`, đúng shipper, chưa nộp trước đó, có `Sales Invoice`…). |

**Con số & Ngưỡng ra quyết định (Nguồn: [payos.py](file:///d:/clothshop/apps/omni_retail/omni_retail/payments/payos.py), [cod_remittance.py](file:///d:/clothshop/apps/omni_retail/omni_retail/omni_retail/doctype/cod_remittance/cod_remittance.py)):**
- **Ngưỡng khớp số tiền Webhook PayOS:** `received_amount + 1 >= required_amount` (dung sai làm tròn **1 đ**).
- **Chặn nhầm luồng thu (`shipper_collection`):** Đơn `Chuyển khoản` (kể cả chưa xác nhận) luôn hiển thị số tiền shipper thu hộ = **`0 đ`**.
- **Tổng tiền công ty thực nhận hôm nay (Dashboard):**
  $$\text{Thực nhận} = \text{Tiền mặt POS} + \text{Chuyển khoản đã xác nhận} + \text{COD đã duyệt nộp}$$
  *(Không cộng trùng `COD chờ đối soát` và `COD shipper đang giữ`).*

---

### SLIDE 9 — Nghiệp vụ Hậu mãi BORIS (Buy Online, Return In-Store)

**Mục tiêu & Thời lượng:** Cho thấy chuỗi xử lý hoàn trả xuyên kênh chặt chẽ cả về Kho lẫn Kế toán (**0,9 phút**).

**Lời thoại mẫu:**
> "Khép kín vòng đời bán lẻ hợp kênh là nghiệp vụ hậu mãi **BORIS**: khách hàng mua online (qua PayOS hoặc COD) trong vòng **7 ngày** có thể tạo yêu cầu trả hàng và mang sản phẩm ra bất kỳ chi nhánh nào gần nhất.
> Sau khi Quản lý điểm bán duyệt yêu cầu và nhân viên tại quầy xác nhận đã nhận hàng hoàn, hệ thống không chỉ đổi trạng thái đơn sang `Đã trả hàng`, mà **tự động sinh trọn bộ 3 chứng từ đối ứng chuẩn kế toán kép**:
> (1) **`Delivery Note Return` (`is_return = 1`)** cộng lại tồn kho và Batch ngay vào **kho của chi nhánh nhận** để cửa hàng có thể bán lại ngay tại quầy mà không phải gửi vòng về kho tổng;
> (2) **`Credit Note` (`Sales Invoice` `is_return = 1`)** ghi giảm doanh thu thuần đúng kỳ và hoàn nguyên giá vốn COGS trên sổ kho;
> (3) **`Payment Entry (Pay)`** khi Quản lý xác nhận hoàn tiền — chi tiền mặt từ quỹ POS chi nhánh hoặc tự sinh mã **VietQR** hoàn chuyển khoản, đồng thời tắt cờ `omni_refund_required` để chặn hoàn tiền hai lần."

**Chú thích thuật ngữ:**

| Thuật ngữ | Giải thích | Thực thi trong ClothShop |
|---|---|---|
| **Delivery Note Return** | Phiếu trả hàng kho (`is_return = 1`) đảo ngược xuất kho bán hàng. | Ghi `actual_qty > 0` vào `omni_return_warehouse` của chi nhánh nhận. |
| **Credit Note** | Hóa đơn điều chỉnh giảm (`Sales Invoice` `is_return = 1`) triệt tiêu doanh thu và công nợ đã ghi nhận. | Liên kết `return_against` về `omni_sales_invoice` gốc. |
| **Payment Entry (Pay)** | Chứng từ chi tiền ra khỏi quỹ tiền mặt hoặc tài khoản ngân hàng công ty. | Tạo tự động qua `confirm_refund()`, gắn `refund_payment_entry`. |

**Con số & Ngưỡng ra quyết định (Nguồn: [return_request.py](file:///d:/clothshop/apps/omni_retail/omni_retail/omni_retail/doctype/return_request/return_request.py)):**
- **Thời hạn đổi trả (`return_window_days`):** **7 ngày** kể từ `omni_delivered_at` và chỉ áp dụng khi `omni_status == "Thành công"`.
- **Chặn yêu cầu trùng:** Một `Sales Order` không thể mở đồng thời 2 `Return Request` đang hoạt động.
- **Tách quyền 3 bước:** Khách gửi / Quản lý duyệt (`approve_request`) → Nhân viên quầy nhận hàng (`confirm_goods_received`) → Quản lý xác nhận chi hoàn tiền (`confirm_refund`).

---

### SLIDE 10 — Màn hình Quản trị Điều hành (`Omni Dashboard`)

**Mục tiêu & Thời lượng:** Đưa bằng chứng giao diện chạy thật và làm rõ chuẩn mực hạch toán KPI tài chính (**1,2 phút**).

**Lời thoại mẫu:**
> "Đây là ảnh chụp trực tiếp màn hình **Omni Dashboard** đang chạy thật tại `/app/omni-dashboard`. Như thầy thấy, các thẻ số liệu không chỉ cộng tổng doanh thu đơn giản, mà hạch toán theo chuẩn kế toán quản trị:
> Phía trên là bảng **Đối soát dòng tiền & COD trong ngày**, tách bạch rạch ròi **Tiền mặt POS**, **Chuyển khoản đã xác nhận** và **COD đã nộp công ty** để ra **Tổng tiền công ty thực nhận**, tách riêng hoàn toàn khỏi cột **COD shipper đang giữ**.
> Phía dưới là 8 thẻ KPI tài chính lọc theo 30 ngày (trên bộ dữ liệu demo kiểm thử): đối chiếu trực tiếp **Doanh thu thuần (`642,6tr`)** với **Doanh thu thực thu (`643,1tr`)** và **Công nợ phải thu (`1,58tr`)**; đặc biệt **Giá vốn hàng bán COGS (`300,2tr`)** được truy xuất từ giá trị xuất kho thực tế trong `Stock Ledger Entry` và bình quân `Bin` — tuyệt đối không lấy giá nhập gần nhất — để cho ra **Lợi nhuận gộp (`342,5tr`)** và **Biên lợi nhuận (`53,3%`)** chính xác, kèm tỷ lệ **Giao thành công lần đầu (`100%`)**."

**Chú thích thuật ngữ:**

| Thuật ngữ | Giải thích | Thực thi trong ClothShop |
|---|---|---|
| **Doanh thu thuần vs Thực thu** | Doanh thu thuần = Gộp − Hàng trả (`Credit Note`); Thực thu = số tiền đã thực sự thu về quỹ/ngân hàng. | `net_revenue` vs `collected_cash`; chênh lệch phản ánh ở `receivable_amount` (Công nợ phải thu). |
| **COGS từ SLE** | Giá vốn hàng bán lấy từ chênh lệch giá trị tồn kho `stock_value_difference` trong `Stock Ledger Entry`. | `_build_sle_cogs_map()` tính `COGS = -SUM(val_diff)` (trả hàng cộng kho thì COGS âm). |
| **First-Attempt Delivery Rate** | Tỷ lệ đơn giao `Thành công` mà chưa từng xuất hiện trạng thái `Giao thất bại` trong `Order Status Log`. | Đánh giá chất lượng vận hành giao hàng chặng cuối. |

**Công thức & Ngưỡng bảo toàn dữ liệu (Nguồn: [revenue_analytics.py](file:///d:/clothshop/apps/omni_retail/omni_retail/omni_retail/page/omni_dashboard/revenue_analytics.py), [omni_dashboard.py](file:///d:/clothshop/apps/omni_retail/omni_retail/omni_retail/page/omni_dashboard/omni_dashboard.py)):**
- **Chống tính trùng hóa đơn POS hợp nhất:** Chỉ lấy `POS Invoice` (`docstatus = 1`) và `Sales Invoice` (`docstatus = 1`) **loại bỏ** `is_consolidated = 1` & `is_pos = 1`.
- **Công thức Giá vốn bình quân fallback:** Nếu chưa có `SLE` chi tiết, lấy `SUM(Bin.stock_value) / SUM(Bin.actual_qty)`, không dùng giá nhập gần nhất.
- **Phân quyền dữ liệu Dashboard:** Chỉ `System Manager` và `Quản lý điểm bán lẻ` truy cập được; nếu user có `User Permission` theo `Retail Store` / `Warehouse` / `POS Profile` thì toàn bộ KPI và biểu đồ tự động khóa trong phạm vi chi nhánh đó.

---

### SLIDE 11 — Kịch bản Demo Trực tiếp (Live Demo Flow — 4 Bước)

**Mục tiêu & Thời lượng:** Tóm tắt đường đi demo mượt mà trước khi thao tác trực tiếp trên hệ thống (**0,5 phút**).

**Lời thoại mẫu:**
> "Ngay sau phần trình bày slide, nhóm sẽ thực hiện **Live Demo 4 bước khép kín** trên hệ thống thật tại `localhost:8080`:
> - **Bước 1:** Đăng nhập tài khoản **Quản lý kho**, mở `Purchase Plan` xem dự báo AI + quy tắc lọc tồn dư, nhập lô hàng qua `Lot Receipt` và chạy `Transfer Plan` chia hàng theo trọng số GPS ra 3 chi nhánh.
> - **Bước 2:** Đóng vai **Khách hàng** trên Webshop, đặt đơn BOPIS (khóa tồn tức thời `Stock Reservation`) và thanh toán qua QR **PayOS** (xác thực `HMAC-SHA256` tự gạch nợ).
> - **Bước 3:** **Quản lý điểm bán** định tuyến đơn online; **Shipper** mở cổng mobile `/shipper` cho thấy PII đang bị ẩn, bấm Claim nhận đơn để mở thông tin, giao hàng xong và nộp `COD Remittance`.
> - **Bước 4:** **Nhân viên bán hàng** thực hiện giao dịch tại quầy POS (giao diện gom màu/size), đóng ca `POS Closing Entry`, xử lý 1 đơn trả hàng **BORIS** sinh đủ 3 chứng từ đối ứng và quay lại `Omni Dashboard` đối chiếu số liệu vừa nhảy."

---

### SLIDE 12 — Kiểm thử Tự động & Đánh giá Chất lượng Hệ thống

**Mục tiêu & Thời lượng:** Chứng minh hệ thống được kiểm chứng bằng kỹ thuật phần mềm nghiêm túc chứ không chỉ "chạy thử bằng tay" (**0,8 phút**).

**Lời thoại mẫu:**
> "Để đảm bảo các công thức tài chính, tồn kho và phân quyền không bị sai sót khi mở rộng, nhóm đã xây dựng **17 file kiểm thử tự động (`test_*.py`)** với tổng cộng **123 kịch bản Unit Test và Integration Test**, đạt tỷ lệ **100% PASS** trên một **site kiểm thử tách biệt (`test_clothshop`)** để không làm bẩn dữ liệu vận hành:
> - **41 test cases** kiểm chứng dự báo nền, lọc nhu cầu thuần, làm tròn MOQ, tính MAPE, Batch FIFO và công thức chia kho GPS `50/35/15`.
> - **29 test cases** kiểm chứng State Machine 9 trạng thái (chặn nhảy bước sai quyền), định tuyến đơn, che giấu PII ở Shipper Board (`test_api_redaction`), POS gom màu/size, đối soát COD và BORIS.
> - **33 test cases** kiểm chứng chữ ký PayOS `HMAC-SHA256`, chống trùng lặp Webhook, VietQR và RBAC trên Dashboard/Trợ lý.
> - **20 test cases** kiểm tra toàn vẹn dữ liệu seed, cùng **10/10 container Docker** hoạt động ổn định và **11/11 tuyến HTTP** trả mã 200."

**Chú thích kỹ thuật (Nguồn: [TEST-REPORT.txt](file:///d:/clothshop/TEST-REPORT.txt)):**
- **Unit Test thuần Python (`27` trong `test_pure.py` + `20` trong `test_seed.py`):** Chạy không cần khởi tạo DB Frappe, test trực tiếp logic toán học thuần (`baseline.py`, `dispatch.py`, `pos.py`, `state_machine.py`).
- **App Integration Tests (`85` test cases trên site `test_clothshop`):** Chạy bằng `bench --site test_clothshop run-tests --app omni_retail --skip-test-records` *(dùng `--skip-test-records` vì site test không nạp fixture mẫu cũ năm 2013 của ERPNext chuẩn)*.

---

### SLIDE 13 — Kết luận, Hạn chế & Hướng phát triển

**Mục tiêu & Thời lượng:** Chốt lại giá trị cốt lõi và thể hiện thái độ khoa học trung thực với giới hạn hiện tại (**0,8 phút**).

**Lời thoại mẫu:**
> "Tổng kết lại, ClothShop SmartOmnichannel đã chứng minh khả năng vận hành khép kín chuỗi cung ứng và bán lẻ đa kênh trên lõi **ERPNext v15** với đầy đủ các bài toán khó: dự báo AI có `Fallback`, chia kho GPS Batch FIFO, khóa tồn BOPIS, ẩn PII shipper, thanh toán PayOS `HMAC-SHA256` và hậu mãi BORIS 3 chứng từ.
> Nhóm cũng nhìn nhận thẳng thắn **3 giới hạn hiện tại**: (1) BORIS hiện hỗ trợ trả toàn bộ đơn, chưa tách dòng trả một phần theo từng SKU trong đơn nhiều món; (2) Khâu giao vận mới dừng ở đội shipper nội bộ qua cổng `/shipper`, chưa tích hợp API hãng vận chuyển 3PL như GHN hay GHTK; (3) Dự báo AI đang gom ở cấp toàn công ty thay vì dự báo riêng lẻ từng chi nhánh. Đây cũng chính là 3 định hướng nâng cấp tiếp theo của nhóm."

---

### SLIDE 14 — Cảm ơn & Phiên hỏi đáp

**Mục tiêu & Thời lượng:** Kết thúc gọn, mở đầu phần Q&A (**0,2 phút**).

**Lời thoại mẫu:**
> "Phần trình bày của Nhóm 04 xin kết thúc tại đây. Cảm ơn thầy và các bạn đã lắng nghe. Sau đây nhóm xin mời thầy đặt câu hỏi và chuyển sang phần Demo trực tiếp trên hệ thống ạ."

---

## Phần 3 — Cheat Sheet: Toàn bộ Con số & Ngưỡng ra quyết định (Học nhanh trước giờ bảo vệ)

| Nhóm nghiệp vụ | Tham số / Ngưỡng | Giá trị trong Code | Ý nghĩa ra quyết định |
|---|---|---|---|
| **Quy mô chuỗi** | Chi nhánh & Kho | `1` Kho tổng + `3` POS + `1` Webshop | Hợp nhất 5 điểm vận hành |
| **Danh mục** | Mẫu & Biến thể | `16` mẫu × `4` size × `6` màu → `128` SKU (`144` Item) | Quản lý SKU chi tiết theo màu/size |
| **Dự báo nền** | Lịch sử & Cửa sổ gần | `78` tuần lịch sử · `8` tuần trọng số (`1..8`) | Càng gần hiện tại trọng số càng cao |
| **Mùa vụ thống kê** | Kẹp biên `seasonal_factor` | `[0,5 – 2,5]` (`min_base_qty = 8`, chu kỳ `52` tuần) | Chống nhiễu tăng/giảm ảo |
| **OpenRouter AI** | Model & Kẹp biên | `deepseek/deepseek-chat` · `[0,3 – 3,0]` · `CHUNK = 25` | `Fallback = 1.0` nếu mất API |
| **Đặt mua (MOQ)** | Kỳ phủ & Đóng gói | `cover=30d` + `lead=7d` + `safety=7d` (`44d`) · `MOQ=5` | $\text{Nhu cầu thuần} \le 0 \Rightarrow \text{Đề xuất} = 0$ |
| **Chia kho GPS** | Trọng số `Transfer Plan` | `50%` Thiếu hụt + `35%` Velocity + `15%` Haversine (`R=6371km`) | Cắt lô **Batch FIFO**, tồn sàn `min_stock = 5` |
| **BOPIS** | Thời hạn giữ hàng | `pickup_expiry_days = 5` ngày | Quá 5 ngày job nền tự hủy & trả tồn |
| **Order Routing** | Tiêu chí `rank_stores()` | `100%` Đủ tồn $\rightarrow$ Quận/TP & GPS $\rightarrow$ Ít đơn tồn | Không đủ 100% tồn thì không auto-route |
| **Giao vận** | State Machine & Thất bại | `9` trạng thái · `14` cạnh · `max_delivery_attempts = 3` | Thất bại lần 4 hệ thống tự hủy |
| **COD Shipper** | Hạn mức & Nhắc nộp | Khóa nhận đơn khi COD $\ge 5.000.000\text{ đ}$ (cảnh báo `80%`) hoặc quá hạn `1` ngày | Nhắc tự động lúc `20:30` trước hạn `21:00` |
| **PayOS Webhook** | Bảo mật & Dung sai | `HMAC-SHA256` (`compare_digest`) · dung sai `1 đ` | `FOR UPDATE` + cờ xác nhận chặn lặp |
| **BORIS** | Hạn trả hàng | `return_window_days = 7` ngày từ khi `Thành công` | Sinh `DN Return` + `Credit Note` + `PE Pay` |
| **Kiểm thử** | Độ phủ QA | `17` file test · `123` test cases · `10` Docker · `11` routes `200` | Tách site `test_clothshop` kiểm thử độc lập |

---

## Phần 4 — 10 Câu hỏi phản biện "xoáy sâu" của giảng viên & Cách trả lời chuẩn kỹ sư

1. **Thầy hỏi:** *"Nếu OpenRouter AI bị lỗi mạng hoặc AI bịa ra hệ số tăng 100 lần thì sao?"*
   - **Trả lời:** Trong [llm.py](file:///d:/clothshop/apps/omni_retail/omni_retail/forecasting/llm.py), mọi hệ số AI trả về đều đi qua `normalize_adjustments()` để kẹp cứng trong biên `[0,3 – 3,0]` và loại bỏ mã hàng lạ. Nếu API lỗi hoặc chưa có key, [planner.py](file:///d:/clothshop/apps/omni_retail/omni_retail/forecasting/planner.py) tự **Fallback `factor = 1.0`** dùng dự báo thống kê nền. Ngoài ra AI chỉ tạo bản nháp `Purchase Plan`, bắt buộc Quản lý kho duyệt mới tạo `Purchase Order`.

2. **Thầy hỏi:** *"Tại sao công thức chia kho chỉ dùng `15%` cho khoảng cách GPS, còn thiếu hụt tới `50%`?"*
   - **Trả lời:** Vì mục tiêu của bán lẻ là **không để cửa hàng hết hàng bán (chống mất doanh thu)** trước, rồi mới tới tối ưu chi phí vận chuyển. Trọng số `50%` thiếu hụt + `35%` tốc độ bán đảm bảo hàng chảy về nơi thực sự đang thiếu và bán nhanh nhất; `15%` Haversine giúp ưu tiên chi nhánh gần khi mức độ thiếu tương đương. Tỷ lệ này tách rõ thành các hệ số trong `build_transfer_rows()` ([transfer_plan.py](file:///d:/clothshop/apps/omni_retail/omni_retail/omni_retail/doctype/transfer_plan/transfer_plan.py#L130)).

3. **Thầy hỏi:** *"Làm sao chứng minh 2 người mua cùng lúc món hàng cuối trên Web và POS không bị bán âm (Overselling)?"*
   - **Trả lời:** Nhóm bật `allow_negative_stock = 0` và `enable_stock_reservation = 1` trong `Stock Settings` ([install.py](file:///d:/clothshop/apps/omni_retail/omni_retail/setup/install.py#L317-L318)). Khi đơn online (nhất là BOPIS) xác nhận, `Stock Reservation Entry` tăng `reserved_qty` ngay lập tức, nên kiểm tra tồn khả dụng `actual_qty - reserved_qty` ở giao dịch kế tiếp sẽ báo thiếu và chặn ngay, không chờ tới lúc giao hàng mới phát hiện hết hàng.

4. **Thầy hỏi:** *"Shipper có thể mở trình duyệt vào `/app` của ERPNext để xem bảng giá nhập hay doanh thu công ty không?"*
   - **Trả lời:** Không. Vai trò `Shipper` được cấu hình `desk_access = 0` trong `install.py` và điều hướng về `/shipper` qua hook `website_home_page` trong [permissions.py](file:///d:/clothshop/apps/omni_retail/omni_retail/permissions.py). Toàn bộ các endpoint Desk/Dashboard đều kiểm tra role rõ ràng (ví dụ `_require_dashboard_access()` ném `PermissionError` nếu shipper truy cập).

5. **Thầy hỏi:** *"Nếu chưa nhận đơn, shipper thấy được thông tin gì? Có lấy được SĐT khách đem bán cho đối thủ không?"*
   - **Trả lời:** Khi chưa nhận đơn (Claim), hàm `_order_card(name, include_details=False)` trong [api.py](file:///d:/clothshop/apps/omni_retail/omni_retail/orders/api.py#L171-L179) chỉ trả về mã đơn, trạng thái và nhãn `"Đơn giao hàng đang chờ nhận"` với `details_hidden: True` — cắt bỏ hoàn toàn tên, SĐT và địa chỉ khách ngay từ backend API (được kiểm chứng bởi `test_api_redaction.py`).

6. **Thầy hỏi:** *"PayOS bắn Webhook 2 lần liên tiếp do timeout mạng thì hệ thống có ghi 2 lần tiền vào sổ cái không?"*
   - **Trả lời:** Không. Hàm `_confirm_transfer()` trong [payos.py](file:///d:/clothshop/apps/omni_retail/omni_retail/payments/payos.py#L357-L389) dùng `frappe.get_doc("Sales Order", so_name, for_update=True)` để khóa hàng (row-level lock) trong MariaDB, sau đó kiểm tra `if cint(so.omni_payment_confirmed): return 200 already_confirmed`. Giao dịch thứ hai chắc chắn bị chặn, đảm bảo **Idempotency**.

7. **Thầy hỏi:** *"Tại sao không tính Lợi nhuận gộp bằng `Giá bán - Giá nhập gần nhất` cho nhanh?"*
   - **Trả lời:** Với hàng thời trang nhập nhiều đợt theo từng lô giá vốn khác nhau, dùng giá nhập gần nhất sẽ làm sai lệch lợi nhuận các lô cũ đang còn tồn (FIFO/Bình quân). Trong [revenue_analytics.py](file:///d:/clothshop/apps/omni_retail/omni_retail/omni_retail/page/omni_dashboard/revenue_analytics.py#L161-L224), nhóm lấy giá vốn trực tiếp từ `-SUM(stock_value_difference)` trong `Stock Ledger Entry` của từng phiếu xuất/trả để khớp 100% với sổ cái kế toán.

8. **Thầy hỏi:** *"Khách mua online tại TP.HCM nhưng ra cửa hàng Đà Nẵng trả hàng (BORIS) thì tồn kho cộng vào đâu?"*
   - **Trả lời:** Cộng đúng vào **kho của chi nhánh Đà Nẵng (`return_warehouse`)** thông qua tham số `frappe.flags.omni_return_warehouse` truyền vào lúc tạo `Delivery Note Return` trong [return_request.py](file:///d:/clothshop/apps/omni_retail/omni_retail/omni_retail/doctype/return_request/return_request.py#L245-L263), giúp chi nhánh nhận hàng có thể bán lại món hàng đó ngay trên POS.

9. **Thầy hỏi:** *"Em nói không sửa lõi ERPNext, vậy khi thêm trường vào `Sales Order` hay chạy logic tự động thì làm kiểu gì?"*
   - **Trả lời:** Frappe hỗ trợ cơ chế `Custom Field` lưu trong metadata của site và file `hooks.py` của app ngoài để đăng ký `doc_events` (`before_save`, `on_submit`, `on_update`), `scheduler_events` và `permission_query_conditions`. Nhờ vậy code gốc trong thư mục `apps/erpnext` giữ nguyên 100% sạch sẽ.

10. **Thầy hỏi:** *"Nếu phải mở rộng thêm chi nhánh thứ 4 tại Cần Thơ, nhóm phải sửa những file code nào?"*
    - **Trả lời:** **Không cần sửa dòng code nào.** Quản trị viên chỉ cần vào ERPNext Desk tạo 1 `Warehouse` mới (kèm tọa độ `latitude`/`longitude`), 1 `POS Profile`, và 1 bản ghi `Retail Store` liên kết kho đó. Toàn bộ Storefront, thuật toán chia kho GPS, thuật toán định tuyến đơn và `Omni Dashboard` đều truy vấn động từ bảng `Retail Store`.
