# QA & Solution Architect — kiểm tra site `clothshop.localhost`

Đã chạy `docker compose exec -T backend bench --site clothshop.localhost console` để kiểm tra dữ liệu site. Luồng BORIS được chạy trong transaction rồi rollback; site không còn phiếu trả hàng thử nghiệm.

## 1. Đặt hàng đa kênh, BOPIS và giao hàng

### (A) Cơ chế trong code

- Vòng đời 9 trạng thái của đơn **online** nằm trong [`state_machine.py`](apps/omni_retail/omni_retail/orders/state_machine.py): `Chờ xác nhận → Đang xử lý → Sẵn sàng giao hàng / Sẵn sàng nhận tại điểm bán → Đang giao hàng → Thành công / Thất bại`; đơn giao thất bại có thể được thử lại, còn đơn nhận tại quầy hoàn tất riêng. Có thêm các trạng thái hủy và trả hàng.
- [`checkout.py`](apps/omni_retail/omni_retail/orders/checkout.py) tạo đơn online: giao tận nhà dùng kho trung tâm; nhận tại cửa hàng dùng kho của cửa hàng đã chọn. [`events.py`](apps/omni_retail/omni_retail/orders/events.py) đặt trạng thái mặc định, kho hàng và bật `reserve_stock` khi ERPNext Stock Reservation được bật.
- Shipper xem đơn và thao tác trong [`api.py`](apps/omni_retail/omni_retail/orders/api.py): `shipper_board()` liệt kê đơn có thể nhận/đang giao; `shipper_action()` ánh xạ nhận đơn, giao thành công và giao thất bại vào state machine. Hoàn tất `DONE` còn tạo Delivery Note, Sales Invoice và ghi nhận COD hoặc Payment Entry qua [`actions.py`](apps/omni_retail/omni_retail/orders/actions.py).
- Job `expire_pickup_orders()` trong [`tasks.py`](apps/omni_retail/omni_retail/orders/tasks.py) hủy đơn `Sẵn sàng nhận tại điểm bán` đã quá số ngày cấu hình. Job được đăng ký chạy hàng ngày trong [`hooks.py`](apps/omni_retail/omni_retail/hooks.py).
- `POS Invoice` là luồng bán tại quầy riêng, không chạy qua 9 trạng thái `omni_status` của Sales Order online.

### (B) Kết quả trên site

- Có 7 Sales Order online đã submit. Order log thể hiện các đường đi gồm đơn còn `Chờ xác nhận`, đơn `Đang xử lý`, BOPIS tới `Sẵn sàng nhận tại điểm bán`, và ba đơn giao tận nhà đã đi đủ tới `Thành công`.
- Có 10 Stock Reservation Entry: hai đơn BOPIS/COD còn `Reserved` ở Quận 1; các đơn khác có reservation ở kho trung tâm hoặc đã `Delivered`.
- `expire_pickup_orders` có lịch chạy Daily; lần chạy gần nhất là 2026-12-11 00:00. Đơn nhận hàng quá hạn tại thời điểm kiểm tra: **không có**. Vì vậy chưa có đơn đủ điều kiện để kiểm chứng thực tế thao tác hủy.
- Bảng shipper hiện có ba đơn trong lịch sử `Thành công`, không có đơn `available` hoặc `mine` để nhận mới.

### (C) Cảnh báo

- Chưa kiểm chứng việc job thực sự hủy một đơn quá hạn vì dữ liệu không có đơn quá hạn.
- Chưa thể thử thao tác nhận đơn mới trên site vì bảng shipper không có đơn khả dụng. Dữ liệu lịch sử xác nhận đã có các đơn đi hết đường giao thành công.
- “Bán tại POS” không xuất hiện trong state machine online; doanh thu POS được theo dõi qua `POS Invoice` riêng.

## 2. Dự báo, nhập lô và điều chuyển kho

### (A) Cơ chế trong code

- [`planner.py`](apps/omni_retail/omni_retail/forecasting/planner.py) tạo dự báo thống kê, dùng doanh số lịch sử, hệ số mùa vụ, tồn kho và hàng đang về. Nếu bật AI và có API key, `ai_adjust()` gọi OpenRouter; sau đó `run()` lập Purchase Plan.
- `PurchasePlan.approve_and_create_pos()` trong [`purchase_plan.py`](apps/omni_retail/omni_retail/omni_retail/doctype/purchase_plan/purchase_plan.py) tạo Purchase Order nháp theo nhà cung cấp và đặt kho nhận là kho trung tâm; các bước gửi NCC nằm trong `send_to_suppliers()`.
- [`transfer_plan.py`](apps/omni_retail/omni_retail/omni_retail/doctype/transfer_plan/transfer_plan.py) tính mục tiêu theo công thức: `mục tiêu tồn = số bán POS trong kỳ / số ngày lịch sử × số ngày phủ`; `lượng đề xuất = max(mục tiêu tồn - tồn hiện tại, 0)`, giới hạn bởi tồn kho trung tâm còn lại. Submit Transfer Plan tạo Stock Entry `Material Transfer`.
- Phép tính dùng tồn `Bin.actual_qty`, doanh số POS theo SKU/kho và cấu hình `history_weeks`/`cover_days`. Công thức không đưa mức tồn an toàn, tồn tối thiểu, đơn online, hoặc hàng đang về vào phép tính điều chuyển.

### (B) Kết quả trên site

- Có 3 Purchase Plan đang `Chờ duyệt`, mỗi plan có 39 dòng và tổng đề xuất 456.870.000₫. Cả ba đều ghi `ai_used = 0`; lý do là **chưa cấu hình OpenRouter API key**. Các kế hoạch hiện tại dùng dự báo thống kê.
- Có 6 Purchase Receipt đã submit vào `Kho trung tâm - CS`, cùng 256 Batch. ERPNext lưu lô qua Serial and Batch Bundle; kiểm tra liên kết xác nhận 256 Batch đi với Purchase Receipt đã submit.
- Có đủ ba Retail Store: Quận 1, Hải Châu, Cầu Giấy.
- Đã gọi `create_transfer_plan()` bằng tài khoản kho trên dữ liệu thật. Không tạo được plan: code trả lỗi **“Tồn kho các điểm bán đã đạt tồn mục tiêu trong kỳ này.”** Site có doanh số POS trong kỳ ở Hải Châu và Quận 1, nhưng dữ liệu tồn hiện có không sinh dòng đề xuất. Không có chứng từ thử nghiệm được lưu.

### (C) Cảnh báo

- Demo điều chuyển hiện bị chặn bởi dữ liệu tồn: không có số lượng nào được đề xuất để chuyển.
- Dự báo AI chưa chạy; cần cấu hình OpenRouter key nếu buổi demo yêu cầu trình bày phần AI. Dự báo thống kê vẫn tạo ra Purchase Plan.
- Công thức Transfer Plan không áp dụng safety stock/minimum và chỉ lấy doanh số POS. Kết quả có thể bỏ sót nhu cầu online hoặc mức tồn sàn của cửa hàng.

## 3. Phân đơn online về cửa hàng

### (A) Cơ chế trong code

- Khi checkout, giao tận nhà gắn kho trung tâm; BOPIS dùng kho cửa hàng khách chọn. Đây là kho mặc định ban đầu, không phải phân tuyến cuối cùng cho mọi đơn.
- [`dispatch.py`](apps/omni_retail/omni_retail/orders/dispatch.py) có `suggest_store_for_order()`, `assign_order_to_store()` và `auto_route_pending_orders()`. Thuật toán xếp cửa hàng theo đủ hàng, khu vực, khoảng cách nếu có tọa độ, rồi số đơn đang xử lý; có giao diện điều phối trên Omni Dashboard.
- `assign_shipper_to_order()` phân công shipper riêng cho đơn giao tận nhà. Tài khoản điều phối giới hạn cho Quản lý điểm bán lẻ/System Manager.

### (B) Kết quả trên site

- Chức năng phân đơn và giao shipper đã có cả API và UI trong dashboard.
- Site có đơn online đang chờ/đang xử lý chưa phân cửa hàng; các đơn hoàn tất hiện vẫn có `omni_assigned_store` rỗng.
- Bộ dữ liệu hiện tại không có tọa độ khách hàng trong Address được đọc bởi `_extract_customer_location()`. Vì vậy xếp hạng thực tế dựa trên thành phố/quận; Haversine chỉ dùng được khi có tọa độ khách và cửa hàng.

### (C) Cảnh báo

- Không phải chỉ gắn cố định một kho: đã có luồng đề xuất và giao diện điều phối. Tuy vậy, tự động điều phối chỉ gán khi có chi nhánh đủ 100% hàng; nếu không, đơn bị bỏ qua để xử lý thủ công.
- Dù `rank_stores()` có hỗ trợ khoảng cách GPS, phần trích vị trí khách hiện không lấy latitude/longitude, nên tiêu chí khoảng cách chính xác chưa hoạt động với Address hiện tại.

## 4. Doanh thu theo role và đối soát cuối ngày

### (A) Cơ chế trong code

- Omni Dashboard nằm ở `/app/omni-dashboard`, quyền trang khai báo trong [`omni_dashboard.json`](apps/omni_retail/omni_retail/omni_retail/page/omni_dashboard/omni_dashboard.json); hàm `get_dashboard_data()` tự kiểm tra role trong [`omni_dashboard.py`](apps/omni_retail/omni_retail/omni_retail/page/omni_dashboard/omni_dashboard.py).
- Doanh thu hôm nay dùng `frappe.utils.nowdate()`, cộng `base_net_total` từ Sales Invoice online và POS Invoice đã submit theo `posting_date`. Biểu đồ hiển thị bảy ngày; bảng tách doanh thu POS/Web theo cửa hàng và theo kho của từng dòng hàng.
- `POS Closing Entry` là chứng từ đóng ca POS chuẩn ERPNext; cấu hình quyền POS cho Nhân viên bán hàng và Quản lý cửa hàng nằm trong [`install.py`](apps/omni_retail/omni_retail/setup/install.py).
- Shipper đối soát bằng `COD Remittance`: `create_daily_remittance()` gom đơn COD đã giao của shipper; submit tạo Payment Entry thu tiền mặt và đánh dấu đơn đã nộp. Admin/Quản lý kho/Quản lý điểm bán có Script Report `COD Remittance by Shipper`, ngoài KPI COD đang giữ trên dashboard.

### (B) Kết quả trên site

| Tài khoản | Omni Dashboard | Kết quả gọi dữ liệu |
|---|---|---|
| `admin` / `Administrator` | Được | 1.722.200₫ hôm nay |
| `quanly` | Được | 1.722.200₫ hôm nay |
| `kho` | Được | 1.722.200₫ hôm nay |
| `banhang` | Được | 1.722.200₫ hôm nay |
| `shipper` | Bị chặn | PermissionError |

Ngày kiểm tra là **2026-12-11**. Doanh thu hôm nay **không về 0**: 1.722.200₫ từ Web; POS đóng góp 0₫ hôm nay vì hai POS Invoice hiện có đều mang posting date 2026-12-10.

- Có một `COD Remittance` đã submit: phải nộp 1.722.200₫, thực nộp 1.722.200₫, chênh lệch 0₫. Dashboard COD đang giữ là 0₫.
- Có 3 POS Profile, nhưng site hiện **không có POS Closing Entry**.
- Report `COD Remittance by Shipper` khả dụng với System Manager, Quản lý kho và Quản lý điểm bán. Dashboard không phải màn hình hợp nhất đối soát tiền POS và COD.

### (C) Cảnh báo

- Nhân viên bán hàng và Quản lý kho nhìn thấy KPI/doanh thu toàn hệ thống; code không lọc doanh thu theo cửa hàng được phân quyền. Đây là phạm vi dữ liệu rộng hơn quyền nghiệp vụ tại một chi nhánh.
- Chưa có chứng từ POS Closing Entry thực tế trên site để kiểm chứng đóng ca. Đối soát POS và COD hiện là hai luồng riêng; chưa thấy màn hình tổng hợp một lần cho toàn hệ thống.

## 5. BORIS — trả hàng và hoàn tiền

### (A) Cơ chế trong code

- [`return_request.py`](apps/omni_retail/omni_retail/omni_retail/doctype/return_request/return_request.py): quản lý duyệt `Return Request`, nhận hàng trả ở chi nhánh, rồi xác nhận hoàn tiền.
- Khi nhân viên xác nhận nhận hàng, code chuyển Sales Order sang `RETURNED`; [`actions.py`](apps/omni_retail/omni_retail/orders/actions.py) tạo Delivery Note trả để nhập tồn vào kho nhận, tạo Sales Invoice trả `is_return=1` (Credit Note), đóng Sales Order và đánh dấu cần hoàn tiền.
- `confirm_refund()` tạo Payment Entry loại `Pay`; với tiền mặt BORIS, dùng phương thức tiền mặt cấu hình trong Omni Retail Settings. Đây là bước xác nhận hoàn tiền tách khỏi bước nhận hàng.

### (B) Kết quả chạy thử trên site

Chạy kịch bản BORIS tiền mặt với đơn online đã giao và đã thu tiền `SAL-ORD-2026-00003`:

1. Quản lý duyệt yêu cầu; trạng thái sang `Chờ nhận hàng hoàn`.
2. Nhân viên bán hàng xác nhận nhận hàng; trạng thái sang `Chờ hoàn tiền`.
3. Hệ thống tạo Delivery Note trả, Credit Note và nhập hàng vào kho của chi nhánh nhận.
4. Quản lý xác nhận hoàn tiền mặt; trạng thái sang `Đã hoàn tiền`, tạo Payment Entry loại Pay.
5. Rollback transaction. Các mã chứng từ phát sinh trong transaction thử nghiệm: `RET-2026-00002`, `MAT-DN-2026-00004`, `ACC-SINV-2026-00082`, `ACC-PAY-2026-00082`. Đã xác nhận yêu cầu thử không còn trong DB và đơn trở lại `Thành công`.

### (C) Cảnh báo

- Luồng hoàn trả toàn bộ đã chạy qua chứng từ, không chỉ đổi `omni_status`.
- `Return Request` hiện không có dòng chọn SKU/số lượng trả; thao tác tạo Credit Note và Delivery Note trả dựa trên toàn bộ phiếu giao. Chưa thấy hỗ trợ trả một phần.

## Lỗi / điểm đứt gãy cần ưu tiên trước demo

| Ưu tiên | Điểm cần xử lý | Tác động demo |
|---|---|---|
| **P1** | Không có POS Closing Entry trên site | Chưa thể trình diễn đối soát kết ca POS bằng chứng từ thực tế. |
| **P1** | Transfer Plan không sinh dòng vì tồn cửa hàng đã đạt mục tiêu | Luồng điều chuyển thực tế không thể demo nếu không có dữ liệu thiếu tồn. |
| **P1** | OpenRouter API key chưa cấu hình | Purchase Plan chỉ chạy dự báo thống kê, không trình diễn được AI. |
| **P1** | Không có đơn đang chờ trên Shipper Board | Chưa thể demo shipper nhận đơn trực tiếp với dữ liệu hiện tại. |
| **P1** | Chưa có màn hình đối soát toàn hệ thống hợp nhất POS và COD | Admin phải xem POS Closing Entry và COD Remittance/report riêng. |
| **P2** | Dashboard hiện doanh thu toàn hệ thống cho cả `kho` và `banhang` | Cần xác nhận đây là chủ ý hay cần giới hạn theo chi nhánh trước khi demo nhiều role. |
| **P2** | Vị trí khách chưa đưa tọa độ GPS vào thuật toán điều phối | Gợi ý cửa hàng dựa chủ yếu vào đủ hàng và thành phố/quận, chưa tính khoảng cách chính xác. |
| **P2** | BORIS chưa hỗ trợ số lượng trả từng phần | Chỉ kiểm chứng được trả toàn bộ đơn; demo hoàn trả một phần không được hỗ trợ. |

**Kết luận QA:** dashboard hoạt động và số doanh thu hôm nay có giá trị; quyền `shipper` bị chặn đúng như cấu hình. BORIS tiền mặt chạy trọn luồng và đã rollback sạch. Các luồng rủi ro nhất cho buổi demo là đóng ca POS, tạo đề xuất điều chuyển và giao đơn mới cho shipper vì site hiện chưa có chứng từ/trạng thái phù hợp để diễn trình.
