# AI Agent Decision Log

- **Học viên:** Lâm Vũ
- **Mã học viên (ID):** 2A202601914
- **Email:** lamvu0607@gmail.com
- **Repository:** `Track2-Day27-2A202601914-LamVu`
- **Ngày:** 2026-08-29

Bản ghi các quyết định kiến trúc và kỹ thuật quan trọng trong quá trình thiết kế, cải tiến và xác minh hệ thống Data & AI Reliability.

---

## Decision 1: Type Validation & Automatic Record Quarantine
- **Hypothesis:** Sử dụng `pd.to_numeric(..., errors='coerce')` mà không kiểm tra kiểu dữ liệu gốc sẽ che giấu hiện tượng type drift (chuỗi không hợp lệ hoặc số thực lọt vào cột integer primary key), gây âm thầm corrupt dữ liệu downstream.
- **Prompt / request to agent:** Thiết kế hàm kiểm tra kiểu dữ liệu nghiêm ngặt trong `validate_dataframe` và phân tách dữ liệu hợp lệ / lỗi bằng `quarantine_records`.
- **Agent proposal:** Bổ sung validator kiểm tra kiểu cho integer, number, datetime, boolean; nếu vi phạm `severity: critical` thì gán action `block`, vi phạm `severity: warning` thì kích hoạt `quarantine_records` để cô lập các bản ghi lỗi mà không làm dừng toàn bộ pipeline.
- **Evidence/test:** `tests_public/test_advanced_features.py::test_contract_type_drift_is_detected` và `test_quarantine_records_and_actions` PASS. Khi chèn chuỗi `"not_an_integer"` vào `order_id`, contract bắt được ngay lập tức với `check="type"`.
- **Accept / reject / revise:** **Accept**.
- **Why:** Ngăn chặn triệt để type drift âm thầm, bảo vệ tính toàn vẹn dữ liệu cho DuckDB và marts models downstream.

---

## Decision 2: Protection Against Customer Dimension (SCD Type 2) Revenue Inflation
- **Hypothesis:** Model `fct_daily_revenue` thực hiện `left join active_customers on o.customer_id = c.customer_id`. Nếu dimension customer có nhiều phiên bản active (SCD Type 2 hoặc trùng lặp), lệnh join sẽ nhân bản đơn hàng khiến doanh thu bị thổi phồng (revenue inflation) dù pipeline vẫn báo `SUCCESS`.
- **Prompt / request to agent:** Viết dbt unit test mô phỏng 1 đơn hàng $100 nhưng customer có 2 dòng active, sau đó sửa model để chống duplicate.
- **Agent proposal:** 
  1. Viết singular test `assert_daily_revenue_equals_completed_order_sum.sql`.
  2. Viết dbt unit test `duplicate_active_customers_do_not_inflate_revenue`.
  3. Sửa CTE `active_customers` trong `fct_daily_revenue.sql` thành `select distinct customer_id from {{ ref('stg_customers') }} where is_active = true`.
- **Evidence/test:** Chạy `dbt build`: 19/19 nodes passed (2 unit tests, 12 data tests, 3 models, 2 seeds). Khi có 2 active customer records cho 1 order, doanh thu tính ra vẫn chính xác $100 thay vì bị nhân đôi lên $200.
- **Accept / reject / revise:** **Accept**.
- **Why:** Đây là nguyên nhân gốc rễ kinh điển của các bug sai lệch doanh thu trong data warehouse khi làm việc với dimension dạng SCD.

---

## Decision 3: Context-Aware Anomaly Detection & Zero-MAD Robust Handling
- **Hypothesis:** Z-score thông thường rất nhạy cảm với outliers trong lịch sử và dễ báo động giả vào cuối tuần khi traffic tự nhiên giảm ~57%. Hơn nữa, khi hơn 50% dữ liệu lịch sử giống hệt nhau, `MAD = 0` sẽ khiến các thuật toán MAD truyền thống bị chia cho 0 hoặc bỏ sót anomaly.
- **Prompt / request to agent:** Cải tiến hàm `mad_detector` xử lý triệt để bài toán zero-MAD, đồng thời nâng cấp chế độ `auto` trong `detect_anomaly` để tự động nhận biết seasonality theo `day_of_week`, `same_segment_history`, và `known_event`.
- **Agent proposal:** 
  - Khi MAD = 0, áp dụng chuẩn thống kê Iglewicz & Hoaglin: tính Mean Absolute Deviation từ median (`mean_ad`). Nếu toàn bộ lịch sử giống hệt nhau, mọi giá trị khác biệt đều là anomaly (`score = inf`).
  - Trong `auto`, nếu `context` truyền `same_segment_history` hoặc `day_of_week`, detector sẽ so sánh dữ liệu với phân khúc cùng thứ trong tuần thay vì toàn bộ lịch sử. Nếu có `known_event` (khuyến mãi, bảo trì), ngưỡng cảnh báo được điều chỉnh phù hợp.
- **Evidence/test:** `test_zero_mad_robust_detection` và `test_seasonality_context_aware_anomaly` PASS. Giá trị 315 vào cuối tuần không bị báo anomaly sai nhờ so khớp với `weekend_segment`.
- **Accept / reject / revise:** **Accept**.
- **Why:** Giảm thiểu alert fatigue và false positives trong vận hành thực tế.

---

## Decision 4: Google SRE Multi-Window Multi-Burn-Rate Alerting
- **Hypothesis:** Cảnh báo dựa trên một cửa sổ duy nhất hoặc chỉ theo dõi single-run error rate sẽ gây ra 2 lỗi: báo động giả khi gặp spike thoáng qua (transient spike), và chậm phát hiện khi ngân sách lỗi bị bào mòn âm thầm trong thời gian dài (slow burn).
- **Prompt / request to agent:** Cài đặt hàm `evaluate_multiwindow_burn` tuân thủ nguyên lý Google SRE Workbook (Alerting on SLOs).
- **Agent proposal:** Chỉ kích hoạt Paging (`page = True, severity = "critical"`) khi và chỉ khi CẢ HAI cửa sổ ngắn hạn (short window) và dài hạn (long window) cùng vượt ngưỡng burn rate (14.4x cho fast burn hoặc 6.0x cho medium burn). Nếu chỉ có cửa sổ ngắn hạn tăng đột biến còn dài hạn vẫn an toàn, xếp vào loại `transient_spike` (`page = False, severity = "warning"`).
- **Evidence/test:** `test_multiwindow_burn_sustained_fast_burn_pages` (short=15x, long=14.5x -> `page=True`) và `test_multiwindow_burn_transient_spike_does_not_page` (short=15x, long=0.5x -> `page=False`) PASS.
- **Accept / reject / revise:** **Accept**.
- **Why:** Phù hợp tuyệt đối với thực tế vận hành SRE, loại bỏ trang báo động ban đêm không cần thiết cho các lỗi tự phục hồi nhanh.

---

## Decision 5: Column-Level Transitive Lineage & Exact Blast Radius Tracing
- **Hypothesis:** Starter code chỉ trả về direct children trong column lineage, khiến việc phân tích phạm vi ảnh hưởng (blast radius) khi một cột đầu nguồn (ví dụ: `raw_orders.amount`) bị sai sót bị đứt gãy giữa chừng.
- **Prompt / request to agent:** Cài đặt thuật toán duyệt đồ thị chuyển tiếp (transitive BFS) cho `get_column_downstream` để lần ra đến tận dashboard CEO.
- **Agent proposal:** Sử dụng BFS với hàng đợi `deque` và tập `seen` để duyệt toàn bộ các cột hạ nguồn phụ thuộc transitive, ngăn ngừa lặp vô tận nếu có cycle.
- **Evidence/test:** `test_column_lineage_transitive_traversal` PASS. Kết quả trả về chính xác: `raw_orders.amount` -> `stg_orders.amount_usd` -> `fct_daily_revenue.daily_revenue` -> `ceo_revenue_dashboard.revenue`.
- **Accept / reject / revise:** **Accept**.
- **Why:** Giúp Data Reliability Engineer và ban giám đốc nhìn thấy ngay lập tức tác động trực tiếp của lỗi dữ liệu đầu nguồn lên KPI doanh thu của ban điều hành.
