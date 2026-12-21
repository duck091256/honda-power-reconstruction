# Đối chiếu bản thảo và tiêu chí nghiệm thu

**Nhận định khi lập kế hoạch, ngày 25/11/2026.** Hai phương pháp hiện tại đã trả lời câu hỏi về khoảng thiếu ngắn. Bản đồ chất lượng cho thấy nhiều đợt còn kênh khác để quan sát. Bước có thể kiểm chứng tiếp theo là đo xem ExtraTrees sử dụng các kênh đó có giảm sai số so với Linear hoặc Blend hay không, và hiệu quả thay đổi thế nào khi mất kênh. T17–T23 cần cung cấp bằng chứng cho câu hỏi này. [Kết quả hiện có](STATUS.md) · [Giao thức đề xuất](SPEC.md#giai-doan-3)

## Những lựa chọn rút ra từ bản thảo

Tham khảo bản *Impact of Donor Meter Loss on Building Load Imputation: A Controlled Comparison of Temporal and Learning-Based Methods* của Phung Nguyen-Van, Duc Tran-Thanh và Lam Mai. SHA-256 của bản đọc là `d43cfdff03bd53e8fc8b6000ef73dd69ba127b8770e6e54568f978bb7644ec29`. Bản thảo lưu cục bộ dưới tên `manuscript.docx`.

| Căn cứ | Áp dụng vào đồ án | Giới hạn cần trình bày |
| --- | --- | --- |
| §2.1. Bài báo báo cáo 57 kênh trong panel đã kiểm định. Với replay, một đợt có thật cung cấp mặt nạ, còn đáp án thuộc cửa sổ nhận mặt nạ. | Kế thừa quy tắc đủ 15 phút và lọc nhật ký của T14. Trình bày sơ đồ từ 71 nguồn P đến tập ca đủ chấm. | Đợt thiếu tự nhiên Q03 cho biết độ phủ. Kết quả trên ca chủ động che chỉ đo độ chính xác khi có tham chiếu. Đợt thật và ca thử có định danh, ý nghĩa và mẫu số riêng. |
| §2.2 và hình 1. Bài giữ cố định công tơ đích và đoạn cần khôi phục khi thay mặt nạ trên kênh hỗ trợ. | Dùng đồ thị tương quan phần dư trên tập huấn luyện, rồi thử ba mức mất kênh trên cùng ca. Dùng Linear làm đối chứng vì chỉ đọc hai biên đích. | So sánh 0/50/100% đo tác động tổng hợp của việc che thêm kênh xếp hạng. Kết luận riêng về danh tính kênh cần nhánh đối chứng ngoài đồ thị, ghép số quan sát bị che ở **từng mốc** và ghép quy mô công suất. Đó là thí nghiệm tiếp sau. |
| §2.3 và bảng 2. Bài báo báo cáo Blend chọn đúng lời giải Linear trong lượt năm 2023. | Cho phép trọng số Blend đạt 0 hoặc 1. Báo số ca hoặc nhóm độ dài mà dự đoán trùng phương pháp cơ sở. Dùng ExtraTrees để kiểm giá trị của đầu vào đa công tơ. | Khi hai phương pháp cho cùng luồng dự đoán, ghi rõ điều đó trong bảng. Chi phí BRITS và ích lợi trên ca dài cần được đánh giá riêng nếu mở rộng. |
| §3.1–3.2. Bài báo báo cáo 99,1% khoảng thiếu ở tập replay mốc năm 2023 dài tối đa một giờ. Xếp hạng mô tả theo nMAE thay đổi khi mỗi công tơ có trọng số bằng nhau. | Chia bảng kết quả theo độ dài, báo cả MAE theo W, nMAE và sai số điện năng. Đặt số ca cạnh số công tơ. | Phân bố độ dài ở tập che có hạn mức phản ánh thiết kế lấy mẫu. Khi công bố tần suất ngoài thực tế, dùng riêng các đợt Q03 và ghi quy tắc gộp đợt. |
| §2.4 và §3.3. Bài chỉ rõ dữ liệu test từng được xem và kiểm ảnh hưởng của từng công tơ. | Chọn tham số bằng kiểm định theo thời gian. So kết quả với và khi bỏ H1.Z20, ghi mẫu số của cả hai. | Cùng một cơ sở Honda và kỳ test đã xem. Chỉ mô tả chênh lệch trên các ca đã đánh giá. |

## Phiếu nghiệm thu cho từng lượt

Những phép kiểm dưới đây đang **chờ thực hiện** cho giai đoạn 3. Khi rà soát, ghi mã run, hash cấu hình, giá trị kỳ vọng và thực tế, số ca/công tơ liên quan, kết luận đạt hoặc chưa đạt và đường dẫn bằng chứng. Mức sai số cao vẫn là kết quả hợp lệ nếu phép đo đúng.

| Hạng mục | Cách phát hiện lỗi | Điều kiện nghiệm thu |
| --- | --- | --- |
| T17 · Nguồn và phạm vi | So hash các tệp panel với manifest T14 và bảng chất lượng với bằng chứng Q03/Q05. Đếm độ phủ trước khi xem sai số. | Các đầu vào đọc được và khớp. Cấu hình xác định biên, lưới tham số, ngân sách và cách chọn ca. Giải thích nhóm không đủ dữ liệu. |
| T18 · Khóa ca và đáp án | Fixture có ô âm, ô thiếu tự nhiên, đoạn chạm biên kỳ và cửa sổ hợp lệ. Đổi thứ tự hàng đầu vào. | Khóa/mặt nạ ổn định, đủ hai biên và đúng số ô có truth. Các ca 15 phút, 1 giờ và 6 giờ của kỳ test đối soát T14. |
| T19 · Kênh hỗ trợ | Thêm giá trị cực lớn vào kỳ test trên fixture rồi dựng lại đồ thị và thang fit. Kiểm ca K = 0, 1, 3 và một kênh quan sát ngắt quãng. | Đồ thị và thang fit giữ cùng hash. Đích không nằm trong đồ thị của chính nó. Số ô che thêm tính theo các giá trị còn quan sát. K = 3 cho 0/2/3 kênh bị che. |
| T20 · Rò rỉ và dự phòng | Thay đáp án đã tách và dự đoán lại từ cùng đầu vào đã che. Kiểm Linear, Seasonal, Blend ở cả ba mức. Thử trường hợp thiếu dữ liệu fit. | Dự đoán giữ nguyên khi thay truth. Ba phương pháp chỉ dùng đích bất biến theo mức che. Mọi dự phòng đều có lý do. Cấu hình, trọng số và mô hình được khóa trước khi chấm test. |
| T21 · Tính điểm | Fixture gồm 4 ô, dự đoán lệch đều +1.000 W, thang fit 2.000 W. Kiểm thêm sai lệch trái dấu và nhóm có 0 ca. | Ví dụ cho MAE 1.000 W, nMAE 0,5 và sai số điện năng 1 kWh. Mỗi ca đủ đúng số ô. Báo cả mẫu số theo ca/công tơ, tỷ lệ có dự đoán và số cặp thật sự thay đổi mặt nạ. |
| T22 · Tái tạo | Chạy ở thư mục mới từ cùng cấu hình, seed và đầu vào. Tính lại điểm từ dự đoán và truth đã xuất. | Khóa, mặt nạ, danh sách kênh và số đếm khớp. Sai số số học nằm trong dung sai đã đăng ký. Ghi thời gian và bộ nhớ thực đo cho từng phương pháp. |
| T23 · Demo và báo cáo | Từ gói đã xuất, mở một ca dài nếu có, đổi mức che rồi bật đường tham chiếu. Chọn một nhóm rỗng và một đợt thiếu tự nhiên. | Demo hiển thị đúng khóa, số kênh và điểm khớp bảng. Nhóm rỗng có lý do. Biểu đồ và bảng trong báo cáo ghi run, đơn vị, mẫu số, phạm vi thời gian và nhóm trọng số. |

Nếu hash nguồn lệch, dừng phần phụ thuộc và ghi tệp lệch. Nếu lỗi ở mã, giữ run lỗi, sửa trên fixture, tạo run mới liên kết lần trước và kiểm lại các phép bị ảnh hưởng. Nếu thiếu ca dài, báo số lượng thực tế cho từng độ dài và tiếp tục các nhóm đủ dữ liệu. Chỉ cập nhật [sổ công việc](TASK.md#giai-doan-3) và [trạng thái](STATUS.md) thành hoàn tất cho bước có bằng chứng đạt.

## Kết quả nghiệm thu thực tế (cập nhật 26/11/2026)

| Hạng mục | Mã run & cấu hình (SHA-256) | Kết quả đối chiếu (kỳ vọng vs thực tế) | Mẫu số liên quan | Kết luận | Bằng chứng |
| --- | --- | --- | --- | --- | --- |
| T17 · Nguồn & độ phủ | `t17_coverage_r2` · `v3` (`f6b24157...`) | 33/33 kiểm tra đạt; khớp lặp `t17_coverage_r3`; khớp 3.487 ca T14 | 71 nguồn P, 11.906.542 ô | ĐẠT | [checks.json](https://github.com/duck091256/honda-power-reconstruction/blob/dev/runs/t17_coverage_r2/checks.json) |
| T18 · Khóa ca & đáp án | `t18_cases` · `v3.1` (`5a615cdd...`) | Khớp 7/7 SHA-256 ở `t18_cases_r2`; 0 lệch với panel T14; khớp 3.487 ca T14 | 15.365 ca (783.690 ô đáp án) | ĐẠT | [summary.json](https://github.com/duck091256/honda-power-reconstruction/blob/dev/runs/t18_cases/summary.json) |
| T19 · Kênh hỗ trợ | `t19_support` · `v3.1` (`5a615cdd...`) | Khớp 7/7 SHA-256 ở `t19_support_r2`; 0 đích tự tham chiếu; mọi ca đổi mặt nạ | 44/71 ct, 440 cạnh, 46.095 kịch bản | ĐẠT | [pair_counts.csv](https://github.com/duck091256/honda-power-reconstruction/blob/dev/runs/t19_support/pair_counts.csv) |
| T20 · Rò rỉ & khóa | `t20_training` · `v3.1` (`5a615cdd...`) | 4 pilot đạt ngân sách; khóa 44 ExtraTrees (100 cây, lá ≥2), Blend α=1; RSS 860 MiB | 4.686 ca val / 40 ct | ĐẠT | [model_lock.json](https://github.com/duck091256/honda-power-reconstruction/blob/dev/runs/t20_training/model_lock.json) |
| E01 · Thăm dò mở rộng | `e01_methods_r3` · `e01` (`8158bbde...`) | Sửa lỗi ngữ cảnh PCHIP ở r2; replay độc lập khớp ≤7,28×10⁻¹² W | 558.432 ô × 5, 70.290 điểm | ĐẠT | [comparison.csv](https://github.com/duck091256/honda-power-reconstruction/blob/dev/runs/e01_methods_r3/comparison.csv) |
| T21 & E02 · Chấm Q4 | `t21_test_r2`, `e02_test` · `v3.1` | Audit độc lập khớp 0 W (T21) và ≤5,82×10⁻¹¹ W (E02); Linear khớp T14 0 W; 1 ca PCHIP dự phòng `H3.Z48` | 4.460 ca / 39 ct / 156.354 ô | ĐẠT | [ket_qua_Q4.md](https://github.com/duck091256/honda-power-reconstruction/blob/dev/output/q4_audit/ket_qua_Q4.md) |
| T22 · Tái tạo & chi phí | `t22_repro_r2` (từ `t22_repro`) · `v3.1` | 78/78 kiểm tra đạt (96/96 ở lượt dựng chuỗi); 44/44 mô hình T20 & 88/88 mô hình E01 khớp SHA-256; dự đoán Q4 lệch 0,0 W; pandas tính lại lệch ≤3,49×10⁻¹⁰; đo RSS sống 8 phương pháp | 6 stage replay, 8 phương pháp | ĐẠT | [reproduction.json](https://github.com/duck091256/honda-power-reconstruction/blob/dev/runs/t22_repro_r2/reproduction.json) |
| T23 · Demo & báo cáo | `t23_delivery_r4` · `v3.1` (`5a615cdd...`) | 21/21 kiểm tra đạt; ZIP 26 MB qua `verify_demo.py` sau giải nén (72h `H3.Z46` đổi mức 0/50/100%, bật tham chiếu, nhóm rỗng `H1.Z10`, 2 đợt thật Q03); 4 SVG hợp lệ; có ảnh Chrome & quyết định BRITS | 4.460 ca Q4, 136.514 đợt Q03 | ĐẠT | [report.md](https://github.com/duck091256/honda-power-reconstruction/blob/dev/runs/t23_delivery_r4/report.md) |
