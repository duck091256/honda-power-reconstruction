# Kết quả khôi phục công suất

[Báo cáo và biểu đồ](report.md) tổng hợp lượt chạy [`t23_delivery_r4`](https://github.com/duck091256/honda-power-reconstruction/tree/dev/runs/t23_delivery_r4). Quý IV/2023 đã được xem ở giai đoạn trước nên kết quả có tính thăm dò.

| Khoảng che | Số ca | Số công tơ |
| --- | ---: | ---: |
| 15 phút | 1.170 | 39 |
| 1 giờ | 1.170 | 39 |
| 6 giờ | 1.147 | 39 |
| 24 giờ | 819 | 37 |
| 72 giờ | 154 | 18 |

## Cách đọc bảng

- [Xếp hạng](tables/comparison_all.csv) dùng `scope=all` cho toàn bộ mẫu. nMAE càng thấp càng tốt. Mỗi nhóm độ dài và mức che có trọng số bằng nhau.
- [Sai số theo nhóm](tables/summary_all.csv) dùng `n_bins` cho số ô 15 phút và `level_pct` cho tỷ lệ công tơ hỗ trợ bị che. Các cột `meter_*` cho mỗi công tơ trọng số bằng nhau, còn `case_*` cho mỗi ca trọng số bằng nhau.
- [Ảnh hưởng của việc che thêm](tables/mask_effect_all.csv) so sánh cùng một ca với mức che 0%. Giá trị `meter_delta_nmae` dương nghĩa là sai số tăng.
- [Các đợt thiếu tự nhiên](tables/q03_bucket_summary.csv) cho biết độ phủ của các kênh hỗ trợ trong toàn bộ lịch sử. Những đợt này thiếu số đo tham chiếu nên không dùng để tính sai số khôi phục.

[Chi phí từng bước](tables/stage_costs.csv) · [Chi phí từng phương pháp](tables/method_costs.csv) · [Kết quả tái tạo](reproduction.json) · [SHA-256](checksums.json)
