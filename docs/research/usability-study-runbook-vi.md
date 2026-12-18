# Quy trình & Bộ tài liệu Thực nghiệm Người dùng Thật (`MANUAL` vs `AI_ASSISTED`)

> **Trạng thái:** Sẵn sàng thu thập dữ liệu (`PENDING HUMAN PARTICIPANTS`).
> **Kiến trúc kiểm chứng:** `multi_agent_1x3` (1 `homecare_orchestrator` + 3 chuyên viên: `diagnostic_agent`, `maintenance_planning_agent`, `service_lifecycle_agent`).
> **Chuẩn đánh giá:** ISO 9241-11:2018 (Effectiveness, Efficiency, Satisfaction).
> **Lưu ý:** Chỉ dùng tài khoản tổng hợp trên môi trường DEV cô lập. Không thu thập SĐT, địa chỉ thật, mật khẩu, thẻ thanh toán thật, hay nội dung chat thô vào tệp xuất telemetry.

---

## 1. Mục tiêu & Thiết kế thực nghiệm
- **Câu hỏi nghiên cứu (RQ):** Việc tích hợp Trợ lý AI lai (`AI_ASSISTED`) vào ứng dụng HomeCare ảnh hưởng như thế nào đến **hiệu quả hoàn thành nhiệm vụ** (`TCR`, `TCR_verified`), **hiệu suất tương tác** (`Time on Task`, số lượt thao tác) và **mức độ hài lòng** (`SUS`) so với cách sử dụng ứng dụng truyền thống (`MANUAL`)?
- **Thiết kế:** Ghép cặp trong cùng chủ thể (**within-subject**). Mỗi người tham gia thực hiện **cả 2 điều kiện** (`MANUAL` và `AI_ASSISTED`) trên 2 bộ tác vụ tương đương (**Bộ A** và **Bộ B**).
- **Quy mô đề xuất:** **12 người** (tối thiểu 8 người cho pilot; chia đều 6 người nhóm AB và 6 người nhóm BA để triệt tiêu hiệu ứng học thuộc app).

---

## 2. Bảng phân bổ đối trọng thứ tự (Counterbalancing — 12 người)

| Mã phiên | Nhóm | Block 1 (Điều kiện + Bộ task) | Block 2 (Điều kiện + Bộ task) |
|---|---|---|---|
| `P01`, `P05`, `P09` | AB-1 | `MANUAL` (Bộ A) | `AI_ASSISTED` (Bộ B) |
| `P02`, `P06`, `P10` | BA-1 | `AI_ASSISTED` (Bộ A) | `MANUAL` (Bộ B) |
| `P03`, `P07`, `P11` | AB-2 | `MANUAL` (Bộ B) | `AI_ASSISTED` (Bộ A) |
| `P04`, `P08`, `P12` | BA-2 | `AI_ASSISTED` (Bộ B) | `MANUAL` (Bộ A) |

---

## 3. Phiếu thông tin & Đồng thuận tham gia (Consent Form mẫu)

- **Đề tài:** Đánh giá khả năng sử dụng Trợ lý AI trong ứng dụng quản lý và chăm sóc thiết bị gia đình HomeCare.
- **Thời lượng:** Khoảng 30–40 phút (5 phút làm quen, 2 block × 10–12 phút, 2 lần điền bảng hỏi SUS ngắn).
- **Dữ liệu thu thập:** Ứng dụng ghi nhận thời điểm bắt đầu/kết thúc từng tác vụ, số lần chuyển màn hình/bấm nút và kết quả hoàn thành trên **tài khoản mẫu**. Không ghi hình khuôn mặt, không thu thập SĐT/địa chỉ thật, không lưu nội dung câu hỏi cá nhân vào bộ dữ liệu phân tích.
- **Quyền người tham gia:** Tham gia hoàn toàn tự nguyện; có thể dừng bất kỳ lúc nào mà không cần nêu lý do. Đây là bài đánh giá **ứng dụng**, không phải đánh giá người dùng.
- **Xác nhận:** *"Tôi đã đọc thông tin trên và đồng ý tham gia phiên thử nghiệm."* — Mã ẩn danh: `P__` · Ngày: `____-__-__` · Ký/tích: `[ ]`.

---

## 4. Bộ kịch bản tác vụ tương đương (Bộ A & Bộ B)

*(Mỗi tác vụ giới hạn tối đa 3–4 phút. Điều phối viên **không** chỉ cách bấm nút; chỉ nhắc đọc lại đề nếu người tham gia hỏi.)*

| Mã | Mục tiêu | Bộ A | Bộ B | Cách đối chiếu DB Java (`outcomes.json`) |
|---|---|---|---|---|
| `T01` | Tra cứu bảo hành | Kiểm tra máy lạnh **phòng khách** còn bảo hành đến ngày nào. | Kiểm tra máy lạnh **phòng ngủ** còn bảo hành đến ngày nào. | So khớp câu trả lời với `GET /api/v1/devices/{id}/warranties` |
| `T02` | Tra cứu lịch bảo dưỡng | Xem ngày đến hạn bảo dưỡng tiếp theo của máy lạnh **Daikin**. | Xem ngày đến hạn bảo dưỡng tiếp theo của máy lạnh **LG**. | So khớp với `GET /api/v1/devices/{id}/maintenance-schedules` |
| `T03` | Tạo lịch nhắc bảo dưỡng | Tạo lịch nhắc *"Vệ sinh lưới lọc"* chu kỳ **3 tháng** cho 1 thiết bị. | Tạo lịch nhắc *"Kiểm tra gas"* chu kỳ **6 tháng** cho 1 thiết bị. | Kiểm tra có đúng 1 bản ghi mới trong `maintenance_schedules` (không trùng) |
| `T04` | Tìm dịch vụ phù hợp | Tìm dịch vụ **vệ sinh máy lạnh** có giá niêm yết thấp nhất. | Tìm dịch vụ **sửa chữa máy lạnh** yêu cầu khảo sát báo giá. | So khớp với `GET /api/v1/services` |
| `T05` | Mở luồng đặt lịch (handoff) | Chọn 1 dịch vụ vệ sinh máy lạnh và đi tới màn hình xác nhận đặt lịch. | Chọn 1 dịch vụ kiểm tra tủ lạnh và đi tới màn hình xác nhận đặt lịch. | Kiểm tra mở đúng màn hình / tạo booking đúng trong `bookings` (nếu yêu cầu gửi) |

*(Ghi chú: Tính năng **chẩn đoán ảnh đa phương thức** chỉ có ở `AI_ASSISTED`, nên cho người dùng thử thêm 1 tác vụ mở rộng `T06_EXPLORATORY` ở cuối phiên bằng ảnh mẫu sinh bởi AI — không gộp vào bảng so sánh ghép cặp `MANUAL` vs `AI_ASSISTED`.)*

---

## 5. Bảng hỏi SUS tiếng Việt (10 câu, thang Likert 1–5)

*Điền **2 lần**: 1 lần ngay sau Block `MANUAL`, 1 lần ngay sau Block `AI_ASSISTED`.*
*(1 = Hoàn toàn không đồng ý · 2 = Không đồng ý · 3 = Trung lập · 4 = Đồng ý · 5 = Hoàn toàn đồng ý)*

1. Tôi nghĩ rằng mình sẽ muốn sử dụng tính năng/cách làm này thường xuyên.
2. Tôi thấy cách làm này phức tạp một cách không cần thiết.
3. Tôi thấy cách làm này dễ sử dụng.
4. Tôi nghĩ rằng mình cần sự hỗ trợ của người có chuyên môn mới sử dụng được.
5. Tôi thấy các chức năng trong cách làm này được tích hợp tốt với nhau.
6. Tôi thấy có quá nhiều sự thiếu nhất quán trong cách làm này.
7. Tôi nghĩ rằng đa số mọi người sẽ học cách sử dụng rất nhanh.
8. Tôi thấy cách làm này khá rườm rà khi sử dụng.
9. Tôi cảm thấy rất tự tin khi sử dụng cách làm này.
10. Tôi phải học rất nhiều thứ trước khi có thể bắt đầu sử dụng.

*Câu hỏi mở rộng (Likert 1–5, ghi nhận thêm):*
- `Q11`: Thông tin/giá cả/lịch hẹn hiển thị rõ ràng và dễ tin cậy.
- `Q12`: Tôi hiểu mình cần làm bước nào tiếp theo khi thao tác.
- `Q13`: Ghi chú tự do (điểm thích nhất / điểm gây khó hiểu nhất).

---

## 6. Checklist vận hành 1 phiên (30–40 phút)

### Trước khi bắt đầu
- [ ] Khởi động stack DEV: 8 Java services (`8080`, `8082–8088`), `homecare-ai-agent` (`uvicorn` + `worker`), Redis, RabbitMQ.
- [ ] Cài sẵn `app-customer-debug.apk` bản mới nhất lên thiết bị/emulator, bật `adb reverse tcp:8080 tcp:8080`.
- [ ] Reset/khôi phục dữ liệu mẫu về trạng thái sạch (`demo-customer-01@homecare.test` hoặc tài khoản mẫu riêng cho phiên).
- [ ] Xác nhận điều phối viên đã ghi mã phiên `P__` theo bảng đối trọng mục 2.

### Trong phiên
- [ ] Giải thích nhanh mục tiêu và ký/xác nhận Consent Form (3 phút).
- [ ] Cho người tham gia làm quen app 2 phút (1 thao tác không tính điểm).
- [ ] **Block 1:** Bật session telemetry (`StudySessionRegistry.start("P01", "T01", "MANUAL")`), đọc từng tác vụ `T01`→`T05`, ghi lại câu trả lời đối chiếu.
- [ ] Thu **bảng hỏi SUS** cho Block 1 ngay khi xong.
- [ ] Nghỉ 1 phút. Đăng xuất/chuyển sang **Block 2** (`AI_ASSISTED`), lặp lại `T01`→`T05` với bộ task còn lại.
- [ ] Thu **bảng hỏi SUS** cho Block 2 + (tùy chọn) thử `T06_EXPLORATORY` với ảnh mẫu.

### Sau phiên — Xuất & tính điểm tự động
1. Xuất bảng `ai_study_telemetry_events` (chỉ các cột không chứa PII) ra `study_export.json`.
2. Chuẩn bị `outcomes.json` (bắt buộc boolean `true`/`false`, khóa `session:condition:task`):
   ```json
   {
     "P01:MANUAL:T01": { "verified": true, "source": "GET /api/v1/devices/.../warranties" },
     "P01:AI_ASSISTED:T03": { "verified": true, "source": "GET /api/v1/devices/.../maintenance-schedules" }
   }
   ```
3. Chuẩn bị `sus.json` (đúng 10 số nguyên `1..5` cho mỗi điều kiện):
   ```json
   {
     "P01": {
       "MANUAL": [3, 3, 4, 2, 3, 2, 4, 3, 3, 2],
       "AI_ASSISTED": [5, 1, 5, 1, 4, 1, 5, 1, 4, 1]
     }
   }
   ```
4. Chạy script đánh giá từ `homecare-ai-agent/`:
   ```powershell
   uv run --no-sync python scripts/evaluate_study.py --input study_export.json --outcomes outcomes.json --sus sus.json
   ```
5. Lưu JSON đầu ra kèm `study_export.json`, `outcomes.json`, `sus.json` vào `homecare-evidence/user-study/<YYYY-MM-DD>/` và tạo mã băm SHA-256.
