# Incident Report — INC-20260829-01

- **Investigator / Incident Commander:** Xuân Thế Độ (2A202601847)
- **Team / Unit:** Data & AI Reliability Team
- **Date:** 2026-08-29
- **Repository:** `day27-track2-XuanTheDo-01847`

## Severity
**P1 — CRITICAL (Executive Dashboard Inaccuracy & Customer-Facing Agent Malfunction)**

## Summary
Vào ngày 2026-08-29, ban giám đốc (CEO) ghi nhận doanh thu trên báo cáo `CEO Dashboard` bị sụt giảm bất thường, đồng thời khách hàng phản ánh Support AI Agent liên tục cung cấp chính sách hoàn tiền (refund policy) đã hết hiệu lực. 
Mặc dù hệ thống orchestration báo pipeline vẫn `SUCCESS`, qua điều tra Data Reliability Game Day phát hiện 3 sự cố diễn ra song song:
1. Ingestion đầu nguồn bị đứt quãng khiến lượng đơn hàng sụt giảm 75% (chỉ nạp 150/600 đơn).
2. Lỗi trùng lặp khóa chính (`order_id`) và nguy cơ nhân bản doanh thu khi join bảng khách hàng SCD Type 2.
3. Luồng đồng bộ tài liệu Knowledge Base bị treo khiến văn bản chính sách hoàn tiền mới bị chậm cập nhật hơn 3 giờ (trễ 190 phút so với ngưỡng SLO 60 phút).

---

## Detection
- **Signal 1 (Data Contracts):** Contract validator phát hiện vi phạm tính duy nhất (`unique`) trên khóa chính `order_id` với mức độ `severity: critical`, kích hoạt cơ chế `action: block`.
- **Signal 2 (Metric Anomaly):** Thuật toán `auto:mad` bắt được sự sụt giảm khối lượng đột ngột từ 600 đơn xuống 150 đơn (`score = 5.53` vượt ngưỡng 3.0).
- **Signal 3 (SLO / Error Budget):** Contract SLO bị đốt cháy với tốc độ cực nhanh (`burn_rate = 1000.00x`), kích hoạt Google SRE multi-window paging alert (`page: True, severity: critical`).
- **Signal 4 (Knowledge Base Freshness):** Thời gian trễ của tài liệu KB đạt 190.0 phút, vi phạm nghiêm trọng SLO `rag_index_freshness` (ngưỡng 60 phút, target 99%).
- **First observed time:** 2026-08-29 09:15:00 UTC.

---

## Root Cause
1. **Lỗi Ingestion Pipeline đầu nguồn (CDC Retry Failure):** Bộ nạp đơn hàng gặp sự cố timeout và thử lại nhiều lần mà không có cơ chế idempotency, dẫn đến việc chèn các đơn hàng trùng lặp và sau đó ngắt đột ngột luồng streaming khiến batch chỉ nạp được 25% dung lượng thực tế. Do pipeline không có data contract validation ở cổng nạp, dữ liệu lỗi âm thầm lọt vào Data Lake/Staging.
2. **Lỗi Join SCD Type 2 trong mô hình dbt:** Model `fct_daily_revenue` thực hiện `left join active_customers on o.customer_id = c.customer_id`. Khi một khách hàng có 2 bản ghi cùng `is_active = true` (do thay đổi hạng thẻ hoặc cập nhật quốc gia trong bảng lịch sử thay đổi chậm), lệnh join tự động nhân đôi số đơn hàng, dẫn đến sai lệch nghiêm trọng về số liệu doanh thu.
3. **Lỗi đồng bộ tài liệu RAG:** Daemon cập nhật tri thức `kb_documents.jsonl` bị gián đoạn tiến trình đồng bộ, khiến các tài liệu mới về chính sách hoàn tiền phiên bản mới nhất không được ingest vào vector database, Support Agent tiếp tục truy vấn tài liệu cũ lưu trong vector index.

---

## Evidence
1. **Contract Failure Log:** 
   ```json
   {
     "check": "unique",
     "column": "order_id",
     "severity": "critical",
     "passed": false,
     "details": "duplicate_rows=6"
   }
   ```
2. **dbt Test Failure (Singular & Unit Test):** Singular test `assert_daily_revenue_equals_completed_order_sum` báo lệch giữa tổng tiền trong `fct_daily_revenue` và tổng tiền trong `stg_orders`.
3. **KB Freshness Calculation:** `(now - max(published_at)) = 190.0 phút > 60 phút threshold`, dẫn đến `breached: true` và `burn_rate > 0`.
4. **Volume Drop Metric Anomaly:** 150 đơn hàng vs baseline lịch sử ~600 đơn, MAD z-score = 5.53 > 3.0.

---

## Blast Radius

### 1. Dataset-Level Blast Radius (từ `stg_orders` và `kb_documents`):
```text
[stg_orders] (corrupted/dropped)
   └── [fct_daily_revenue] (marts aggregation sai lệch)
         └── [ceo_revenue_dashboard] (CEO thấy số liệu sai lệch)

[kb_documents] (stale > 3h)
   └── [kb_active_docs] (chứa chính sách cũ)
         └── [rag_index] (vector index lỗi thời)
               └── [support_agent] (AI trả lời sai chính sách cho khách hàng)
```

### 2. Column-Level Transitive Lineage:
```text
raw_orders.amount
   └── stg_orders.amount_usd
         └── fct_daily_revenue.daily_revenue
               └── ceo_revenue_dashboard.revenue

kb_documents.content
   └── kb_active_docs.content
         └── rag_index.embedding
               └── support_agent.answer
```

---

## Mitigation
1. **Kích hoạt Data Contract Enforcement:** Thiết lập validator ở cổng nạp (`src/contract_validator.py`). Tự động chặn pipeline (`block`) khi có lỗi critical và cách ly bản ghi vi phạm (`quarantine_records`) vào vùng kiểm toán.
2. **Sửa lỗi dbt Mart Model:** Cập nhật `fct_daily_revenue.sql` với CTE `select distinct customer_id from {{ ref('stg_customers') }} where is_active = true`, bổ sung singular test và dbt unit tests ngăn ngừa fan-out join.
3. **Phục hồi tiến trình KB Ingestion:** Đồng bộ lại tài liệu tri thức, cấu hình bộ giám sát độ trễ `rag_index_freshness` cảnh báo tức thì khi vượt 60 phút.

---

## Recovery
1. Chạy lại `python scripts/reset_lab.py` để khôi phục trạng thái chuẩn sạch.
2. Thực hiện `python scripts/sync_dbt_seeds.py` và `dbt build --project-dir dbt_project --profiles-dir dbt_project`: toàn bộ 19 model/test/unit test thành công.
3. Chạy `python scripts/run_baseline.py` và `python gx/validate_orders.py`: hệ thống đạt chuẩn 100%.

---

## Verification
- [x] **Contract healthy:** 0 failed checks, 0 critical failures, action = `pass`.
- [x] **dbt tests healthy:** 19/19 nodes passed (2 unit tests, 12 data tests, 3 models, 2 seeds).
- [x] **Anomaly returned to expected range:** Volume 600 đơn trong ngưỡng kiểm soát, MAD detector ổn định.
- [x] **SLO healthy / budget understood:** Burn rate = 0.00x, budget tiêu thụ 0%, paging cleared (`page: False`).
- [x] **Downstream output verified:** Doanh thu trên `fct_daily_revenue` khớp 100% với đơn hàng thực tế; Knowledge Base cập nhật văn bản mới nhất.

---

## Prevention / Action Items
| Action | Owner | Deadline | Why |
|---|---|---|---|
| Triển khai Data Contract Gateway trước khi nạp vào Staging / Warehouse | Data Platform Team | 2026-09-05 | Chặn đứng dữ liệu rác/trùng lặp ngay tại biên ingestion |
| Bắt buộc dbt unit test cho toàn bộ model có join dimension SCD Type 2 | Analytics Engineers | 2026-09-08 | Ngăn ngừa lỗi nhân đôi doanh thu do multi-version dimension |
| Áp dụng chính sách cảnh báo Multi-Window Multi-Burn-Rate theo Google SRE | SRE / Observability | 2026-09-10 | Loại bỏ alert fatigue và chỉ page trực đêm khi lỗi kéo dài |
| Tích hợp kiểm tra Freshness tự động cho Knowledge Base RAG pipeline | AI Support Team | 2026-09-12 | Đảm bảo Support Agent luôn sử dụng văn bản chính sách mới nhất |
| Thiết lập Dead-Letter Queue (DLQ) tự động cách ly bản ghi lỗi (Quarantine) | Data Ops | 2026-09-15 | Pipeline tiếp tục chạy với dữ liệu sạch trong khi bản ghi lỗi được lưu để điều tra |
