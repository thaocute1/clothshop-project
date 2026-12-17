# Tài liệu DocType tự xây dựng trong Omni Retail

**Phạm vi:** tài liệu này mô tả DocType được định nghĩa trong app `omni_retail` và các field `omni_*`/GPS bổ sung vào DocType chuẩn ERPNext. Các chứng từ như `Sales Order`, `Purchase Order`, `Purchase Receipt`, `Stock Entry`, `Batch`, `Sales Invoice`, `Delivery Note`, `Payment Entry`, POS Opening/Closing và Serial and Batch Bundle vẫn là DocType ERPNext; app liên kết/tùy biến chúng, không định nghĩa lại.

## 1. Danh mục DocType

| DocType | Loại | Mục đích |
|---|---|---|
| `COD Remittance` | Chứng từ/Danh mục | Chứng từ shipper bàn giao tiền COD đã thu về cho công ty. |
| `COD Remittance Item` | Bảng con | Bảng con của COD Remittance; mỗi dòng là một Sales Order/Invoice COD được đưa vào một lần đối soát. |
| `Lot Receipt` | Chứng từ/Danh mục | Chứng từ nhập kho gọn theo SKU/lô nhà cung cấp. |
| `Lot Receipt Item` | Bảng con | Bảng con theo từng mã hàng biến thể/SKU, số lượng, đơn giá và thành tiền; là nguồn tạo dòng Purchase Receipt. |
| `Omni Retail Settings` | Single | DocType dạng Single (một bản ghi cấu hình toàn site): kho trung tâm, chính sách pickup/ship/return, phương thức thanh toán, VietQR/payOS, OpenRouter, kỳ lịch sử và tham số dự báo. |
| `Order Status Log` | Chứng từ/Danh mục | Nhật ký audit trạng thái Sales Order omnichannel: đơn, trạng thái trước/sau, người thao tác, thời điểm và ghi chú. |
| `Purchase Plan` | Chứng từ/Danh mục | Kế hoạch dự báo/mua hàng theo SKU. |
| `Purchase Plan Item` | Bảng con | Bảng con SKU của Purchase Plan, lưu dự báo nền/sau AI, bán thực tế, tồn/on-order, lead time, nhu cầu thuần, safety stock, MOQ, đề xuất, duyệt, giá và lý do. |
| `Retail Store` | Chứng từ/Danh mục | Danh mục chi nhánh POS. |
| `Return Request` | Chứng từ/Danh mục | Yêu cầu hủy đơn hoặc trả hàng/hoàn tiền online, gồm BORIS trả tại chi nhánh và trả qua shipper về kho. |
| `Seasonal Event` | Chứng từ/Danh mục | Khai báo sự kiện/mùa vụ, ngày bắt đầu/kết thúc, lặp lại hằng năm và nhóm hàng/tác động dự kiến. |
| `Transfer Plan` | Chứng từ/Danh mục | Đề xuất điều chuyển từ kho trung tâm về các Retail Store. |
| `Transfer Plan Item` | Bảng con | Bảng con từng đề xuất SKU–chi nhánh nhận; giữ kho xuất/nhận, tồn hiện tại, tồn mục tiêu, đề xuất, lượng chuyển được duyệt/thực tế, Batch, km, điểm ưu tiên và giải thích. |

## 2. Quy trình nghiệp vụ chính

### Dự báo → Purchase Plan → PO → nhập kho → Transfer Plan
1. `forecasting.planner.run()` tạo Purchase Plan theo SKU từ lịch sử bán, tồn khả dụng, lượng đang về, lead time, safety days và quy cách MOQ. Nếu bật AI và có API key, AI điều chỉnh hệ số; nếu thiếu key thì kế hoạch thống kê vẫn được tạo.
2. Người có quyền quản lý kho/System Manager duyệt Purchase Plan; PO nháp được nhóm theo Supplier. Gửi nhà cung cấp sẽ submit PO; có email nhà cung cấp thì hệ thống gửi thư, có thể kèm PDF.
3. Nhập hàng bằng Purchase Receipt ERPNext hoặc Lot Receipt. Với Purchase Receipt, hook `before_submit` trong `apps/omni_retail/omni_retail/hooks.py` tự gắn Batch cho SKU bật quản lý lô nếu dòng chưa có Batch. Lot Receipt tạo Purchase Receipt thay mặt người dùng. `supplier_lot` được ghi vào remarks của Purchase Receipt để tham chiếu; Batch nội bộ của ERPNext có mã riêng do hook Purchase Receipt sinh.
4. Nút trên Purchase Receipt đã submit mở tạo Transfer Plan cho các Batch vừa nhập. Transfer Plan tính phân bổ theo tồn, sức bán, min stock và GPS; submit sinh Stock Entry và liên kết lại trên Transfer Plan.

### Vòng đời đơn online, COD và hoàn trả
- `Sales Order` là chứng từ đơn hàng chính; trạng thái omnichannel nằm trong custom field `omni_status`. Hook Sales Order ghi nhận/xác thực chuyển trạng thái; Order Status Log lưu audit.
- Khi shipper nộp COD, COD Remittance kiểm tra đơn đã DONE, COD, đúng shipper, có Sales Invoice và chưa đối soát; submit tạo Payment Entry Receive/Cash và đánh dấu đơn đã remitted.
- Return Request xử lý hủy hoặc trả hàng. Với return: quản lý duyệt, nhận hàng BORIS/shipper, hệ thống ghi nhận hàng trả về và chứng từ giảm doanh thu; người quản lý xác nhận hoàn tiền để tạo Payment Entry Pay. Chi tiết tình huống phụ thuộc trạng thái đơn, phương thức trả và cấu hình tài khoản.

### Thiết lập chi nhánh
`Retail Store` liên kết chi nhánh với kho/POS Profile; tọa độ được dùng cho định tuyến và phân bổ. `Omni Retail Settings` là cấu hình cấp site dùng chung. Seasonal Event cung cấp lịch sự kiện cho dự báo.

### Sơ đồ liên kết chứng từ

```mermaid
flowchart LR
  PP[Purchase Plan] --> PPI[Purchase Plan Item]
  PP --> PO[Purchase Order ERPNext]
  PO --> PR[Purchase Receipt ERPNext]
  LR[Lot Receipt] --> PR
  PR --> B[Batch ERPNext]
  PR --> TP[Transfer Plan]
  TP --> TPI[Transfer Plan Item]
  TP --> SE[Stock Entry ERPNext]
  RS[Retail Store] --> WH[Warehouse ERPNext]
  RS --> POS[POS Profile ERPNext]
  SO[Sales Order ERPNext] --> LOG[Order Status Log]
  SO --> RR[Return Request]
  RR --> PE[Payment Entry ERPNext]
  SO --> COD[COD Remittance]
  COD --> CODI[COD Remittance Item]
  COD --> PE
  CFG[Omni Retail Settings] -. config .-> PP
  CFG -. config .-> TP
  CFG -. config .-> RR
```

## 3. Schema và quyền theo từng DocType

Các bảng dưới được đọc trực tiếp từ JSON DocType hiện tại. `Req.` là bắt buộc; `RO` là read-only. Quyền hiển thị là quyền khai báo ở DocType; một số thao tác còn có kiểm tra vai trò trong controller/API. Với child table, quyền thao tác thừa hưởng từ chứng từ cha.

### COD Remittance

**Mục đích và logic:** Chứng từ shipper bàn giao tiền COD đã thu về cho công ty. Khi submit, tạo Payment Entry loại Receive/Cash cho từng hóa đơn, đánh dấu Sales Order đã nộp COD. Khi cancel, hủy các Payment Entry do chứng từ này sinh và gỡ liên kết nộp COD. Validation giới hạn các đơn online đã giao DONE, phương thức COD, thuộc đúng shipper, chưa nộp trước đó, hóa đơn đã submit; bắt buộc ghi chú nếu tiền thực nộp lệch tổng phải nộp.

**Định danh:** module `Omni Retail`; loại `DocType thường`; autoname `format:COD-{YYYY}-{#####}`.

**Code liên quan:** `apps/omni_retail/omni_retail/omni_retail/doctype/cod_remittance/cod_remittance.py: CODRemittance.validate, on_submit, on_cancel, create_daily_remittance; test_cod_remittance.py.`

**Quyền khai báo trên DocType:**

| Role | Được phép |
|---|---|
| System Manager | read, write, create, submit, cancel, delete, print, email, report, export, share |
| Shipper | read, write, create |
| Quản lý kho | read, write, create, submit, cancel, delete, print, report, export |
| Quản lý điểm bán lẻ | read, write, create, submit, cancel, delete, print, report, export |

**Các field:**

| Fieldname | Nhãn | Kiểu | Options/Link tới | Req. | RO | Default |
|---|---|---|---|---:|---:|---|
| `shipper` | Shipper | Link | User | ✓ |  |  |
| `posting_date` | Ngày đối soát | Date |  | ✓ |  | Today |
| `company` | Công ty | Link | Company |  | ✓ |  |
| `currency` | Tiền tệ | Link | Currency |  | ✓ |  |
| `items` | Đơn COD | Table | COD Remittance Item | ✓ |  |  |
| `expected_amount` | Tổng phải nộp | Currency | currency |  | ✓ |  |
| `actual_amount` | Số thực nộp | Currency | currency | ✓ |  |  |
| `difference_amount` | Chênh lệch | Currency | currency |  | ✓ |  |
| `notes` | Ghi chú chênh lệch | Small Text |  |  |  |  |

### COD Remittance Item

**Mục đích và logic:** Bảng con của COD Remittance; mỗi dòng là một Sales Order/Invoice COD được đưa vào một lần đối soát. Số tiền COD được lấy từ grand_total của đơn; Payment Entry được gắn sau khi submit phiếu cha.

**Định danh:** module `Omni Retail`; loại `Child Table`; autoname `Frappe mặc định`.

**Code liên quan:** `cod_remittance/cod_remittance.py và cod_remittance_item.json.`

**Các field:**

| Fieldname | Nhãn | Kiểu | Options/Link tới | Req. | RO | Default |
|---|---|---|---|---:|---:|---|
| `sales_order` | Đơn bán hàng | Link | Sales Order | ✓ |  |  |
| `sales_invoice` | Hóa đơn bán hàng | Link | Sales Invoice |  | ✓ |  |
| `customer` | Khách hàng | Link | Customer |  | ✓ |  |
| `cod_amount` | Tiền COD | Currency | currency | ✓ | ✓ |  |
| `payment_entry` | Phiếu thu | Link | Payment Entry |  | ✓ |  |

### Lot Receipt

**Mục đích và logic:** Chứng từ nhập kho gọn theo SKU/lô nhà cung cấp. Lúc submit tạo Purchase Receipt ERPNext, từ đó cập nhật Stock Ledger/Batch theo cơ chế chuẩn ERPNext; trường purchase_receipt giữ liên kết. Hủy Lot Receipt sẽ hủy Purchase Receipt. Không nhận template cha, hàng serial, SKU trùng hoặc số lượng không hợp lệ. Dùng Purchase Receipt trực tiếp khi cần chọn Batch/serial phức tạp.

**Định danh:** module `Omni Retail`; loại `DocType thường`; autoname `format:LOT-{YYYY}-{#####}`.

**Code liên quan:** `apps/omni_retail/omni_retail/omni_retail/doctype/lot_receipt/lot_receipt.py: validate, on_submit, on_cancel, get_variants; lot_receipt.js; test_lot_receipt.py.`

**Quyền khai báo trên DocType:**

| Role | Được phép |
|---|---|
| System Manager | read, write, create, submit, cancel, delete, print, report, export |
| Quản lý kho | read, write, create, submit, cancel, delete, print, report, export |

**Các field:**

| Fieldname | Nhãn | Kiểu | Options/Link tới | Req. | RO | Default |
|---|---|---|---|---:|---:|---|
| `supplier` | Nhà cung cấp | Link | Supplier | ✓ |  |  |
| `supplier_lot` | Mã lô nhà cung cấp | Data |  |  |  |  |
| `posting_date` | Ngày nhập | Date |  | ✓ |  | Today |
| `company` | Công ty | Link | Company | ✓ |  |  |
| `warehouse` | Kho nhận | Link | Warehouse | ✓ |  |  |
| `item_template` | Mẫu sản phẩm | Link | Item |  |  |  |
| `load_variants` | Tải mã SP theo mẫu | Button |  |  |  |  |
| `items` | Chi tiết mã SP / màu / size | Table | Lot Receipt Item | ✓ |  |  |
| `total_qty` | Tổng số lượng | Float |  |  | ✓ |  |
| `total_amount` | Tổng tiền theo tiền tệ công ty | Currency | currency |  | ✓ |  |
| `currency` | Tiền tệ | Link | Currency |  | ✓ |  |
| `purchase_receipt` | Phiếu nhập kho | Link | Purchase Receipt |  | ✓ |  |
| `remarks` | Ghi chú | Small Text |  |  |  |  |

### Lot Receipt Item

**Mục đích và logic:** Bảng con theo từng mã hàng biến thể/SKU, số lượng, đơn giá và thành tiền; là nguồn tạo dòng Purchase Receipt.

**Định danh:** module `Omni Retail`; loại `Child Table`; autoname `Frappe mặc định`.

**Code liên quan:** `lot_receipt/lot_receipt.py và lot_receipt_item.json.`

**Các field:**

| Fieldname | Nhãn | Kiểu | Options/Link tới | Req. | RO | Default |
|---|---|---|---|---:|---:|---|
| `item_code` | Mã SP | Link | Item | ✓ |  |  |
| `item_name` | Tên SP / biến thể | Data |  |  | ✓ |  |
| `qty` | Số lượng | Float |  | ✓ |  |  |
| `rate` | Đơn giá nhập | Currency |  | ✓ |  |  |
| `amount` | Thành tiền | Currency |  |  | ✓ |  |

### Omni Retail Settings

**Mục đích và logic:** DocType dạng Single (một bản ghi cấu hình toàn site): kho trung tâm, chính sách pickup/ship/return, phương thức thanh toán, VietQR/payOS, OpenRouter, kỳ lịch sử và tham số dự báo. Password fields lưu qua cơ chế Password của Frappe.

**Định danh:** module `Omni Retail`; loại `Single`; autoname `Frappe mặc định`.

**Code liên quan:** `apps/omni_retail/omni_retail/omni_retail/doctype/omni_retail_settings/omni_retail_settings.json; được đọc bởi forecasting, orders, payments và setup.`

**Quyền khai báo trên DocType:**

| Role | Được phép |
|---|---|
| System Manager | read, write, create, delete, print, email, report, export, share |
| Quản lý kho | read, write |
| Quản lý điểm bán lẻ | read |
| Nhân viên bán hàng | read |

**Các field:**

| Fieldname | Nhãn | Kiểu | Options/Link tới | Req. | RO | Default |
|---|---|---|---|---:|---:|---|
| `sb_order` | Đơn hàng online | Section Break |  |  |  |  |
| `central_warehouse` | Kho trung tâm (xuất đơn giao tại nhà) | Link | Warehouse |  |  |  |
| `pickup_expiry_days` | Số ngày giữ hàng cho đơn nhận tại điểm bán | Int |  |  |  | 5 |
| `max_delivery_attempts` | Số lần giao tối đa trước khi tự hủy | Int |  |  |  | 3 |
| `return_window_days` | Số ngày cho phép trả hàng | Int |  |  |  | 7 |
| `cb_o` |  | Column Break |  |  |  |  |
| `cod_mode_of_payment` | Hình thức thanh toán COD / tại quầy | Link | Mode of Payment |  |  |  |
| `transfer_mode_of_payment` | Hình thức thanh toán chuyển khoản | Link | Mode of Payment |  |  |  |
| `bank_transfer_info` | Thông tin chuyển khoản hiển thị cho khách | Small Text |  |  |  |  |
| `sb_vietqr` | VietQR & Webhook | Section Break |  |  |  |  |
| `vietqr_bank_id` | Mã ngân hàng VietQR | Data |  |  |  |  |
| `vietqr_account_no` | Số tài khoản VietQR | Data |  |  |  |  |
| `vietqr_account_name` | Tên chủ tài khoản VietQR | Data |  |  |  |  |
| `webhook_api_key` | Webhook API Key | Password |  |  |  |  |
| `sb_payos` | payOS (Thanh toán & Hoàn tiền tự động) | Section Break |  |  |  |  |
| `payos_enabled` | Sử dụng payOS cho thanh toán chuyển khoản | Check |  |  |  | 0 |
| `payos_client_id` | payOS Client ID | Data |  |  |  |  |
| `payos_api_key` | payOS API Key | Password |  |  |  |  |
| `cb_payos` |  | Column Break |  |  |  |  |
| `payos_checksum_key` | payOS Checksum Key | Password |  |  |  |  |
| `payos_public_base_url` | Public Base URL (HTTPS) | Data |  |  |  |  |
| `sb_ai` | AI dự báo nhu cầu (OpenRouter / DeepSeek) | Section Break |  |  |  |  |
| `ai_enabled` | Dùng AI để điều chỉnh dự báo | Check |  |  |  | 1 |
| `openrouter_api_key` | OpenRouter API Key | Password |  |  |  |  |
| `ai_model` | Model | Data |  |  |  | deepseek/deepseek-chat |
| `ai_base_url` | API base URL | Data |  |  |  | https://openrouter.ai/api/v1 |
| `cb_ai` |  | Column Break |  |  |  |  |
| `schedule` | Lịch chạy tự động | Select | Hằng tuần (thứ Hai) / Hằng ngày / Tắt |  |  | Hằng tuần (thứ Hai) |
| `min_ai_factor` | Hệ số AI tối thiểu | Float |  |  |  | 0.3 |
| `max_ai_factor` | Hệ số AI tối đa | Float |  |  |  | 3 |
| `sb_plan` | Tham số lập kế hoạch mua hàng | Section Break |  |  |  |  |
| `history_weeks` | Số tuần lịch sử dùng để phân tích | Int |  |  |  | 78 |
| `cover_days` | Kỳ phủ hàng (ngày) | Int |  |  |  | 30 |
| `safety_days` | Tồn an toàn (ngày bán) | Int |  |  |  | 7 |
| `cb_p` |  | Column Break |  |  |  |  |
| `default_lead_time_days` | Thời gian giao hàng mặc định của NCC (ngày) | Int |  |  |  | 7 |
| `default_supplier` | Nhà cung cấp mặc định | Link | Supplier |  |  |  |

### Order Status Log

**Mục đích và logic:** Nhật ký audit trạng thái Sales Order omnichannel: đơn, trạng thái trước/sau, người thao tác, thời điểm và ghi chú. Được tạo bởi các chuyển trạng thái và luồng hủy/trả; không phải chứng từ kế toán.

**Định danh:** module `Omni Retail`; loại `DocType thường`; autoname `hash`.

**Code liên quan:** `apps/omni_retail/omni_retail/omni_retail/doctype/order_status_log/order_status_log.py; omni_retail/orders/state_machine.py; return_request.py.`

**Quyền khai báo trên DocType:**

| Role | Được phép |
|---|---|
| System Manager | read, write, create, delete, print, email, report, export, share |
| Quản lý điểm bán lẻ | read, print, report, export |
| Quản lý kho | read, print, report, export |
| Nhân viên bán hàng | read, print, report, export |

**Các field:**

| Fieldname | Nhãn | Kiểu | Options/Link tới | Req. | RO | Default |
|---|---|---|---|---:|---:|---|
| `sales_order` | Đơn hàng | Link | Sales Order | ✓ |  |  |
| `from_status` | Từ trạng thái | Data |  |  |  |  |
| `to_status` | Sang trạng thái | Data |  |  |  |  |
| `cb1` |  | Column Break |  |  |  |  |
| `actor` | Người thực hiện | Link | User |  |  |  |
| `actor_name` | Tên người thực hiện | Data |  |  |  |  |
| `log_time` | Thời điểm | Datetime |  |  |  |  |
| `sb1` |  | Section Break |  |  |  |  |
| `note` | Ghi chú | Small Text |  |  |  |  |

### Purchase Plan

**Mục đích và logic:** Kế hoạch dự báo/mua hàng theo SKU. forecasting.planner.run lập kế hoạch thống kê và có thể gọi OpenRouter điều chỉnh; thiếu API key thì dùng thống kê, ghi chú lỗi và tiếp tục. Nhu cầu thuần = forecast_qty + lead_time_demand + safety_stock - available_stock - on_order. Nhu cầu không dương được đặt đề xuất/duyệt bằng 0; khi dương thì làm tròn theo MOQ step. Nút duyệt tạo PO nháp theo nhà cung cấp; gửi NCC submit PO và gửi email/PDF nếu có email. Trạng thái nghiệp vụ gồm Đang chạy, Chờ duyệt, Đã tạo PO, Đã gửi NCC, Từ chối, Lỗi.

**Định danh:** module `Omni Retail`; loại `DocType thường`; autoname `naming_series:`.

**Code liên quan:** `apps/omni_retail/omni_retail/omni_retail/doctype/purchase_plan/purchase_plan.py: validate, approve_and_create_pos, send_to_suppliers, reject; forecasting/planner.py, forecasting/baseline.py, forecasting/tasks.py.`

**Quyền khai báo trên DocType:**

| Role | Được phép |
|---|---|
| System Manager | read, write, create, delete, print, email, report, export, share |
| Quản lý kho | read, write, create, delete, print, email, report, export, share |
| Quản lý điểm bán lẻ | read, print, report, export |

**Các field:**

| Fieldname | Nhãn | Kiểu | Options/Link tới | Req. | RO | Default |
|---|---|---|---|---:|---:|---|
| `naming_series` | Series | Select | KHMH-.YYYY.-.##### |  |  | KHMH-.YYYY.-.##### |
| `title` | Tiêu đề | Data |  |  |  |  |
| `status` | Trạng thái | Select | Đang chạy / Chờ duyệt / Đã tạo PO / Đã gửi NCC / Từ chối / Lỗi |  | ✓ | Đang chạy |
| `company` | Công ty | Link | Company |  |  |  |
| `cb1` |  | Column Break |  |  |  |  |
| `run_date` | Ngày chạy | Date |  |  | ✓ |  |
| `forecast_from` | Dự báo từ ngày | Date |  |  | ✓ |  |
| `forecast_to` | Dự báo đến ngày | Date |  |  | ✓ |  |
| `horizon_days` | Số ngày dự báo | Int |  |  | ✓ |  |
| `sb_mape` | Đánh giá độ chính xác dự báo | Section Break |  |  |  |  |
| `baseline_mape` | MAPE dự báo nền (%) | Float |  |  | ✓ |  |
| `ai_mape` | MAPE dự báo AI (%) | Float |  |  | ✓ |  |
| `mape_improvement_text` | So sánh MAPE | Data |  |  | ✓ |  |
| `sb_run` | Thông tin lần chạy | Section Break |  |  |  |  |
| `ai_used` | Đã dùng AI | Check |  |  | ✓ |  |
| `ai_model` | Model AI | Data |  |  | ✓ |  |
| `total_amount` | Tổng giá trị đề xuất | Currency |  |  | ✓ |  |
| `triggered_by` | Người/nguồn kích hoạt | Data |  |  | ✓ |  |
| `sb_ai` | Phân tích của AI | Section Break |  |  |  |  |
| `ai_summary` | Nhận định tổng quan | Text |  |  | ✓ |  |
| `events_considered` | Yếu tố ngoại cảnh đã xét | Small Text |  |  | ✓ |  |
| `ai_error` | Ghi chú kỹ thuật | Small Text |  |  | ✓ |  |
| `sb_items` | Đề xuất mua hàng | Section Break |  |  |  |  |
| `items` | Chi tiết | Table | Purchase Plan Item |  |  |  |
| `sb_po` | Đơn mua hàng đã tạo | Section Break |  |  |  |  |
| `purchase_orders` | Purchase Order | Small Text |  |  | ✓ |  |
| `approved_by` | Người duyệt | Link | User |  | ✓ |  |
| `approved_on` | Thời điểm duyệt | Datetime |  |  | ✓ |  |

### Purchase Plan Item

**Mục đích và logic:** Bảng con SKU của Purchase Plan, lưu dự báo nền/sau AI, bán thực tế, tồn/on-order, lead time, nhu cầu thuần, safety stock, MOQ, đề xuất, duyệt, giá và lý do. Đây là dữ liệu tính toán/audit ở cấp SKU, không ở cấp Batch.

**Định danh:** module `Omni Retail`; loại `Child Table`; autoname `Frappe mặc định`.

**Code liên quan:** `purchase_plan_item.json; tạo dữ liệu bởi forecasting/planner.py.`

**Các field:**

| Fieldname | Nhãn | Kiểu | Options/Link tới | Req. | RO | Default |
|---|---|---|---|---:|---:|---|
| `item_code` | Sản phẩm | Link | Item | ✓ |  |  |
| `item_name` | Tên sản phẩm | Data |  |  | ✓ |  |
| `item_group` | Dòng sản phẩm | Link | Item Group |  | ✓ |  |
| `supplier` | Nhà cung cấp | Link | Supplier |  |  |  |
| `cb1` |  | Column Break |  |  |  |  |
| `sold_recent` | Đã bán 8 tuần gần nhất | Float |  |  | ✓ |  |
| `baseline_forecast` | Dự báo nền (thống kê) | Float |  |  | ✓ |  |
| `seasonal_factor` | Hệ số mùa vụ (thống kê) | Float |  |  | ✓ |  |
| `ai_factor` | Hệ số điều chỉnh AI | Float |  |  | ✓ |  |
| `ai_forecast` | Dự báo sau AI | Float |  |  | ✓ |  |
| `actual_sold_qty` | Bán thực tế | Float |  |  | ✓ |  |
| `cb2` |  | Column Break |  |  |  |  |
| `current_stock` | Tồn hiện tại | Float |  |  | ✓ |  |
| `on_order` | Đang về | Float |  |  | ✓ |  |
| `lead_time_days` | Lead time (ngày) | Int |  |  | ✓ |  |
| `suggested_qty` | SL AI đề xuất | Float |  |  | ✓ |  |
| `sb1` |  | Section Break |  |  |  |  |
| `approved_qty` | SL duyệt mua | Float |  |  |  |  |
| `rate` | Đơn giá mua | Currency |  |  |  |  |
| `amount` | Thành tiền | Currency |  |  | ✓ |  |
| `cb3` |  | Column Break |  |  |  |  |
| `reason` | Lý do / phân tích | Small Text |  |  |  |  |
| `lead_time_demand` |  | Float |  |  | ✓ |  |
| `safety_stock` |  | Float |  |  | ✓ |  |
| `net_requirement` |  | Float |  |  | ✓ |  |
| `moq_step` |  | Float |  |  | ✓ |  |
| `min_stock` |  | Float |  |  | ✓ |  |

### Retail Store

**Mục đích và logic:** Danh mục chi nhánh POS. Mỗi bản ghi liên kết một Warehouse và tùy chọn POS Profile, quản lý, thông tin khu vực, nhận pickup và tọa độ GPS. Khi tạo chỉ cần tên điểm bán, controller có thể tự tạo Warehouse con và POS Profile; khi cập nhật có thể gắn quản lý vào POS Profile. Một Warehouse không được gắn với nhiều Retail Store.

**Định danh:** module `Omni Retail`; loại `DocType thường`; autoname `field:store_name`.

**Code liên quan:** `apps/omni_retail/omni_retail/omni_retail/doctype/retail_store/retail_store.py: before_validate, validate, on_update; transfer_plan.py và orders/dispatch.py dùng tọa độ.`

**Quyền khai báo trên DocType:**

| Role | Được phép |
|---|---|
| System Manager | read, write, create, delete, print, email, report, export, share |
| Quản lý điểm bán lẻ | read, write, create, print, email, report, export, share |
| Quản lý kho | read, print, report, export |
| Nhân viên bán hàng | read, print, report, export |

**Các field:**

| Fieldname | Nhãn | Kiểu | Options/Link tới | Req. | RO | Default |
|---|---|---|---|---:|---:|---|
| `store_name` | Tên điểm bán | Data |  | ✓ |  |  |
| `warehouse` | Kho của điểm bán | Link | Warehouse | ✓ |  |  |
| `pos_profile` | POS Profile | Link | POS Profile |  |  |  |
| `manager` | Quản lý điểm bán | Link | User |  |  |  |
| `cb1` |  | Column Break |  |  |  |  |
| `is_active` | Đang hoạt động | Check |  |  |  | 1 |
| `allow_pickup` | Cho phép khách nhận hàng tại đây | Check |  |  |  | 1 |
| `phone` | Điện thoại | Data |  |  |  |  |
| `city` | Tỉnh / Thành phố | Data |  |  |  |  |
| `district` | Quận / Huyện | Data |  |  |  |  |
| `address` | Địa chỉ | Small Text |  |  |  |  |
| `sb_geo` | Tọa độ địa lý (Điều phối đơn hàng) | Section Break |  |  |  |  |
| `latitude` | Vĩ độ (Latitude) | Float |  |  |  |  |
| `cb_geo` |  | Column Break |  |  |  |  |
| `longitude` | Kinh độ (Longitude) | Float |  |  |  |  |

### Return Request

**Mục đích và logic:** Yêu cầu hủy đơn hoặc trả hàng/hoàn tiền online, gồm BORIS trả tại chi nhánh và trả qua shipper về kho. Yêu cầu return chỉ cho đơn DONE còn trong return_window_days; cancel chỉ khi PENDING/PROCESSING. Quản lý duyệt/từ chối; BORIS chờ nhân viên nhận hàng, trả vận chuyển chờ shipper lấy; khi xác nhận hàng về, state machine cập nhật RETURNED và tạo Delivery Note Return/Credit Note theo nghiệp vụ; bước hoàn tiền tạo Payment Entry Pay và lưu link chứng từ. Trạng thái hoàn tiền và giao nhận được quản lý riêng trong Return Request.

**Định danh:** module `Omni Retail`; loại `DocType thường`; autoname `format:RET-{YYYY}-{#####}`.

**Code liên quan:** `apps/omni_retail/omni_retail/omni_retail/doctype/return_request/return_request.py: validate_return_eligibility, validate_cancel_eligibility, approve_request, reject_request, confirm_goods_received, get_refund_qr, confirm_refund, shipper_return_board/action/upload_return_proof; return_request.js.`

**Quyền khai báo trên DocType:**

| Role | Được phép |
|---|---|
| System Manager | read, write, create, delete, print, email, report, export, share |
| Quản lý điểm bán lẻ | read, write, create, print, email, report, export |
| Nhân viên bán hàng | read, write, print, report |
| Quản lý kho | read, write, print, report |

**Các field:**

| Fieldname | Nhãn | Kiểu | Options/Link tới | Req. | RO | Default |
|---|---|---|---|---:|---:|---|
| `sales_order` | Đơn hàng online | Link | Sales Order | ✓ |  |  |
| `customer` | Khách hàng | Link | Customer |  | ✓ |  |
| `customer_name` | Tên khách hàng | Data |  |  | ✓ |  |
| `cb_top` |  | Column Break |  |  |  |  |
| `request_type` | Loại yêu cầu | Select | Trả hàng hoàn tiền / Hủy đơn hàng | ✓ |  | Trả hàng hoàn tiền |
| `status` | Trạng thái | Select | Chờ duyệt / Chờ shipper lấy hàng hoàn / Shipper đang lấy hàng hoàn / Chờ nhận hàng hoàn / Chờ hoàn tiền / Đã hoàn tiền / Đã hủy đơn / Từ chối |  | ✓ | Chờ duyệt |
| `posting_date` | Ngày gửi yêu cầu | Date |  |  | ✓ | Today |
| `sb_return` | Hình thức hoàn hàng (Online / BORIS) | Section Break |  |  |  |  |
| `return_method` | Hình thức trả hàng | Select |  / Trả tại chi nhánh (BORIS) / Gửi vận chuyển về kho |  |  | Trả tại chi nhánh (BORIS) |
| `return_store` | Chi nhánh nhận hàng hoàn (BORIS) | Link | Retail Store |  |  |  |
| `return_warehouse` | Kho nhập lại hàng hoàn | Link | Warehouse |  | ✓ |  |
| `cb_reason` |  | Column Break |  |  |  |  |
| `reason` | Lý do | Select | Sai kích cỡ / không vừa / Sản phẩm lỗi / hư hỏng / Không đúng mô tả / Đổi ý không muốn mua nữa / Khác | ✓ |  | Sai kích cỡ / không vừa |
| `customer_note` | Ghi chú của khách hàng | Small Text |  |  |  |  |
| `sb_refund` | Thông tin hoàn tiền | Section Break |  |  |  |  |
| `refund_method` | Hình thức hoàn tiền | Select | Chuyển khoản ngân hàng / Tiền mặt tại chi nhánh / Không cần hoàn tiền |  |  | Chuyển khoản ngân hàng |
| `refund_amount` | Số tiền hoàn | Currency |  |  | ✓ |  |
| `cb_bank` |  | Column Break |  |  |  |  |
| `bank_name` | Ngân hàng nhận hoàn tiền | Data |  |  |  |  |
| `bank_account_no` | Số tài khoản | Data |  |  |  |  |
| `bank_account_name` | Tên chủ tài khoản | Data |  |  |  |  |
| `sb_process` | Xử lý nội bộ (Quản lý & Chi nhánh) | Section Break |  |  |  |  |
| `reviewed_by` | Người duyệt | Link | User |  | ✓ |  |
| `reviewed_on` | Thời điểm duyệt | Datetime |  |  | ✓ |  |
| `review_note` | Ghi chú duyệt / lý do từ chối | Small Text |  |  |  |  |
| `return_shipper` | Shipper lấy hàng hoàn | Link | User |  | ✓ |  |
| `shipper_picked_on` | Thời điểm shipper bàn giao về kho | Datetime |  |  | ✓ |  |
| `cb_proc2` |  | Column Break |  |  |  |  |
| `received_by` | Người nhận hàng hoàn | Link | User |  | ✓ |  |
| `received_on` | Thời điểm nhận hàng hoàn | Datetime |  |  | ✓ |  |
| `refund_reference` | Mã giao dịch hoàn tiền | Data |  |  | ✓ |  |
| `refunded_on` | Thời điểm hoàn tiền | Datetime |  |  | ✓ |  |
| `sb_links` | Chứng từ liên kết | Section Break |  |  |  |  |
| `return_delivery_note` | Phiếu nhập hàng hoàn (DN Return) | Link | Delivery Note |  | ✓ |  |
| `return_sales_invoice` | Hóa đơn ghi giảm (Credit Note) | Link | Sales Invoice |  | ✓ |  |
| `refund_payment_entry` | Phiếu chi hoàn tiền (Payment Entry) | Link | Payment Entry |  | ✓ |  |

### Seasonal Event

**Mục đích và logic:** Khai báo sự kiện/mùa vụ, ngày bắt đầu/kết thúc, lặp lại hằng năm và nhóm hàng/tác động dự kiến. Validate ngày kết thúc không trước ngày bắt đầu. Forecasting lấy sự kiện đang hiệu lực để cung cấp ngữ cảnh/điều chỉnh dự báo.

**Định danh:** module `Omni Retail`; loại `DocType thường`; autoname `field:event_name`.

**Code liên quan:** `apps/omni_retail/omni_retail/omni_retail/doctype/seasonal_event/seasonal_event.py; forecasting/data.py: upcoming_events; setup/install.py: ensure_seasonal_events.`

**Quyền khai báo trên DocType:**

| Role | Được phép |
|---|---|
| System Manager | read, write, create, delete, print, email, report, export, share |
| Quản lý kho | read, write, create, delete, print, email, report, export, share |
| Quản lý điểm bán lẻ | read, write, create, print, email, report, export, share |

**Các field:**

| Fieldname | Nhãn | Kiểu | Options/Link tới | Req. | RO | Default |
|---|---|---|---|---:|---:|---|
| `event_name` | Tên sự kiện / mùa vụ | Data |  | ✓ |  |  |
| `event_type` | Loại | Select | Mùa vụ / Lễ tết / Sự kiện mua sắm / Khác |  |  | Sự kiện mua sắm |
| `recurring_yearly` | Lặp lại hằng năm (theo ngày dương lịch) | Check |  |  |  |  |
| `cb1` |  | Column Break |  |  |  |  |
| `from_date` | Từ ngày | Date |  | ✓ |  |  |
| `to_date` | Đến ngày | Date |  | ✓ |  |  |
| `is_active` | Đang áp dụng | Check |  |  |  | 1 |
| `sb1` | Tác động dự kiến | Section Break |  |  |  |  |
| `affected_item_groups` | Dòng sản phẩm bị ảnh hưởng | Small Text |  |  |  |  |
| `impact_note` | Mô tả tác động đến nhu cầu | Small Text |  |  |  |  |

### Transfer Plan

**Mục đích và logic:** Đề xuất điều chuyển từ kho trung tâm về các Retail Store. Tính theo nhu cầu tồn mục tiêu (tốc độ bán × coverage_days + min_stock), thiếu hụt so với actual_qty, điểm ưu tiên kết hợp thiếu hụt 50%, sales velocity 35%, gần kho 15%; khoảng cách dùng Haversine. Nguồn có thể là tồn Batch FIFO hiện có hoặc Batch của một Purchase Receipt đã submit. Submit tạo và submit Stock Entry Material Transfer gắn batch_no/SABB; cancel Transfer Plan hủy Stock Entry liên kết. GPS kho trung tâm và mọi chi nhánh active bắt buộc phải có.

**Định danh:** module `Omni Retail`; loại `DocType thường`; autoname `format:TRF-{YYYY}-{#####}`.

**Code liên quan:** `apps/omni_retail/omni_retail/omni_retail/doctype/transfer_plan/transfer_plan.py: validate, on_submit, on_cancel, haversine_km, build_transfer_rows, create_transfer_plan; test_transfer_plan.py; purchase_receipt.js.`

**Quyền khai báo trên DocType:**

| Role | Được phép |
|---|---|
| System Manager | read, write, create, submit, cancel, delete, print, email, report, export, share |
| Quản lý kho | read, write, create, submit, cancel, delete, print, report, export |

**Các field:**

| Fieldname | Nhãn | Kiểu | Options/Link tới | Req. | RO | Default |
|---|---|---|---|---:|---:|---|
| `posting_date` | Ngày chuyển | Date |  | ✓ |  | Today |
| `central_warehouse` | Kho trung tâm | Link | Warehouse | ✓ |  |  |
| `company` | Công ty | Link | Company | ✓ |  |  |
| `coverage_days` | Số ngày phủ | Int |  |  | ✓ |  |
| `history_from` | Lịch sử bán từ ngày | Date |  |  | ✓ |  |
| `history_to` | Lịch sử bán đến ngày | Date |  |  | ✓ |  |
| `stock_entry` | Phiếu chuyển kho | Link | Stock Entry |  | ✓ |  |
| `items` | Đề xuất chuyển hàng | Table | Transfer Plan Item | ✓ |  |  |
| `source_purchase_receipt` |  | Link | Purchase Receipt |  | ✓ |  |

### Transfer Plan Item

**Mục đích và logic:** Bảng con từng đề xuất SKU–chi nhánh nhận; giữ kho xuất/nhận, tồn hiện tại, tồn mục tiêu, đề xuất, lượng chuyển được duyệt/thực tế, Batch, km, điểm ưu tiên và giải thích. Số lượng trong tất cả dòng phải nằm trong tồn khả dụng nguồn/lô khi submit.

**Định danh:** module `Omni Retail`; loại `Child Table`; autoname `Frappe mặc định`.

**Code liên quan:** `transfer_plan_item.json; sinh bởi build_transfer_rows() và trở thành dòng Stock Entry khi submit cha.`

**Các field:**

| Fieldname | Nhãn | Kiểu | Options/Link tới | Req. | RO | Default |
|---|---|---|---|---:|---:|---|
| `item_code` | Sản phẩm | Link | Item | ✓ |  |  |
| `from_warehouse` | Kho xuất | Link | Warehouse | ✓ | ✓ |  |
| `to_warehouse` | Kho nhận | Link | Warehouse | ✓ | ✓ |  |
| `current_qty` | Tồn hiện tại | Float |  |  | ✓ |  |
| `target_qty` | Tồn mục tiêu | Float |  |  | ✓ |  |
| `suggested_qty` | SL đề xuất | Float |  |  | ✓ |  |
| `transfer_qty` | SL chuyển thực tế | Float |  | ✓ |  |  |
| `batch_no` |  | Link | Batch |  | ✓ |  |
| `distance_km` |  | Float |  |  | ✓ |  |
| `priority_score` |  | Float |  |  | ✓ |  |
| `allocation_reason` |  | Small Text |  |  | ✓ |  |

## 4. Các field app bổ sung vào DocType ERPNext chuẩn

Được tạo/cập nhật idempotent bởi `apps/omni_retail/omni_retail/setup/install.py:ensure_custom_fields()`; dữ liệu nằm ngay trên DocType chuẩn ERPNext.

| DocType chuẩn | Field | Ý nghĩa |
|---|---|---|
| Sales Order | `omni_is_online`, `omni_status`, `omni_delivery_method`, `omni_pickup_store`, `omni_assigned_store`, `omni_routing_reason` | Kênh online, state machine, giao tận nhà/nhận tại POS, chi nhánh xử lý và lý do điều phối. |
| Sales Order | `omni_payment_method`, `omni_payment_confirmed`, `omni_payos_order_code`, `omni_payos_checkout_url`, `omni_payos_qr_code`, `omni_payment_reference` | Phương thức/trạng thái thanh toán và dữ liệu đối soát PayOS/chuyển khoản. |
| Sales Order | `omni_shipper`, `omni_delivery_attempts`, `omni_delivery_failures`, `omni_ready_at`, `omni_delivered_at`, `omni_handled_by` | Giao nhận, số lần giao và người xử lý. |
| Sales Order | `omni_refund_required`, `omni_delivery_note`, `omni_sales_invoice`, `omni_return_sales_invoice`, `omni_cod_remittance`, `omni_cod_remitted` | Liên kết chứng từ bán/giao/hoàn tiền và cờ COD. |
| Quotation | `omni_delivery_method`, `omni_pickup_store`, `omni_payment_method` | Mang lựa chọn nhận hàng/thanh toán từ báo giá. |
| Supplier | `omni_order_email` | Email nhận PO. |
| Item | `omni_moq_step`, `omni_min_stock` | Bội số đóng gói nhập và tồn an toàn tối thiểu. Mặc định 5. |
| Warehouse | `latitude`, `longitude` | GPS dùng cho định tuyến/điều phối kho. |
| Purchase Order | `omni_purchase_plan` | Liên kết ngược PO về Purchase Plan tạo ra PO. |

## 5. Màn hình, endpoint và job liên quan

- **Desk forms:** Purchase Plan, Transfer Plan, Return Request, COD Remittance, Lot Receipt và Retail Store mở qua tìm kiếm DocType. `Purchase Receipt` có custom button; `Transfer Plan` có script form/list.
- **Omni Dashboard** và POS là Page, không phải DocType. Shipper board và storefront là website routes; chúng đọc/cập nhật Sales Order/Return Request qua API.
- **Scheduler hằng ngày:** `orders.tasks.expire_pickup_orders`, `forecasting.tasks.scheduled_run`, `forecasting.mape.update_expired_plans` khai báo trong `apps/omni_retail/omni_retail/hooks.py`.
- **Thiết lập sau migrate:** `apps/omni_retail/omni_retail/setup/install.py:after_migrate` gọi setup role, custom fields, GPS, shortcuts và Kanban. Tọa độ GPS thực tế cần được kiểm tra/cập nhật nếu địa chỉ chi nhánh đổi.

## 6. Tệp kiểm thử và lưu ý vận hành

- Test tập trung: `cod_remittance/test_cod_remittance.py`, `lot_receipt/test_lot_receipt.py`, `transfer_plan/test_transfer_plan.py`, `forecasting/test_baseline.py`, `stock/test_batch_utils.py`, `page/omni_dashboard/test_omni_dashboard.py`, `orders/test_dispatch.py`, `tests/test_return_request.py`.
- Submit chứng từ có thể ghi sổ kế toán/tồn kho thật. Thử nghiệm nên dùng site/test data và kiểm tra liên kết chứng từ con trước khi cancel; cancel có thể tạo bút toán đảo theo chuẩn ERPNext.
- `Batch` và `Serial and Batch Bundle` là chứng từ chuẩn ERPNext. App gán Batch cho Purchase Receipt và chuyển Batch/SABB qua Stock Entry; không có custom DocType riêng mang tên Batch trong app.
- `Purchase Plan Item`, `Transfer Plan Item`, `COD Remittance Item`, `Lot Receipt Item` là child table, không nên tạo/đọc như chứng từ độc lập ngoài parent.

---

Tài liệu sinh từ source tree `apps/omni_retail/omni_retail/omni_retail/doctype`, `apps/omni_retail/omni_retail/hooks.py`, `apps/omni_retail/omni_retail/setup/install.py`, forecasting và stock module. Cần cập nhật khi schema/controller thay đổi.
