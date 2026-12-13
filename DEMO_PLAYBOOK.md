# ClothShop — đánh giá sản phẩm và kịch bản demo

**Ngày kiểm tra:** 10-12-2026  
**Mục tiêu:** demo khách hàng doanh nghiệp, không sửa mã nguồn.  
**Quy ước bằng chứng:** **Đã xác minh runtime** = thao tác/endpoint đọc được trực tiếp trên site; **Đã xác minh mã** = có implementation nhưng chưa chạy nghiệp vụ đầu-cuối; **Chưa xác minh** = không được giới thiệu như chức năng đã hoạt động.

## 1. Kết luận điều hành

ClothShop là site ERPNext/Frappe v15 đang chạy, có app cài `omni_retail` và website bán lẻ tùy biến. Đây không chỉ là mockup: danh mục sản phẩm, lọc thuộc tính, trang biến thể/giá khuyến mãi/tình trạng hàng, dashboard backend, báo cáo COD và kế hoạch dự báo đã có thể kiểm tra trên site.

**Chưa sẵn sàng cho demo bán hàng end-to-end.** Trên giao diện sản phẩm, thao tác **Thêm vào giỏ hàng** gọi API bị **403 – “Function is not whitelisted”**; giỏ vẫn trống và checkout không thể tiếp tục tạo đơn. Đây là blocker P0. Không nên trình diễn như thể khách có thể đặt đơn trực tuyến cho đến khi sửa và kiểm thử lại.

**Những gì đã chứng minh được:**

- Tất cả container ứng dụng, database, Redis, worker, scheduler và Mailpit đang chạy; site cài `frappe 15.126.1`, `erpnext 15.125.0`, `payments`, `webshop`, `omni_retail 0.1.0`.
- `/`, `/shop`, `/checkout`, `/track` trả 200; `/shipper` chuyển khách vãng lai sang đăng nhập. Danh mục live hiển thị 16 sản phẩm; trang Áo khoác bomber có lựa chọn màu/size, giá khuyến mãi, hàng tại ba cửa hàng.
- Dashboard backend chạy được trên dữ liệu site; report COD trả dữ liệu.
- Kế hoạch `KHMH-2026-00003` ở trạng thái **Chờ duyệt**, có `ai_used=1`, model `deepseek/deepseek-chat`, tóm tắt và dòng dự báo đã lưu. Ví dụ `AKH03-M-NVY`: baseline 33.54, AI factor 1.2, forecast 40.24, số lượng gợi ý 22. Đây là bằng chứng về kết quả đã lưu, không phải lần gọi AI mới do buổi kiểm tra thực hiện.
- **48 unit test thuần Python** chạy thành công. Bộ Frappe integration tests chưa chạy được vì site đang tắt `allow_tests`; không tự bật cấu hình đó.

Không tạo đơn, không submit phiếu chuyển kho, không gửi email nhà cung cấp, không gọi thanh toán thật. Mã nguồn không bị thay đổi.

> **Ghi nhận tác vụ có side effect:** Trong lúc khảo sát đã chạy `omni_retail.setup.demo.seed` trên site. Lệnh báo tạo/đồng bộ tài khoản demo, đảm bảo 3 cửa hàng, 16 sản phẩm/128 biến thể, tạo khuyến mãi; tồn kho và lịch sử bán đã có nên được bỏ qua; không có sản phẩm mới được publish trong lượt đó. Đây là dữ liệu demo trong DB đã persist, không phải thao tác chỉ đọc. Không chạy reset/xóa dữ liệu; cần báo chủ site và xác nhận dữ liệu demo trước khi dùng lại.

## 2. Kiến trúc và phạm vi sản phẩm

### Runtime

`docker-compose.yml` dựng Nginx frontend → Frappe backend; MariaDB 10.6 lưu dữ liệu; Redis tách cache và queue; Socket.IO/realtime, worker queue ngắn/dài, scheduler và volume site/log/database. Compose mount source `apps/omni_retail` vào app runtime. OpenRouter được dùng trong mã dự báo; VietQR tạo URL ảnh thanh toán; webhook thanh toán là endpoint riêng. Không có bằng chứng về kết nối marketplace (Shopee/Lazada/social), payment gateway production hoặc HA/multi-node.

### Phần mở rộng `omni_retail`

| Miền | Hành vi trong mã |
|---|---|
| Storefront | Trang chủ, `/shop`, `/product`, lọc theo nhóm/size/màu/giá, chọn biến thể, giá/khuyến mãi và thông tin tồn theo cửa hàng. |
| Online order | Bổ sung trường trên Sales Order, state machine theo nhân viên/shipper/khách, log trạng thái, giao hàng, thanh toán, trả/hủy; checkout hỗ trợ giao tận nơi/nhận cửa hàng và COD/chuyển khoản. |
| Retail operations | DocType Retail Store, Transfer Plan tạo Stock Entry khi submit, COD Remittance và report theo shipper. |
| Demand planning | Lịch sử bán POS + Sales Invoice, forecast thống kê/mùa vụ, AI điều chỉnh qua OpenRouter, đề xuất Purchase Plan; người có quyền kho duyệt và sinh Purchase Order. |
| Dashboard | API tổng hợp doanh thu Web/POS, trạng thái đơn, COD đang giữ, giao hàng, sản phẩm bán/tồn cao. |
| Quyền | Role quản lý cửa hàng, quản lý kho, bán hàng, shipper; hạn chế quyền đọc Customer và chi tiết thẻ đơn shipper. |

GenAI hiện là **hỗ trợ dự báo nhu cầu và giải thích gợi ý nhập hàng**, không thấy chatbot, agent hội thoại hay AI tự động ra quyết định mua hàng. `Purchase Plan` yêu cầu người quản lý duyệt trước khi tạo PO. Dữ liệu gửi cho model theo mã/tên/nhóm hàng, doanh số tổng hợp, tồn, sự kiện và khuyến mãi; mã dự báo không gửi hồ sơ khách hàng trong payload này.

### Ma trận mức độ hoàn thiện

| Chức năng | Mức độ | Bằng chứng / giới hạn demo |
|---|---|---|
| ERPNext/Frappe + app cài trên site | **Đã xác minh runtime** | `bench list-apps`; các service đang chạy. Chỉ các module đang cài/cấu hình mới được giới thiệu, không mặc định nói toàn bộ ERPNext đã triển khai. |
| Catalog, lọc và product detail | **Đã xác minh runtime** | `/shop` hiển thị 16 sản phẩm; filter; trang bomber có biến thể, giá sale và tồn ở Cầu Giấy/Hải Châu/Quận 1. |
| Thêm giỏ hàng | **Lỗi P0** | Click thật gây 403 “Function is not whitelisted”; không thêm sản phẩm. |
| Checkout và đặt đơn mới | **UI có, luồng chưa chạy** | Form checkout hiển thị; giỏ trống; chưa thể xác minh tạo Sales Order từ khách vãng lai do lỗi add-to-cart. |
| Quản lý trạng thái online | **Mã + dữ liệu hiện có; chưa E2E** | State machine cho phép/chặn bước hợp lệ; `bench execute` xác minh bước chờ xác nhận → đang xử lý và quyền khách; có Sales Order online ở nhiều trạng thái. Chưa thực hiện transition làm thay đổi chứng từ. |
| POS và bán đa kênh | **Một phần đã xác minh** | Dashboard query có nhánh Web/POS và dữ liệu cả hai kênh. Chưa chạy POS checkout trên UI trong lần kiểm tra. Không có bằng chứng đồng bộ marketplace. |
| Tồn kho cửa hàng | **Một phần đã xác minh** | Product detail báo còn hàng ở ba cửa hàng; Transfer Plan `TRF-2026-00011` là draft, chưa có Stock Entry. Không nói đã chuyển tồn. |
| COD reconciliation | **Đã xác minh report backend** | Report chạy và trả tổng đã thu/đã nộp/đang giữ. Có dòng shipper `Administrator`, nên dữ liệu demo cần chuẩn hóa trước khi chiếu. |
| Dashboard | **Đã xác minh API; UI chưa E2E** | Backend trả KPI, biểu đồ Web/POS, trạng thái và top SKU. Dữ liệu là demo: doanh thu hôm nay 0; không dùng như KPI kinh doanh thật. |
| Forecast thống kê + GenAI | **Có kết quả đã lưu; chưa chạy mới** | Purchase Plan 00003 có model, summary và AI factor; chưa chủ động gọi provider trong phiên này. |
| Purchase Plan → PO / email NCC | **Implementation có; chưa chạy** | Có bước duyệt, nhóm PO theo nhà cung cấp, gửi email/PDF. Không submit/gửi khi chưa xác nhận Mailpit/email và dữ liệu. |
| VietQR / webhook | **Implementation + test unit; tích hợp thật chưa xác minh** | Có tạo URL VietQR, xác thực webhook bằng key, kiểm tra số tiền/mã đơn/idempotency. Chưa xác minh ngân hàng/provider hoặc webhook ngoài. |
| Shipper portal | **Route có, truy cập yêu cầu đăng nhập** | Khách vãng lai bị redirect; chưa đăng nhập và thao tác giao hàng trên UI. |
| Quyền và user role | **Implementation có; chưa kiểm thử đăng nhập từng role** | Role/protection trong mã; chỉ nên demo với tài khoản riêng đã kiểm tra quyền. |

### UI/UX và dữ liệu

Storefront có nhận diện thương hiệu, điều hướng tiếng Việt, lọc sản phẩm, chọn biến thể, hiển thị giá gốc/giá ưu đãi và chọn nhận hàng/thanh toán. Checkout có form người nhận, COD/VietQR, coupon. Tuy nhiên một giao diện hiển thị không chứng minh luồng hoạt động; hiện lỗi API thêm giỏ khiến luồng mua bị ngắt. Các giá, đơn, doanh số, promo và kế hoạch tại site là dữ liệu demo/seed; không trình bày như số liệu khách hàng thật.

## 3. Lỗi và hạng mục cần xử lý trước demo

| Ưu tiên | Hạng mục | Điều kiện đóng |
|---|---|---|
| **P0** | Sửa API add-to-cart: `storefront.js` gọi `webshop.webshop.shopping_cart.cart.update_cart`; runtime trả 403. Xác minh method tương thích phiên bản Webshop đang cài, guest permission, CSRF và payload. | Test browser guest: chọn SKU → add → giỏ giữ đúng SKU/qty/giá sau reload → đặt đơn tạo Sales Order và log. Không chỉ kiểm tra HTTP 200. |
| **P0** | Kiểm thử luồng mua và fulfill sau sửa | Kiểm tra COD + chuyển khoản, giao tận nơi + pickup, thiếu tồn, coupon, retry/thất bại, quyền từng actor; dùng site clone/dữ liệu có thể reset. |
| **P1** | Frappe test suite hiện bị tắt (`allow_tests`); các test DB/integration chưa có kết quả. | Bật/run chỉ trên môi trường test được phê duyệt; ghi nhận kết quả và tắt lại nếu cần. |
| **P1** | Tài khoản demo dùng mật khẩu chung hard-code trong seeder; Compose cũng có fallback mật khẩu mặc định. | Thay/rotate tài khoản trước demo; không chia sẻ mật khẩu trong deck, chat hoặc màn hình; không dùng `Administrator` cho nghiệp vụ thường. |
| **P1** | Dữ liệu báo cáo không sạch: COD report có shipper `Administrator`; dashboard ghi doanh thu hôm nay bằng 0. | Chốt ngày demo, chuẩn hóa shipper/đơn/thu COD và chọn KPI có dữ liệu; không sửa/xóa chứng từ nếu chưa được chủ dữ liệu duyệt. |
| **P1** | `ONBOARDING.md` tự mô tả workspace chỉ có Compose/.env và không có source, nhưng repo hiện có app source đầy đủ và site đang chạy. | Cập nhật tài liệu onboarding riêng sau khi được duyệt; đừng dùng tài liệu hiện tại để giới thiệu kiến trúc. |
| **P1** | Chưa xác minh OpenRouter key/quota/timeout, VietQR account, webhook, email/PDF và Mailpit end-to-end. | Kiểm thử với credentials demo; xác nhận nhà cung cấp/model, dữ liệu gửi đi và đầu nhận mail trước ngày trình diễn. |
| **P2** | Chưa kiểm thử role-based UI trên các user demo và các trang Desk. | Đăng nhập role manager/sales/warehouse/shipper, kiểm tra đúng màn hình và chỉ xem đúng phạm vi dữ liệu. |

## 4. Tình huống kinh doanh và dữ liệu mẫu

**Tình huống:** ClothShop chuẩn bị mùa lạnh tháng 12. Khách đặt bomber màu navy size L qua web; chọn giao tận nơi và COD. Nhân viên xử lý, kho xuất hàng, shipper giao; quản lý theo dõi doanh thu và tiền COD, sau đó xem AI gợi ý bổ sung hàng áo khoác.

| Dữ liệu | Giá trị demo |
|---|---|
| Công ty | ClothShop, VND, múi giờ Asia/Ho_Chi_Minh. |
| Cửa hàng | ClothShop Cầu Giấy, Hải Châu, Quận 1. |
| SKU | Sản phẩm `AKH01` (Áo khoác bomber), biến thể ví dụ `AKH01-L-NVY`. Trang live mặc định hiển thị navy/L; tồn báo còn ở ba điểm bán. Kiểm tra lại tồn kho trung tâm trước khi chọn giao tận nơi. |
| Giá/khuyến mãi | Giá hiển thị trước giảm 528.000đ; giá web 475.200đ theo promo giảm 10%. Không áp coupon `CHAOMUNG` cho giỏ 1 món vì coupon yêu cầu đạt ngưỡng tối thiểu. |
| Khách hư cấu | Nguyễn Minh Anh, `minhanh@example.test`, `0901234567`; địa chỉ demo tại TP. Hồ Chí Minh. Không dùng dữ liệu khách thật. |
| Nhận hàng/thu tiền | Giao tại nhà + COD để minh họa giao hàng và COD. Nếu kho giao không đủ, đổi sang pickup ở cửa hàng được báo còn hàng. |
| Kế hoạch AI có sẵn | `KHMH-2026-00003`, trạng thái Chờ duyệt; dùng để minh họa kết quả đã lưu, không bấm chạy mới trong kịch bản mặc định. |

**Kỳ vọng sau khi blocker được sửa:** cart thể hiện đúng biến thể và giá; checkout tạo Sales Order online ở trạng thái chờ xác nhận; audit log có sự kiện đặt đơn; các bước nhân viên/shipper sinh chứng từ ERPNext tương ứng; dashboard/report cập nhật theo dữ liệu mới. Đây là acceptance criteria cần kiểm thử, **không phải kết quả đã được chứng minh trên site hiện tại**.

## 5. Kịch bản demo (30–35 phút)

> **Chế độ ngay hôm nay:** trình diễn catalog → đơn có sẵn (chỉ đọc) → dashboard/report → AI plan. Không thử add-to-cart trước khách.  
> **Chế độ end-to-end:** chỉ áp dụng sau khi P0 đóng và checklist pre-demo đạt.

| Bước | Thao tác giao diện | Lời thoại gợi ý / giá trị |
|---|---|---|
| **1. Đăng nhập (2 phút)** | Mở `http://localhost:8080/login`; đăng nhập bằng user **quản lý cửa hàng** đã chuẩn bị; vào Desk/Workspace Omni Retail. Xác nhận ngôn ngữ và công ty. | “Đây là ERPNext/Frappe làm lõi; quyền và màn hình được cấp theo vai trò, không phải một bộ quản trị tách rời.” Không chiếu mật khẩu; nếu trang Workspace không hiện, dừng phần Desk và dùng kịch bản dự phòng. |
| **2. Sản phẩm (4 phút)** | Trên Desk mở Item và tìm `AKH01`; sau đó mở `/shop`, lọc Áo khoác, click bomber; đổi màu/size, xem giá gốc/sale và trạng thái tồn. | “Một mã sản phẩm có nhiều SKU theo size/màu. Nhân viên và khách xem cùng thông tin sản phẩm/giá khuyến mãi; tránh tư vấn từ bảng tính cũ.” Nêu rõ số tồn phải đối chiếu Bin và kho cụ thể. |
| **3. Đơn hàng (5 phút)** | **Sau khi sửa P0:** chọn SKU, thêm giỏ, nhập khách hư cấu, giao tận nơi/COD, đặt đơn; mở Sales Order/board Đơn hàng online và log. **Trước khi sửa:** chỉ mở một đơn online chờ xác nhận có sẵn và trình bày read-only. | “Đơn web được đưa vào chứng từ Sales Order chuẩn, nhưng có trạng thái xử lý/audit riêng cho giao nhận.” Nói thật: luồng tạo đơn mới hiện đang bị chặn bởi lỗi 403. |
| **4. Tồn kho và fulfillment (5 phút)** | Mở tồn của SKU theo warehouse/cửa hàng; mở Transfer Plan draft `TRF-2026-00011` nếu phù hợp. Mô tả luồng phiếu giao/stock entry bằng chứng từ đã có; không submit transfer trong buổi demo khi chưa có bản dữ liệu reset. | “Đề xuất điều chuyển dựa trên bán POS theo kho, tồn cửa hàng và tồn trung tâm. Chỉ khi submit mới sinh Stock Entry.” Không gọi bản draft hiện có là một lần điều chuyển đã hoàn tất. |
| **5. Bán hàng đa kênh (4 phút)** | Mở Omni Dashboard; so sánh Web/POS, trạng thái đơn, COD đang giữ và top SKU. Có thể mở POS Invoice mẫu read-only. | “Dashboard gom kết quả từ Sales Invoice liên kết đơn online và POS Invoice. Đây là visibility trên dữ liệu ERP; không đồng nghĩa đã kết nối sàn bên thứ ba.” Dữ liệu hiện tại là demo; doanh thu hôm nay bằng 0 nên không dùng làm KPI thành tích. |
| **6. AI/GenAI (5 phút)** | Mở Purchase Plan `KHMH-2026-00003`; chỉ ra kỳ dự báo, AI model, summary, baseline, AI factor, tồn và số lượng gợi ý. Không bấm run/approve/send trong buổi mặc định. | “Thống kê tạo baseline; model chỉ điều chỉnh khi có gợi ý hợp lệ, có factor giới hạn và reason; con người vẫn phê duyệt trước khi tạo PO. Đây là demand-planning AI, không phải chatbot.” |
| **7. Báo cáo và quản trị (5 phút)** | Mở report COD theo shipper; đối chiếu đã thu/đã nộp/đang giữ. Mở Omni Retail Settings để giải thích cấu hình lịch forecast, kho trung tâm, VietQR; mở role/user đã chuẩn bị. | “Mỗi số liệu cần truy về chứng từ gốc; COD đang giữ không đồng nhất với tiền đã nộp.” Nếu báo cáo còn shipper Administrator hoặc dữ liệu lẫn test, không chiếu bảng đó. |
| **8. Kết thúc (2 phút)** | Tóm tắt luồng từ SKU → đơn → tồn/giao → báo cáo → quyết định mua hàng. | “Giá trị là dùng chung dữ liệu và quy trình ERP, giảm nhập lại và tăng khả năng kiểm soát. Các tích hợp ngoài và SLA cần pilot/kiểm chứng riêng.” |

### Phương án chuyển cảnh khi lỗi

- Nếu Desk/dashboard chưa đăng nhập được: không tiếp tục thử mật khẩu trước khách; chuyển sang storefront đã xác minh và dùng ảnh/screenshot dashboard đã được làm mới, gắn nhãn dữ liệu demo.
- Nếu cart vẫn lỗi sau deploy: không tạo đơn từ UI, không giả lập thành công; mở đơn có sẵn read-only và nêu rõ defect đang được khắc phục.
- Nếu OpenRouter/provider không truy cập được: mở plan đã lưu; trình bày pipeline thống kê và AI output đã persisted; không bấm chạy mới hoặc nói model vừa trả lời.
- Nếu report có record Administrator hoặc ngày doanh thu không phù hợp: chuyển sang phần architecture/forecast, không diễn giải con số gây hiểu lầm.

## 6. Checklist trước buổi trình diễn

### P0 — bắt buộc

- [ ] Sửa 403 add-to-cart và test E2E bằng trình duyệt ở guest: variant/qty/price đúng, reload vẫn có giỏ, checkout tạo đúng 1 đơn.
- [ ] Test cùng các tổ hợp home/pickup và COD/transfer; thiếu tồn phải báo lỗi đúng, không tạo đơn.
- [ ] Tạo bản backup/clone demo có thể reset; chỉ dùng đơn/SKU chuyên demo. Chốt người chịu trách nhiệm hoàn nguyên dữ liệu nếu submit phiếu.
- [ ] Chuẩn bị user riêng cho manager, warehouse, sales, shipper; đổi mật khẩu dùng chung hard-code; không demo bằng Administrator.
- [ ] Xác nhận host/port, HTTPS nếu ra ngoài máy local, không để `.env`, password, API key hoặc bank account xuất hiện trên màn hình.

### P1 — độ tin cậy nội dung

- [ ] Chạy Frappe integration tests trong site test riêng được phép; site hiện tại báo `Testing is disabled`.
- [ ] Kiểm tra tồn thực tại warehouse và cửa hàng sẽ demo; chốt lại giá, coupon, event và ngày hiệu lực.
- [ ] Chuẩn hóa dữ liệu đơn/shipper/COD, bỏ qua các bản ghi demo không dùng; xác nhận mọi thao tác reset với chủ dữ liệu.
- [ ] Kiểm tra đăng nhập/role trên đúng giao diện Desk và portal shipper; kiểm tra upload proof, timeline, quyền khách.
- [ ] Kiểm tra OpenRouter key/quota/model, timeout/fallback; xác nhận provider nhận trường dữ liệu nào; chuẩn bị plan đã lưu để fallback.
- [ ] Kiểm tra VietQR, webhook secret, idempotency, amount matching bằng sandbox; không dùng giao dịch thật.
- [ ] Kiểm tra SMTP/Mailpit và PDF trước khi trình diễn duyệt/gửi PO; dùng email `.example.test`/sandbox, không gửi NCC thật.
- [ ] Làm mới dashboard/report sau khi chốt dữ liệu; ghi rõ dữ liệu demo và thời điểm chụp.
- [ ] Sửa hoặc gắn cảnh báo tài liệu `ONBOARDING.md` đang sai về source/runtime.

### 5 phút trước khi bắt đầu

- [ ] `docker compose ps`: backend/frontend/db/Redis/workers/scheduler đều healthy/running.
- [ ] Mở sẵn tab login, `/shop`, sản phẩm bomber, dashboard/report và Purchase Plan dự phòng.
- [ ] Đăng xuất tài khoản không dùng; tắt thông báo/email cá nhân, ẩn terminal/env/DevTools.
- [ ] Cart test lần cuối bằng bản demo; nếu không pass, đánh dấu “read-only demo” và không thử lại trực tiếp.
- [ ] Có người giữ thời gian, người thao tác, một máy/network dự phòng, và kịch bản kết thúc khi external AI/network lỗi.

## 7. Câu hỏi phản biện và câu trả lời mẫu

**ERPNext khác Frappe thế nào?**  
Frappe là framework metadata/DocType, permission, API, website, queue và scheduler. ERPNext là business app chạy trên Frappe, cung cấp các nghiệp vụ như Selling/Stock/Buying/Accounting. ClothShop thêm app `omni_retail`; không khẳng định mọi module ERPNext mặc định đã được cấu hình đầy đủ cho khách.

**Đây có phải một ERP mới thay ERPNext?**  
Không. Sales Order, Item, Purchase Order, Stock Entry, Sales Invoice và POS Invoice tiếp tục là chứng từ ERPNext; app thêm Custom Fields, DocType, hooks, workflow và giao diện cho vận hành bán lẻ/đơn online.

**“SmartOmnichannel” đồng bộ những kênh nào?**  
Source hiện hỗ trợ website riêng, POS/warehouse của ERPNext, giao tận nơi/nhận tại cửa hàng và quy trình shipper/COD. Không tìm thấy adapter/API đồng bộ marketplace hay social commerce trong source; không hứa tích hợp Shopee/Lazada nếu chưa có dự án và kiểm thử riêng.

**GenAI làm gì, có tự nhập hàng không?**  
Tính baseline từ lịch sử bán/mùa vụ, gửi dữ liệu tổng hợp cùng sự kiện/khuyến mãi đến OpenRouter, nhận hệ số và lý do rồi tạo Purchase Plan. Không tự phát hành PO: người quản lý kho phải duyệt. Không có chatbot trong phạm vi mã hiện thấy.

**AI có thể bịa số hoặc provider lỗi thì sao?**  
Parser chỉ giữ mã hàng hợp lệ, chuẩn hóa factor và kẹp factor theo ngưỡng; lỗi được lưu vào plan để xử lý. Nếu không có API key thì pipeline vẫn có thể lập dự báo thống kê. Đây không thay thế kiểm tra forecast/approval; cần benchmark MAPE và test provider trên dữ liệu khách trước khi cam kết độ chính xác.

**Dữ liệu nào rời hệ thống khi gọi AI?**  
Payload source gồm mã/tên/nhóm SKU, doanh số theo tuần, baseline, tồn/on-order, sự kiện và promotion; không thấy trường tên/điện thoại/địa chỉ khách trong payload forecast. Cần xác nhận cấu hình provider, retention, khu vực xử lý và policy doanh nghiệp trước production.

**VietQR đã kết nối ngân hàng chưa?**  
Source tạo link/QR và webhook có kiểm tra API key, mã đơn, amount, loại giao dịch và trạng thái đã xác nhận. Đây chưa chứng minh bank webhook production, đối soát với ngân hàng hay settlement; demo chỉ dùng sandbox/record đã lưu.

**Dữ liệu và audit nằm ở đâu?**  
MariaDB trong volume persistent; đơn là Sales Order bổ sung metadata, log là Order Status Log; tồn/kế toán tiếp tục dùng chứng từ ERPNext. Redis phục vụ cache/queue; worker xử lý nền. Chính sách backup/retention/DR production cần cấu hình và xác nhận riêng.

**Có phân quyền cho shipper và khách không?**  
Source có role, query/permission hooks, API kiểm tra actor và ẩn thông tin khách ở thẻ đơn chờ nhận. Đây là implementation; cần xác minh bằng đăng nhập từng role, negative tests và kiểm thử portal trên site đích trước khi cam kết.

**Có scale production/HA không?**  
Compose hiện là topology demo với một backend/frontend/database. Có queue workers và scheduler, nhưng source này không chứng minh HA, horizontal scaling, DR, monitoring/SLA hoặc production security. Cần thiết kế triển khai riêng theo tải và yêu cầu khách.

**Có thể demo đặt hàng thật ngay hôm nay không?**  
Chưa. Test browser hiện tại nhận 403 ở API thêm giỏ; chúng tôi sẽ không mô phỏng thành công. Có thể demo catalog và các dashboard/plan đã lưu ở chế độ read-only, sau đó chạy acceptance test end-to-end trên bản đã sửa.

## 8. Bằng chứng kỹ thuật đã thực hiện

- `docker compose ps`; `bench --site clothshop.localhost list-apps`; route HTTP/browser smoke test.
- Đã thao tác thật: lọc catalog, mở product detail bomber, thử add-to-cart và đọc trạng thái checkout. Add-to-cart thất bại với 403; không có đơn mới được tạo.
- `bench execute` đọc DocType, đơn online, plan, dashboard và report COD; kiểm tra state machine thuần không ghi DB.
- `python -m unittest` trong Python environment của bench: **48 tests passed** (`orders.test_api_redaction`, `demo.test_seed`, `tests.test_pure`).
- `bench run-tests --app omni_retail`: chưa chạy, vì site trả `Testing is disabled`; không đổi `allow_tests`.
- Không đọc/ghi giá trị trong `.env`; không tạo giao dịch bank, email thật hoặc submit transfer/PO.

