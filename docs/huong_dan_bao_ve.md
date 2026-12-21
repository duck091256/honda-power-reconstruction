# Tổng kết và hướng dẫn bảo vệ đồ án Big Data Honda

Đồ án đã có pipeline Spark, bộ đánh giá có thể tái tạo và demo Streamlit để bảo vệ kỹ thuật. Sổ việc ghi hoàn tất T01–T23, Q01–Q05 và E01–E02. Bài nói dưới đây giả định **8 phút, gồm 2 phút demo**. Đối chiếu thời lượng, mẫu slide và yêu cầu về cụm Spark với rubric của học phần. [Sổ công việc](../TASK.md) · [Nghiệm thu](../REVIEW.md) · [Yêu cầu học phần đã kiểm](feasibility.md)

## Bài toán và kết quả

Chuyên viên năng lượng cần ước lượng lại công suất và điện năng của một công tơ sau khi một khoảng gián đoạn đã kết thúc. Nhóm dựng bảng công suất tác dụng 15 phút từ dữ liệu Honda, thử tám phương pháp trên các khoảng có đáp án, rồi đo ảnh hưởng khi dữ liệu từ các công tơ hỗ trợ cũng bị che. [Đặc tả](../SPEC.md)

```text
71 tệp gzip công suất P
  → Spark chia tác vụ theo công tơ, kiểm cờ chất lượng và gom ô 15 phút UTC
  → Parquet: 11.906.542 ô, gồm 4.717.365 ô đủ chuẩn tham chiếu từ 51 công tơ
  → Chọn ca có quan sát hợp lệ, che đoạn đích và tạo ba mức che kênh hỗ trợ
  → Dự đoán từ đầu vào đã che, lưu kết quả rồi nối đáp án để chấm
  → Báo cáo theo độ dài, công tơ và mức che, kèm demo từ gói kết quả
```

| Nội dung | Kết quả để trình bày |
| --- | --- |
| Quy mô xử lý | **208.746.721 dòng đầu vào từ 71 tệp P**. Các số **71 nguồn P**, **51 công tơ có ô tham chiếu** và **39 công tơ có ca Q4** là ba mẫu số ở ba bước. Bản thảo báo cáo **57 kênh** trong panel đã kiểm định của bài báo. [Manifest T14](https://github.com/duck091256/honda-power-reconstruction/blob/dev/runs/t14_full/run_manifest.json) · [Phễu dữ liệu T23](https://github.com/duck091256/honda-power-reconstruction/blob/dev/runs/t23_delivery_r4/report.md) |
| Phần Big Data | Spark chạy `local[2]`, chia việc theo công tơ và ghi Parquet kèm checkpoint. Ở phép đo T13 với **16 công tơ × 12 tháng**, **7.145.599 dòng trong kỳ**, dựng và ghi panel trung vị **2,815 giây Spark / 7,262 giây DuckDB**, truy vấn **0,164 / 0,012 giây**. Hai công cụ dùng hai luồng, mỗi số là trung vị ba lượt trên máy cục bộ. [Mã dựng panel](../src/honda/scale.py) · [Benchmark T13/T15](https://github.com/duck091256/honda-power-reconstruction/blob/dev/runs/t15_delivery/report.md) |
| So sánh Q4/2023 | **4.460 ca**, **39 công tơ**, **156.354 ô tham chiếu**, trải trên 5 độ dài và 3 mức che. **Linear và Blend 0,4849**, **BoostResidual 0,5054**, **PCHIP 0,5060**. Đây là nMAE tổng hợp, thấp hơn là tốt hơn. Blend chọn trọng số 1 cho Linear ở cả 5 độ dài. Cả tám phương pháp có dự đoán cho toàn bộ ca đã chọn ở cả ba mức. [Audit Q4](https://github.com/duck091256/honda-power-reconstruction/blob/dev/output/q4_audit/ket_qua_Q4.md) · [Bảng xếp hạng](https://github.com/duck091256/honda-power-reconstruction/blob/dev/runs/t23_delivery_r4/bundle/comparison_all.csv) |
| Khi mất kênh hỗ trợ | Với BoostResidual, che 100% so với 0% làm nMAE **tăng 0,0253** ở nhóm **72 giờ** (154 ca, 18 công tơ), và **giảm 0,0129** ở nhóm **24 giờ** (819 ca, 37 công tơ). Hai phép so ghép cặp trên cùng ca, lấy trung bình đều theo công tơ. [Biểu đồ ΔnMAE](https://github.com/duck091256/honda-power-reconstruction/blob/dev/runs/t23_delivery_r4/charts/mask_effect_delta_nmae.svg) |
| Đợt thiếu tự nhiên | Trong **136.514 đợt** toàn lịch sử, **97,22%** dài dưới 1 giờ. **103.239/136.514 đợt (75,63%)** có ít nhất một công tơ khác hợp lệ suốt đợt. Riêng nhóm từ 72 giờ chỉ có **74/256 đợt (28,91%)** đạt điều kiện này. Đây là số đo độ phủ quan sát. [Bảng Q03](https://github.com/duck091256/honda-power-reconstruction/blob/dev/runs/t23_delivery_r4/bundle/q03_bucket_summary.csv) |
| Tái tạo | T22 dựng lại từ bảng 15 phút qua sáu bước, đạt **78/78 kiểm tra** ở lượt đối soát r2. Sai khác lớn nhất giữa các dự đoán Q4 gốc và tái tạo là **0,0 W**. [Báo cáo T22](https://github.com/duck091256/honda-power-reconstruction/blob/dev/runs/t22_repro_r2/reproduction.json) |

## Kịch bản 8 phút

**Mở đầu trong 30 giây.**

> Thưa thầy cô, nhóm em nghiên cứu cách ước lượng lại công suất khi một công tơ bị thiếu dữ liệu. Tình huống là chuyên viên năng lượng xem lại lịch sử sau khi khoảng gián đoạn đã kết thúc. Nhóm xử lý hơn 208 triệu dòng Honda bằng Spark, thử khôi phục trên các khoảng có đáp án và kiểm tra xem kết quả thay đổi thế nào khi những công tơ hỗ trợ cũng thiếu dữ liệu.

| Thời gian | Nội dung trên slide | Lời giải thích |
| --- | --- | --- |
| 0:30–1:45 | Pipeline và phễu **71 → 51 → 39** | Spark chia công việc theo công tơ. Một ô 15 phút cần đủ 15 vị trí phút UTC phân biệt, giá trị hợp lệ và qua bộ lọc nhật ký. Các ô thiếu hoặc xung đột giữ cờ và lý do. Dùng một dòng benchmark T13 để nói rõ chi phí dựng bảng và chi phí truy vấn. |
| 1:45–3:15 | Ca thử, hai biên, ba mức che | Vẽ một đoạn đích gồm hai biên quan sát và phần ở giữa bị che. Chọn ca đủ tham chiếu ở toàn đoạn. Fit học trước, kiểm định Q2–Q3 chọn cấu hình, Q4 chấm cấu hình đã khóa. Giải thích `truth` nằm riêng và được nối sau khi lưu dự đoán. |
| 3:15–4:45 | Kết quả Q4 và biểu đồ ΔnMAE | Nói **Linear/Blend 0,4849, BoostResidual 0,5054**. BoostResidual tốt hơn Linear trên kiểm định (0,3903 so với 0,4061) nhưng thứ hạng đảo ở Q4. Trình bày hai nhóm 24 và 72 giờ để chỉ ra tác động của kênh hỗ trợ thay đổi theo nhóm ca. |
| 4:45–6:45 | Demo Streamlit | Cho xem cùng một ca khi tăng mức che. Sau đó mở một đợt thiếu tự nhiên để giải thích độ phủ kênh hỗ trợ. |
| 6:45–8:00 | Tái tạo, giới hạn, kết luận | Nêu đã tái tạo Q4 với chênh lệch 0,0 W. Kết quả có phạm vi hồi cứu, trên các đoạn đủ tham chiếu và hai biên. Q4 từng được xem ở T14. Đề xuất Linear làm mốc cho các phép thử sau. |

**Lời kết khoảng 20 giây.**

> Nhóm em đã bàn giao pipeline từ dữ liệu phút đến bảng 15 phút và bộ đánh giá có thể tái tạo. Trên 4.460 ca hồi cứu quý IV/2023, nội suy tuyến tính là mốc có nMAE tổng hợp thấp nhất. Kênh hỗ trợ có thể hữu ích ở một số ca dài. Hiệu quả thay đổi theo nhóm ca và cần được kiểm tra thêm trên một kỳ dữ liệu mới.

## Demo trên máy bảo vệ

Từ thư mục gốc nhánh `dev` đã có `.venv`, chạy lệnh dưới đây. Trên máy khác, giải nén ZIP, cài trước phụ thuộc Python 3.12 theo README đi kèm, chạy `verify_demo.py` rồi mở Streamlit. Demo đọc các bảng đã xuất và chạy cục bộ. [Gói ZIP T23](https://github.com/duck091256/honda-power-reconstruction/blob/dev/runs/t23_delivery_r4/honda-phase3-demo.zip) · [Hướng dẫn dự án](../README.md)

```bash
.venv/bin/python -m streamlit run app/main.py --server.address=127.0.0.1 --browser.gatherUsageStats=false -- --bundle runs/t23_delivery_r4/bundle
```

1. Mở tab **Khôi phục khoảng trống**. Giữ công tơ mặc định **H3.Z46**, **72 giờ**, ca bắt đầu **30/11/2023 01:00 UTC**, khóa bắt đầu bằng `00c656b13951`. Chọn hai đường **Linear** và **BoostResidual** để biểu đồ dễ đọc.
2. Bật **Hiện tham chiếu**. Chỉ đoạn được tô là khoảng chủ động che. Giải thích đường tham chiếu là quan sát đã giữ lại để chấm.
3. Đổi **0% → 50% → 100%**. Số kênh hỗ trợ còn quan sát đi từ **10/10 → 5/10 → 0/10**. nMAE của BoostResidual trên ca này là **0,1269 → 0,2168 → 0,2420**. Linear giữ nguyên vì dùng hai biên của công tơ đích.
4. Mở tab **Đợt thiếu tự nhiên thực tế**. Chọn ví dụ **H3.Z48, 72,5 giờ** có **290/290 ô** được ít nhất một kênh khác hỗ trợ. Nếu còn thời gian, chọn **H3.Z71, 73,5 giờ**, có **0/294 ô** được hỗ trợ. Trình bày số kênh và nguyên nhân loại ô. Các đợt này thiếu tham chiếu để chấm sai số.
5. Nếu hội đồng hỏi về nhóm rỗng, chọn **H1.Z10**, **72 giờ**. Chuỗi hợp lệ dài nhất là **192 ô**, trong khi một ca cần **288 ô che + 2 ô biên = 290 ô**.

Mở sẵn [ảnh demo](https://github.com/duck091256/honda-power-reconstruction/blob/dev/output/playwright/honda-phase3-demo.png) và [biểu đồ sai số theo độ dài](https://github.com/duck091256/honda-power-reconstruction/blob/dev/runs/t23_delivery_r4/charts/nmae_by_duration_mask.svg) để dự phòng. Gói ZIP đã được kiểm lại sau giải nén, gồm hash của 29 tệp, đổi mức che, bật tham chiếu, nhóm rỗng, hai ví dụ đợt thật và bốn SVG.

## Câu phản biện và câu trả lời

**Big Data nằm ở đâu?** Spark tổ chức phần xử lý hơn 208 triệu dòng theo các tác vụ công tơ. Nhóm kiểm tra dữ liệu phút, tổng hợp theo lưới UTC, ghi Parquet và lưu checkpoint để tiếp tục từ các công tơ đã đạt đối soát. Benchmark thực hiện trên một laptop ở chế độ Spark local, nên kết quả mô tả chi phí trong cấu hình đó.

**Vì sao dùng 15 phút? Tính điện năng thế nào?** Một ô lưu công suất trung bình trong 15 phút theo W. Điện năng của ô bằng công suất trung bình nhân 0,25 giờ rồi chia 1.000 để đổi sang kWh. Nếu sai lệch đều +1.000 W trong bốn ô, sai số điện năng của cả khoảng là 1 kWh. MAE đo sai lệch tuyệt đối từng ô, còn sai số điện năng tổng có thể triệt tiêu khi sai lệch trái dấu.

**Có rò rỉ dữ liệu khi dùng điểm sau khoảng trống?** Bài toán được đặt sau khi khoảng gián đoạn kết thúc, nên hai ô sát biên nằm trong dữ liệu được phép dùng. Các giá trị thật bên trong khoảng che được giữ riêng đến bước chấm. Với yêu cầu dự báo theo thời gian thực, cần thiết kế quy trình chỉ dùng dữ liệu đến thời điểm dự đoán.

**nMAE 0,4849 nghĩa là gì?** Với mỗi ca, lấy MAE theo W chia cho thang của công tơ, là trung bình `|P|` trên miền fit với sàn 1 W. Sau đó lấy trung bình ca trong từng công tơ, trung bình đều giữa các công tơ đủ điểm, rồi trung bình đều qua 15 nhóm độ dài × mức che. Đây là sai số chuẩn hóa không đơn vị. `H2.Z62` có thang fit 14,76 W. Khi tính độ nhạy bằng cách bỏ công tơ này, điểm Linear tổng hợp đổi từ 0,4849 xuống 0,2964. Riêng nhóm 72 giờ, nMAE đều công tơ sau khi bỏ là 0,1684 trên 140 ca và 17 công tơ. [Cách tính và độ nhạy](https://github.com/duck091256/honda-power-reconstruction/blob/dev/runs/t23_delivery_r4/report.md)

**Vì sao 50% che năm công tơ trong demo? Chọn công tơ hỗ trợ bằng cách nào?** Nhóm bỏ hồ sơ theo thứ và ô giờ rồi tính Spearman trên phần dư tại các mốc cả hai cùng hợp lệ trong miền fit. Giữ tối đa 10 công tơ theo độ lớn của tương quan, yêu cầu ít nhất 1.000 mốc chung. Trong mỗi ca, dùng thứ hạng đó để che một nửa số công tơ còn quan sát, làm tròn lên. Ca demo có 10 công tơ nên che 5. Tương quan mô tả liên hệ thống kê.

**Tại sao mô hình phức tạp thua Linear?** Trên các ca đủ hai biên, Linear bám được mức tại hai đầu. BoostResidual có lợi thế trên kiểm định, nhưng Q4 cho sai số tổng hợp cao hơn. Tác động khi che kênh đổi chiều giữa 24 và 72 giờ cho thấy lợi ích tùy nhóm. Nhóm đã đo cả hai kỳ và cần thêm dữ liệu ngoài kỳ để kiểm tra nguyên nhân.

**100% ca có dự đoán có nghĩa là xử lý được mọi đợt mất?** Tỷ lệ đó tính trên 4.460 ca Q4 đủ điều kiện, có đáp án và hai ô biên. Với đợt thiếu tự nhiên, nhóm đo được số ô và công tơ hỗ trợ còn quan sát. Muốn đánh giá độ chính xác khi áp dụng thực tế, cần một nguồn tham chiếu độc lập hoặc phép thử phù hợp với mẫu mất thực.

**Đóng góp của nhóm so với bản thảo là gì?** Nhóm đã triển khai và đối soát pipeline cục bộ, công bố phễu từ 71 nguồn đến 39 công tơ được chấm ở Q4, so tám phương pháp trên cùng ca và bàn giao demo thay đổi mức che. Con số 57 là quy mô panel bài báo báo cáo, còn các số 71, 51 và 39 có mẫu số riêng của đồ án.

**Nếu làm tiếp thì ưu tiên gì?** Chọn một cửa sổ dữ liệu chưa xem, công bố cách chấm trước và bổ sung ca dài hoặc ca thiếu biên. Khi đã có đủ mẫu và ngân sách, có thể đánh giá BRITS trên cùng phép thử và báo cả chi phí. [Định hướng sau T23](https://github.com/duck091256/honda-power-reconstruction/blob/dev/runs/t23_delivery_r4/report.md)

## Chuẩn bị trước khi vào phòng

- Tập nói trọn mạch trong 8 phút và biết vị trí hai bảng cần mở khi bị hỏi sâu. [Bảng điểm và độ nhạy Q4](https://github.com/duck091256/honda-power-reconstruction/blob/dev/runs/t23_delivery_r4/report.md) · [Chi phí Big Data](https://github.com/duck091256/honda-power-reconstruction/blob/dev/runs/t15_delivery/report.md)
- Chép ZIP và ảnh demo sang đúng máy trình chiếu. Chạy `verify_demo.py` và thử thao tác đổi mức che trước khi vào phòng. [Gói đã kiểm](https://github.com/duck091256/honda-power-reconstruction/blob/dev/runs/t23_delivery_r4/honda-phase3-demo.zip)
- Đối chiếu rubric, thời lượng và mẫu slide. Khi nêu kết quả trên slide, ghi run, số ca, số công tơ, đơn vị và cách lấy trung bình. [Checklist báo cáo](checklist_bao_cao.md)
