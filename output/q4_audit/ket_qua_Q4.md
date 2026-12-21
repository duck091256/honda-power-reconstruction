# Khôi phục công suất Honda trong quý IV/2023

Hai lượt chấm dùng 4.460 ca trên 39 công tơ, với 156.354 ô công suất được chủ động che. Mỗi ca có ba kịch bản mất kênh hỗ trợ. T21 dùng bốn phương pháp đã khóa ở T20. E02 dùng bốn phương pháp bổ sung đã học từ E01 và đối chứng Linear. Cả hai lượt tạo dự đoán và ghi tệp trước khi nối đáp án.

| Phương pháp | nMAE kiểm định Q2–Q3 | nMAE Q4 |
|---|---:|---:|
| Linear | 0,4061 | 0,4849 |
| Blend | 0,4061 | 0,4849 |
| Boosting học phần dư | 0,3903 | 0,5054 |
| PCHIP | 0,4141 | 0,5060 |
| Nội suy đã trừ mùa vụ | 0,3915 | 0,5155 |
| Ridge học phần dư | 2,4340 | 3,8097 |
| ExtraTrees | 5,8157 | 7,6369 |
| Seasonal | 6,0503 | 7,7086 |

nMAE thấp hơn biểu thị sai số nhỏ hơn. Trong mỗi nhóm, lấy trung bình theo ca của từng công tơ, sau đó lấy trung bình đều giữa các công tơ có ca. Điểm tổng hợp cho mỗi tổ hợp độ dài và mức che trọng số 1/15. Blend đã chọn trọng số Linear bằng 1 trên cả năm độ dài ở T20.

## Khoảng trống dài khi giữ các kênh hỗ trợ còn quan sát

| Độ dài | Số ca và công tơ Q4 | Linear Q4 | Boosting phần dư Q4 | Nội suy đã trừ mùa vụ Q4 |
|---|---:|---:|---:|---:|
| 24 giờ | 819 ca / 37 công tơ | 0,6055 | 0,6070 | 0,6069 |
| 72 giờ | 154 ca / 18 công tơ | 0,8187 | 0,8604 | 0,9185 |

Ở mức che 0%, boosting học phần dư đã giảm nMAE ở cả 24 và 72 giờ trong miền kiểm định. Trên Q4, Linear có nMAE thấp hơn ở cả hai nhóm này. Khi lấy trung bình đều cả ba mức che ở 24 giờ, boosting đạt 0,6036 và Linear đạt 0,6055. Tại 72 giờ, che toàn bộ kênh hỗ trợ làm nMAE của boosting tăng thêm 0,0253 trên cùng 154 ca. Tại 24 giờ, mức che 100% làm điểm giảm 0,0129 trên 819 ca. Tác động phụ thuộc độ dài và tập công tơ có ca.

## Audit và phạm vi kết luận

Audit độc lập phát hiện bộ đọc r2 bỏ một phần ngữ cảnh đầu hoặc cuối batch, ảnh hưởng đến 598 ô PCHIP của 33 ca kiểm định. Sau sửa, PCHIP ở r3 khớp tuyệt đối với kết quả tính lại từ ngữ cảnh T18. Audit r3 đối chiếu đủ 558.432 ô–kịch bản và 70.290 điểm từng ca. Năm cột dự đoán có sai khác lớn nhất 7,28 × 10⁻¹² W. Cấu hình E02 đã khóa trước khi chấm Q4.

Linear tái tạo toàn bộ dự đoán T14 tương ứng với 3.487 ca cũ, sai khác lớn nhất 0 W. Quý IV từng được xem ở T14, vì vậy kết quả là so sánh hồi cứu trên các khoảng có tham chiếu. Từng phương pháp đều có dự đoán trên toàn bộ ca ở cả ba mức. Dữ liệu gốc tại `runs/t21_test_r2` và `runs/e02_test`.

Ba bảng CSV kèm theo ghi điểm tổng hợp, điểm chi tiết và tác động che kênh so với mức 0%. Trường `study` cho biết số liệu thuộc T21 hay E02. Cột `scope` phân biệt toàn mẫu và phép tính bỏ riêng một công tơ.

Audit Q4 đã nối lại 156.354 ô đáp án với panel T14, tính lại toàn bộ điểm từng ca cùng các bảng ghép cặp và độ nhạy. Lượt T21 đầu gặp lỗi đặt tên cột khi xuất bảng xếp hạng; lượt r2 ghi đủ bảng, với SHA-256 dự đoán trùng lượt đầu. E02 phát lại đủ năm phương pháp từ mô hình và ngữ cảnh đã khóa; sai khác lớn nhất là 5,83 × 10⁻¹¹ W ở RidgeResidual. Một ca PCHIP chỉ có hai biên quan sát, do đó dùng Linear ở cả ba mức che.

T21 cũng được phát lại độc lập trên 172 ca bao phủ 39 công tơ và mọi độ dài có ca ở mỗi công tơ. Cả 118.404 dự đoán trong mẫu kiểm này khớp tuyệt đối.
