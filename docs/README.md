# Tài liệu đồ án Honda

| Mục đích | Tài liệu |
| --- | --- |
| Đọc kết quả chính | [Báo cáo tổng hợp](../results/report.md) · [Bảng sai số](../results/tables/summary_all.csv) · [Biểu đồ](../results/charts/) |
| Xem thử một ca | [Mở demo Streamlit](reproduce.md#demo) · [Kịch bản bảo vệ](huong_dan_bao_ve.md) |
| Chuẩn bị báo cáo | [Checklist](checklist_bao_cao.md) · [Bằng chứng theo giai đoạn](project/STATUS.md) |
| Tìm hiểu phương pháp | [Nguồn dữ liệu](project/feasibility.md) · [Đặc tả](project/SPEC.md) · [Tiêu chí nghiệm thu](project/REVIEW.md) |
| Chạy lại thí nghiệm | [Cài đặt và tái tạo](reproduce.md) · [Cấu hình đánh giá](../configs/evaluation_v3_1.json) |
| Tra cứu lịch sử | [Kế hoạch](project/PLAN.md) · [Nhật ký thực nghiệm](project/TASK.md) · [Đề xuất và kết quả pilot](archive/) |

## Đọc mã theo luồng dữ liệu

1. [Kiểm kê nguồn](../src/honda/inventory.py) và [dựng bảng công suất 15 phút](../src/honda/scale.py) từ các tệp đo từng phút.
2. [Lập bản đồ chất lượng](../src/honda/quality_workflow.py) để xác định các đợt thiếu tự nhiên và công tơ còn quan sát được.
3. [Chọn đoạn có số đo tham chiếu](../src/honda/phase3_cases.py) và [che thêm công tơ hỗ trợ](../src/honda/phase3_support.py) trên cùng một ca.
4. [Huấn luyện](../src/honda/phase3_training.py), [thử các phương pháp bổ sung](../src/honda/phase3_extension.py) và [chấm dự đoán](../src/honda/phase3_test.py).
5. [Đối soát lượt chạy lại](../src/honda/phase3_repro.py) và [đóng gói demo](../src/honda/phase3_delivery.py).
