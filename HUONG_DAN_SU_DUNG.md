# Hướng dẫn sử dụng hệ thống ClothShop (Omni Retail trên ERPNext)

Tài liệu này tổng hợp các chức năng quan trọng, phân quyền tài khoản và hướng dẫn thao tác thực tế trên dự án **ClothShop** (nền tảng ERPNext v15 + Webshop + ứng dụng nghiệp vụ đa kênh `omni_retail`).

---

## 1. Đường dẫn truy cập nhanh

| Khu vực | Đường dẫn | Đối tượng sử dụng |
|---|---|---|
| **Trang chủ cửa hàng (Webshop)** | http://localhost:8080/ | Khách hàng / Khách vãng lai |
| **Danh sách sản phẩm** | http://localhost:8080/shop | Khách hàng |
| **Giỏ hàng & Thanh toán** | http://localhost:8080/checkout | Khách hàng |
| **Tra cứu / Theo dõi đơn hàng** | http://localhost:8080/track | Khách hàng |
| **Tài khoản khách hàng** | http://localhost:8080/account | Khách hàng |
| **Cổng giao hàng (Shipper Portal)** | http://localhost:8080/shipper | Shipper |
| **Đăng nhập hệ thống** | http://localhost:8080/login | Tất cả người dùng |
| **Trang quản trị ERPNext (Desk)** | http://localhost:8080/app | Nhân viên / Quản lý / Admin |
| **Bảng điều hành (Omni Dashboard)** | http://localhost:8080/app/omni-dashboard | Quản lý / Nhân viên |
| **Bán hàng tại quầy (POS)** | http://localhost:8080/app/point-of-sale | Nhân viên bán hàng / Quản lý |
| **Mailpit (Hộp thư test SMTP)** | http://localhost:8025 | Kiểm tra email gửi ra (PO, thông báo...) |

---

## 2. Tài khoản đăng nhập & Phân quyền theo vai trò

Đăng nhập tại http://localhost:8080/login:

### 2.1. Tài khoản nội bộ (truy cập ERPNext Desk — `/app`)

| Vai trò | Tài khoản (Email / Username) | Mật khẩu | Tên hiển thị | Phạm vi nghiệp vụ chính |
|---|---|---|---|---|
| **Super Admin** | `Administrator` | `admin` | Administrator | Toàn quyền hệ thống, cấu hình kỹ thuật |
| **Quản trị hệ thống** | `admin@clothshop.local` | `admin` | Quản trị hệ thống | Quản trị chung (`System Manager`), cài đặt `Omni Retail Settings` |
| **Quản lý điểm bán lẻ** | `quanly@clothshop.local` | `ClothShop@2026` | Trần Minh Quản | Quản lý bán hàng, POS, khuyến mãi/coupon, duyệt/xử lý đơn online, xem Bảng điều hành |
| **Quản lý kho** | `kho@clothshop.local` | `ClothShop@2026` | Lê Thị Kho | Quản lý tồn kho/lô, tạo & duyệt `Purchase Plan` (AI), tạo `Transfer Plan` chuyển hàng về chi nhánh, nhập/xuất kho |
| **Nhân viên bán hàng** | `banhang@clothshop.local` | `ClothShop@2026` | Phạm Thu Bán | Bán tại quầy POS, xác nhận & xử lý đơn hàng online |

### 2.2. Tài khoản Website / Portal (không vào `/app`)

| Vai trò | Tài khoản (Email) | Mật khẩu | Tên hiển thị | Trang mặc định |
|---|---|---|---|---|
| **Shipper** | `shipper@clothshop.local` | `ClothShop@2026` | Võ Văn Giao | http://localhost:8080/shipper |
| **Khách hàng** | `khach@clothshop.local` | `ClothShop@2026` | Nguyễn Văn An | http://localhost:8080/ |

---

## 3. Các chức năng quan trọng của hệ thống

Hệ thống trong ERPNext Desk được tổ chức thành 2 Workspace chính:
- **Điểm bán lẻ:** Bán tại quầy (POS), Đơn chờ xác nhận, Đơn đang xử lý, Đơn chờ khách đến nhận, Khách hàng, Yêu cầu chuyển hàng từ kho, Chương trình khuyến mãi, Mã coupon, Bảng điều hành.
- **Kho & Mua hàng:** Kế hoạch mua hàng (AI), Đơn nhập hàng (PO), Phiếu nhập kho, Phiếu xuất/chuyển kho, Yêu cầu chuyển hàng, Sản phẩm, Lô sản phẩm, Nhà cung cấp, Bảng điều hành.

---

### 3.1. Kênh bán hàng Online (Webshop / Storefront)

- **Duyệt sản phẩm có biến thể (Màu sắc & Kích cỡ S/M/L/XL):** Truy cập `/shop` để lọc theo nhóm sản phẩm (Áo thun, Áo sơ mi, Áo khoác, Áo len, Quần dài, Quần short, Váy đầm) và chọn biến thể tại trang chi tiết `/product`.
- **Giỏ hàng & Thanh toán đa kênh (`/checkout`):**
  - Chọn **Hình thức nhận hàng**:
    - `Giao tại nhà`: kiểm tra tồn kho tại **Kho trung tâm**.
    - `Nhận tại điểm bán` (Click & Collect): chọn 1 trong 3 chi nhánh (`ClothShop Quận 1`, `ClothShop Cầu Giấy`, `ClothShop Hải Châu`). Hệ thống **kiểm tra tồn kho thực tế từng cửa hàng** và cảnh báo ngay nếu chi nhánh đó thiếu hàng.
  - Chọn **Phương thức thanh toán**:
    - `Thanh toán khi nhận hàng (COD)`
    - `Chuyển khoản` (tự động hiển thị thông tin ngân hàng / mã **VietQR** nếu đã cấu hình trong `Omni Retail Settings`).
- **Theo dõi & Quản lý đơn (`/track`, `/account`):** Khách hàng xem tiến trình xử lý đơn hàng theo thời gian thực và có thể tự hủy đơn khi đơn vẫn đang ở trạng thái `Chờ xác nhận`.

---

### 3.2. Bán hàng tại quầy (POS) & Quản lý điểm bán lẻ (`Retail Store`)

- Hệ thống quản lý nhiều điểm bán lẻ (`Retail Store`), mỗi chi nhánh gắn với một kho riêng (mặc định có sẵn 3 chi nhánh: Quận 1 — TP.HCM, Cầu Giấy — Hà Nội, Hải Châu — Đà Nẵng).
- **Quy trình bán hàng tại quầy:**
  1. Vào Workspace **Điểm bán lẻ** → **Mở ca POS** (`POS Opening Entry`) để ghi nhận số dư đầu ca.
  2. Mở màn hình **Bán tại quầy (POS)** (`/app/point-of-sale`), chọn sản phẩm, khách hàng, áp dụng chương trình khuyến mãi / mã coupon và thanh toán → tạo `POS Invoice`.
  3. Cuối ca chọn **Đóng ca POS** (`POS Closing Entry`) để chốt doanh thu và đối chiếu tiền mặt/chuyển khoản.

---

### 3.3. Xử lý vòng đời đơn hàng Online (State Machine & Kanban)

Mọi đơn hàng online (`Sales Order` có đánh dấu `omni_is_online = 1`) đều đi qua máy trạng thái chặt chẽ (ngăn chuyển nhảy cóc hoặc sai quyền) và tự động lưu nhật ký vào `Order Status Log`.

```mermaid
flowchart LR
    P["Chờ xác nhận"] -->|Nhân viên| PR["Đang xử lý"]
    P -->|Khách / NV / Hệ thống| C["Đã hủy"]
    PR -->|NV - Giao tại nhà| RS["Sẵn sàng giao hàng"]
    PR -->|NV - Nhận tại điểm bán| RP["Sẵn sàng nhận tại điểm bán"]
    PR -->|NV / Hệ thống| C
    RS -->|Shipper| SH["Đang giao hàng"]
    RS -->|NV / Hệ thống| C
    SH -->|Shipper| D["Thành công"]
    SH -->|Shipper| F["Giao thất bại"]
    F -->|NV cho giao lại| RS
    F -->|NV / Quá số lần thử| C
    RP -->|NV giao khách tại quầy| D
    RP -->|NV / Quá hạn giữ hàng| C
    D -->|Nhân viên| RT["Đã trả hàng"]
```

- **Theo dõi trực quan:** Mở danh sách `Sales Order` → chuyển sang chế độ **Kanban Board: `Đơn hàng online`** hoặc bấm các lối tắt trên Workspace **Điểm bán lẻ** (`Đơn chờ xác nhận`, `Đơn đang xử lý`, `Đơn chờ khách đến nhận`).
- **Tự động hóa nền (Scheduler chạy hàng ngày):**
  - Tự động hủy các đơn `Sẵn sàng nhận tại điểm bán` nếu khách không đến lấy quá số ngày quy định (`pickup_expiry_days`, mặc định 5 ngày).
  - Tự động hủy đơn giao thất bại khi vượt quá số lần giao lại tối đa.

---

### 3.4. Giao hàng (Shipper Portal) & Đối soát tiền thu hộ COD (`COD Remittance`)

1. **Thao tác của Shipper (`/shipper`):**
   - Đăng nhập bằng `shipper@clothshop.local` / `ClothShop@2026`.
   - Xem danh sách đơn `Sẵn sàng giao hàng`, bấm nhận giao (`Đang giao hàng`), sau đó xác nhận `Thành công` hoặc `Giao thất bại` (có ghi lý do).
2. **Đối soát & Nộp tiền COD (`COD Remittance`):**
   - Quản lý/Kế toán vào ERPNext Desk → tìm **COD Remittance** → tạo phiếu mới và chọn shipper.
   - Chọn các đơn COD online đã giao `Thành công` của shipper đó.
   - Khi bấm **Submit**, hệ thống tự động:
     - Sinh **Payment Entry** (phiếu thu tiền mặt) tương ứng cho từng `Sales Invoice`.
     - Đánh dấu các đơn hàng đó là đã nộp COD (`omni_cod_remitted = 1`) để tránh đối soát trùng.

---

### 3.5. Điều chuyển hàng từ Kho trung tâm về Chi nhánh (`Transfer Plan`)

- **Mục đích:** Bổ sung hàng tự động từ `Kho trung tâm` về kho của các chi nhánh bán lẻ khi tồn tại cửa hàng xuống thấp.
- **Cách thực hiện (tài khoản Quản lý kho `kho@clothshop.local`):**
  1. Vào Workspace **Kho & Mua hàng** → **Yêu cầu chuyển hàng** (`Transfer Plan`).
  2. Chạy chức năng tạo đề xuất chuyển hàng tự động: hệ thống tính lượng bán lịch sử tại từng chi nhánh, tính tồn mục tiêu theo số ngày phủ hàng (`coverage_days`), đối chiếu với tồn kho trung tâm để gợi ý số lượng chuyển cho từng SKU.
  3. Kiểm tra/điều chỉnh số lượng và bấm **Submit** → hệ thống **tự động tạo và ghi sổ `Stock Entry` (loại `Material Transfer`)** để xuất kho trung tâm và nhập vào kho chi nhánh.

---

### 3.6. Dự báo nhu cầu & Kế hoạch mua hàng bằng AI (`Purchase Plan`)

Đây là tính năng nổi bật kết hợp thống kê lịch sử bán hàng và AI (OpenRouter LLM) để đề xuất nhập hàng:

1. **Cơ chế dự báo:**
   - Tổng hợp doanh số bán hàng lịch sử theo tuần (mặc định 78 tuần / 18 tháng) và tính **hệ số mùa vụ cơ sở** ở cấp sản phẩm mẫu.
   - Nếu bật AI trong `Omni Retail Settings` (có cấu hình `OPENROUTER_API_KEY`), hệ thống gửi dữ liệu doanh số, tồn kho, hàng đang về (`on_order`), **Sự kiện mùa vụ (`Seasonal Event`)** và **Chương trình khuyến mãi** lên AI để đề xuất hệ số điều chỉnh và giải thích lý do.
2. **Quy trình duyệt & đặt hàng (tài khoản Quản lý kho `kho@clothshop.local`):**
   - Vào Workspace **Kho & Mua hàng** → **Kế hoạch mua hàng (AI)** (`Purchase Plan`).
   - Xem số lượng đề xuất, điều chỉnh cột **Số lượng duyệt mua** (`approved_qty`) và nhà cung cấp cho từng SKU.
   - Bấm **Duyệt & Tạo PO** (`approve_and_create_pos`): hệ thống tự động gom các SKU theo từng nhà cung cấp và tạo các **Purchase Order** nháp (trạng thái chuyển sang `Đã tạo PO`).
   - Bấm **Gửi nhà cung cấp** (`send_to_suppliers`): hệ thống tự động **Submit** các PO và gửi email kèm file PDF đơn đặt hàng cho từng nhà cung cấp (có thể mở Mailpit tại http://localhost:8025 để xem email vừa gửi).
3. **Đo lường độ chính xác (MAPE):** Hệ thống có tác vụ định kỳ hàng ngày tự động tính sai số dự báo MAPE cho các kế hoạch đã hết kỳ để đánh giá chất lượng dự báo.

---

### 3.7. Bảng điều hành tổng hợp (`Omni Dashboard`)

Truy cập tại http://localhost:8080/app/omni-dashboard (dành cho Quản lý điểm bán lẻ, Quản lý kho, Nhân viên bán hàng, Admin):
- Theo dõi **doanh thu 7 ngày gần nhất** tách theo kênh **Web** và **POS**.
- Xem nhanh **doanh thu hôm nay**, **doanh thu tuần này**.
- So sánh **doanh thu theo từng chi nhánh bán lẻ** (Quận 1, Cầu Giấy, Hải Châu).
- Theo dõi top sản phẩm bán chạy và tình trạng đơn hàng cần chú ý (chờ xác nhận, giao thất bại...).

---

### 3.8. Cấu hình hệ thống (`Omni Retail Settings`)

Truy cập bằng cách tìm `Omni Retail Settings` trên thanh tìm kiếm của ERPNext Desk (tài khoản `Administrator` hoặc `admin@clothshop.local`) để thiết lập:
- **Kho trung tâm** (`central_warehouse`).
- **Thông tin VietQR:** Mã ngân hàng, số tài khoản, tên chủ tài khoản.
- **Chính sách đơn online:** Số ngày giữ hàng nhận tại điểm bán (`pickup_expiry_days`), số lần giao lại tối đa.
- **Cấu hình AI dự báo:** Bật/tắt AI, API Key OpenRouter, tên model (mặc định `deepseek/deepseek-chat`), biên độ hệ số AI, số ngày phủ hàng (`cover_days`), tồn an toàn (`safety_days`), lead time mặc định.

---

## 4. Kịch bản dùng thử nhanh (End-to-End)

Bạn có thể thử trọn vẹn 1 vòng đời bán hàng đa kênh theo 5 bước sau:

1. **Khách đặt hàng:** Đăng nhập `khach@clothshop.local` / `ClothShop@2026` → vào `/shop` → thêm sản phẩm vào giỏ → vào `/checkout` → chọn `Giao tại nhà` + `Thanh toán khi nhận hàng (COD)` → đặt hàng.
2. **Nhân viên xử lý đơn:** Đăng nhập `banhang@clothshop.local` / `ClothShop@2026` → vào `/app` → Workspace **Điểm bán lẻ** → mở **Đơn chờ xác nhận** → chuyển trạng thái `Đang xử lý` → `Sẵn sàng giao hàng`.
3. **Shipper giao hàng:** Đăng nhập `shipper@clothshop.local` / `ClothShop@2026` → tự động vào `/shipper` → nhận giao (`Đang giao hàng`) → xác nhận `Thành công`.
4. **Đối soát COD:** Đăng nhập `quanly@clothshop.local` / `ClothShop@2026` → mở **COD Remittance** → chọn shipper & đơn vừa giao → **Submit** để sinh phiếu thu tiền mặt tự động.
5. **Xem báo cáo:** Vào http://localhost:8080/app/omni-dashboard để xem doanh thu cập nhật theo kênh Web/POS và chi nhánh.

---

## 5. Các lệnh Docker vận hành thường dùng

Chạy trong thư mục gốc `d:\DownLoad\clothershop`:

```powershell
# Khởi động toàn bộ hệ thống
docker compose up -d

# Kiểm tra trạng thái các container
docker compose ps

# Xem log backend nếu cần debug
docker compose logs -f backend

# Dừng hệ thống (vẫn giữ nguyên dữ liệu database & site)
docker compose down
```
# Nhập hàng theo lô và doanh thu cửa hàng

- Mở **Kho & Mua hàng → Nhập hàng theo lô**, tạo phiếu, chọn nhà cung cấp, công ty, kho nhận và ngày nhập. Mã lô nhà cung cấp là thông tin tham chiếu của cả chuyến hàng.
- Chọn mẫu sản phẩm rồi bấm **Tải mã SP theo mẫu** để thêm các mã màu/size đã tồn tại. Có thể thêm nhiều mẫu hoặc chọn mã SP trực tiếp. Chức năng này không tạo mã sản phẩm mới; cần khai báo mẫu và các biến thể trước.
- Nhập số lượng thực nhận và đơn giá theo đơn vị tồn kho, tiền tệ công ty; xóa các dòng không nhận. Mỗi mã chỉ xuất hiện một lần. Ví dụ lô gồm áo đen M: 10, áo đen L: 15 thì nhập hai dòng và tồn tăng lần lượt 10, 15.
- Lưu nháp chưa cộng tồn. **Submit** tạo và ghi sổ một **Purchase Receipt**, cộng kho riêng cho từng mã. Sản phẩm quản lý Batch sẽ dùng cơ chế tự tạo Batch của ERPNext, mỗi mã có Batch riêng; mã lô nhà cung cấp không thay thế Batch.
- Mở nút **Phiếu nhập kho** để xem chứng từ và Batch. Hủy phiếu lô sẽ hủy phiếu nhập tương ứng; ERPNext kiểm tra hàng đã sử dụng và các giao dịch liên quan. Sản phẩm quản lý serial hoặc cần chọn Batch có sẵn phải nhập bằng Purchase Receipt chuẩn.
- Mở **Bảng điều hành** (`/app/omni-dashboard`) để xem bảng doanh thu từng cửa hàng trong 7 ngày gần nhất: **Bán tại quầy / Online / Tổng doanh thu**. Biểu đồ có lựa chọn **Theo cửa hàng**.
- Doanh thu lấy từ hóa đơn đã ghi sổ, sau giảm giá và trước thuế, theo tiền tệ công ty; hóa đơn trả hàng ghi số âm theo ngày trả. Online được nhận diện từ hóa đơn gắn với đơn online, phân theo kho của từng dòng hóa đơn. Không tính đơn mới đặt chưa có hóa đơn.
- Kho chưa gắn cửa hàng hiện ở **Chưa gán cửa hàng**. Mỗi kho nên gắn một cửa hàng; nếu dữ liệu cũ có nhiều cửa hàng dùng chung kho, báo cáo chọn một cửa hàng theo thứ tự mã để tránh nhân đôi doanh thu. Cửa hàng ngừng hoạt động vẫn được giữ trong báo cáo lịch sử.
