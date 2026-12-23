# Đặc tả đồ án · Khôi phục dữ liệu công suất điện Honda bằng Apache Spark

**Giai đoạn 3** được mô tả ở [đặc tả khoảng trống dài và công tơ hỗ trợ](#giai-doan-3). Các mục trước đó ghi hợp đồng của các lượt đã bàn giao.

**Người dùng** là chuyên viên phân tích năng lượng đang xem lại lịch sử một công tơ sau khi một khoảng gián đoạn đã kết thúc. Họ chọn công tơ, ngày và khoảng trống để xem hai cách ước lượng đường công suất và lượng điện tương ứng. Nhóm phát triển cần biết sai số thay đổi ra sao khi khoảng trống dài hơn, và Spark cần bao nhiêu thời gian, dung lượng để xử lý dữ liệu.

**Sản phẩm tối thiểu** gồm pipeline Spark chạy theo lô trên một máy, bộ đánh giá có thể chạy lại và demo cục bộ đọc kết quả đã xuất. Một lượt demo hoàn chỉnh đi từ đoạn đo có thật → che có kiểm soát → khôi phục → bật đường tham chiếu → đọc sai số. Phạm vi học phần và quyền dùng nguồn cần được xác minh ở T01.

## Dữ liệu và quy tắc tham chiếu

- Nguồn ứng viên là Honda Research Institute, Offenbach, dữ liệu và nhật ký trên [Dryad](https://doi.org/10.5061/dryad.73n5tb363). Định danh kênh bằng metadata về thiết bị, đại lượng **tổng công suất tác dụng điện**, đơn vị và quy ước thời gian. Tên cột P riêng lẻ chưa đủ bằng chứng. Ghi URI/phiên bản, điều khoản sử dụng, SHA-256 và đường dẫn tệp đã đọc.
- Bài báo mô tả 57 kênh tham chiếu. Quy mô được báo cáo cho đồ án là số kênh và thời gian thực sự qua kiểm tra trong workspace này. Nguồn W cùng các kết quả P1–P3 của đồ án trước có mục tiêu và hợp đồng dữ liệu riêng.
- Quy ước đề xuất cho MVP là phút UTC và ô 15 phút dạng [t, t+15 phút), gắn nhãn bằng t. Xác minh ý nghĩa timestamp và giá trị phút từ tài liệu nguồn trước khi áp dụng. Ô hợp lệ cần đủ 15 vị trí phút phân biệt, giá trị hữu hạn và đơn vị chuẩn hóa về watt. Giữ dấu của công suất. Gộp bản sao đồng nhất, đánh dấu ô xung đột hoặc thiếu phút là không hợp lệ. Dùng trung bình số học của 15 giá trị phút khi metadata hỗ trợ cách đại diện này.
- Tham chiếu dùng bản quan sát gốc. Loại dữ liệu đã sửa/điền và khoảng bị nhật ký đánh dấu công suất không đáng tin. Đề xuất vùng đệm 15 phút mỗi phía theo bài báo, chốt cách ánh xạ nhật ký ở T02. Nếu thiếu nguồn đối chiếu, ghi mức kiểm chứng thực tế và giải quyết trước khi chấm Honda.
- Phân biệt ba trạng thái hiển thị: có quan sát hợp lệ, thiếu/không hợp lệ tự nhiên, chủ động che để đánh giá. Chỉ trạng thái cuối có giá trị thật dùng chấm điểm.

## Thiết kế đánh giá đề xuất

1. **Chia theo thời gian.** Từ thống kê độ phủ, chọn hai miền UTC rời nhau: lịch sử để xây hồ sơ mùa vụ/phát triển, giai đoạn sau để đánh giá. Ghi ngày biên trước khi xem sai số. Toàn bộ khoảng che và hai điểm biên nội suy phải nằm trong cùng miền đánh giá. Dùng thời điểm sau khoảng trống vì đây là khôi phục hồi cứu.
2. **Tạo ca thử.** Dùng ba độ dài 1, 4 và 24 ô liên tiếp (15 phút, 1 giờ và 6 giờ). Mỗi ca thuộc một công tơ, có tham chiếu hợp lệ suốt đoạn và một ô hợp lệ sát mỗi đầu. Chọn bằng độ phủ. Đề xuất sắp các ứng viên theo hash của seed 42, công tơ, thời điểm và độ dài, chốt hạn mức từng nhóm trước test. Lưu danh sách ca và lý do loại. Một ca là một tình huống mô phỏng.
3. **Hai phương pháp.** Linear nội suy theo thời gian giữa hai giá trị sát biên. Seasonal lấy trung vị trong lịch sử của cùng công tơ, cùng thứ trong tuần và cùng ô giờ UTC. Khóa thứ tự dự phòng cho Seasonal là cùng ô giờ trong lịch sử, rồi trung vị lịch sử của công tơ. Đếm lần dùng dự phòng. Thiếu cả lịch sử thì ghi ca chưa có dự đoán. Hai phương pháp nhận ngữ cảnh đã che và dùng cùng danh sách ca.
4. **Chấm theo ca.** Với tập G gồm các ô che, tính MAE công suất bằng trung bình của |P dự đoán − P tham chiếu| theo watt. Tính sai số tuyệt đối điện năng bằng 0,25/1000 × |tổng công suất dự đoán trên G − tổng công suất tham chiếu trên G| theo kWh. Công thức dùng công suất trung bình ô và bước 15 phút đã xác minh. Báo từng độ dài với số ca dự kiến, số ca có dự đoán của mỗi phương pháp, số ca ghép cặp và số công tơ. So sánh trung bình theo ca trên tập ghép cặp. Công bố cả tỷ lệ dự đoán được và lý do thiếu.
5. **Đo phần Big Data.** Spark đọc nguồn theo lô, kiểm tra, gom phút, ghi panel Parquet và tạo các bảng đánh giá. So truy vấn lọc cùng công tơ/khoảng ngày trên Parquet thường và Parquet phân vùng theo năm/tháng UTC. Cùng hàng, schema logic, codec và tài nguyên. Ghi thời gian tạo từng bản, số file, dung lượng, thời gian truy vấn (1 làm nóng + 3 lần đo mỗi bản, báo trung vị), số hàng và digest logic của kết quả. Ghi phiên bản Spark/Java, số core, RAM, quy mô đầu vào và điều kiện cache. Chấp nhận kết quả chậm hơn.

## Hợp đồng đầu ra dự kiến

| Bảng hoặc tệp | Khóa / trường thiết yếu | Ai sử dụng |
| --- | --- | --- |
| source_manifest | source_id, URI, hash, kênh, đại lượng, đơn vị, timezone, căn cứ metadata | ETL và người kiểm tra |
| panel_15m | meter_id + bin_start_utc, power_w, valid_ref, minute_count, reason, source_id hoặc liên kết tới danh sách nguồn | Spark và bộ tạo ca |
| cases và truth | case_id, meter_id, start_utc, n_bins, split; truth có thêm bin_start_utc và ref_w | Scorer đọc truth; bộ dự đoán chỉ nhận dữ liệu đã che |
| predictions | case_id + bin_start_utc + method, pred_w, fallback hoặc reason | Scorer và demo |
| case_scores và summary | run_id, case_id, method, mae_w, abs_energy_error_kwh; tổng hợp theo độ dài, kèm mẫu số | Báo cáo và demo |
| run_manifest và cost | hash nguồn/cấu hình, phiên bản mã/môi trường, seed, số dòng, thời gian, dung lượng, hash đầu ra logic | Tái tạo và benchmark |

## Tiêu chí hoàn thành

Trên fixture tính tay, pipeline cho đúng khóa, khoảng UTC, số phút, cờ hợp lệ, dự đoán và đơn vị. Trên dữ liệu thật, khóa panel duy nhất, các ô che có tham chiếu, thay giá trị truth sau khi che không làm đổi dự đoán. Hai lần chạy cùng đầu vào/cấu hình khớp khóa, mặt nạ và số liệu trong dung sai đã đăng ký. Demo mở được từ một run lưu sẵn và hiển thị quan sát, đoạn che, hai ước lượng, tham chiếu cùng mẫu số. Kết luận về độ chính xác chỉ bao phủ các ca thực sự chấm được.

Mở rộng như mô hình đa công tơ, khoảng dự báo và triển khai cluster sẽ cần câu hỏi và ngân sách riêng sau MVP. Lộ trình và sổ công việc nằm ở [PLAN.md](PLAN.md) và [TASK.md](TASK.md).

## Phạm vi pilot v1 đã chốt ở T01–T02

Nguồn là các quan sát trong tệp harmonized của H1.Z11, H1.Z12, H1.Z20, H1.Z24 trong quý I/2023 UTC. Giai đoạn harmonized chuẩn hóa đơn vị và dấu trước khi nhà cung cấp sửa lỗi hoặc điền. Giữ dấu của bản này. Một phút hợp lệ cần timestamp đúng đầu phút UTC và giá trị hữu hạn. Bất kỳ bản ghi lệch giây nào làm ô chứa nó không hợp lệ. Các ô không có hàng vẫn xuất hiện trong panel. Công suất ô là trung bình đại diện của 15 mẫu tức thời. kWh tính từ các ô là điện năng ước lượng có dấu.

Đọc cả danh mục nhật ký tự động và tay. Áp nội dung tham chiếu URN chung hoặc đúng URN.P, với thời điểm đầu/cuối bao hàm và đệm 15 phút hai phía. Loại mọi ô có giao với đoạn đệm. Nhật ký theo trường năng lượng W hoặc đại lượng khác không được quy thành lỗi riêng của P. Đăng ký tệp và biên ở [sources_v1](../../configs/sources_v1.json).

## Cấu hình đánh giá v1 đã khóa ở T06

Lịch sử từ 01-01 đến trước 01-03-2023 UTC. Đánh giá từ 06-03 đến trước 01-04-2023 UTC. Để riêng lát T02–T04 khỏi kỳ chấm. Chọn tối đa 30 ca mỗi công tơ mỗi độ dài theo thứ tự SHA-256 seed 42. Các ô che trong cùng công tơ và cùng độ dài không trùng nhau. Các độ dài khác nhau có thể dùng chung thời điểm. Áp quy tắc, dung sai và ngân sách trong [evaluation_v1](../../configs/evaluation_v1.json). Spark đọc và dựng panel. Phần sinh ca, dự đoán, chấm và xuất bảng nhỏ dùng Python trên pilot đã giới hạn.

Giai đoạn 2 dùng bảng 2 và 4 của Engel và cộng sự để xác định URN điện và đơn vị W. Nhật ký H1.Z19 ghi sai reference, nhật ký H3.ZE50/H3.ZE51 ghi sai tiền tố tòa nhà. Mục Manual specification của tác giả xác định đích tương ứng H1.Z19, H4.ZE50 và H4.ZE51; bảng nguồn chạy giữ hash các YAML gốc. Khi dùng timestamp harmonized, loại khỏi tham chiếu thời kỳ trước 01-04-2020 UTC của thiết bị ABB có rủi ro trôi đồng hồ gateway; giữ các hàng và thống kê lý do.

T14 ghi lưới UTC theo biên quan sát của từng tệp kênh, làm tròn ra ngoài đến vạch 15 phút. Lịch sử cho Seasonal là [01-04-2020, 01-10-2023), kỳ chấm là [01-10-2023, 01-01-2024). Thiết kế chỉ che các đoạn có tham chiếu và hai biên hợp lệ. Tối đa 30 ca cho mỗi công tơ và độ dài. Số 57 trong bài chính §3.1 thuộc panel đã qua kiểm định của bài, trong đó có điều kiện tối thiểu 30 ngày quan sát ở giai đoạn fit. T11 đếm nguồn P trước khi xét điều kiện ô và ca của pipeline này.

## Hợp đồng bản đồ chất lượng Q01–Q05

- Khóa panel theo công tơ và UTC microsecond. Dùng phạm vi riêng của từng công tơ trong T14. Mẫu số tại mốc là số kênh có ô trong phạm vi. Đợt là chuỗi tối đại các ô không hợp lệ liền nhau, có khóa `(meter_id, start_us, end_us)` với hai biên UTC dạng [đầu, cuối). Tính trước khi lọc theo tháng. Mỗi ô có một lý do chính theo T14.
- Bản đồ gồm năm bảng Parquet Snappy, mỗi bảng một tệp dữ liệu. `episodes` lưu khóa và số ô, `episode_reasons` lưu số ô theo lý do, `timeline` lưu số kênh trong phạm vi, hợp lệ và không hợp lệ tại từng mốc, `support` lưu mẫu số, số ô có kênh khác hợp lệ và số kênh khác hợp lệ suốt đợt. `log_links` lưu khóa đợt, chỉ số khoảng (từ 0) trong `channels[meter_id].intervals` đã khóa ở T11 và hai biên bao hàm của khoảng. Đợt [s,e) giao khoảng [l,r] khi l < e và r ≥ s. Lời mô tả sự kiện chỉ được trích nếu truy về nguồn theo hash.
- Truy vấn chi tiết đọc bảng đã dựng và chiếu panel cùng phạm vi để đếm số ô hợp lệ của từng kênh khác. Mẫu số số ô hỗ trợ luôn là số ô toàn đợt. Các kênh hợp lệ suốt đợt là tập có số ô hợp lệ bằng mẫu số. Trùng thời điểm là quan sát về độ phủ. Các phép đo theo [đề xuất Q04](../archive/de_xuat_ban_do_chat_luong.md) và cấu hình khóa ở Q01. Các tỷ lệ dùng số đếm nguyên trước khi làm tròn khi hiển thị.

<a id="giai-doan-3"></a>

## Giai đoạn 3 · Khôi phục khoảng trống dài với công tơ hỗ trợ

**Quyết định cần hỗ trợ.** Khi chuyên viên năng lượng xem lại một khoảng trống dài từ 15 phút đến ba ngày, phương pháp nào cho sai số nhỏ trên những công tơ đã thử? Ước lượng thay đổi bao nhiêu nếu các công tơ có liên hệ thống kê cũng mất dữ liệu? Sản phẩm là bảng so sánh có thể tính lại và một lượt demo cho phép đổi mức mất kênh trên cùng một ca. T16 lập chiến lược. T17–T23 mới tạo bằng chứng thực nghiệm. [Tiến độ](STATUS.md) · [Công việc](TASK.md#giai-doan-3) · [Tiêu chí kiểm tra](REVIEW.md)

### Dữ liệu, thời gian và đơn vị so sánh

Dùng bảng công suất 15 phút của T14 và các bảng chất lượng Q03 đã đối soát. Một ô của một công tơ có khóa duy nhất gồm mã công tơ và thời điểm UTC. Quy tắc 15 phút quan sát hợp lệ, dấu công suất, khoảng đệm nhật ký và vùng rủi ro đồng hồ kế thừa từ T14. Giữ riêng ba trạng thái quan sát hợp lệ, thiếu tự nhiên và chủ động che. Chỉ trạng thái cuối có đáp án để chấm. Bản đồ Q03 cung cấp độ phủ thực tế và ví dụ cho demo. Các đợt thiếu tự nhiên có thể kéo dài qua ranh giới tháng.

| Miền UTC theo v3.1, tính cả đầu và loại cuối | Dữ liệu được dùng |
| --- | --- |
| 01/04/2020 đến 25/03/2023 | Học hồ sơ mùa vụ, thang công suất, quan hệ giữa công tơ và mô hình. Dùng nhãn của các ca che nhân tạo trong miền này để huấn luyện. |
| 01/04/2023 đến 24/09/2023 | Chọn trọng số Blend và so cấu hình ExtraTrees trên dữ liệu kiểm định. |
| 01/10/2023 đến 01/01/2024 | Chấm cấu hình đã khóa. Quý này đã được xem ở T14 nên kết quả có tính khám phá. |

T18 khóa phương án Q2–Q3 của T17 trước khi chấm. Ở 72 giờ, số ca kiểm định tăng từ 8 lên 231 và số ca fit giảm từ 988 còn 969. [So sánh hai phương án](https://github.com/duck091256/honda-power-reconstruction/blob/dev/runs/t17_coverage_r2/split_comparison.csv) · [Cấu hình v3.1](../../configs/evaluation_v3_1.json)

Hai khoảng đệm bảy ngày nằm giữa các miền. Giữ đáp án, hai ô sát biên và mọi ngữ cảnh dùng cho một ca trong cùng miền. Dùng lịch UTC cho đặc trưng thứ và ô giờ để đối chiếu cách dựng Seasonal của đồ án. T17 kiểm độ phủ và lưu cấu hình cùng SHA-256. Nếu phải đổi biên theo độ phủ hay ngân sách, ghi lý do và phiên bản trước khi chấm. Cả bốn phương pháp dùng chung miền huấn luyện.

Một **ca** gồm một công tơ đích, thời điểm bắt đầu và số ô chủ động che. Năm độ dài là 1, 4, 24, 96 và 288 ô, tương ứng với 15 phút, 1 giờ, 6 giờ, 24 giờ và 72 giờ. Cần đủ tham chiếu trên toàn khoảng và hai ô hợp lệ sát hai đầu. Chọn theo thứ tự hash seed 42, tối đa 30 ca mỗi công tơ, độ dài và miền. Các ca cùng nhóm có khoảng che rời nhau. Giữ khóa T14 cho ba độ dài cũ ở quý IV và đối soát với danh sách lưu sẵn. Các độ dài khác nhau có thể dùng chung thời điểm. Ghi cả nhóm có 0 ca và lý do. Các chỉ số Seasonal giai đoạn 3 được tính lại vì miền huấn luyện đã đổi.

### Công tơ hỗ trợ và cách tạo kịch bản

1. Trên miền huấn luyện, trừ trung vị cùng thứ và ô giờ của từng công tơ khỏi từng quan sát. Với mỗi cặp công tơ khác nhau, tính Spearman trên phần dư tại các mốc cùng hợp lệ. Giữ cặp có ít nhất 1.000 mốc chung và hệ số hữu hạn. Chọn tối đa 10 kênh theo trị tuyệt đối của hệ số, hòa thì xếp theo mã kênh. Lưu hệ số có dấu, số cặp mốc, thứ hạng và mã hai công tơ. Quan hệ này mô tả sự đồng biến hoặc nghịch biến của dữ liệu.
2. Ở mỗi ca, lập danh sách theo thứ hạng của những kênh hỗ trợ có ít nhất một giá trị hợp lệ bên trong khoảng che. Gọi số kênh này là K. Tạo ba kịch bản từ cùng đầu vào. Mức 0% giữ toàn bộ quan sát còn sẵn. Mức 50% che thêm các quan sát của ⌈K/2⌉ kênh đầu. Mức 100% che các quan sát của cả K kênh. Chỉ can thiệp trong khoảng đích. Ví dụ K = 3 thì các mức lần lượt che thêm 0, 2, 3 kênh. Ghi K, mã kênh bị che, số ô có dữ liệu bị che từng mốc và tỷ lệ thực tế.
3. Mọi mức dùng cùng khóa ca, đáp án và ngữ cảnh đích. Khi K = 0, ca vẫn đóng góp cho độ phủ và kết quả mức tự nhiên. Khi hai mặt nạ trùng nhau, ghi nhận trùng và chỉ tính một lần cho cùng phép so sánh. Chênh lệch do mất kênh chỉ tính trên cặp có thay đổi quan sát thực. Đếm số ca đủ cặp cho từng độ dài và mức. Phép thử trả lời tác động của việc che thêm các kênh đã xếp hạng. Muốn tách tác động của *danh tính* kênh khỏi lượng dữ liệu bị mất cần thêm đối chứng ghép lượng mất từng mốc như §2.2 của bản thảo.

### Bốn phương pháp và dữ liệu đầu vào

| Phương pháp | Cách ước lượng và chọn cấu hình |
| --- | --- |
| Linear | Nội suy giữa hai ô sát biên. Dùng để đối soát với T14 và kiểm độ bất biến khi che kênh khác. |
| Seasonal | Lấy trung vị của công tơ theo thứ và ô giờ UTC trong miền huấn luyện. Dự phòng theo ô giờ rồi theo công tơ. Ghi số lần dùng từng mức. |
| Blend | Với mỗi độ dài, chọn một trọng số α trong {0, 0,25, 0,50, 0,75, 1} trên kiểm định. Dự đoán bằng α × Linear + (1 − α) × Seasonal. Chọn nMAE trung bình đều theo công tơ thấp nhất trên các ca chung ở mức 0%. Khi hòa chọn α lớn hơn. Nếu kiểm định thiếu ca hoặc thiếu Seasonal, dùng Linear và ghi lý do. |
| ExtraTrees | Huấn luyện theo công tơ đích, dự đoán công suất chia cho thang của công tơ. Đặc trưng gồm lịch UTC, độ dài, vị trí trong khoảng, giá trị hai biên đích, công suất kênh hỗ trợ tại mốc và cờ quan sát sau che. Thay giá trị kênh thiếu bằng trung vị huấn luyện của kênh rồi giữ cờ thiếu. Tạo ví dụ huấn luyện với cả ba mức che. Dùng cùng một mô hình đã học cho ba mức ở kỳ chấm. Khi thiếu dữ liệu để học mô hình cho một công tơ, ghi rõ ca dùng Linear dự phòng. |

T17 đăng ký lưới tham số ExtraTrees nhỏ, seed, hạn mức ca huấn luyện và ngân sách CPU/RAM/thời gian dựa trên máy chạy. T20 chọn cấu hình theo nMAE trung bình đều giữa các công tơ trên kiểm định, rồi cho trọng số bằng nhau giữa các nhóm độ dài và mức che có ca chung. Ghi quy tắc xử lý hòa trước khi chọn. Ở T20, seed 42 chọn đều các mốc không hoàn lại trong từng ca, sau đó chọn đều trong tập mốc của từng công tơ. Mỗi mốc đóng góp đủ ba mức che. Hạn mức 256 ví dụ/ca và 12.000 ví dụ/công tơ tính gộp cả ba mức. Đặc trưng vị trí là (chỉ số ô tính từ 1)/(số ô + 1). Công bố phần dùng dự phòng và kết quả riêng trên ca có mô hình đã học. Bộ dự đoán nhận dữ liệu đã che của từng ca và tham số đã học. Bộ chấm nạp đáp án theo khóa sau khi lưu dự đoán.

### Cách đo, lưu và trình bày

- Với một ca đủ dự đoán, MAE là trung bình sai lệch tuyệt đối theo W. Thang công tơ là giá trị lớn hơn giữa 1 W và trung bình |P| trên các ô huấn luyện hợp lệ của công tơ đó. nMAE bằng MAE chia cho thang này, không có đơn vị. Nếu thiếu toàn bộ lịch sử, đánh dấu thiếu thang cho nMAE và ghi mẫu số riêng. Sai số điện năng tuyệt đối là 0,25 × |tổng sai lệch công suất trên khoảng| / 1.000, đơn vị kWh.
- Với mỗi độ dài và mức che, báo số ca chọn, số ca dự đoán đủ, số ca ghép cặp và số công tơ. So phương pháp trên cùng tập khóa đủ điểm. Báo trung bình đều theo ca và trung bình đều theo công tơ sau khi lấy trung bình các ca của từng công tơ. Với tác động mất kênh, tính nMAE ở mức 50% hoặc 100% trừ nMAE ở mức 0% **trong cùng ca và cùng phương pháp** rồi mới tổng hợp. Giá trị dương nghĩa là sai số tăng. Ghi riêng nhóm rỗng, ca dự phòng và mẫu số của từng phép so.
- Mỗi run lưu cấu hình, lệnh, phiên bản mã và môi trường, thời gian, hash đầu vào/đầu ra, danh sách ca, mặt nạ, mô hình/trọng số, bảng điểm và chi phí huấn luyện/suy luận. Khóa dự đoán là (case_id, mức che, method, bin_us), khóa đáp án là (case_id, bin_us). Tách ca theo miền thời gian trong danh mục. Ghi lý do cho từng dự đoán thiếu. Tái chạy ở thư mục mới, kiểm khóa và mặt nạ chính xác, so số thực theo dung sai đã đăng ký.
- Bản báo cáo đi từ số nguồn → số kênh có tham chiếu → số công tơ và ca đủ chấm từng độ dài. Đặt bảng sai số cạnh biểu đồ sai số theo độ dài và mức che. Mỗi hình ghi đơn vị, phép lấy trung bình, mẫu số và run. Giao diện khôi phục cho chọn ca, mức che, phương pháp và bật tham chiếu. Hiển thị số kênh còn quan sát, số ca dự phòng trong nhóm, lý do nhóm rỗng. Giao diện chất lượng tiếp tục dùng để chọn một đợt thiếu tự nhiên và xem độ phủ thực tế.

BRITS là hướng sau T23. Quyết định thử dựa trên sai số còn lại ở ca dài, số ca đủ lịch sử và chi phí huấn luyện đo được trên máy. Các phương pháp đã đánh giá vẫn có kết quả báo cáo khi mô hình mới chậm hơn, trùng dự đoán hoặc cho sai số lớn hơn.

### E01 · Thử nghiệm bổ sung trên miền kiểm định

E01 là lượt thăm dò mở sau khi đã xem điểm kiểm định T20. Dùng nguyên các ca T18, ba mặt nạ T19, thang fit và phép tính nMAE T20. Đóng băng tham số và hai phép kiểm độ nhạy trước khi chạy. PCHIP dùng các ô đích còn quan sát trong ngữ cảnh T18. SeasonalAdjusted nội suy phần dư quanh hồ sơ tuần UTC học từ fit rồi cộng lại hồ sơ bên trong khoảng. Ridge và gradient boosting học (đáp án − Linear)/thang fit theo công tơ trên đúng mẫu mốc và mức che của T20. Sai khác được chấm trên cùng ca với Linear. [Cấu hình E01](../../configs/extension_e01.json)

### E02 · Đánh giá chuyển kỳ

E02 dùng cùng ca, đáp án, thang fit và mẫu số với T21. Chấm cả bốn phương pháp E01 đã khóa và Linear trên quý IV. Báo điểm theo ca, công tơ, độ dài, mức che và độ nhạy khi bỏ riêng H1.Z20 hoặc H2.Z62. Chỉ số tổng hợp cho trọng số bằng nhau giữa 15 nhóm độ dài và mức che. Các kết quả T14 từng dùng cùng kỳ quý IV.
