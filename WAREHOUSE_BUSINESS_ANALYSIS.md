# Phân tích nghiệp vụ phân hệ Quản lý kho — ClothShop

> **Phạm vi và cách đọc:** Báo cáo được lập từ source code hiện có trong `apps/omni_retail`. Các tên chức năng, công thức và quyền bên dưới được đối chiếu với code. Ví dụ số là tình huống minh họa, không phải ảnh chụp tồn kho hiện tại. Các chức năng ERPNext chuẩn được phân biệt với phần ClothShop tùy biến; việc có DocType hoặc quyền truy cập không đồng nghĩa mọi thao tác đã được gắn vào màn hình tùy chỉnh.

## 1. Tóm tắt cho khách hàng

ClothShop chạy một mô hình **một kho trung tâm + kho riêng cho từng cửa hàng**. Kho được cấu hình trong `Omni Retail Settings.central_warehouse`; mỗi `Retail Store` liên kết một Warehouse và POS Profile. Tồn được ghi theo **SKU và Warehouse**, còn giao dịch mua, bán, chuyển và kiểm kê tạo chứng từ ERPNext để cập nhật Bin và Stock Ledger.

Warehouse Hub là giao diện vận hành riêng cho Quản lý kho. Nó gom dự báo mua hàng, nhận PO/nhập nhanh, điều chuyển, hàng khách trả về kho và Purchase Invoice. POS Hub sử dụng kho trên POS Profile của nhân viên để tra tồn khả dụng và xuất kho khi bán. Quản lý cửa hàng gửi yêu cầu bổ sung bằng Material Request.

Một số điểm cần nói chính xác khi demo:

- “AI” điều chỉnh dự báo mua nếu cấu hình AI khả dụng; có phương án nền thống kê khi không có API key hoặc AI lỗi. Ma trận Warehouse Hub lại dùng tốc độ bán 30 ngày, tồn và GPS theo công thức riêng.
- “Kiểm kê nhanh” trên Hub điều chỉnh qua Stock Entry kiểu Material Receipt/Material Issue; đây không phải quy trình Stock Reconciliation chuẩn.
- Báo cáo tồn riêng trong app là Dashboard đọc Bin/SLE. Báo cáo Stock Balance và Stock Ledger là báo cáo chuẩn ERPNext được workspace liên kết.
- Source có luồng Purchase Invoice và thanh toán nhà cung cấp, nhưng phiếu nhập kho và Purchase Invoice là hai nghiệp vụ/chứng từ khác nhau.

## 2. Mô hình kho và luồng tổng thể

### 2.1 Mô hình dữ liệu

| Đối tượng | Vai trò trong ClothShop | Dữ liệu/kết nối quan trọng |
|---|---|---|
| Company | Pháp nhân của giao dịch kho và kế toán | Company trên Warehouse, PO, PR, Stock Entry, POS Invoice |
| Warehouse | Một địa điểm lưu kho ERPNext | Cây Warehouse; kho tổng đọc từ `Omni Retail Settings`; cửa hàng trỏ tới kho cụ thể |
| Retail Store | Hồ sơ cửa hàng nghiệp vụ | `warehouse`, `pos_profile`, `manager`, `is_active`, địa chỉ, tọa độ |
| POS Profile | Cấu hình bán hàng/POS | Chứa Warehouse bán hàng, Company, bảng giá, phương thức thanh toán |
| Bin | Số dư hiện hành theo Item–Warehouse | `actual_qty`, `reserved_qty`, `ordered_qty`, `valuation_rate`, `stock_value` |
| Stock Ledger Entry (SLE) | Lịch sử biến động tồn đã ghi sổ | Nguồn cho báo cáo/lịch sử FIFO; phát sinh từ chứng từ kho đã submit |

Trong cây Warehouse, setup tạo kho trung tâm dưới kho gốc và nhóm “Điểm bán lẻ”; mỗi chi nhánh có Warehouse riêng. Tên thực tế có hậu tố abbreviation Company, ví dụ setup tạo `Kho trung tâm - <abbr>` và kho cửa hàng theo `ClothShop <tên> - <abbr>`. Dữ liệu demo định nghĩa Quận 1, Cầu Giấy, Hải Châu; cấu hình site thực tế có thể khác.

```mermaid
flowchart TD
    Supplier[NCC] --> PO[Purchase Order]
    PO --> PR[Purchase Receipt]
    PR --> Central[(Warehouse trung tâm)]
    Central -->|Material Transfer / Transfer Plan| Store1[(Warehouse cửa hàng 1)]
    Central -->|Material Transfer / Transfer Plan| Store2[(Warehouse cửa hàng 2)]
    Store1 --> POS[POS Invoice, update_stock]
    Store2 --> POS2[POS Invoice, update_stock]
    POS --> Bin[Bin theo SKU và Warehouse]
    POS --> SLE[Stock Ledger Entry]
    PR --> Bin
    PR --> SLE
    Store1 -. yêu cầu .-> MR[Material Request: Material Transfer]
    MR -. xử lý tại Hub .-> Central
```

### 2.2 Tồn kho theo POS

POS Profile quyết định Warehouse của phiên bán. `get_pos_catalog` đọc số thực tế và reserved của kho đó, tính `available_qty = max(0, actual_qty - reserved_qty)`. Khi tạo POS Invoice, code kiểm tra số bán không vượt tồn khả dụng, gắn Warehouse cho từng dòng và tạo chứng từ `POS Invoice` với `update_stock=1`; submit chứng từ làm ERPNext xuất kho và ghi SLE. POS yêu cầu có ca mở (POS Opening Entry); ca đóng dùng POS Closing Entry.

**Hệ quả:** tồn trung tâm không tự động được xem là tồn cửa hàng. Muốn bán tại quầy, hàng cần ở Warehouse của POS Profile. Đơn online là luồng khác, có thể dùng kho trung tâm hoặc kho được điều phối; không nên cộng tồn online và tồn POS của các cửa hàng để thay cho số tồn theo kho.

## 3. Nghiệp vụ đầu-cuối

### 3.1 Lập nhu cầu và mua hàng

1. `get_reorder_suggestions` chạy pipeline forecast: dữ liệu Sales Invoice (loại consolidated POS để tránh đếm trùng) và POS Invoice, lịch sử đến 78 tuần theo cấu hình, tồn khả dụng gộp và lượng đang đặt theo Bin. Hàm `stock_levels()` cộng tồn khả dụng và ordered trên **tất cả Warehouse** theo SKU; đây là góc nhìn tổng mạng lưới, không phải số tồn riêng kho trung tâm.
2. Baseline tính tốc độ bán có trọng số trên tối đa 8 tuần gần nhất; hệ số mùa vụ đối chiếu cùng kỳ năm trước nếu đủ dữ liệu (giới hạn thống kê 0,5–2,5). AI có thể điều chỉnh ở cấp sản phẩm mẫu trong ngưỡng cấu hình; AI xem xét sự kiện mùa vụ và Pricing Rule khuyến mãi. Nếu không có key hoặc gọi AI lỗi, plan vẫn có thể sử dụng baseline và ghi chú lỗi.
3. Công thức nhu cầu cơ bản:

   `Nhu cầu đặt = bán/ngày × (lead time + cover days + safety days) − tồn khả dụng − hàng đang về`.

   Nếu thiếu hàng, số lượng được làm tròn theo MOQ/bội số đặt. Cấu hình mặc định trong Settings: cover 30 ngày, safety 7 ngày, lead time mặc định 7 ngày; trên từng Item có `min_order_qty`, `omni_moq_step`, `omni_min_stock`, supplier/lead time.
4. Kết quả được lưu trong custom `Purchase Plan`, trạng thái Chờ duyệt. Người có quyền duyệt có thể sửa `approved_qty`, nhóm dòng theo NCC và tạo PO nháp. Gửi NCC sẽ submit PO và gửi email kèm PDF nếu tạo được; nếu không có email NCC, ghi trong danh sách `no_email`.
5. Có thể tạo đề xuất thủ công từ Warehouse Hub; đây cũng tạo Purchase Plan Chờ duyệt, không tự tạo PO ngay.

**Ví dụ minh họa:** SKU bán bình quân 2 cái/ngày; lead time 7 ngày, cover 30 ngày, safety 7 ngày; tồn khả dụng 50, PO đang về 20. Nhu cầu = 2×(7+30+7)−50−20 = 26 cái. Nếu bội số đóng gói là 5, lượng đề xuất là 30 cái. Đây là số tham khảo cần người duyệt, không phải lệnh mua tự gửi ngay.

### 3.2 Nhập hàng

Warehouse Hub có hai kiểu nhập:

| Kiểu nhập | Nguồn | Cách ghi nhận |
|---|---|---|
| Theo PO | PO đã submit, còn lượng chưa nhận, dòng nhận ở kho trung tâm | Mở PO, nhập một phần/toàn phần còn lại; kiểm tra mã dòng PO, không cho vượt lượng chưa nhận; tạo và submit Purchase Receipt |
| Nhập nhanh không PO | Chọn NCC, SKU, số lượng và giá; có thể nhập mã lô NCC | Tạo và submit Purchase Receipt tại kho trung tâm. Request ID/idempotency giúp gửi lại request không tạo phiếu trùng |
| Lot Receipt | Desk DocType nhập lô theo mẫu sản phẩm/biến thể | Khi submit tự tạo Purchase Receipt liên kết; dòng phải là SKU hàng tồn/mua được, không phải template, không hỗ trợ serial; kiểm tra UOM nguyên nếu áp dụng |

Với Item `has_batch_no`, hook tạo Batch nếu receipt line chưa có lô; lưu lô NCC và dấu vết các lô ở field tùy chỉnh. Batch thường gắn nguồn Purchase Receipt. Warehouse Hub hiển thị lịch sử PR gần đây và tồn theo lô. Trường hợp cần serial, Lot Receipt chặn và hướng người dùng nhập bằng Purchase Receipt.

Sau nhập kho, Bin và SLE là số liệu tồn có thẩm quyền; Batch balance được tổng hợp từ SLE cùng Serial and Batch Bundle, có hỗ trợ dữ liệu ledger kiểu cũ.

### 3.3 Điều chuyển về cửa hàng

Có hai luồng chính:

1. **Chi nhánh yêu cầu:** Quản lý điểm bán tạo Material Request loại Material Transfer; source mặc định kho trung tâm, đích là kho chi nhánh, ngày cần hàng mặc định sau 2 ngày. Quản lý kho xem yêu cầu trong Hub; `fulfill_material_request` kiểm tra số còn phải giao và tồn khả dụng rồi tạo/submit Stock Entry Material Transfer.
2. **Phân bổ chủ động:** Hub dựng ma trận SKU × cửa hàng từ tồn khả dụng kho trung tâm, tồn cửa hàng, POS sales 30 ngày và tọa độ. Nó ưu tiên thiếu nhiều rồi gần hơn; target theo SKU ít nhất `max(min_stock, ceil(sold_30/2)+min_stock)`. Bấm “Xuất chuyển theo ma trận” tạo Transfer Plan và submit ngay, phát sinh Stock Entry.
3. **Draft Transfer Plan nâng cao:** custom `create_transfer_plan` dùng doanh số theo kho từ POS và đơn online trong lịch sử (mặc định đến 78 tuần), mục tiêu cover days, min stock và khoảng cách. Có thể liên kết Purchase Plan để áp dụng hệ số mùa vụ/AI và giữ lại 15% tại kho trung tâm. UI/DocType hỗ trợ nháp, chỉnh lượng rồi submit; khi submit Transfer Plan tạo Stock Entry. Có thể giới hạn theo Purchase Receipt nguồn và các lô còn tồn của receipt đó.

Với Item theo lô, code chia lô theo thứ tự ngày nhận (FIFO) và gắn batch vào dòng xuất. Kiểm tra tồn khả dụng dùng `actual_qty - reserved_qty`. Hủy Transfer Plan đã submit sẽ hủy Stock Entry liên kết theo code.

### 3.4 Xuất kho và bán POS

- Bán tại cửa hàng: POS Invoice trừ kho POS Profile sau submit. Màn POS cảnh báo/chặn nếu quantity vượt available.
- Giao hàng online: ERPNext Sales Order/Delivery Note và luồng fulfillment online tạo chứng từ xuất theo kho được chọn/điều phối. Phần này liên quan storefront/dispatch, không phải thao tác nhập kho của Warehouse Hub.
- Dashboard tính KPI xuất gồm Stock Entry Material Issue cộng Delivery Note; chuyển kho được thống kê riêng bằng Stock Entry Material Transfer.
- Không thấy một màn “xuất hàng thủ công” tổng quát mới trong Warehouse Hub; thực hiện bằng chứng từ ERPNext hoặc luồng POS/fulfillment.

### 3.5 Kiểm kê và đối soát

Warehouse Hub cho chọn kho trung tâm hoặc Warehouse của Retail Store đang hoạt động, tìm Item tồn kho không phải template/serial, xem actual/reserved và batch. Nhân viên nhập số đếm và lý do.

- Nếu số đếm khác hệ thống, API kiểm tra bin/batch, UOM yêu cầu số nguyên, kiểm tra batch thuộc đúng SKU, bảo vệ khỏi dữ liệu tồn cũ bằng `expected_qty`; ghi tăng bằng Stock Entry Material Receipt, ghi giảm bằng Material Issue.
- Item theo lô có thể đếm tổng SKU hoặc từng lô. Giảm không chỉ rõ batch sẽ phân bổ FIFO. Tăng yêu cầu có valuation rate hợp lệ.
- Nếu không có chênh lệch, không tạo chứng từ.
- Đây là **điều chỉnh nhanh bằng Stock Entry**, khác Stock Reconciliation (ERPNext chuẩn). Dashboard có thể đọc Stock Reconciliation đã submit và Stock Entry có remarks “Kiểm kê” để trình bày chênh lệch.

Khuyến nghị dùng Stock Reconciliation chuẩn cho kiểm kê tổng kỳ, điều chỉnh nhiều SKU hoặc cần kiểm soát chặt theo posting date và giá trị chênh lệch; Hub quick audit hợp kiểm tra nhanh theo Item/kho.

### 3.6 Hàng khách trả, hủy đơn và giao thất bại

Code hiện có **hai luồng sau bán khác nhau**. Hủy đơn chưa giao không phải là “hàng hoàn”; đơn giao thất bại/khách từ chối nhận cũng không phải Return Request trả hàng đã giao.

| Tình huống | Luồng thực tế trong source | Kho đích/stock effect |
|---|---|---|
| Khách yêu cầu hủy khi đơn `Chờ xác nhận` hoặc `Đang xử lý` | Tạo Return Request loại `Hủy đơn hàng`; quản lý duyệt, chuyển Sales Order sang Cancelled. Không có shipper đi lấy hàng. Nếu đơn đã thanh toán chuyển khoản, đặt cờ cần hoàn và tạo Payment Entry Pay khi quản lý xác nhận refund | Không tạo phiếu hàng trả; nếu chưa có Delivery Note thì hủy Sales Order, không nhập lại tồn |
| Khách yêu cầu hủy sau khi đơn đã sẵn sàng/đang giao | Storefront validator chỉ cho tạo yêu cầu hủy ở Pending/Processing. State machine có một số chuyển READY/FAILED → CANCELLED cho staff/system, nhưng đây không phải nhánh customer cancel chuẩn | Cần vận hành như dừng giao/return-to-origin; không nên dùng nhánh cancel trước dispatch |
| Khách trả sau khi đã nhận, chọn BORIS | Return Request lưu `return_store`; `validate` ánh xạ `return_warehouse` sang Warehouse của cửa hàng. POS Hub có luồng nhận BORIS ngay tại quầy: tạo Return Request, xác nhận nhận hàng và hoàn tiền tiền mặt qua Payment Entry | Delivery Note Return ghi vào Warehouse của cửa hàng được chọn; Credit Note ghi giảm doanh thu/công nợ. Đây là đường phù hợp khi hàng thực sự được bàn giao tại cửa hàng |
| Khách trả sau khi đã nhận, chọn gửi vận chuyển về kho | `validate` gán `return_warehouse` là `Omni Retail Settings.central_warehouse`; quản lý duyệt → chờ shipper → shipper nhận việc → tải ảnh bằng chứng → action `delivered_to_warehouse` chuyển request sang Chờ nhận hàng hoàn. Warehouse Hub mới xác nhận nhận và gọi `confirm_goods_received` | Trước khi kho xác nhận: chưa có phiếu hàng trả và chưa nhập lại tồn. Khi xác nhận: Delivery Note Return nhập vào kho trung tâm, Credit Note được tạo; request sang Chờ hoàn tiền |
| GHN báo giao thất bại/khách từ chối hoặc vận đơn đang hoàn | `ghn._apply_ghn_status` gom nhiều trạng thái (`delivery_fail`, `return_transporting`, `returned`, `cancel`, `damage`...) về `FAILED`; đơn giữ Delivery Note gốc mở. Warehouse Hub liệt kê đơn thất bại/hủy còn lượng giao chưa hoàn; nhân viên xác nhận nhận tại kho nguồn mới lập Delivery Note Return | Callback không tự tăng tồn. Ghi nhận vật lý tạo phiếu trả theo Warehouse trên Delivery Note gốc; không đi qua Return Request hay tạo Credit Note vì đơn chưa giao thành công |

**Kết luận về “shipper nhận hoàn về kho tổng hay điểm POS”:** với Return Request của đơn đã giao thành công, code phân luồng rõ: khách tự mang trả thì nhập về kho của POS/cửa hàng khách chọn; shipper lấy hàng hoàn thì đích cấu hình là kho tổng, không phải POS. Tuy nhiên nút bàn giao của Shipper chỉ đổi trạng thái và tải bằng chứng; hàng chỉ được ghi nhận tồn sau khi kho tổng xác nhận trong Warehouse Hub. Với kiện GHN giao thất bại/khách từ chối, code hiện không điều phối về kho tổng; nó tự nhập lại theo Warehouse của Delivery Note gốc, có thể là kho chi nhánh hoặc trung tâm.

```mermaid
stateDiagram-v2
    [*] --> ChoDuyet: Khách gửi Return Request
    ChoDuyet --> DaHuy: Hủy trước khi giao / quản lý duyệt
    ChoDuyet --> ChoNhanTaiPOS: Trả BORIS, quản lý duyệt
    ChoDuyet --> ChoShipper: Trả sau giao, chọn gửi về kho
    ChoNhanTaiPOS --> DaNhanTaiPOS: POS xác nhận hàng thực tế
    ChoShipper --> ShipperDangLay: Shipper nhận yêu cầu
    ShipperDangLay --> ChoKhoXacNhan: Có ảnh bàn giao về kho tổng
    ChoKhoXacNhan --> ChoHoanTien: Kho xác nhận hàng và ghi Delivery Note Return + Credit Note
    DaNhanTaiPOS --> ChoHoanTien: Ghi Delivery Note Return + Credit Note tại Warehouse cửa hàng
    ChoHoanTien --> DaHoanTien: Quản lý lập Payment Entry Pay
```

#### Đánh giá rủi ro và thiết kế đề xuất

Các trạng thái GHN `return_transporting`/`return_sorting`/`returning`/`return_fail` và `damage` vẫn được gom về `FAILED`, nhưng transition không tự lập Delivery Note Return. Warehouse Hub yêu cầu xác nhận nhận thực tế trước khi tạo phiếu trả kho. Ghi chú xác nhận được lưu ở Delivery Note Return. Quy trình hiện chưa có bước QC chi tiết, lưu ảnh kiện GHN trong Hub hay so sánh số lượng thực nhận từng SKU; nhân viên cần kiểm tra kiện trước khi bấm xác nhận.

Luồng mục tiêu nên thống nhất theo **đích trả và xác nhận vật lý**, không chỉ theo trạng thái carrier:

1. **Hủy trước xuất kho:** chỉ hủy đơn/chứng từ giữ hàng; không tạo phiếu nhập. Nếu có tiền đã thu, hoàn qua Payment Entry và lưu mã giao dịch.
2. **Đơn đã giao, khách trả tại cửa hàng:** khách chọn cửa hàng cụ thể; POS xác nhận SKU/qty và người nhận. Ghi nhận vào Warehouse cửa hàng đó. Hàng chưa qua kiểm tra nên đưa vào khu vực returns/quarantine hoặc trạng thái chờ QC nếu cấu hình kho/ERP cho phép; chỉ chuyển sang hàng bán được sau kiểm tra.
3. **Đơn đã giao, shipper lấy hàng trả:** route mặc định về **kho tổng/khu nhận hàng hoàn**, không tự đưa vào tồn bán được tại POS. Shipper nhận job, lấy kiện, tải ảnh/mã niêm phong; trạng thái là Đang vận chuyển hàng hoàn. Khi kho tổng quét Return Request/AWB và đối chiếu SKU/qty, mới tạo chứng từ nhận hàng vào returns/quarantine warehouse. Sau QC, chuyển hàng đạt về central sellable stock hoặc lập chuyển kho; hàng lỗi/hỏng vào damaged/scrap flow.
4. **Giao thất bại hoặc khách từ chối nhận khi chưa hoàn tất giao:** không dùng Return Request của khách đã nhận. Giữ trạng thái `FAILED`/`Đang hoàn về nguồn` nhưng chưa tăng tồn. Carrier hoặc shipper báo đã bàn giao kiện; nhân viên tại kho nguồn xác nhận thực nhận và mới lập Delivery Note Return về đúng Warehouse nguồn. Nếu muốn gom mọi kiện về kho tổng, phải có bước chuyển vật lý về trung tâm và chứng từ chuyển kho sau khi xác nhận.
5. **Hoàn tiền:** chỉ thực hiện khi đủ điều kiện thương mại. Với trả hàng, đề xuất mặc định sau khi xác nhận nhận hàng (và QC nếu chính sách yêu cầu); cancellation chưa giao có thể hoàn ngay khi quản lý duyệt. Tách rõ Credit Note (điều chỉnh công nợ/doanh thu) khỏi Payment Entry (dòng tiền trả khách).
6. **Đối soát:** mỗi kiện có Return Request/RMA, đơn gốc, AWB, SKU/qty dự kiến–thực nhận, đích Warehouse, người bàn giao/nhận, ảnh, tình trạng QC, Delivery Note Return, Credit Note, Payment Entry và timestamps. Chênh lệch số lượng phải tạo exception để quản lý xử lý, không tự nhập đủ theo số khách khai.

**Mặc định vận hành trong code:** BORIS → kho của cửa hàng do khách chọn; shipper pickup sau khi khách đã nhận hàng → kho tổng; giao thất bại/khách từ chối trước giao thành công → đơn chờ nhân viên xác nhận nhận thực tế tại Warehouse trên Delivery Note gốc, rồi hệ thống mới lập phiếu trả kho. Đây là thao tác ghi nhận nhập lại tồn, không bao gồm QC hoặc biên bản chênh lệch số lượng.

**Trả hàng nhà cung cấp (inbound supplier return):** Step 5 có thao tác tạo debit note từ Purchase Invoice, chọn dòng/qty trả có kiểm tra không vượt dòng hóa đơn. Đây là Purchase Invoice return/debit note. Không thấy màn Warehouse Hub riêng để tạo Stock Entry trả hàng NCC; việc cập nhật tồn phải theo chứng từ ERPNext/source PI và cấu hình `update_stock`/return liên quan.

## 4. SKU, size, màu và số dư

ERPNext dùng Item template (`has_variants=1`) làm mẫu, rồi tạo Item variant là SKU cụ thể (`variant_of`) với `Item Variant Attribute`. Demo ClothShop dùng thuộc tính “Kích cỡ” và “Màu”, size S/M/L/XL, nhóm màu theo sản phẩm. Ví dụ:

| Mẫu | Thuộc tính | SKU ví dụ |
|---|---|---|
| ATN01 — Áo thun cotton basic | Đen/Trắng × S/M/L/XL | SKU biến thể của ATN01, tên dạng `Áo thun cotton basic - Đen - M` |
| QJN01 — Quần jeans slim fit | Xanh navy/Đen × S/M/L/XL | Từng size-màu có mã Item riêng |

Demo tạo 16 mẫu; mỗi mẫu có 2 màu × 4 size, tổng 128 biến thể. Đây là cấu hình seed demo, không bắt buộc mọi dữ liệu thật phải có đúng 16 mẫu/128 SKU.

Item variant, không phải template cha, được dùng cho tồn, mua, nhận, bán và điều chuyển. POS Hub hiển thị size/màu bằng thuộc tính variant; có thể tìm theo barcode, tên, mã. Mẫu cha giúp gom dự báo theo product family, nhưng tồn kho vẫn tính từng SKU. Không cộng tồn các size để thay thế việc kiểm soát tồn SKU, vì size bán lệch nhau.

`Bin.actual_qty` là số tồn thực; `reserved_qty` là phần đã giữ; POS và đề xuất chuyển thường xét available = max(0, actual − reserved). `ordered_qty` là lượng đang đặt, không phải hàng đã có trong kho. `Stock Ledger Entry` là dòng biến động, không phải số dư snapshot; số dư được tổng hợp theo item/warehouse và giao dịch.

## 5. Doctype ERPNext và tùy chỉnh

| Doctype | Mặc định ERPNext | Vai trò trong ClothShop |
|---|---|---|
| Item | Có | Mẫu/variant, cờ stock/sales/purchase, UOM, batch/serial, supplier, rate, lead time; thêm custom `omni_min_stock`, `omni_moq_step` |
| Warehouse | Có | Kho vật lý/logic gắn Company; custom GPS lat/long; phân cấp kho tổng/nhóm cửa hàng/kho cửa hàng |
| Purchase Order | Có | Đơn mua NCC; PO submit là nguồn cho nhập nhận từng phần; custom link Purchase Plan |
| Purchase Receipt | Có | Xác nhận hàng đã nhận; submit cập nhật stock ledger/kho; custom supplier lot và request id/payload để hỗ trợ Hub |
| Purchase Invoice | Có | Công nợ NCC, thanh toán, debit note; không tự đồng nghĩa đã nhận hàng. Checkbox `update_stock` của ERPNext có thể làm PI tác động tồn theo cấu hình/chứng từ |
| Stock Entry | Có | Material Receipt/Issue/Transfer; dùng cho điều chuyển, fulfillment, quick audit |
| Stock Reconciliation | Có | Chứng từ chuẩn ERPNext để khai báo số lượng thực tế và điều chỉnh chênh lệch; được cấp quyền và dashboard đọc, nhưng Hub quick audit không tạo chứng từ này |
| Stock Ledger Entry | Có | Ledger vật tư phát sinh từ chứng từ; dùng bởi báo cáo Stock Ledger, in/out dashboard và batch balances |
| Bin | Có | Snapshot tồn/đặt trước/giá trị theo item–warehouse |
| Batch / Serial and Batch Bundle | Có | Theo dõi lô/serial; ClothShop gắn batch receipt và phân bổ FIFO |
| Material Request | Có | Yêu cầu điều chuyển từ chi nhánh tới kho tổng |
| POS Invoice / POS Opening Entry / POS Closing Entry | Có | Bán tại quầy, xuất tồn, quản lý ca |
| Purchase Plan, Purchase Plan Item | Custom app | Kế hoạch dự báo, kiểm duyệt, sinh PO theo NCC |
| Transfer Plan, Transfer Plan Item | Custom app | Đề xuất và ghi nhận điều chuyển; submit sinh Stock Entry |
| Lot Receipt, Lot Receipt Item | Custom app | Nhập hàng theo lô/mẫu và tự sinh Purchase Receipt |
| Retail Store, Omni Retail Settings | Custom app | Cửa hàng–kho–POS mapping và cấu hình trung tâm/dự báo |
| Return Request, Return Request Item | Custom app | Quản lý yêu cầu trả/hủy, nhận hàng hoàn và refund workflow |

**Giải thích thuật ngữ:**

- **SKU:** mã Item cụ thể có thể tồn riêng (thường một tổ hợp mẫu–size–màu).
- **Actual stock:** tồn đã ghi sổ tại kho; **available stock:** actual trừ phần reserved.
- **PO:** Purchase Order, cam kết/đơn đặt NCC; chưa phải hàng đã nhập.
- **PR:** Purchase Receipt, chứng từ xác nhận đã nhận hàng vào kho.
- **PI:** Purchase Invoice, hóa đơn/công nợ NCC; có thể nhận hàng trước hóa đơn.
- **Material Transfer:** Stock Entry chuyển cùng số lượng từ kho nguồn sang kho đích.
- **FIFO:** ưu tiên lô nhập trước khi xuất; code sắp lô theo received_on.
- **SLE:** Stock Ledger Entry, từng dòng tăng/giảm tồn sau giao dịch; không sửa số dư trực tiếp.
- **MOQ / MOQ step:** số lượng tối thiểu/quy cách bội số nhà cung cấp.
- **MAPE:** sai số phần trăm tuyệt đối trung bình dùng để so sánh độ chính xác forecast baseline/AI nếu có dữ liệu.

## 6. Warehouse Hub, dashboard, báo cáo và cảnh báo

### 6.1 Warehouse Hub (`/warehouse-hub`)

| Khu vực | Dữ liệu/chức năng chính |
|---|---|
| Tổng quan | Count Item, Batch, Purchase Plan/Order/Receipt, Transfer Plan, Stock Entry, Warehouse, Bin, Seasonal Event; badge PO chờ nhận, MR, hàng trả, plan và PI/PR |
| Bước 1 — Nhập hàng | Đề xuất mua, Purchase Plan gần đây, đề xuất thủ công |
| Bước 2 — Nhận hàng | PO nhận một phần hoặc nhập nhanh; PR gần đây; tồn Batch và truy nguyên lô NCC |
| Bước 3 — Điều chuyển | MR từ cửa hàng, ma trận phân bổ theo tồn/bán/GPS, lịch sử Transfer Plan/Stock Entry; tạo draft hoặc ghi sổ trực tiếp |
| Bước 4 — Kiểm kê/hoàn hàng | Quick audit theo kho/SKU/batch; hàng khách trả gửi về trung tâm cần xác nhận |
| Bước 5 — Hóa đơn mua | Phiếu PR chưa billed đủ, PO chưa billed đủ, danh sách PI, trạng thái công nợ, tạo/thanh toán/hủy/return PI và xem chi tiết ledger/payment |

Purchase Invoice workflow có lọc trạng thái/NCC/tìm kiếm, KPI unpaid/overdue/draft/paid. `get_purchase_invoices_hub` giới hạn danh sách PR/PO/PI để giao diện nhẹ (lần lượt 40/30/120) và trả danh mục Item tối đa 300.

### 6.2 Dashboard Quản lý kho

`get_warehouse_dashboard` nhận khoảng ngày, Warehouse, Item, tìm kiếm, filter alert và pagination. Dashboard gồm tồn/giá trị theo Warehouse; SKU hết/sắp hết/tồn lâu/đề xuất reorder; số phiếu PR, issue (Stock Entry Material Issue + Delivery Note), transfer; biểu đồ in/out/ending từ SLE; PO; yêu cầu điều chuyển; kiểm kê từ Stock Reconciliation và Stock Entry có remarks kiểm kê.

Ngưỡng cảnh báo trong snapshot:

| Mã | Quy tắc theo code |
|---|---|
| Hết hàng | `actual_qty <= 0` |
| Sắp hết | `0 < actual_qty <= max(1, omni_min_stock hoặc 5)` |
| Tồn lâu | Có tồn và số ngày từ lần xuất gần nhất (nếu có, nếu không lấy lần nhập) ≥ 30 |
| Reorder | SKU xuất hiện trong đề xuất mua ở kho trung tâm |

ERPNext Stock Balance và Stock Ledger là báo cáo chuẩn; workspace app có shortcut đến Stock Balance, Warehouse, Stock Ledger. Trong custom report folder của app chỉ thấy report COD, không thấy một Query/Script Report kho riêng.

### 6.3 Đề xuất mua hàng “AI”

Đây là **hệ trợ giúp quyết định**, không phải tự động mua hàng. Baseline thuần thống kê luôn được xây; AI (OpenRouter, model cấu hình mặc định `deepseek/deepseek-chat`) điều chỉnh hệ số theo product template, clamp trong min/max factor. Planner xem lịch sử bán, seasonal factor, sự kiện Seasonal Event, Pricing Rule khuyến mãi, tồn, on-order, lead time, cover/safety, MOQ; lưu plan cùng model, AI used, MAPE và lỗi gọi AI. Quản lý duyệt qty, PO được tạo theo NCC.

Lưu ý nghiệp vụ: forecast gom template để tính yếu tố mùa vụ nhưng lượng mua và số tồn tính theo SKU. Cần rà soát size-curve, pack multiple, lead time thực và chiến dịch mới trước khi duyệt.

## 7. Vai trò và phân quyền

| Vai trò | Công việc kho liên quan theo source | Giới hạn cần lưu ý |
|---|---|---|
| Quản lý kho | Warehouse Hub và Warehouse Dashboard; xem/nhận PR, PO, điều chuyển, kiểm kê, đọc PI và supplier; duyệt Purchase Plan/Transfer Plan | Hub API `_require_warehouse_access` cho Quản lý kho/System Manager; phần lớn quy trình quản lý toàn chuỗi |
| Quản lý điểm bán lẻ | Tạo Material Request cho cửa hàng trong phạm vi; POS quản lý/ca; quyền đọc và sửa Retail Store/Purchase Plan/PO theo grants | Scope dùng User Permission; nếu không có, suy ra `Retail Store.manager`; yêu cầu chỉ được tạo cho cửa hàng thuộc scope |
| Nhân viên bán hàng | POS theo POS Profile được gán, tra tồn, bán, ca; một số quy trình BORIS tại quầy; đọc Item/Bin/Retail Store/POS Profile | Giao diện liệt kê profile gán cho user, nhưng `_resolve_pos_profile` fallback về profile đầu tiên nếu thiếu mapping và chấp nhận tên profile truyền vào nếu tồn tại; cần quản trị kiểm tra mapping/user permission thực tế |
| System Manager/Administrator | Toàn quyền quản trị và vận hành; API quản lý kho cho phép | Nên dùng vai trò vận hành riêng cho thao tác hàng ngày |
| Shipper | Nhận/lấy hàng hoàn theo board/action trong luồng trả | Không có quyền quản lý tồn kho tổng; bàn giao không tự thay thao tác xác nhận nhận hàng của kho |

Setup cấp quyền cho Quản lý kho trên Purchase Order, Lot Receipt, Purchase Receipt, Transfer Plan, Stock Entry, Material Request, Stock Reconciliation, Batch, Warehouse, Item, Bin, Purchase Plan và Stock Ledger Entry. Dashboard warehouse hiện yêu cầu role Quản lý kho/System Manager; không dùng scope cửa hàng như dashboard của quản lý cửa hàng/nhân viên bán hàng.

## 8. Chuẩn ERPNext, tùy biến, và phần chưa thấy trong code

| Phân loại | Ví dụ |
|---|---|
| ERPNext mặc định được tái sử dụng | Item/variant, Warehouse, PO/PR/PI, Material Request, Stock Entry, Stock Reconciliation, Bin/SLE, Batch, POS Invoice, Stock Balance/Stock Ledger |
| ClothShop tùy biến | Warehouse Hub API/UI, Retail Store ↔ Warehouse ↔ POS Profile, forecast/Purchase Plan, Transfer Plan, Lot Receipt, nhập nhanh với request ID, quick audit qua Stock Entry, phân bổ batch FIFO, Return Request, dashboard và ngưỡng custom |
| Chưa thấy triển khai/không nên cam kết | WMS bin location/pick-pack-putaway; barcode scan end-to-end nhập/xuất kho; wave picking; serial workflow trên quick audit/Lot Receipt; nhiều cấp duyệt mua với hạn mức tiền; SLA/ASN NCC; tự động tạo PO và gửi không qua duyệt; stock count campaign/variance approval riêng; dashboard KPI chính thức như inventory turnover/aging valuation; tự động đối soát mọi khoản chênh theo lô; audit trail độc lập mọi chỉnh sửa; tách quality/hold/quarantine warehouse workflow |

Các mục “chưa thấy” nghĩa là không tìm thấy luồng tương ứng trong source được phân tích; ERPNext nền có thể cung cấp một phần trong Desk hoặc qua cấu hình khác. Cần xác minh site/customization và chính sách vận hành trước khi coi là cam kết.

**Điểm cần kiểm soát khi triển khai:**

1. Dashboard và snapshot tồn dùng các Warehouse được liên kết; báo cáo Stock Balance/SLE vẫn là nơi đối chiếu chứng từ gốc.
2. Quick audit ghi Material Issue/Receipt, nên người vận hành cần lý do, kiểm tra batch và thẩm quyền trước khi submit; dùng Stock Reconciliation khi cần quy trình kiểm kê chính thức.
3. Dashboard slow-moving suy ra từ ngày xuất gần nhất ở cấp Item–Warehouse, không tính tuổi của từng batch cụ thể.
4. Quick receipt/manual purchase receipt và PO receipt là PR; không tự sinh PI ở cùng bước. Step 5 là bước công nợ riêng.
5. POS source hiện kiểm tra tồn khả dụng trước khi submit. Khi có nhiều checkout đồng thời, ERPNext submit/ledger vẫn là điểm bảo vệ sau cùng; cần kiểm thử tải thực tế tại quầy.
6. Code cấp quyền một số DocType với grants rộng theo role; scope UI/API nghiệp vụ có vai trò quan trọng. Không nên thay role mapping/User Permission chỉ để “sửa nhanh” nếu chưa rà soát.
7. Trong Warehouse Dashboard, tồn/KPI snapshot và biểu đồ SLE có lọc Warehouse; các bộ đếm PR, Material Issue, Delivery Note và Material Transfer trong kỳ được đếm theo toàn site, không lọc theo Warehouse đã chọn. `issue_count` dựa Material Issue + Delivery Note, không đếm riêng POS Invoice dù POS Invoice có thể cập nhật tồn.

## 9. Tình huống demo số liệu

### Tình huống A — PO, nhận từng phần, chuyển cửa hàng và POS

Giả sử PO đặt 100 áo ATN01-Đen-M với giá vốn 85.000đ/cái về kho trung tâm.

1. PO submit: `ordered_qty` tăng; actual stock chưa tăng.
2. NCC giao 60: lập PR nhận 60; trung tâm +60, SLE vào 60. PI có thể đến sau.
3. Warehouse Hub điều chuyển 20 ra Quận 1: Material Transfer; trung tâm 40, Quận 1 20; tổng hai kho vẫn 60.
4. POS Quận 1 bán 3: POS Invoice submit; Quận 1 còn 17; tổng hệ thống còn 57.
5. Nhận 40 còn lại: PR nhận phần còn; tổng hệ thống lên 97, PO 100% received.

Số 97 bỏ qua các giao dịch khác, hàng hỏng, returns và UOM conversion; ví dụ nhằm minh họa nguyên tắc ledger.

### Tình huống B — SKU thiếu tại một chi nhánh

ATN01-Đen-M có tồn trung tâm khả dụng 40, Quận 1 có 2, bán 30 ngày gần nhất 18, tồn tối thiểu 5. Target ma trận Quận 1 = `max(5, ceil(18/2)+5) = 14`, shortage 12. Nếu kho trung tâm có đủ khả dụng và lô, ma trận có thể gợi ý đến 12. Quản lý xem chi nhánh, batch FIFO và lý do trước khi ghi sổ.

### Tình huống C — Kiểm kê lệch

Bin ghi 17, đếm thực tế 15. Quick audit tạo Material Issue 2, remarks ghi SKU/kho/số cũ–mới/lý do; Bin sau submit về 15. Nếu chọn batch, số đếm/điều chỉnh ràng buộc batch. Với đợt kiểm kê tổng, dùng Stock Reconciliation chuẩn thay vì xem quick audit như biên bản kiểm kê nhiều cấp.

## 10. Câu hỏi khách hàng thường gặp

| Câu hỏi | Trả lời |
|---|---|
| Hàng nhập PO xong có bán được ngay không? | Sau khi Purchase Receipt submit vào đúng Warehouse và có tồn khả dụng. PO chỉ ghi lượng đang về, chưa phải tồn thực. |
| Vì sao trung tâm còn hàng mà POS báo hết? | POS đọc kho gắn với POS Profile của cửa hàng. Cần điều chuyển hàng đến đúng kho; tồn trung tâm không cộng tự động vào tồn cửa hàng. |
| Đang về có tính là tồn không? | Không. `ordered_qty` hiển thị hàng đang về; available POS dựa trên actual trừ reserved. |
| Size M hết nhưng size L còn, hệ thống có coi mẫu còn hàng? | Có thể màn sản phẩm gom theo mẫu để chọn màu/size; nghiệp vụ tồn, mua và xuất vẫn là SKU riêng. |
| Có thể nhận thiếu PO không? | Có. Hub nhận từng phần và kiểm tra không vượt số lượng còn nhận; PO vẫn hiện khi còn lượng chưa nhận. |
| Nhập hàng có tự ghi công nợ NCC không? | Không nhất thiết. PR ghi nhận nhận hàng/kho; PI ghi nhận hóa đơn/công nợ. Step 5 hỗ trợ lập PI từ PR/PO hoặc thủ công. |
| Đề xuất AI có tự đặt hàng không? | Không. Hệ thống lập Purchase Plan, người được quyền rà soát/duyệt; sau đó tạo PO theo NCC và có bước gửi NCC. |
| Điều chuyển có làm tăng tổng tồn công ty không? | Không. Material Transfer giảm kho nguồn và tăng kho đích; tổng lượng không đổi, trừ khác biệt UOM/ledger khác. |
| FIFO có được đảm bảo không? | Luồng phân bổ batch của Hub/Transfer Plan sắp theo ngày nhận. Cần bảo đảm Item có batch tracking và receipt/lô được ghi nhận đúng. |
| Có báo cáo tồn theo kho không? | Có Stock Balance chuẩn ERPNext và Dashboard quản lý kho; dùng Stock Ledger để lần theo từng biến động. |
| Kiểm kê nhanh có phải Stock Reconciliation không? | Không. Hub quick audit tạo Stock Entry Material Receipt/Issue. Stock Reconciliation là chứng từ ERPNext riêng cho điều chỉnh kiểm kê chuẩn. |
| Trả hàng khách có nhập lại tồn ngay khi tạo yêu cầu không? | Không. Cần qua duyệt và xác nhận nhận hàng; lúc ghi nhận chứng từ trả mới tác động kho. Hàng gửi shipper chưa đồng nghĩa kho đã nhận. |

## 11. Kịch bản demo nghiệp vụ kho (20–25 phút)

| Thời lượng | Người demo | Thao tác / thông điệp |
|---|---|---|
| 2 phút | Quản lý kho | Mở Warehouse Hub; giải thích kho tổng, ba kho cửa hàng, KPI và nguồn tồn Bin/SLE |
| 4 phút | Quản lý kho | Mở gợi ý mua ATN01/QJN01; chỉ ra lịch sử, tồn, on-order, lead time, MOQ, hệ số baseline/AI; tạo Purchase Plan nháp/chờ duyệt |
| 3 phút | Người duyệt | Chỉnh approved qty/NCC, duyệt tạo PO; nêu rõ PO chưa phải tồn; gửi NCC chỉ khi cấu hình email phù hợp |
| 3 phút | Quản lý kho | Nhận một phần PO vào central, thêm supplier lot; xem PR và lô; mở tồn theo batch |
| 3 phút | Quản lý cửa hàng | Tạo Material Request loại Material Transfer từ Quận 1; giải thích kho nguồn/đích |
| 3 phút | Quản lý kho | Mở MR hoặc matrix; xem tồn/nhu cầu/batch FIFO; tạo/submit Transfer Plan hoặc ghi chuyển qua ma trận |
| 2 phút | Thu ngân | Vào POS Profile Quận 1, kiểm tra tồn khả dụng, bán 1 SKU; mở lại Warehouse Hub/Dashboard thấy xuất kho |
| 2 phút | Quản lý kho | Thực hiện quick audit trên SKU demo (chỉ môi trường demo), nêu Stock Entry và khi nào dùng Stock Reconciliation |
| 2 phút | Quản lý kho | Mở PR chưa bill và Step 5 PI; lập PI nháp/submit theo chính sách, xem outstanding/payment/return option |
| 1 phút | Điều phối | Chỉ luồng khách trả: duyệt → shipper lấy → kho xác nhận nhận → hoàn tiền; nhấn mạnh các trạng thái không đồng nhất |

**Chuẩn bị demo:** site demo có Item variants, kho trung tâm và Retail Store/POS Profile được liên kết; Supplier/Item Price; tồn và batch; một PO nhận một phần; một user cho từng vai trò; ca POS mở được; seasonal events/Purchase Plan nếu muốn trình diễn AI. Không chạy thao tác kiểm kê/hoàn tiền/thanh toán thật trên site production chỉ để minh họa.

## 12. Đề xuất cải tiến

1. Xây biên bản Stock Count riêng: snapshot thời điểm, người đếm, blind count, chênh lệch theo SKU/batch, người duyệt và liên kết Stock Reconciliation.
2. Thêm kiểm soát giới hạn giá trị/qty cho Purchase Plan, approval matrix theo ngân sách và lưu lý do thay đổi forecast/approved qty.
3. Cải thiện phân bổ theo size curve và sell-through từng SKU; hiện seasonal factor gom ở template nhưng tốc độ branch matrix có thể phân bổ cùng SKU dựa trên sales history.
4. Bổ sung tuổi tồn theo batch, expiry date/FEFO khi ngành hàng cần; slow-moving hiện ở item–warehouse và không phải tuổi từng lô.
5. Chuẩn hóa dashboard: phân biệt hàng đang về, actual, reserved, available; định nghĩa tồn âm/stock value/slow-moving và drill-down đến chứng từ.
6. Thêm barcode flow cho nhận, putaway, chuyển, kiểm kê và POS để giảm nhập mã thủ công; xác nhận hỗ trợ serial ở các luồng riêng.
7. Tạo báo cáo vận hành kho bổ sung: aging valuation, stock turn, days of supply, fill rate PO, sai lệch nhận hàng, transfer lead time, shrinkage, return-to-stock.
8. Bổ sung test end-to-end cho PR → PI, batch FIFO ở POS/transfer, đồng thời nhận PO và kiểm kê, phân quyền theo kho, cancel/return và đối soát dashboard với Stock Balance/SLE.

## 13. File source tham chiếu chính

- `apps/omni_retail/omni_retail/warehouse_hub.py` — các API Warehouse Hub và logic receipt/transfer/audit/Purchase Invoice.
- `apps/omni_retail/omni_retail/role_dashboards.py` — Warehouse Dashboard, scope cửa hàng và yêu cầu bổ sung.
- `apps/omni_retail/omni_retail/pos_hub.py` — POS catalog, tồn khả dụng, POS Invoice, BORIS và ca POS.
- `apps/omni_retail/omni_retail/forecasting/{data.py,baseline.py,planner.py}` — dữ liệu, công thức nền, AI và Purchase Plan.
- `apps/omni_retail/omni_retail/omni_retail/doctype/{purchase_plan,transfer_plan,lot_receipt,retail_store,omni_retail_settings,return_request}` — DocType và lifecycle tùy chỉnh.
- `apps/omni_retail/omni_retail/omni_retail/page/omni_dashboard/revenue_analytics.py` — snapshot tồn/cảnh báo dùng bởi dashboard.
- `apps/omni_retail/omni_retail/setup/install.py` và `setup/demo.py` — quyền, custom fields, seed cấu hình và dữ liệu demo.
- `apps/omni_retail/omni_retail/www/warehouse-hub/index.html` và `public/js/warehouse_hub.js` — giao diện Hub.
