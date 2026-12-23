# Báo cáo Giai đoạn 3 · Khôi phục khoảng trống dài với công tơ hỗ trợ (Honda P)

**Mã bàn giao:** `t23_delivery_r4` · **Cấu hình khóa:** `configs/evaluation_v3_1.json` (SHA-256 `5a615cddbc83b9fd9b8aa357f9f4a481b7247a31e3cf1f587df2135532b7c456`)
**Chuỗi run đã đối soát:** T11 `t11_inventory` · T14 `t14_full` · Q03 `q03_map_r2` · T18 `t18_cases` · T19 `t19_support` · T20 `t20_training` · T21 `t21_test_r2` · E01 `e01_methods_r3` · E02 `e02_test` · T22 `t22_repro_r2`.

## 1. Tóm tắt kết quả chính và phễu dữ liệu

Trên **4.460 ca đánh giá quý IV/2023 UTC** (39 công tơ, 156.354 ô tham chiếu, 5 độ dài từ 15 phút đến 72 giờ, 3 mức che kênh hỗ trợ 0% / 50% / 100%), **Linear** (và **Blend**, do chọn α = 1 ở cả năm độ dài) đạt nMAE tổng hợp 15 nhóm thấp nhất là **0,4849**, thấp hơn **BoostResidual** (**0,5054**), **PCHIP** (**0,5060**), **SeasonalAdjusted** (**0,5155**), **RidgeResidual** (**3,8097**), **ExtraTrees** (**7,6369**) và **Seasonal** (**7,7086**). Toàn bộ 8 phương pháp dự đoán đủ 100% ở cả ba mức che. Quý IV/2023 đã từng được xem ở T14 nên kết quả này mang tính khám phá hồi cứu.

| Bước trong phễu dữ liệu | Quy mô thực đo trong workspace | Ghi chú nguồn và điều kiện |
| --- | ---: | --- |
| Thư mục URN cục bộ (T11) | 81 URN | Đối chiếu bảng 2 & 4 của Engel và cộng sự |
| Nguồn công suất tác dụng điện P hợp lệ (T11) | 71 tệp gzip | 208.746.721 dòng phút, 1.484.219.373 byte gzip (bài báo báo cáo 57 kênh sau kiểm định §3.1) |
| Bảng công suất 15 phút (T14) | 11.906.542 ô | Khóa `(meter_id, bin_us)` UTC, phạm vi riêng từng kênh |
| Ô tham chiếu hợp lệ (T14) | 4.717.365 ô / 51 công tơ | Đủ 15 vị trí phút UTC, loại khoảng nhật ký đệm ±15 phút và vùng đồng hồ ABB trước 01/04/2020 |
| Đồ thị công tơ hỗ trợ miền fit (T19) | 44/71 công tơ · 440 cạnh | 01/04/2020–25/03/2023 UTC, tối đa 10 kênh/công tơ, ≥1.000 mốc chung |
| Tập ca hồi cứu v3.1 (T18) | 15.365 ca (783.690 ô đáp án) | Fit: 6.219 ca (44 ct) · Val Q2–Q3: 4.686 ca (40 ct) · Test Q4: 4.460 ca (39 ct, 156.354 ô) |

## 2. Độ phủ theo độ dài, mẫu số và lý do nhóm rỗng (T18–T19)

| Độ dài khoảng che | Fit (01/04/2020–25/03/2023) | Kiểm định Q2–Q3 (01/04–24/09/2023) | Chấm Q4 (01/10/2023–01/01/2024) | Công tơ Q4 có 0 ca |
| --- | ---: | ---: | ---: | ---: |
| 15 phút (1 ô) | 1.320 ca / 44 ct | 1.200 ca / 40 ct | 1.170 ca / 39 ct | 32/71 ct |
| 1 giờ (4 ô) | 1.320 ca / 44 ct | 1.200 ca / 40 ct | 1.170 ca / 39 ct | 32/71 ct |
| 6 giờ (24 ô) | 1.320 ca / 44 ct | 1.162 ca / 40 ct | 1.147 ca / 39 ct | 32/71 ct |
| 24 giờ (96 ô) | 1.290 ca / 43 ct | 893 ca / 37 ct | 819 ca / 37 ct | 34/71 ct |
| 72 giờ (288 ô) | 969 ca / 39 ct | 231 ca / 28 ct | 154 ca / 18 ct | 53/71 ct |

- **Khớp T14:** Ba độ dài cũ (15 phút, 1 giờ, 6 giờ) giữ chính xác 3.487 khóa ca test của T14; dự đoán `Linear` khớp 0,0 W.
- **Lý do nhóm rỗng ở Q4:** 32/71 công tơ không có ca ở bất kỳ độ dài nào do `out_of_scope_in_split` hoặc `no_valid_reference_in_split`. Trong 39 công tơ còn lại, có 2 công tơ thiếu ca 24 giờ và 21 công tơ thiếu ca 72 giờ do `max_streak_shorter_than_gap_plus_edges` (ví dụ `H1.Z10` có chuỗi hợp lệ dài nhất 192 ô < 290 ô cần cho 72 giờ, nguyên nhân chính `off_minute_grid`).
- **Mặt nạ kênh hỗ trợ (T19):** Cả 4.460 ca Q4 đều có K ≥ 1 kênh hỗ trợ còn quan sát và cả ba mức che 0% / 50% / 100% đều tạo mặt nạ khác nhau (4.460/4.460 ca đổi mặt nạ ở mỗi cặp mức).

## 3. Sai số khôi phục trên Q4/2023 và tác động mất kênh hỗ trợ (T21 & E02)

### 3.1. Xếp hạng tổng hợp 8 phương pháp (Kiểm định Q2–Q3 vs Q4 và độ nhạy công tơ)

Điểm tổng hợp lấy trung bình theo ca trong từng công tơ, sau đó trung bình đều giữa các công tơ có ca, rồi trung bình đều qua 15 nhóm (5 độ dài × 3 mức che). Đơn vị: **nMAE không có đơn vị** (MAE theo W chia cho thang fit của từng công tơ `max(1 W, mean(|P|))`).

| Phương pháp | Lượt | nMAE Val Q2–Q3 (40 ct / 4.686 ca) | nMAE Q4 toàn bộ (39 ct / 4.460 ca) | nMAE Q4 bỏ H1.Z20 (38 ct) | nMAE Q4 bỏ H2.Z62 (38 ct, E02) | Ghi chú |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| Linear | T21 | 0,4061 | 0,4849 | 0,4787 | 0,2964 | Chỉ dùng 2 biên đích; bất biến theo mức che |
| Blend | T21 | 0,4061 | 0,4849 | 0,4787 | — | T20 chọn α = 1 ở cả 5 độ dài → trùng dự đoán Linear |
| BoostResidual | E02 | 0,3903 | 0,5054 | 0,4986 | 0,3178 | Học phần dư (truth − Linear)/thang fit bằng HistGBR |
| PCHIP | E02 | 0,4141 | 0,5060 | 0,5002 | 0,2988 | 1 ca dự phòng Linear (`H3.Z48`, 1 giờ, `only_two_edges`) |
| SeasonalAdjusted | E02 | 0,3915 | 0,5155 | 0,5086 | 0,3284 | Nội suy phần dư quanh hồ sơ tuần UTC; bất biến theo mức che |
| RidgeResidual | E02 | 2,4340 | 3,8097 | 3,8874 | 3,7094 | Hồi quy Ridge phần dư; nhạy mạnh với ngoại lệ kênh hỗ trợ ở mức 0% |
| ExtraTrees | T21 | 5,8157 | 7,6369 | 7,7541 | — | 100 cây, lá ≥2; dự đoán mức tuyệt đối → sai số lớn khi dịch chuyển phân bố & thang nhỏ |
| Seasonal | T21 | 6,0503 | 7,7086 | 7,8038 | — | Trung vị thứ × ô giờ UTC từ miền fit; bất biến theo mức che |

![Sai số nMAE theo độ dài và mức che](charts/nmae_by_duration_mask.svg)

![Chuyển kỳ Q2-Q3 sang Q4 và độ nhạy công tơ](charts/sensitivity_meters_and_val_vs_q4.svg)

### 3.2. Chi tiết theo độ dài khoảng trống tại mức che 0% và 100% (Toàn bộ 39 công tơ Q4)

| Độ dài | Mẫu số ghép cặp | Phương pháp | Lượt | Mức che | nMAE đều công tơ | nMAE đều ca | MAE công tơ (W) | Điện năng công tơ (kWh) | Ca dự phòng |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 15 phút | 1170 ca / 39 ct | Linear | T21 | 0/50/100% (bất biến) | 0,2927 | 0,2927 | 1.487,00 | 0,372 | 0 |
| 15 phút | 1170 ca / 39 ct | BoostResidual | E02 | 0% | 0,3083 | 0,3083 | 1.607,40 | 0,402 | 0 |
| 15 phút | 1170 ca / 39 ct | BoostResidual | E02 | 100% | 0,2863 | 0,2863 | 1.525,60 | 0,381 | 0 |
| 15 phút | 1170 ca / 39 ct | PCHIP | E02 | 0/50/100% (bất biến) | 0,2912 | 0,2912 | 1.416,13 | 0,354 | 0 |
| 15 phút | 1170 ca / 39 ct | SeasonalAdjusted | E02 | 0/50/100% (bất biến) | 0,3075 | 0,3075 | 1.552,54 | 0,388 | 0 |
| 15 phút | 1170 ca / 39 ct | ExtraTrees | T21 | 0% | 6,1607 | 6,1607 | 2.676,88 | 0,669 | 0 |
| 15 phút | 1170 ca / 39 ct | ExtraTrees | T21 | 100% | 6,1711 | 6,1711 | 2.851,95 | 0,713 | 0 |
| 15 phút | 1170 ca / 39 ct | Seasonal | T21 | 0/50/100% (bất biến) | 6,2528 | 6,2528 | 5.283,57 | 1,321 | 0 |
| 1 giờ | 1170 ca / 39 ct | Linear | T21 | 0/50/100% (bất biến) | 0,3366 | 0,3366 | 1.859,09 | 1,292 | 0 |
| 1 giờ | 1170 ca / 39 ct | BoostResidual | E02 | 0% | 0,3619 | 0,3619 | 2.079,93 | 1,522 | 0 |
| 1 giờ | 1170 ca / 39 ct | BoostResidual | E02 | 100% | 0,3494 | 0,3494 | 2.006,02 | 1,446 | 0 |
| 1 giờ | 1170 ca / 39 ct | PCHIP | E02 | 0/50/100% (bất biến) | 0,3466 | 0,3466 | 1.864,19 | 1,319 | 1 |
| 1 giờ | 1170 ca / 39 ct | SeasonalAdjusted | E02 | 0/50/100% (bất biến) | 0,3543 | 0,3543 | 2.044,46 | 1,407 | 0 |
| 1 giờ | 1170 ca / 39 ct | ExtraTrees | T21 | 0% | 6,1897 | 6,1897 | 2.855,23 | 2,266 | 0 |
| 1 giờ | 1170 ca / 39 ct | ExtraTrees | T21 | 100% | 6,2022 | 6,2022 | 3.120,67 | 2,475 | 0 |
| 1 giờ | 1170 ca / 39 ct | Seasonal | T21 | 0/50/100% (bất biến) | 6,2774 | 6,2774 | 5.233,20 | 5,088 | 0 |
| 6 giờ | 1147 ca / 39 ct | Linear | T21 | 0/50/100% (bất biến) | 0,3711 | 0,3779 | 2.381,77 | 10,182 | 0 |
| 6 giờ | 1147 ca / 39 ct | BoostResidual | E02 | 0% | 0,3963 | 0,4036 | 2.439,56 | 10,210 | 0 |
| 6 giờ | 1147 ca / 39 ct | BoostResidual | E02 | 100% | 0,3854 | 0,3925 | 2.395,89 | 9,896 | 0 |
| 6 giờ | 1147 ca / 39 ct | PCHIP | E02 | 0/50/100% (bất biến) | 0,3750 | 0,3819 | 2.400,71 | 10,403 | 0 |
| 6 giờ | 1147 ca / 39 ct | SeasonalAdjusted | E02 | 0/50/100% (bất biến) | 0,3903 | 0,3975 | 2.454,16 | 10,237 | 0 |
| 6 giờ | 1147 ca / 39 ct | ExtraTrees | T21 | 0% | 6,1893 | 6,3129 | 3.058,15 | 12,870 | 0 |
| 6 giờ | 1147 ca / 39 ct | ExtraTrees | T21 | 100% | 6,2178 | 6,3419 | 3.460,44 | 14,935 | 0 |
| 6 giờ | 1147 ca / 39 ct | Seasonal | T21 | 0/50/100% (bất biến) | 6,3061 | 6,4320 | 6.066,97 | 34,847 | 0 |
| 24 giờ | 819 ca / 37 ct | Linear | T21 | 0/50/100% (bất biến) | 0,6055 | 0,5558 | 3.271,28 | 58,538 | 0 |
| 24 giờ | 819 ca / 37 ct | BoostResidual | E02 | 0% | 0,6070 | 0,5292 | 3.267,25 | 55,218 | 0 |
| 24 giờ | 819 ca / 37 ct | BoostResidual | E02 | 100% | 0,5940 | 0,5240 | 3.200,76 | 51,901 | 0 |
| 24 giờ | 819 ca / 37 ct | PCHIP | E02 | 0/50/100% (bất biến) | 0,6164 | 0,5694 | 3.263,65 | 59,407 | 0 |
| 24 giờ | 819 ca / 37 ct | SeasonalAdjusted | E02 | 0/50/100% (bất biến) | 0,6069 | 0,5345 | 3.189,32 | 52,303 | 0 |
| 24 giờ | 819 ca / 37 ct | ExtraTrees | T21 | 0% | 6,6907 | 8,7656 | 3.632,45 | 56,178 | 0 |
| 24 giờ | 819 ca / 37 ct | ExtraTrees | T21 | 100% | 6,7548 | 8,8167 | 4.198,20 | 67,620 | 0 |
| 24 giờ | 819 ca / 37 ct | Seasonal | T21 | 0/50/100% (bất biến) | 6,8037 | 8,8569 | 6.368,14 | 144,358 | 0 |
| 72 giờ | 154 ca / 18 ct | Linear | T21 | 0/50/100% (bất biến) | 0,8187 | 1,2406 | 1.720,68 | 79,942 | 0 |
| 72 giờ | 154 ca / 18 ct | BoostResidual | E02 | 0% | 0,8604 | 1,2029 | 2.327,54 | 136,539 | 0 |
| 72 giờ | 154 ca / 18 ct | BoostResidual | E02 | 100% | 0,8857 | 1,2082 | 2.667,12 | 163,381 | 0 |
| 72 giờ | 154 ca / 18 ct | PCHIP | E02 | 0/50/100% (bất biến) | 0,9010 | 1,3750 | 1.762,01 | 85,323 | 0 |
| 72 giờ | 154 ca / 18 ct | SeasonalAdjusted | E02 | 0/50/100% (bất biến) | 0,9185 | 1,2156 | 3.434,82 | 219,459 | 0 |
| 72 giờ | 154 ca / 18 ct | ExtraTrees | T21 | 0% | 12,8545 | 20,7758 | 3.489,64 | 229,133 | 0 |
| 72 giờ | 154 ca / 18 ct | ExtraTrees | T21 | 100% | 12,8651 | 20,7748 | 4.028,17 | 263,261 | 0 |
| 72 giờ | 154 ca / 18 ct | Seasonal | T21 | 0/50/100% (bất biến) | 12,9030 | 20,8136 | 4.797,08 | 329,915 | 0 |

### 3.3. Tác động che kênh hỗ trợ (ΔnMAE = nMAE mức che − nMAE mức 0% trên cùng ca)

Các phương pháp chỉ dùng công tơ đích (`Linear`, `Blend`, `Seasonal`, `PCHIP`, `SeasonalAdjusted`) có ΔnMAE = **0,0000** ở mọi độ dài và mức che. Bảng dưới báo trung bình đều theo công tơ trên toàn bộ các ca có mặt nạ thay đổi thực tế (toàn bộ 39 công tơ Q4):

| Độ dài | Cặp ghép đủ điểm | BoostResidual Δ(50%−0%) | BoostResidual Δ(100%−0%) | ExtraTrees Δ(50%−0%) | ExtraTrees Δ(100%−0%) | RidgeResidual Δ(100%−0%) |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 15 phút | 1170 ca / 39 ct | -0,0126 | -0,0221 | 0,0306 | 0,0105 | -11,5204 |
| 1 giờ | 1170 ca / 39 ct | -0,0027 | -0,0125 | 0,0231 | 0,0126 | -11,5376 |
| 6 giờ | 1147 ca / 39 ct | -0,0030 | -0,0109 | 0,0296 | 0,0285 | -11,2059 |
| 24 giờ | 819 ca / 37 ct | 0,0027 | -0,0129 | 0,0612 | 0,0641 | -12,3590 |
| 72 giờ | 154 ca / 18 ct | 0,0280 | 0,0253 | 0,0276 | 0,0106 | -0,0188 |

![Tác động che kênh hỗ trợ ΔnMAE](charts/mask_effect_delta_nmae.svg)

- **Diễn giải chính:** Ở 72 giờ (154 ca / 18 công tơ), che toàn bộ kênh hỗ trợ làm `BoostResidual` tăng sai số thêm **+0,0253 nMAE** (và trên ca ví dụ demo `H3.Z46` khóa `00c656b13951`, nMAE tăng từ **0,1269** → **0,2168** → **0,2420**). Ngược lại, ở 24 giờ (819 ca / 37 công tơ), che 100% làm `BoostResidual` giảm nhẹ **−0,0129 nMAE** (trung bình 3 mức 0,6036 so với Linear 0,6055). Điều này cho thấy kênh hỗ trợ có thể giúp ở khoảng rất dài nhưng cũng dễ mang nhiễu chuyển kỳ vào mô hình học phần dư.
- **Độ nhạy theo công tơ:** Khi loại `H2.Z62` (thang fit chỉ 14,76 W), nMAE tổng hợp Q4 của `Linear` giảm từ **0,4849** xuống **0,2964**, `PCHIP` đạt **0,2988**, `BoostResidual` đạt **0,3178**; ở 72 giờ (140 ca / 17 ct), `Linear` đạt 0,1684 (trung bình đều công tơ) so với `BoostResidual` 0,2126 (nhưng tính theo trung bình đều ca, `BoostResidual` đạt 0,1358 thấp hơn `Linear` 0,1773 — phản ánh sự chênh lệch trọng số giữa công tơ có nhiều và ít ca dài).

## 4. Ví dụ đợt thiếu tự nhiên thực tế từ bản đồ chất lượng (Q03 / Q05)

Khác với tập ca chủ động che có hạn mức 30 ca/công tơ/độ dài ở trên, phân bố gián đoạn thực tế trong toàn lịch sử 71 kênh (`runs/q03_map_r2`, 136.514 đợt) chủ yếu là các khoảng ngắn: **97,22%** đợt dài dưới 1 giờ (132.718 đợt), trong khi 142 đợt dài 24–<72 giờ và 256 đợt dài ≥72 giờ. Tổng cộng **103.239/136.514 đợt (75,63%)** có ít nhất một công tơ khác hợp lệ suốt đợt.

| Nhóm thời lượng đợt thật (Q03) | Tổng số đợt | Có ≥1 kênh hợp lệ suốt đợt | Tỷ lệ liên tục | Có ≥1 ô hỗ trợ | 0 ô hỗ trợ |
| --- | ---: | ---: | ---: | ---: | ---: |
| <1 giờ (1–3 ô) | 132.718 | 100.091 | 75,42% | 100.661 | 32.057 |
| 1–<6 giờ (4–23 ô) | 2.683 | 2.295 | 85,54% | 2.572 | 111 |
| 6–<24 giờ (24–95 ô) | 715 | 649 | 90,77% | 710 | 5 |
| 24–<72 giờ (96–287 ô) | 142 | 130 | 91,55% | 140 | 2 |
| ≥72 giờ (≥288 ô) | 256 | 74 | 28,91% | 250 | 6 |

Các đợt thật dưới đây đã được đối soát trực tiếp với panel T14, đồ thị kênh hỗ trợ T19 và khoảng nhật ký T11, và tích hợp sẵn trong tab thứ hai của demo:

| Công tơ | Khoảng thời gian UTC | Thời lượng | Ô được hỗ trợ | Kênh liên tục (cả hệ / top-10 T19) | Lý do T14 chính | Liên kết nhật ký T11 |
| --- | --- | ---: | ---: | ---: | --- | ---: |
| `H1.Z11` | [2020-12-04 09:00 UTC, 2020-12-04 15:00 UTC) | 24 ô (360 phút) | 24/24 | 24 (4/10) | `missing_minute:23, off_minute_grid:1` | 0 |
| `H3.Z48` | [2023-01-30 16:30 UTC, 2023-01-31 16:30 UTC) | 96 ô (1.440 phút) | 96/96 | 22 (7/10) | `missing_minute:96` | 0 |
| `H3.Z48` | [2023-04-14 12:30 UTC, 2023-04-17 13:00 UTC) | 290 ô (4.350 phút) | 290/290 | 15 (4/10) | `missing_minute:290` | 0 |
| `H1.Z21` | [2023-04-29 04:00 UTC, 2023-04-29 10:00 UTC) | 24 ô (360 phút) | 1/24 | 0 (0/10) | `issue_interval:23, missing_minute:1` | 1 |
| `H3.Z71` | [2023-09-15 07:15 UTC, 2023-09-18 08:45 UTC) | 294 ô (4.410 phút) | 0/294 | 0 (0/10) | `issue_interval:195, missing_minute:99` | 80 |

![Phân bố đợt thiếu tự nhiên Q03 và chi phí suy luận T22](charts/natural_episodes_and_costs.svg)

## 5. Kiểm chứng tái tạo và chi phí tài nguyên (T22)

Lượt tái tạo `t22_repro_r2` (kế thừa chuỗi dựng mới `runs/t22_repro_{t18,t19,t20,t21,e01,e02}` từ `runs/t22_repro`, chạy trên `AMD Ryzen 7 7735HS with Radeon Graphics`, RAM 14,4 GiB, Python 3.12, scikit-learn `1.9.1`) đạt **78/78** phép kiểm trong dung sai đã đăng ký (`abs=10⁻⁸`, `rel=10⁻¹²`):
- T18 (6/6 tệp) và T19 (7/7 tệp) khớp SHA-256 tuyệt đối.
- T20 khớp SHA-256 trên 44/44 mô hình ExtraTrees, `profiles.json`, `selection.json` và 89.034 dòng điểm kiểm định; E01 khớp SHA-256 trên 88/88 mô hình Ridge/Boost và 0,0 W trên toàn bộ 558.432 × 5 ô kiểm định.
- T21 (1.876.248 dự đoán) và E02 (2.345.310 dự đoán) đều có sai khác dự đoán lớn nhất **0,0 W**; `case_scores.csv` và `mask_deltas.csv` khớp SHA-256; các bảng tổng hợp khớp trong 1,16 × 10⁻¹⁰; tính lại độc lập từ `predictions.parquet` và `truth.parquet` bằng pandas khớp trong **3.49e-10**.
- Tất cả các công đoạn đều nằm trong ngân sách (`tree_rss_limit = 3.072 MiB`, `artifact_cap = 1.024 MiB/run`, `fit_limit = 120 s/công tơ`).

### 5.1. Chi phí theo công đoạn (chuỗi tái tạo `t22_repro`)

| Công đoạn | Run gốc (wall s / MiB) | Run tái tạo | Wall tái tạo (s) | RSS đỉnh thực đo (MiB) | Dung lượng (MiB) | Trong ngân sách |
| --- | --- | --- | ---: | ---: | ---: | --- |
| T18 | `t18_cases` (32,2s / 22,3 MiB) | `t22_repro_t18` | 46,55 | 364,7 | 22,30 | Đạt |
| T19 | `t19_support` (19,6s / 8,8 MiB) | `t22_repro_t19` | 23,99 | 334,0 | 8,84 | Đạt |
| T20 | `t20_training` (295,2s / 938,8 MiB) | `t22_repro_t20` | 309,92 | 764,5 | 938,80 | Đạt |
| T21 | `t21_test_r2` (30,1s / 41,5 MiB) | `t22_repro_t21` | 24,55 | 1.361,4 | 41,46 | Đạt |
| E01 | `e01_methods_r3` (31,9s / 41,4 MiB) | `t22_repro_e01` | 34,70 | 749,0 | 41,44 | Đạt |
| E02 | `e02_test` (22,7s / 57,2 MiB) | `t22_repro_e02` | 21,99 | 1.366,1 | 57,17 | Đạt |

### 5.2. Chi phí huấn luyện và suy luận cô lập theo từng phương pháp (Q4: 4.460 ca × 3 mức = 469.062 ô–kịch bản)

| Phương pháp | Lượt | Công tơ fit | Thời gian fit tái tạo (s) | Lưu trữ mô hình (MiB) | Suy luận cô lập Q4 (wall s) | Tính dự đoán thuần (s) | RSS đỉnh cô lập (MiB) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Linear | T21 | 0 | 0,00 | 0,000 | 3,96 | 0,133 | 331,1 |
| Seasonal | T21 | 0 | 0,00 | 0,981 | 3,08 | 0,133 | 329,3 |
| Blend | T21 | 0 | 0,00 | 0,981 | 2,73 | 0,137 | 331,3 |
| ExtraTrees | T21 | 44 | 58,70 | 926,951 | 14,29 | 2,674 | 583,7 |
| PCHIP | E02 | 0 | 0,00 | 0,000 | 3,44 | 1,043 | 329,2 |
| SeasonalAdjusted | E02 | 0 | 0,00 | 0,981 | 2,92 | 0,368 | 329,3 |
| RidgeResidual | E02 | 44 | 13,87 (gộp E01) | 0,066 | 4,57 | 0,098 | 354,8 |
| BoostResidual | E02 | 44 | 13,87 (gộp E01) | 3,560 | 6,06 | 1,164 | 357,3 |

## 6. Giới hạn hiện tại và căn cứ quyết định thử BRITS ở giai đoạn sau

### Giới hạn cần nêu rõ khi báo cáo
- **Tính khám phá trên Q4/2023:** Kỳ quý IV/2023 từng được dùng ở T14 và chọn phương án val Q2–Q3 dựa trên độ phủ T17; kết quả đo sai số trên đoạn quan sát hợp lệ được chủ động che, không suy ra sai số trên các đợt thiếu tự nhiên không có đáp án.
- **Tác động của công tơ thang nhỏ và chuyển mùa:** `H2.Z62` (thang fit 14,76 W) làm tăng vọt nMAE khi công suất Q4 đổi mức, làm khác biệt rõ giữa toàn mẫu (0,4849) và mẫu bỏ `H2.Z62` (0,2964). Các mô hình học từ miền fit 2020–03/2023 chưa thích nghi tốt với dịch chuyển mức nền ở cuối năm 2023.
- **Diễn giải kịch bản mất kênh 0/50/100%:** Phép thử che theo thứ hạng Spearman đo tác động tổng hợp của việc mất các kênh xếp hạng đầu; muốn tách riêng vai trò *danh tính kênh* khỏi *số lượng quan sát bị mất*, cần bổ sung đối chứng ghép lượng mất từng mốc ngoài đồ thị như §2.2 bản thảo.
- **Hạ tầng và học phần:** Mọi phép đo thực hiện trên một máy laptop CPU (Spark local[2] và DuckDB/scikit-learn 1–2 luồng). Nếu rubric học phần yêu cầu triển khai cụm Spark nhiều nút, cần bổ sung bước chạy kiểm chứng trên cụm được cấp.

### Quyết định về BRITS sau T23
Theo điều kiện trong `SPEC.md` (căn cứ vào sai số còn lại ở ca dài, số ca đủ lịch sử và chi phí đo trên máy), **chưa khuyến nghị triển khai BRITS trong phạm vi CPU cục bộ hiện tại; chỉ mở nhánh BRITS ở giai đoạn sau khi thỏa ba điều kiện:**
1. **Sai số còn lại và dịch chuyển phân bố:** Ở 24–72 giờ trên Q4, `Linear` vẫn đạt 0,6055 / 0,8187 (và 0,4717 / 0,1684 khi bỏ `H2.Z62`), trong khi `BoostResidual` dù cải thiện mạnh trên kiểm định Q2–Q3 (0,6409 / 0,6357) lại không giữ được ưu thế trên Q4 (0,6070 / 0,8604 ở mức 0%). Trước khi dùng mô hình chuỗi sâu nặng hơn như BRITS, cần giải quyết nguồn gốc dịch chuyển mức nền/mùa vụ giữa kỳ huấn luyện và kỳ kiểm tra.
2. **Số ca dài đủ lịch sử còn hạn chế:** Ở 72 giờ, tập fit có 969 ca (39 công tơ), kiểm định có 231 ca (28 công tơ) và Q4 chỉ còn 154 ca trên 18 công tơ (không có công tơ tòa H1 nào), nên dễ quá khớp với mạng RNN hai chiều nhiều tham số.
3. **Chi phí tài nguyên trên CPU cục bộ:** Trên máy hiện tại chưa có GPU/PyTorch cho bài toán này; riêng `ExtraTrees` đã chiếm 309,9 s (926,95 MiB mô hình) còn `BoostResidual` chỉ tốn 13,9 s (3,56 MiB). Nếu có ngân sách GPU riêng sau T23, thử nghiệm BRITS phải giữ nguyên khóa ca T18, mặt nạ T19 và đặt cạnh `Linear` cùng `BoostResidual` để đối chiếu công bằng cả sai số lẫn chi phí.

## 7. Hướng dẫn mở demo cục bộ từ gói bàn giao

Từ thư mục giải nén `honda-phase3-demo.zip` (hoặc trực tiếp từ workspace với `-- --bundle runs/t23_delivery_r4/bundle`):

```bash
python -m venv .venv
.venv/bin/python -m pip install -r requirements-demo.txt
.venv/bin/python verify_demo.py
.venv/bin/python -m streamlit run app/main.py --server.address 127.0.0.1
```

Giao diện gồm hai tab: tab đầu cho phép chọn công tơ (gồm cả nhóm rỗng kèm lý do), độ dài (15 phút–72 giờ), tháng UTC, **mức che kênh hỗ trợ (0% / 50% / 100%)**, chọn trong 8 phương pháp và bật/tắt đường tham chiếu; tab thứ hai trình bày các **đợt thiếu tự nhiên thực tế** từ bản đồ chất lượng Q03 cùng độ phủ kênh hỗ trợ ngoài thực tế.
