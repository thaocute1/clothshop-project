# Omni Retail

## Cập nhật Nhập kho & Lô

Khi cập nhật mã nguồn được bind mount vào Docker, chạy migration và khởi động lại các tiến trình Python đang phục vụ ứng dụng. Migration tạo các trường mã lô NCC và mã yêu cầu trên Purchase Receipt hiện có.

```powershell
docker compose exec -T backend bench --site clothshop.localhost migrate
docker compose restart backend queue-short queue-long scheduler
docker compose restart frontend
```

Kiểm tra qua portal bằng vai trò Quản lý kho. API `get_receivable_orders` phải trả `central_batches`. Các API `get_stock_audit_items` và `get_warehouse_returns` phải trả dữ liệu hoặc danh sách rỗng đúng trạng thái.

Khi tích hợp HTTP với `confirm_warehouse_receipt`, gửi `request_id` là một UUID cho mỗi lượt nhận và giữ nguyên mã khi gửi lại. Với PO, gửi `purchase_order_item` cho từng dòng thực nhận. Tạo UUID mới khi bắt đầu lượt nhận khác.
