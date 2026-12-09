# Clothshop — tài liệu onboarding và phân tích kiến trúc

> **Phạm vi và mức độ chắc chắn:** Tài liệu này được lập từ những gì hiện có tại thư mục project: `docker-compose.yml` và `.env`. Không có mã nguồn Frappe app, frontend, controller, DocType JSON/Python, migration, test, API specification hay database dump trong workspace. Vì vậy, các nhận định về cấu hình triển khai được trích từ file; phần mô tả ERPNext/Frappe là kiến thức nền tảng và được đánh dấu riêng, không được xem là bằng chứng nhóm đã triển khai tính năng đó.
>
> Docker Compose được kiểm tra cú pháp thành công bằng `docker compose config --quiet`. Không thể kiểm tra runtime vì Docker daemon không khả dụng (`dockerDesktopLinuxEngine` không chạy). Không đọc hoặc công bố giá trị bí mật trong `.env`.

## 1. Tóm tắt cho người mới

Tên stack trong Compose là `clothshop`. Đây là một **bộ triển khai ERPNext/Frappe dạng container**, sử dụng image mặc định `leevox/clothshop-omni:v15`; danh sách app được ghi vào `sites/apps.txt` gồm `frappe`, `erpnext`, `payments`, `webshop`, `omni_retail` ([docker-compose.yml](./docker-compose.yml#L3-L9), [docker-compose.yml](./docker-compose.yml#L45-L62)).

Điều có thể kết luận chắc chắn:

- Project định cấu hình MariaDB 10.6, Redis 6.2 cho cache/queue, Nginx frontend, Frappe backend, Socket.IO, hai nhóm worker nền và scheduler.
- Dữ liệu MariaDB, site files và log được gắn Docker volumes để tồn tại ngoài vòng đời container.
- Nginx công bố site ra host qua cổng `HTTP_PORT` (mặc định 8080), proxy tới backend `backend:8000` và websocket `websocket:9000` ([docker-compose.yml](./docker-compose.yml#L81-L110)).
- Có bước cấu hình app và khởi tạo site trước khi backend, worker, scheduler chạy ([docker-compose.yml](./docker-compose.yml#L45-L79), [docker-compose.yml](./docker-compose.yml#L112-L146)).

Điều **chưa thể xác nhận**:

- Mục tiêu nghiệp vụ chi tiết của app `omni_retail`, các quy trình cửa hàng/omnichannel thực tế, người dùng/role, UI đã tùy biến, API do nhóm viết, DocType custom, schema dữ liệu và mức độ hoàn thiện.
- `omni_retail` có phải mã nhóm tự phát triển hay không, nội dung image thực tế có đúng với tag hay không, các app được cài thành công vào site hay chỉ được khai báo.
- Biến OpenRouter có được sử dụng bởi code nào không; Compose chỉ chuyển biến vào tiến trình khởi tạo site.

Vì thế, mô tả an toàn nhất hiện tại là: **một cấu hình runtime để chạy một image đóng gói sẵn ERPNext/Webshop/omni_retail; chưa có bằng chứng source-level để phân biệt cấu hình ERPNext tiêu chuẩn với custom nghiệp vụ của nhóm.**

## 2. Bằng chứng đã kiểm tra

| Quan sát | Bằng chứng |
|---|---|
| Workspace có hai file (`docker-compose.yml`, `.env`), không thấy source app | Liệt kê file trong `D:\clothshop` và toàn bộ cây hiện có |
| App được khai báo cho Bench/site | `printf ... > sites/apps.txt` tại [docker-compose.yml](./docker-compose.yml#L51-L62) |
| Image app mặc định | `leevox/clothshop-omni:v15` tại [docker-compose.yml](./docker-compose.yml#L3-L9) |
| MariaDB, Redis, Mailpit | [docker-compose.yml](./docker-compose.yml#L12-L43) |
| Tên site, mật khẩu admin, OpenRouter, seed demo được truyền khi tạo site | [docker-compose.yml](./docker-compose.yml#L64-L79) |
| HTTP và websocket proxy | [docker-compose.yml](./docker-compose.yml#L89-L110) |
| Frappe socketio, queue workers, scheduler | [docker-compose.yml](./docker-compose.yml#L112-L146) |
| Persistent volumes | [docker-compose.yml](./docker-compose.yml#L7-L9), [docker-compose.yml](./docker-compose.yml#L26-L27), [docker-compose.yml](./docker-compose.yml#L148-L152) |
| Các tên biến trong `.env` (không đưa giá trị vào tài liệu) | `IMAGE`, `SITE_NAME`, `HTTP_PORT`, `MAILPIT_PORT`, `ADMIN_PASSWORD`, `DB_ROOT_PASSWORD`, `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`, `SEED_DEMO` |
| Compose parse được; runtime chưa kiểm tra | `docker compose config --quiet` thành công; `docker compose ps` không kết nối được Docker daemon |

`init-site.sh`, `nginx-entrypoint.sh`, nội dung image, các app đã đóng gói và database/site hiện hữu **không nằm trong workspace**, nên không thể đọc source hay khẳng định hành vi của chúng.

## 3. Tổng quan bài toán và nghiệp vụ

### 3.1 Mục tiêu có thể suy ra từ tên/cấu hình

Tên project `clothshop`, image `clothshop-omni`, và app `webshop`/`omni_retail` gợi ý đây có thể là giải pháp quản lý bán lẻ/quần áo có kênh web. Đây chỉ là **gợi ý từ naming**, không phải xác nhận chức năng. Không có mô hình sản phẩm, tồn kho, đơn hàng, thanh toán, khách hàng, cửa hàng hay kênh bán trong source hiện có.

Mục tiêu thực tế và đối tượng sử dụng cần được xác nhận bằng demo/site hoặc mã nguồn:

- Quản trị viên hệ thống cấu hình site, user và quyền.
- Nhân viên nghiệp vụ có thể là nhóm sử dụng ERPNext/retail, nhưng không có role mapping hoặc user journey nào được cung cấp để xác nhận tên vai trò và quyền.
- Khách hàng có thể là đối tượng của webshop, nhưng chưa có cấu hình website, trang sản phẩm, checkout hay tài khoản khách hàng nào trong source để xác nhận.

### 3.2 Những nghiệp vụ xác nhận được

| Nghiệp vụ / khả năng | Trạng thái | Căn cứ |
|---|---|---|
| Dựng các dịch vụ nền phục vụ ERPNext/Frappe | **Có cấu hình** | các service trong Compose |
| Khởi tạo site qua `init-site.sh` | **Có lệnh gọi; hành vi bên trong chưa đọc được** | [docker-compose.yml](./docker-compose.yml#L64-L79) |
| Khai báo danh sách app Frappe cho site/Bench | **Có cấu hình** | [docker-compose.yml](./docker-compose.yml#L51-L62) |
| Phục vụ HTTP qua Nginx proxy tới Frappe backend | **Có cấu hình** | [docker-compose.yml](./docker-compose.yml#L89-L110) |
| Kết nối realtime qua Socket.IO | **Có cấu hình** | [docker-compose.yml](./docker-compose.yml#L91-L97), [docker-compose.yml](./docker-compose.yml#L112-L119) |
| Xử lý tác vụ ngắn/dài và lịch định kỳ | **Có tiến trình được khai báo**; không xác nhận job nghiệp vụ nào | [docker-compose.yml](./docker-compose.yml#L121-L146) |
| Bán hàng, kho, mua hàng, kế toán, webshop checkout, omni-channel | **Chưa xác nhận ở project** | không có app source, site config, API, DocType hay kiểm thử |
| AI/OpenRouter | **Chỉ thấy biến cấu hình được chuyển vào create-site** | [docker-compose.yml](./docker-compose.yml#L70-L78); không thấy consumer |

## 4. Kiến trúc hệ thống

### 4.1 Sơ đồ runtime quan sát được

```mermaid
flowchart LR
    Browser[Trình duyệt / client]
    subgraph Compose[Docker Compose: clothshop]
        Nginx[frontend\nNginx :8080]
        Backend[backend\nFrappe/ERPNext :8000]
        Socket[websocket\nFrappe Socket.IO :9000]
        DB[(db\nMariaDB 10.6)]
        Cache[(redis-cache\nRedis 6.2)]
        Queue[(redis-queue\nRedis 6.2)]
        WShort[queue-short\nbench worker]
        WLong[queue-long\nbench worker]
        Scheduler[scheduler\nbench schedule]
        Mailpit[mailpit\nSMTP test inbox :8025]
        Init[configurator\nbench set-config]
        Site[create-site\ninit-site.sh]
        VSite[(volume: sites)]
        VDB[(volume: db-data)]
        VLogs[(volume: logs)]
        VQueue[(volume: redis-queue-data)]
    end
    Browser -->|HTTP host port mặc định 8080| Nginx
    Nginx -->|proxy HTTP backend:8000| Backend
    Browser -. realtime qua proxy/config .-> Nginx
    Nginx -->|Socket.IO websocket:9000| Socket
    Init -->|db_host=db| DB
    Init -->|ghi apps.txt / config| VSite
    Site -->|khởi tạo site; chi tiết trong image| DB
    Backend --> DB
    Backend --> Cache
    Backend --> Queue
    WShort --> Queue
    WLong --> Queue
    Scheduler --> Queue
    Backend --> VSite
    Backend --> VLogs
    DB --- VDB
    Queue --- VQueue
    Mailpit -. không thấy cấu hình gửi mail nối .-> Backend
```

**Lưu ý:** Quan hệ giữa browser và websocket có thể được proxy theo cấu hình Nginx của image; Compose chỉ đặt upstream `SOCKETIO=websocket:9000`, không chứa file Nginx để xác nhận chi tiết đường dẫn. Mailpit được khai báo và publish cổng, nhưng Compose không cấu hình SMTP host/port cho Frappe nên không khẳng định mail thực sự đi vào Mailpit.

Không có khai báo CPU, RAM, host hardware, load balancer ngoài Docker network hay production cloud resources trong source. Sơ đồ là topology container, không phải sơ đồ phần cứng vật lý.

### 4.2 Vai trò các service

| Service | Vai trò xác nhận từ Compose | Căn cứ |
|---|---|---|
| `db` | MariaDB 10.6; cấu hình charset `utf8mb4`; lưu ở `db-data` | [docker-compose.yml](./docker-compose.yml#L12-L27) |
| `redis-cache` | Redis cache endpoint cho Frappe | [docker-compose.yml](./docker-compose.yml#L29-L32), [docker-compose.yml](./docker-compose.yml#L55-L60) |
| `redis-queue` | Redis queue và Socket.IO Redis endpoint; có volume riêng | [docker-compose.yml](./docker-compose.yml#L33-L37), [docker-compose.yml](./docker-compose.yml#L57-L60) |
| `configurator` | Ghi `apps.txt`, cấu hình host/port DB, Redis, backend và Socket.IO | [docker-compose.yml](./docker-compose.yml#L45-L62) |
| `create-site` | Chạy `init-site.sh`, truyền biến khởi tạo site | [docker-compose.yml](./docker-compose.yml#L64-L79) |
| `backend` | App image; không override command nên lệnh mặc định nằm trong image | [docker-compose.yml](./docker-compose.yml#L81-L88) |
| `frontend` | Chạy `nginx-entrypoint.sh`, proxy backend/socketio, publish HTTP port | [docker-compose.yml](./docker-compose.yml#L89-L110) |
| `websocket` | Chạy Frappe Socket.IO Node process | [docker-compose.yml](./docker-compose.yml#L112-L119) |
| `queue-short`, `queue-long` | Bench workers với các tên queue khác nhau | [docker-compose.yml](./docker-compose.yml#L121-L137) |
| `scheduler` | Chạy `bench schedule` | [docker-compose.yml](./docker-compose.yml#L139-L146) |
| `mailpit` | Mail testing tool với port host mặc định 8025 | [docker-compose.yml](./docker-compose.yml#L39-L43) |

`depends_on` tạo thứ tự khởi động: DB khỏe → configurator hoàn tất → create-site hoàn tất → backend, websocket, worker và scheduler. Điều này thể hiện dependency/boot order, **không phải** bằng chứng các app nghiệp vụ khởi động hoặc xử lý được một đơn hàng thành công.

### 4.3 API và kết nối

- **API do project tự viết:** Không thể liệt kê; không có Python/JS source hay OpenAPI trong workspace.
- **API nền tảng Frappe (kiến thức chung, chưa xác minh cụ thể ở site này):** Frappe thường cung cấp resource API cho DocType và method API cho hàm được expose. Việc một endpoint cụ thể tồn tại còn phụ thuộc app đã cài, quyền user và code server.
- **Kết nối nội bộ được khai báo:** frontend → `backend:8000`; frontend → `websocket:9000`; backend/site config trỏ DB host `db`, Redis cache `redis-cache:6379`, queue/socketio `redis-queue:6379`.
- **Kết nối ngoài:** Có `OPENROUTER_API_KEY` và `OPENROUTER_MODEL` trong environment của create-site, nhưng không có evidence về HTTP client, endpoint, timeout, prompt, auth, hay nơi sử dụng.

## 5. ERPNext/Frappe: nền tảng và phần của project

### 5.1 Nền tảng mặc định cung cấp gì? (kiến thức nền, không phải kết quả source scan)

**Frappe Framework** là nền web framework hướng metadata/DocType. Những khả năng thường có gồm:

- DocType metadata, form/list/report views và Desk UI.
- User, Role, permission levels và kiểm tra quyền theo DocType/document.
- ORM/document API (`frappe.get_doc`, `frappe.get_list`/các API tương đương), validation hooks, lifecycle hooks.
- HTTP routing, method API, resource API, session/authentication và request handling.
- Background jobs/queue, scheduler, cache, realtime events và website framework.
- Migration/patch mechanism và cấu hình theo site/app.

**ERPNext** là business app chạy trên Frappe; bản thân ERPNext thường cung cấp các miền như Selling, Buying, Stock, Accounting, CRM, Projects, Manufacturing, HR/Payroll tùy phiên bản/cài đặt. Webshop/payments là các app riêng được cấu hình trong danh sách ở Compose.

Đây là mô tả tổng quát về hệ sinh thái; **không xác nhận** toàn bộ feature/module mặc định đang cài, bật, cấu hình hay dùng trên site của project.

### 5.2 Bằng chứng project cấu hình/kế thừa gì

| Nội dung | Bằng chứng và cách diễn giải |
|---|---|
| Dùng image ứng dụng đóng gói | Image mặc định `leevox/clothshop-omni:v15` ([docker-compose.yml](./docker-compose.yml#L3-L5)); source bên trong không có ở workspace |
| Danh sách app Frappe | `frappe`, `erpnext`, `payments`, `webshop`, `omni_retail` được ghi vào `sites/apps.txt` ([docker-compose.yml](./docker-compose.yml#L51-L55)) |
| Cấu hình database/Redis/webserver/socketio | `bench set-config` ở configurator ([docker-compose.yml](./docker-compose.yml#L55-L62)) |
| Site và biến khởi tạo | `SITE_NAME`, admin password, OpenRouter settings, HTTP port, host URL, `SEED_DEMO` được truyền cho create-site ([docker-compose.yml](./docker-compose.yml#L70-L79)) |
| Tùy chỉnh Docker orchestration | Service split, boot dependencies, volumes, proxy env, worker queues và network alias trong Compose |
| Custom DocType / DocType extension / hooks / controller / UI | **Không có bằng chứng để xác nhận** |
| Nhóm tự viết `omni_retail` | Tên app xuất hiện; không có source/metadata để xác nhận tác giả, chức năng hoặc mức độ custom |

Khai báo tên app trong `apps.txt` **không chứng minh** app đã được install vào database site. Xác minh cần truy cập image/site, kiểm tra `bench --site <site> list-apps`, source app và DocType metadata.

### 5.3 Tính năng đã xong / đang làm / chỉ có UI?

Không có trạng thái commit/task/test/UI trong workspace nên không thể phân loại theo quy trình nghiệp vụ. Dùng các nhãn trung thực sau:

- **Có cấu hình (không đồng nghĩa hoàn tất nghiệp vụ):** hạ tầng container, app-name list, site bootstrap invocation, HTTP proxy, Socket.IO process, queue workers, scheduler và volume mapping.
- **Đang/chưa xác định:** image app, site creation, app install/migration, SMTP integration, seed demo, OpenRouter use; chưa có runtime evidence để biết trạng thái.
- **Chỉ có UI:** không có màn hình source/screenshot/runtime; chưa xác định được màn hình nào.
- **Chưa có bằng chứng:** custom API, custom DocType, custom workflow, custom role, custom theme/branding, logic inventory/order/payment/shipping/omnichannel.

Không nên nói khi bảo vệ rằng các nghiệp vụ bán hàng/kho/thanh toán/omnichannel đã hoàn thành cho đến khi có thể thao tác trên site và chỉ ra DocType, endpoint/hook, test hoặc log xác nhận.

## 6. UI/UX, màn hình và vai trò

### 6.1 Điều xác nhận được

Compose có một HTTP entrypoint: host port mặc định 8080 → container frontend port 8080. Nginx nhận `FRAPPE_SITE_NAME_HEADER`, upstream backend và Socket.IO ([docker-compose.yml](./docker-compose.yml#L89-L110)). Các file HTML/JS/CSS, route, theme và website builder config không được cung cấp.

Do đó:

- Không thể lập danh sách màn hình thực tế, menu, form fields, validation, trạng thái loading/error, responsive/mobile UX hay điều hướng.
- Không thể chỉ ra vai trò và quyền nhìn thấy từng màn hình; không có User/Role/permission records.
- Không thể xác nhận nhóm đã customize Desk, webshop storefront, checkout, branding, component hay CSS.
- `webshop` trong apps list chỉ chứng minh tên app được khai báo, không chứng minh storefront hoặc checkout chạy được.

### 6.2 UI nền tảng và khu vực cần kiểm tra (không khẳng định đã bật)

Frappe thường có Desk để truy cập module/workspace, list/form/report views sinh từ DocType; ERPNext cung cấp workspace/module theo business app; Webshop có thể cung cấp website storefront. Những gì người dùng thật sự thấy phụ thuộc app installation, role, workspace config và customizations của site.

Để hoàn tất onboarding UI, cần runtime/source và chụp lại:
1. Login và role matrix.
2. Workspace/Desk menu cho từng role.
3. Storefront, product detail, cart, checkout và trạng thái sau mua (nếu tồn tại).
4. Form/list của các DocType custom và validation/error states.
5. Tùy biến website/theme, client scripts, page scripts, custom fields, fixtures và website settings.

## 7. Data Architecture và ERD

### 7.1 Database và persistence thấy trong cấu hình

- DB container dùng `mariadb:10.6`, charset server `utf8mb4`, collation `utf8mb4_unicode_ci`; dữ liệu nằm ở volume `db-data` mount vào `/var/lib/mysql` ([docker-compose.yml](./docker-compose.yml#L12-L27)).
- Frappe được cấu hình DB host là `db`, port 3306 ([docker-compose.yml](./docker-compose.yml#L55-L56)).
- Site files gắn `sites` vào `/home/frappe/frappe-bench/sites`; logs gắn volume `logs` ([docker-compose.yml](./docker-compose.yml#L7-L9)).
- Redis queue có volume `redis-queue-data`; Redis cache không có volume trong cấu hình ([docker-compose.yml](./docker-compose.yml#L29-L37)).
- Không có dump DB, schema migration, SQL query hay DocType JSON/Python để thống kê bảng/cột, nullability, index, dữ liệu mẫu hoặc quan hệ thực tế.

### 7.2 ERD: phần project xác nhận được và phần còn thiếu

Không thể dựng ERD nghiệp vụ project mà không bịa entity. ERD dưới đây chỉ thể hiện ranh giới persistence đã biết; các bảng DocType cụ thể được đánh dấu chưa quan sát.

```mermaid
erDiagram
    DOCKER_VOLUME_DB_DATA ||--|| MARIADB_INSTANCE : persists
    MARIADB_INSTANCE ||--o{ FRAPPE_SITE_SCHEMA : hosts
    FRAPPE_SITE_SCHEMA ||--o{ DOCTYPE_TABLES_UNKNOWN : "tables not supplied"
    DOCTYPE_TABLES_UNKNOWN }o..o{ OTHER_DOCTYPE_TABLES_UNKNOWN : "links/child relations unknown"
    DOCKER_VOLUME_SITES ||--|| FRAPPE_SITE_FILES_UNKNOWN : persists
```

`FRAPPE_SITE_SCHEMA`, `DOCTYPE_TABLES_UNKNOWN` và các quan hệ nét chấm là **nhãn mô tả vùng chưa đọc được**, không phải tên bảng tồn tại trong database này.

### 7.3 Mô hình dữ liệu Frappe thường gặp (kiến thức nền)

Trong Frappe, DocType là định nghĩa metadata cho document. Nhiều DocType dạng document lưu vào bảng có quy ước tên `tab<DocType>`; DocType dạng child table thường có các trường liên kết như `parent`, `parenttype`, `parentfield` và `idx`. `Link` field thường chứa tên document được tham chiếu; quan hệ nghiệp vụ có thể được Frappe kiểm tra ở tầng ứng dụng, không nên tự suy ra mọi Link đều là foreign-key constraint SQL. Single DocType và các loại DocType khác có quy tắc lưu trữ riêng.

```mermaid
erDiagram
    TAB_PARENT_DOCTYPE ||--o{ TAB_CHILD_DOCTYPE : "parent / parenttype / parentfield"
    TAB_LINKED_DOCTYPE ||..o{ TAB_PARENT_DOCTYPE : "Link field (logical reference)"
    DOCTYPE_METADATA ||--o{ TAB_PARENT_DOCTYPE : "defines fields and behavior"
```

Đây là **mẫu tổng quát**, không phải schema đã trích từ Clothshop. Để xác nhận cần source app và site database/metadata.

### 7.4 Luồng dữ liệu frontend → API → backend → DB → frontend

Luồng HTTP dự kiến theo kiến trúc Frappe và cấu hình proxy:

1. Trình duyệt gửi HTTP tới host port được map từ `HTTP_PORT` (mặc định 8080).
2. `frontend`/Nginx forward request tới backend `backend:8000` và chuyển site header theo `FRAPPE_SITE_NAME_HEADER`.
3. Frappe backend xác thực session/quyền và thực thi API/DocType handler. Tên endpoint/handler cụ thể **không có trong source hiện tại**.
4. Backend đọc/ghi MariaDB theo site; thao tác async có thể đưa job qua Redis queue và worker, nhưng chưa biết nghiệp vụ nào làm vậy.
5. Backend trả response HTTP để Nginx chuyển về browser. Realtime có thể qua Socket.IO; Compose khai báo websocket service và Redis Socket.IO config.

Ví dụ sequence mang tính kiến trúc, không khẳng định một API bán hàng cụ thể đã được phát triển:

```mermaid
sequenceDiagram
    actor User as Người dùng
    participant UI as Browser/UI (chưa có source)
    participant N as frontend / Nginx
    participant API as backend / Frappe
    participant DB as MariaDB
    participant R as Redis queue
    participant W as queue worker
    User->>UI: Thao tác (endpoint cụ thể chưa xác định)
    UI->>N: HTTP request
    N->>API: proxy tới backend:8000
    API->>DB: đọc/ghi document (schema chưa có)
    opt Tác vụ bất đồng bộ nếu handler enqueue
        API->>R: đưa job vào queue
        R->>W: worker nhận job
        W->>DB: cập nhật kết quả
    end
    API-->>N: HTTP response
    N-->>UI: response hiển thị
```

### 7.5 Ví dụ luồng nghiệp vụ để tập trình bày — cần xác minh

Một luồng thường gặp trong giải pháp retail là **catalog → tạo giỏ/đơn → kiểm tra tồn → thanh toán → cập nhật trạng thái/đơn giao hàng**. Không có bằng chứng đây là luồng Clothshop đang chạy. Khi demo hoặc kiểm tra source, cần ghi lại cho từng bước:

| Bước cần xác minh | Bằng chứng nên thu thập |
|---|---|
| Màn hình tạo/xem sản phẩm | route/page, screenshot, DocType và fields |
| Thêm giỏ hoặc tạo đơn | browser network request, endpoint/method, request/response |
| Ghi đơn | DocType được insert/update, controller/validation, transaction |
| Tồn kho/thanh toán | handler tích hợp, chứng từ ERPNext, error/retry behavior |
| Tác vụ nền | `frappe.enqueue`/scheduler event, queue name, worker log |
| Kết quả cho người dùng | response, realtime event, email/notification và trạng thái UI |

Không dùng luồng minh họa này để khẳng định đã hoàn thành nếu chưa có evidence.

## 8. Cấu hình và vận hành

### 8.1 Biến cấu hình

`docker-compose.yml` cung cấp default values cho `IMAGE`, `SITE_NAME`, `HTTP_PORT`, `MAILPIT_PORT`, `ADMIN_PASSWORD`, `DB_ROOT_PASSWORD`, `OPENROUTER_MODEL`, `SEED_DEMO`; `OPENROUTER_API_KEY` mặc định rỗng. `.env` có các tên biến này, nhưng tài liệu không ghi lại giá trị để tránh lộ secret.

Các điểm cần chú ý khi onboarding:

- Default `admin` cho mật khẩu DB/admin chỉ là fallback trong Compose; không nên để nguyên khi chạy môi trường chia sẻ/production.
- `SEED_DEMO` mặc định `0`; code tiêu thụ biến và dữ liệu seed ở trong image nên chưa thể kiểm tra tác dụng.
- `OPENROUTER_*` được inject vào `create-site`; không có source chứng minh AI feature được gọi.
- Mailpit expose cổng mặc định 8025; không có cấu hình kết nối SMTP ở file này.

### 8.2 Khởi động

Thứ tự mà file định nghĩa:

1. `db` đạt health check.
2. `configurator` ghi app list và global Bench config.
3. `create-site` gọi `init-site.sh`.
4. `backend`, `frontend`, `websocket`, worker và scheduler chạy theo dependencies.

Tài liệu này **không chạy `docker compose up`**, không pull image và không thay đổi database. Chỉ kiểm tra tĩnh Compose; Docker daemon hiện không chạy.

## 9. Hai mươi kiến thức người mới nên nắm

1. Workspace đang chứa cấu hình triển khai, không chứa source app.
2. Tên Compose project là `clothshop`.
3. Image mặc định `leevox/clothshop-omni:v15` là image đóng gói; không suy ra nội dung code từ tag.
4. `sites/apps.txt` được tạo với năm tên app: `frappe`, `erpnext`, `payments`, `webshop`, `omni_retail`.
5. Ghi app vào `apps.txt` không tự chứng minh app đã install vào site.
6. MariaDB 10.6 là DB được khai báo.
7. Charset/collation server đặt `utf8mb4` / `utf8mb4_unicode_ci`.
8. Volume `db-data` giữ dữ liệu DB ngoài container.
9. Volume `sites` giữ site files; volume `logs` giữ log.
10. Redis cache và Redis queue là hai service riêng.
11. Redis queue còn được cấu hình làm Redis endpoint cho Socket.IO.
12. Nginx container `frontend` là điểm vào HTTP từ host.
13. Backend upstream là `backend:8000`.
14. Socket.IO process chạy trên port 9000 trong container.
15. Có worker cho short/default và long/default/short queues.
16. Scheduler là process riêng chạy `bench schedule`.
17. `configurator` thiết lập các endpoint bằng `bench set-config`.
18. `create-site` là script nội bộ image; source không có để đọc.
19. OpenRouter env xuất hiện nhưng chức năng AI chưa được chứng minh.
20. Compose parse thành công nhưng runtime chưa được xác minh vì Docker daemon không khả dụng.

## 10. Ba mươi câu hỏi bảo vệ có thể gặp và câu trả lời trung thực

### Bài toán và phạm vi

**1. Dự án giải quyết bài toán gì?**
Tên `clothshop` và image `clothshop-omni` gợi ý bài toán bán lẻ/quần áo đa kênh. Đây mới là suy luận từ tên; source hiện có chỉ xác nhận cấu hình chạy ERPNext/Frappe, không đủ để xác nhận use case.

**2. Vì sao nói đây là dự án ERPNext/Frappe?**  
Compose sử dụng image có tên `clothshop-omni:v15`, cấu hình Bench và khai báo app `frappe` cùng `erpnext` trong `sites/apps.txt`. Không có source để xác nhận phiên bản patch hoặc app cài thành công.

**3. Ai là người dùng của hệ thống?**  
Chưa xác định được vai trò thực tế. Không có User, Role, permission configuration hay tài liệu nghiệp vụ trong workspace. ERPNext có cơ chế user/role tiêu chuẩn nhưng không thể suy ra role cụ thể của project.

**4. Nghiệp vụ nào đã hoàn thành?**  
Chỉ xác nhận được các service và boot configuration được mô tả trong Compose. Không có bằng chứng test/runtime về catalog, order, inventory, payment hay fulfillment.

**5. `omni_retail` là gì?**  
Đó là một tên app được ghi vào `sites/apps.txt`. Không có app source, metadata hoặc README của app để xác nhận chức năng, tác giả hay quan hệ với ERPNext.

### Kiến trúc và vận hành

**6. Request từ browser đi vào hệ thống ở đâu?**  
Qua `frontend`/Nginx, port host mặc định 8080 được map vào port 8080 của container. Nginx được cấu hình upstream `backend:8000`.

**7. Nginx có trực tiếp xử lý nghiệp vụ không?**  
Không có bằng chứng cho điều đó. Compose định nghĩa nó là frontend proxy; nghiệp vụ được kỳ vọng ở Frappe backend nhưng source backend không có trong workspace.

**8. Backend lắng nghe port nào?**  
Compose đặt `webserver_port=8000` và `webserver_host=http://backend`; frontend trỏ `BACKEND=backend:8000`.

**9. Redis có vai trò gì?**  
Có hai Redis service: `redis-cache` cho cache và `redis-queue` cho queue/socketio theo Bench config. Cấu hình không cho biết chính xác từng function nào sử dụng chúng.

**10. Vì sao có hai queue worker?**  
Để chạy worker process với tập queue khác nhau: một worker dùng `short,default`, worker kia `long,default,short`. Không thể suy ra job nghiệp vụ nào được enqueue vào đó nếu không có source.

**11. `scheduler` làm gì?**  
Service chạy `bench schedule`. Đây là scheduler của Frappe; chưa có bằng chứng về scheduled event cụ thể của project.

**12. WebSocket được triển khai thế nào?**  
Service `websocket` chạy `frappe/socketio.js`, Compose đặt socketio port 9000 và frontend nhận upstream `websocket:9000`. Chi tiết URL proxy nằm trong Nginx config của image, không có ở đây.

**13. Mailpit có nghĩa là gửi email đã hoạt động chưa?**  
Chưa thể kết luận. Mailpit service được khai báo, port mặc định 8025 được publish; không thấy cấu hình SMTP của Frappe trỏ tới Mailpit.

**14. Thứ tự khởi động site là gì?**  
DB phải healthy trước configurator; configurator hoàn tất trước create-site; backend và các tiến trình khác phụ thuộc configurator/create-site. Điều đó chỉ xác nhận dependency order, không chứng minh bootstrap thành công.

**15. Dữ liệu nào tồn tại khi container được tạo lại?**  
Theo cấu hình, MariaDB dùng volume `db-data`, Bench sites dùng `sites`, logs dùng `logs`, Redis queue dùng `redis-queue-data`. Không thấy volume gắn cho Redis cache.

### ERPNext, API và dữ liệu

**16. Database của project là gì?**  
MariaDB 10.6 với cấu hình `utf8mb4`; schema và dữ liệu thực tế không được cung cấp.

**17. DocType là gì trong Frappe?**  
DocType là metadata định nghĩa document (fields, loại dữ liệu, quyền và hành vi liên quan). Đây là khái niệm nền tảng; chưa có DocType metadata của project để liệt kê.

**18. Quan hệ giữa các DocType được lưu thế nào?**  
Frappe thường dùng `Link` để trỏ tới document khác và child DocType để biểu diễn các dòng con, thường qua `parent`/`parenttype`/`parentfield`/`idx`. Quan hệ cụ thể của Clothshop chưa được quan sát.

**19. Project có custom DocType nào?**  
Không thể xác nhận. Không có JSON/Python DocType hoặc snapshot metadata trong workspace.

**20. Có thể nêu tên bảng và field không?**  
Không thể nêu bảng/field nghiệp vụ thực tế mà không bịa. Cần đọc DocType files hoặc chạy schema inspection trên database site. Quy ước `tab<DocType>` chỉ là kiến thức Frappe tổng quát.

**21. API nào đã được nhóm phát triển?**  
Không có API custom nào xác nhận được vì source controller/method/API spec không có. Compose chỉ định tuyến tới backend Frappe.

**22. Transaction boundary của đặt hàng/thanh toán là gì?**  
Chưa xác định. Cần đọc handler/service và transaction behavior của Frappe, đồng thời kiểm thử rollback/error; không thể suy ra từ Docker Compose.

**23. App list có chứng minh các app đã được install không?**  
Không. `apps.txt` ghi danh sách app cho Bench; trạng thái site cần kiểm tra bằng Bench trên site, chẳng hạn `bench --site <site> list-apps`.

**24. ERPNext mặc định có những nghiệp vụ nào?**  
ERPNext thường cung cấp các module business như Selling, Buying, Stock, Accounting và các module khác tùy app/version/config. Đây là khả năng nền tảng, không phải bằng chứng tất cả đã bật hoặc được nhóm sử dụng.

**25. Nhóm đã customize những gì?**  
Hiện xác nhận được các lựa chọn orchestration: image/tag, service split, app list, ports, volumes, environment, startup dependencies và proxy/worker config. Customization bên trong ERPNext/DocType/UI không có source để xác nhận.

### UI, kiểm thử và giới hạn

**26. Có những màn hình nào?**  
Chưa xác định. Không có frontend source, screenshot hoặc runtime. Chỉ biết HTTP được công bố qua Nginx.

**27. Role nào có quyền thao tác đơn hàng/tồn kho?**  
Chưa xác định. Cần Role Permission Manager, permission records/fixtures, User records phù hợp và test bằng user của từng role.

**28. OpenRouter đang cung cấp tính năng nào?**  
Chưa thể khẳng định tính năng nào. Compose truyền `OPENROUTER_API_KEY` và `OPENROUTER_MODEL` vào create-site; không có code chứng minh chúng được đọc hoặc gọi.

**29. Đã kiểm thử gì?**  
Trong phạm vi phiên này, chỉ `docker compose config --quiet` được chạy và thành công. Không có test suite trong workspace; runtime không kiểm tra được vì Docker daemon không chạy.

**30. Cần làm gì để chứng minh hệ thống end-to-end?**  
Cần có image/source và môi trường chạy; xác nhận app đã install, đăng nhập theo role, thao tác một nghiệp vụ cụ thể, ghi lại network/API request, DocType/document thay đổi, job/worker nếu có, kết quả UI và test/trace tương ứng. Hiện tại không nên tuyên bố luồng nghiệp vụ đã hoạt động.

## 11. Lộ trình học để tự giải thích hệ thống

### Chặng 1 — Hiểu topology (30–60 phút)

Đọc [docker-compose.yml](./docker-compose.yml) theo thứ tự:
1. `x-app` và image/volumes.
2. `db`, `redis-cache`, `redis-queue`, `mailpit`.
3. `configurator` và `create-site`.
4. `backend`, `frontend`, `websocket`.
5. worker, scheduler và volumes.

Tự vẽ lại sơ đồ ở mục 4 mà không nhìn tài liệu. Phân biệt service/process, network endpoint, host port và persistent volume.

### Chặng 2 — Nắm Frappe/ERPNext (nửa ngày)

Học theo trình tự: Bench và site → app install → DocType/document → Link/child table → permissions → controller/hooks → resource/method API → queue/scheduler/realtime. Với mỗi khái niệm, ghi riêng:
- **Frappe/ERPNext chuẩn**: cơ chế nền tảng.
- **Bằng chứng Clothshop**: file/method/DocType cụ thể.
- **Chưa biết**: câu hỏi cần hỏi nhóm hoặc kiểm tra runtime.

Không biến kiến thức chuẩn của framework thành tuyên bố về project.

### Chặng 3 — Bổ sung source/runtime còn thiếu

Yêu cầu nhóm cung cấp:
- Source của app `omni_retail` và mọi custom app/client assets.
- Dockerfile/build manifest hoặc image provenance/commit SHA.
- Frappe app manifests, DocType JSON/Python, hooks, patches, fixtures, client scripts và API methods.
- Site config đã redacted, danh sách app cài trên site, DocType export/schema hoặc database snapshot đã khử dữ liệu nhạy cảm.
- Role/permission matrix, user journeys, screenshots hoặc video demo.
- Test cases, CI output, logs và API traces cho ít nhất một luồng nghiệp vụ hoàn chỉnh.

Không đưa `.env` thật, token, mật khẩu hoặc dữ liệu khách hàng vào tài liệu/onboarding.

### Chặng 4 — Trace một nghiệp vụ end-to-end

Chọn một luồng được nhóm xác nhận đang chạy. Trace UI event → API request → Frappe method/controller → DocType/document writes → transaction/error behavior → queue/worker nếu có → response/realtime/UI. Tạo sơ đồ tuần tự dựa trên file và line thật; ghi lại success, validation failure, permission failure và retry behavior. Chỉ sau bước này mới có thể lập ERD nghiệp vụ và đánh dấu mức hoàn thành đáng tin cậy.

### Chặng 5 — Chuẩn bị vấn đáp

Tập trả lời 30 câu hỏi ở mục 10 theo nguyên tắc: nêu kết luận → chỉ dẫn chứng → chỉ giới hạn. Với câu hỏi chưa biết, trả lời chính xác rằng cần source/runtime nào để xác minh, thay vì đoán.

## 12. Kết luận và trạng thái onboarding

Hiện có thể giải thích **cấu hình hạ tầng Docker và ý đồ dùng ERPNext/Frappe** ở mức tốt. Chưa thể giải thích **nghiệp vụ thực tế, custom code, UI, API, DocType và ERD của chính project** vì những phần này nằm trong image hoặc repo/site không có trong workspace. Đây là giới hạn dữ liệu đầu vào, không phải bằng chứng các tính năng đó không tồn tại.

| Nhóm | Trạng thái hiện tại |
|---|---|
| Docker Compose / topology khai báo | **Đã đọc; Compose parse hợp lệ** |
| Container runtime và site khởi động | **Chưa xác minh** — Docker daemon không chạy |
| ERPNext/Frappe apps được cấu hình | **Có tên app trong config**; trạng thái cài đặt thực tế chưa xác minh |
| Custom backend/frontend/API | **Chưa thể đánh giá** — source không có |
| UI/roles/UX customization | **Chưa thể đánh giá** |
| DocType/schema/ERD nghiệp vụ | **Chưa thể lập từ bằng chứng hiện tại** |
| Use case retail/omnichannel | **Gợi ý từ naming, chưa được xác nhận** |

Tài liệu sẽ cần được cập nhật sau khi có source app và quyền truy cập một site chạy được; khi đó thay các đoạn “chưa xác nhận” bằng đường dẫn file, tên DocType/API, line xử lý và kết quả kiểm thử cụ thể.
