# Khôi phục công suất điện từ dữ liệu Honda

Nhóm dùng Apache Spark để tổng hợp [số đo công suất tác dụng tại Honda Offenbach](https://doi.org/10.5061/dryad.73n5tb363) theo khoảng 15 phút. Thí nghiệm so sánh 8 phương pháp khôi phục khoảng trống từ 15 phút đến 72 giờ khi che thêm 0%, 50% hoặc 100% số công tơ hỗ trợ.

## Trình bày trực tiếp môn Big Data

Mở thư mục gốc của nhánh `dev` trên máy đã cài môi trường dự án rồi chạy

```bash
bash scripts/demo_big_data.sh
```

Mở [Honda Power](http://127.0.0.1:8517). Khi tập, bấm **Lời dẫn** để chọn [bản 4 phút hoặc 8 phút](docs/KICH_BAN_DEMO_BIG_DATA.md). Mỗi màn hình có thao tác, lời nói và mục **Khi thầy cô hỏi** riêng. Nhấn Esc để đóng lời dẫn. Khi trình bày, giới thiệu biểu đồ rồi bật **Che 72 giờ**. Dùng nút xanh để chuyển qua sáu mục. Bấm F11 để chiếu toàn màn hình. Dừng máy chủ bằng Ctrl+C.

- [Dashboard](app/defense.py) cần các thư mục `runs/t13_scaling_r3`, `runs/t14_full`, `runs/q04_benchmark` và `runs/t23_delivery_r4/bundle` trên nhánh `dev`. Gói ZIP T23 cũ chỉ chứa phần xem kết quả. Không cần thư mục nguồn Honda hay huấn luyện lại.
- Nếu chuyển máy, dùng Python 3.12, chạy `uv venv --python 3.12 .venv` rồi `uv pip install --python .venv/bin/python -r requirements.txt`. Trên Windows, khởi động bằng `.venv\Scripts\python.exe -m streamlit run app/defense.py --server.address 127.0.0.1 --server.port 8517`.
- Nút **Chạy Spark SQL** dùng Java 17 hoặc 21 và PySpark để đối chiếu lại độ phủ của 71 tệp Parquet. Đặt `JAVA_HOME` hoặc dùng JRE 21 sẵn trong `.runtime` trên máy phát triển. Mỗi lượt lưu ở `runs/demo_coverage_*`. Khi chưa chạy, bảng ghi rõ kết quả đã lưu. Các phần còn lại hoạt động độc lập với Java.

## Nội dung kho mã

| Thư mục | Nội dung |
| --- | --- |
| [src/honda/](src/honda/) và [configs/](configs/) | Xử lý dữ liệu, tạo khoảng trống, huấn luyện và chấm điểm |
| [results/](results/) | [Báo cáo](results/report.md), [bảng số liệu](results/tables/) và [biểu đồ](results/charts/) |
| [app/](app/) | Giao diện Streamlit để xem từng ca và các đợt thiếu tự nhiên |
| [scripts/](scripts/) và [tests/](tests/) | Đối soát kết quả và kiểm thử |
| [docs/](docs/) | [Thiết kế thí nghiệm](docs/project/SPEC.md#giai-doan-3), [hướng dẫn chạy](docs/reproduce.md) và [tài liệu bảo vệ](docs/huong_dan_bao_ve.md) |

## Kết quả quý IV/2023

Trên **4.460 ca thử nghiệm ở 39 công tơ**, Linear và Blend cùng đạt nMAE thấp nhất **0,4849**. Blend chọn trọng số 1 cho Linear ở cả 5 độ dài. Đây là đánh giá hồi cứu trên các đoạn có số đo tham chiếu.

- [So sánh 8 phương pháp](results/tables/comparison_all.csv) và [sai số theo độ dài](results/tables/summary_all.csv)
- [Thay đổi sai số khi mất công tơ hỗ trợ](results/charts/mask_effect_delta_nmae.svg) và [bảng số liệu](results/tables/mask_effect_all.csv)
- [Tải demo độc lập](https://github.com/duck091256/honda-power-reconstruction/raw/refs/heads/dev/runs/t23_delivery_r4/honda-phase3-demo.zip) · [Cách mở demo](docs/reproduce.md#demo) · [Dữ liệu từng lượt chạy](https://github.com/duck091256/honda-power-reconstruction/tree/dev/runs)

Kiểm tra SHA-256 của 12 tệp kết quả từ thư mục gốc với Python 3.11 trở lên.

```bash
python scripts/verify_results.py
```
