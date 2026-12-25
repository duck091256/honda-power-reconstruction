# Kịch bản nói khi demo Honda Power

**Chỉ cần nhớ mạch này khi tập.** Tòa nhà vẫn dùng điện nhưng có lúc hệ thống thiếu số đo. Nhóm dùng Spark để tìm những đoạn đo đủ và đáng tin. Sau đó, nhóm giấu một đoạn đã biết, thử điền lại rồi mở số đo thật ra để chấm. Nhờ vậy, nhóm biết khi nào nối hai điểm là đủ và khi nào nên thử cách khác.

Tập **bản 4 phút** trước. Dùng **bản 8 phút** khi muốn giải thích kỹ hơn và chạy Spark trực tiếp. Các mốc thời gian là gợi ý, có chừa thời gian thao tác.

**Chữ đậm là việc bạn làm.** Chỉ nói những đoạn có vạch dọc ở bên trái. Nút xanh góc trên bên phải đưa bạn sang phần tiếp theo.

Mở [Honda Power](http://127.0.0.1:8517) ở mục **Tổng quan**. Nếu cần khởi động lại, chạy `bash scripts/demo_big_data.sh` từ thư mục dự án. Nút **Lời dẫn** hiện đúng phần đang tập. Nhấn Esc để đóng. Khi chiếu chung màn hình, thầy cô cũng thấy lời dẫn nếu bạn mở nó.

## Bản 4 phút

### 1. Tổng quan · 0:00–0:45

**Mở đầu khi đường xanh còn nguyên.**

> Em xin chào thầy cô. Đồ án của nhóm em thuộc lĩnh vực phân tích dữ liệu năng lượng. Nhóm em dùng Apache Spark để xử lý dữ liệu công tơ điện và thử xem học máy có giúp khôi phục những số đo bị thiếu chính xác hơn không.

**Bật Che 72 giờ. Chỉ vào khoảng trống vừa xuất hiện.**

> Thầy cô có thể thấy đường màu xanh bị đứt ở đây. Giả sử suốt ba ngày này, hệ thống không nhận được số đo, nhưng đèn và điều hòa vẫn chạy. Vậy làm sao mình biết trong ba ngày đó các thiết bị đã dùng khoảng bao nhiêu điện?

### 2. Spark SQL · 0:45–1:35

**Chỉ bốn bước phía trên. Bản ngắn dùng bảng đã lưu, không cần bấm chạy.**

> Trước khi điền chỗ trống, nhóm em cần biết số đo nào đáng tin. Dữ liệu của Honda có hơn 208 triệu dòng từ 71 công tơ. Spark chia việc theo công tơ để máy của nhóm xử lý được hai tệp cùng lúc.
>
> Nhóm chia thời gian thành từng ô 15 phút để tính công suất trung bình. Ví dụ, nếu chỉ có số đo của 13 phút thì ô đó bị đánh dấu thiếu.

**Chỉ bảng H1.Z11, tháng 2020-12.**

> Đây là bảng Spark SQL đã tổng hợp. Riêng công tơ này, trong gần ba nghìn ô của tháng 12, có 2.181 ô có thể dùng làm đáp án để kiểm tra.

### 3. Hiệu năng · 1:35–2:00

**Giữ 16 × 12 tháng. Chỉ hai thanh bên trái, rồi hai thanh bên phải.**

> Nhóm em cũng đo thời gian xử lý trên cùng một máy. Với dữ liệu một năm của 16 công tơ, cách dùng Spark mất khoảng 2,8 giây để tạo bảng, còn DuckDB mất khoảng 7,3 giây. Khi chỉ cần đọc lại một đoạn ngắn của một công tơ thì DuckDB nhanh hơn.

### 4. Thiếu tự nhiên · 2:00–2:30

**Giữ H1.Z11 ngày 04/12/2020. Rê chuột lên ô màu đầu tiên.**

> Đây là một đoạn thiếu thật. Ô đầu tiên chỉ có số đo của 13 trong 15 phút. Từ 9 giờ đến 15 giờ, cả 24 ô đều không đạt yêu cầu.
>
> Nếu em điền lại đoạn này thì lấy gì để kiểm tra xem em điền có đúng không? Đó là lý do nhóm em làm phép thử sau.

### 5. Khôi phục · 2:30–3:25

**Bấm Ca mẫu. Giữ 0% và Dự đoán. Chỉ đường cam rồi đường xanh dương.**

> Em quay lại ba ngày ở đầu bài. Đoạn này vốn có đủ số đo. Nhóm giấu đi, thử điền lại rồi mới so với đáp án.
>
> Đường cam là Linear, nối thẳng hai điểm ở hai đầu khoảng trống. Đường xanh dương là BoostResidual, mô hình học máy dùng thêm số đo từ các công tơ khác để điều chỉnh đường cam.

**Bật Hiện tham chiếu. Chỉ cột MAE (W).**

> Đường nét đứt là số đo thật. Trung bình, Linear lệch 955 watt còn BoostResidual lệch khoảng 754 watt. Số nhỏ hơn nghĩa là đoán sát hơn.

**Bấm 100%. Chỉ lại đúng cột đó.**

> Khi em che số đo của cả mười công tơ hỗ trợ, sai số của BoostResidual tăng lên khoảng 1.438 watt. Linear vẫn giữ nguyên vì hai điểm mà nó dùng vẫn còn.

### 6. Kết quả · 3:25–4:00

**Giữ So sánh 15 nhóm. Chỉ hai dòng đầu bảng bên trái.**

> Vừa rồi mô hình học máy có lúc thắng. Nhưng khi xét cả 4.460 lần thử trên 39 công tơ, Linear và Blend đứng đầu bảng. Hai cách bằng điểm vì cuối cùng Blend cũng chọn dùng đường thẳng của Linear.
>
> Vậy nếu còn số đo ở hai đầu, nhóm em sẽ thử nối hai điểm trước. Từ đó, mình tính lượng điện từng ô 15 phút rồi cộng lại để ước lượng cả ba ngày. Em xin cảm ơn thầy cô.

## Bản 8 phút

### 1. Tổng quan · 0:00–1:15

**Để nguyên biểu đồ. Nhìn thầy cô khi nói hai câu đầu.**

> Em xin chào thầy cô. Đồ án của nhóm em thuộc lĩnh vực phân tích dữ liệu năng lượng. Nhóm em dùng Apache Spark để xử lý dữ liệu công tơ điện và thử xem học máy có giúp khôi phục những số đo bị thiếu chính xác hơn không.
>
> Trên màn hình là số đo từ một công tơ tại cơ sở nghiên cứu Honda ở Đức. Mỗi phút, công tơ ghi lại công suất điện. Nhìn đường màu xanh, đoạn nào lên cao thì lúc đó thiết bị đang dùng điện ở mức lớn hơn.

**Bật Che 72 giờ. Dừng một nhịp để thầy cô thấy đoạn giữa biến mất.**

> Bây giờ em giấu đi ba ngày số đo. Giả sử trong ba ngày này, công tơ mất kết nối nhưng đèn và điều hòa vẫn chạy. Nếu điền số 0 vào đây thì coi như các thiết bị đó không dùng điện.
>
> Vậy mình có thể ước lượng ba ngày đó đã dùng bao nhiêu điện bằng cách nào? Và làm sao biết mình ước lượng có sát không?

**Chỉ 71 công tơ và hơn 208 triệu dòng.**

> Đầu tiên, nhóm phải tìm những số đo đáng tin trong hơn 208 triệu dòng của 71 công tơ. Đây là phần nhóm em dùng Spark.

### 2. Spark SQL · 1:15–3:05

**Bấm Chạy Spark SQL một lần. Trong lúc đợi, chỉ bốn bước từ trái sang phải.**

> Em vừa cho Spark chạy lại bước thống kê. Trong lúc chờ, em xin trình bày cách nhóm chuẩn bị dữ liệu cho bảng bên phải.
>
> Mỗi công tơ có một tệp riêng. Muốn kiểm tra tệp thứ hai, em không cần đợi kết quả của tệp thứ nhất. Vì thế, nhóm dùng Spark để chia việc theo từng tệp. Trên máy của nhóm có hai luồng cùng làm việc, tức là có thể xử lý hai tệp cùng lúc.

**Chỉ bước Gom 15 mốc phút.**

> Nhóm chia thời gian thành từng ô 15 phút. Ví dụ, ô bắt đầu lúc 9 giờ cần số đo từ 9 giờ 00 đến 9 giờ 14. Khi số đo đủ và đạt yêu cầu, chương trình tính công suất trung bình của ô đó.
>
> Giả sử công suất trung bình là 4 kilowatt. Vì 15 phút bằng một phần tư giờ, ô này tiêu thụ đúng một số điện. Cộng các ô lại, mình sẽ biết tổng lượng điện đã dùng.
>
> Tại sao phải kiểm tra từng phút? Giả sử 9 giờ 05 được ghi hai lần, còn 9 giờ 06 lại bị thiếu. Đếm thì vẫn có 15 dòng, nhưng thực ra chỉ có 14 phút khác nhau.
>
> Nhóm lưu bảng của từng công tơ vào tệp Parquet. Spark SQL đọc lại các tệp này để đếm xem mỗi tháng có bao nhiêu ô đạt yêu cầu.

**Chỉ H1.Z11, tháng 2020-12. Đọc cột Số ô từ dòng Tổng lên dòng Đủ điều kiện.**

> Công tơ này có 2.976 ô trong tháng 12, trong đó 2.181 ô đạt yêu cầu. Nếu lấy số ô đạt yêu cầu chia cho tổng số ô trên toàn bộ lịch sử của 71 công tơ, mình sẽ được con số 39,6% ở màn hình đầu.

**Nếu thấy Đã đối chiếu trực tiếp, nói thêm câu sau. Nếu chưa thấy, dùng bảng đã lưu và chuyển sang Hiệu năng.**

> Lần chạy vừa rồi cho kết quả trùng với toàn bộ 8.850 nhóm đã lưu. Tiếp theo, em xin trình bày thời gian nhóm đo được khi xử lý dữ liệu.

### 3. Hiệu năng · 3:05–4:00

**Giữ 16 × 12 tháng. Chỉ khung Dựng và ghi Parquet.**

> Dùng Spark thì nhanh hơn ở bước nào? Nhóm em thử làm cùng một việc bằng Spark và một công cụ khác là DuckDB. Thanh càng ngắn thì chạy càng nhanh.
>
> Ở phép đo này, nhóm lấy dữ liệu một năm của 16 công tơ. Để tạo và lưu bảng, cách dùng Spark mất khoảng 2,8 giây, còn DuckDB mất khoảng 7,3 giây.

**Chỉ khung Đọc một đoạn H1.Z20, rồi khung Dựng bản đồ chất lượng.**

> Khi chỉ đọc lại một đoạn ngắn, DuckDB nhanh hơn. DuckDB cũng nhanh hơn khi tìm các đợt thiếu liên tiếp trên cả 71 công tơ.
>
> Vì vậy, nhóm dùng Spark để chia việc và tổng hợp dữ liệu, rồi dùng DuckDB để tìm các đợt thiếu. Em xin mở một đợt cụ thể.

### 4. Thiếu tự nhiên · 4:00–4:55

**Giữ H1.Z11, ngày 04/12/2020. Rê chuột lên ô đầu tiên để hiện 13/15 phút.**

> Vẫn là công tơ ở phần Spark SQL. Lần này em chỉ xem sáu tiếng, từ 9 giờ đến 15 giờ theo giờ UTC trên màn hình.
>
> Ô đầu tiên chỉ có số đo của 13 phút, thiếu mất hai phút. Cả dãy có 23 ô thiếu phút và một ô ghi lệch khỏi đầu phút. Vậy dù còn 138 dòng dữ liệu, cả 24 ô đều không đạt yêu cầu.

**Chỉ dòng Kênh đủ suốt đợt ở bên phải.**

> Trong sáu tiếng đó, 24 công tơ khác vẫn ghi đủ. Nhóm có thể tham khảo số đo của chúng. Nhưng nếu em nói mình đã điền đúng, em sẽ lấy gì để chứng minh?
>
> Để kiểm tra được, nhóm chọn một đoạn đã biết đáp án, giấu đáp án đi rồi cho từng cách thử điền lại.

### 5. Khôi phục · 4:55–6:35

**Bấm Ca mẫu. Giữ H3.Z46, 72 giờ, BoostResidual và 0%. Tắt Dự đoán để thấy khoảng trống.**

> Đây là ba ngày em đã che ở đầu bài. Công tơ cần điền lại số đo gọi là công tơ đích. Mỗi giờ có bốn ô, nên 72 giờ cần điền 288 giá trị.

**Bật lại Dự đoán. Dùng con trỏ đi dọc đường cam từ trái sang phải.**

> Nhìn hai đầu khoảng trống, em vẫn còn hai số đo. Cách đơn giản nhất là lấy thước nối thẳng hai điểm này. Đó là đường cam, tên là Linear.
>
> Nhưng khi điều hòa bật rồi tắt, công suất có thể tăng rồi giảm. Đường thẳng sẽ bỏ qua những thay đổi đó. Vì vậy nhóm thử thêm BoostResidual, tức đường xanh dương. Mô hình này học từ dữ liệu cũ và dùng thêm số đo của công tơ khác để điều chỉnh đường cam.

**Bật Hiện tham chiếu. Chỉ đường nét đứt, rồi chỉ cột MAE (W).**

> Các dự đoán đã được lưu từ trước. Đường nét đứt em vừa bật là số đo thật. Ví dụ, nếu số đo thật là một nghìn watt mà em điền chín trăm thì lệch một trăm watt. Lấy trung bình độ lệch ở cả 288 điểm, mình được cột MAE.
>
> Linear lệch khoảng 955 watt, còn BoostResidual lệch khoảng 754 watt. Lần này mô hình học máy sát hơn.

**Chọn 50% rồi 100%. Chỉ số kênh còn lại và giữ con trỏ ở cột MAE (W).**

> Vẫn ba ngày đó, em giảm số công tơ hỗ trợ từ mười xuống năm, rồi xuống không. Lúc này BoostResidual lệch tới 1.438 watt. Linear vẫn lệch 955 watt vì hai điểm ở hai đầu vẫn còn.
>
> Vậy nếu xét tất cả những lần thử thì cách nào tốt hơn?

### 6. Kết quả · 6:35–8:00

**Ở So sánh 15 nhóm, giữ nMAE. Chỉ Linear và Blend bên trái.**

> Nhóm thử tám cách trên 4.460 trường hợp của 39 công tơ. Vì mỗi công tơ đo một mức công suất khác nhau, nhóm chia sai số cho mức công suất điển hình của từng công tơ. Điểm này gọi là nMAE, càng nhỏ càng tốt.
>
> Linear và Blend đứng đầu. Hai cách bằng điểm vì sau khi thử kết hợp với dữ liệu cũ, Blend cũng chọn dùng hoàn toàn đường thẳng của Linear.

**Chỉ bảng bên phải. Chọn Điện năng (kWh), tìm hàng 24 giờ, đọc từ cột Linear sang Che 0%.**

> Vậy nếu nối hai điểm đã tốt thì thử thêm bảy cách khác để làm gì?
>
> Em xin quay lại câu hỏi đầu bài về tổng điện năng. Nếu giờ đầu em tính thừa một số điện, giờ sau tính thiếu một số thì cộng lại vẫn ra đúng tổng. Vậy dự đoán sát từng điểm và tính đúng tổng là hai việc khác nhau.
>
> Nhìn hàng 24 giờ, khi không che thêm công tơ hỗ trợ, Linear tính lệch trung bình gần 59 số điện. SeasonalAdjusted có xét thêm thói quen dùng điện theo tuần, lệch khoảng 52 số. Đó là mức giảm sai số ước lượng. Lượng điện đã dùng vẫn như cũ.

**Dừng ở bảng kết quả để kết luận.**

> Khi còn đủ hai đầu, nhóm em sẽ thử Linear trước. Nếu cần tính tổng điện năng, nhóm sẽ so thêm sai số theo kilowatt giờ và kiểm tra lại trên dữ liệu mới. Em xin cảm ơn thầy cô.

## Khi thầy cô hỏi

### 1. Tổng quan

**Công suất với điện năng khác nhau thế nào?**

Công suất cho biết thiết bị đang dùng điện ở mức nào. Điện năng là tổng lượng điện đã dùng trong một khoảng thời gian. Ví dụ, một thiết bị chạy đều ở 1.000 watt trong một giờ sẽ tiêu thụ 1 kWh, thường gọi là một số điện.

**39,6% được tính thế nào? Có phải mất hơn 60% dữ liệu không?**

Nhóm lấy 4.717.365 ô hợp lệ chia cho 11.906.542 ô của toàn bộ 71 công tơ. Có ô vẫn còn số đo nhưng thời gian ghi chưa đủ tin cậy. Vì vậy, không thể kết luận rằng đã mất hơn 60% dữ liệu.

**Bốn phần còn lại trên vòng tròn là gì?**

- 26,4% thuộc thời kỳ chưa xác minh đồng hồ của một số thiết bị ABB-B24 trước ngày 01/04/2020.
- 24,9% có số đo lệch đầu phút, ví dụ ghi lúc 09:01:12 thay vì 09:01:00.
- 6,7% nằm trong khoảng bị nhật ký cảnh báo, kể cả 15 phút đệm hai phía.
- 2,3% được xếp vào nhóm thiếu phút. Mỗi ô chỉ nhận một lý do chính. Các tỷ lệ làm tròn nên cộng lại có thể ra 99,9%.

**Vì sao từ 71 công tơ lại còn 51 rồi 39?**

Nhóm đọc 71 nguồn. Trong toàn bộ lịch sử, 51 công tơ có ít nhất một ô hợp lệ. Khi giới hạn vào quý IV/2023 và tìm các đoạn đủ điều kiện để thử, nhóm còn 39 công tơ. Con số 57 trong bài báo thuộc bộ tiêu chí riêng của tác giả.

### 2. Spark SQL

**Phần Big Data nằm ở đâu?**

Nhóm cần kiểm tra cùng một bộ quy tắc trên hơn 208 triệu dòng. Spark giúp chia việc theo tệp, rồi dùng SQL tổng hợp kết quả từ 71 bảng công tơ. Nhóm đã đo trên một máy chạy hai luồng. Nhóm chưa đo trên cụm nhiều máy.

**Tám tệp một đợt mà chỉ có hai luồng là sao?**

Có thể hình dung tám bài cần chấm nhưng chỉ có hai người chấm. Ai xong trước nhận bài tiếp theo. Nhóm gửi tối đa tám việc mỗi đợt, nên 71 tệp chia thành chín đợt. Con số này chỉ tính riêng bước tạo bảng.

**Driver, RDD và worker làm gì?**

Driver là chương trình điều phối. Ở bước tạo bảng, RDD chứa danh sách công việc đã chia phần, mỗi phần mô tả một tệp cần đọc. Worker thực hiện công việc, dùng PyArrow để đọc và NumPy để kiểm tra, tính trung bình. Sau mỗi đợt, chương trình lưu tiến độ để có thể kiểm tra và dùng lại kết quả khi chạy tiếp.

**Tại sao lưu Parquet? Lệnh collect có kéo hết dữ liệu về không?**

Parquet lưu theo cột nên truy vấn có thể chỉ đọc những cột cần dùng. Khi dựng bảng, worker ghi tệp và trả thống kê nhỏ. Khi thống kê độ phủ, lệnh collect lấy về 8.850 nhóm đã tổng hợp. Mỗi nhóm gồm một công tơ, một tháng và một trạng thái.

**Bấm Chạy Spark SQL có chạy lại toàn bộ đồ án không?**

Nút này chạy lại truy vấn trên 71 tệp Parquet có sẵn và so từng dòng với kết quả đã lưu. COUNT đếm ô 15 phút, SUM cộng số dòng ban đầu. Nhóm đã xử lý tệp nén và huấn luyện từ trước. Phần học máy dùng Python, NumPy và scikit-learn.

**Nếu Spark chưa chạy xong thì nói gì?**

“Em đang cho Spark kiểm tra lại kết quả. Trong lúc đợi, em xin dùng bảng đã lưu bên phải để giải thích cách đọc.” Nếu có báo lỗi, nói rõ “Lượt chạy trực tiếp chưa thành công, em xin trình bày kết quả của lần chạy đã lưu.”

### 3. Hiệu năng

**2,815 giây có phải thời gian xử lý hơn 208 triệu dòng không?**

Đây là phép đo riêng với 16 công tơ trong 12 tháng. Khoảng 7,1 triệu dòng nằm trong thời gian được chọn. Nhóm đo ba lần, xếp từ nhanh đến chậm rồi lấy giá trị ở giữa, gọi là trung vị.

**Vì sao có lúc Spark nhanh hơn, lúc DuckDB nhanh hơn?**

Việc tạo bảng từ nhiều tệp và việc đọc lại một đoạn nhỏ có chi phí khác nhau. Ở phép đo tạo bảng, Spark đã mở phiên còn DuckDB mở kết nối trong lúc đo. Vì vậy kết quả chỉ mô tả hai cách triển khai của nhóm trên máy này.

**Biểu đồ dưới đo gì?**

Cả hai cách đều bắt đầu từ bảng 15 phút đã có sẵn của 71 công tơ, rồi tìm các đợt thiếu liên tiếp và lập bảng chất lượng. Spark mất khoảng 17,45 giây, DuckDB mất khoảng 2,96 giây. Cách triển khai Spark còn ghi và đọc lại bảng trung gian.

### 4. Thiếu tự nhiên

**Có 138 dòng mà sao lại nói thiếu?**

Một giờ có bốn ô 15 phút. Sáu giờ có 24 ô. Ở ví dụ này, 23 ô thiếu phút và một ô có số đo lệch đầu phút. Phần dữ liệu còn lại chưa đủ để xác định chính xác công suất trung bình theo quy tắc của nhóm.

**Hai số 24 bên phải khác nhau thế nào?**

Dòng 24/24 đếm khoảng thời gian. Cả 24 khoảng đều có ít nhất một công tơ khác đo hợp lệ. Dòng bên dưới đếm thiết bị. Có 24 công tơ khác đo hợp lệ suốt cả sáu giờ. Hai số này tình cờ bằng nhau.

**Thiếu tự nhiên có phải mất điện không?**

Ta chỉ biết dữ liệu thiếu hoặc không đạt yêu cầu. Muốn xác nhận mất điện, cần thêm bằng chứng về sự cố. Giá trị 0 W là một phép đo cụ thể nên không thể tự gán vào chỗ trống.

### 5. Khôi phục

**Sao H1.Z11 có nhiều ô hợp lệ bên Spark SQL nhưng lại không chọn được 72 giờ?**

Spark SQL đếm từng ô. Khi khôi phục 72 giờ, nhóm cần 288 ô liên tiếp và thêm một ô sát mỗi đầu, tức 290 ô. Trong quý IV/2023, H1.Z11 có 7.753 ô hợp lệ nhưng chuỗi dài nhất chỉ có 151 ô. Chỉ 18 công tơ có ca 72 giờ. Bấm **Ca mẫu** để trở lại H3.Z46.

**Bộ dự đoán có được xem đáp án không? Sao được dùng số đo sau khoảng trống?**

Nhóm đang xem lại lịch sử nên số đo sau khoảng trống đã có sẵn. Nhóm cất riêng số đo trong khoảng cần điền. Sau khi lưu dự đoán, chương trình mới ghép lại đáp án để chấm. Nút Hiện tham chiếu chỉ bật hoặc tắt đường số đo thật trên biểu đồ.

**0%, 50%, 100% là phần trăm của cái gì?**

Đó là phần công tơ hỗ trợ bị che thêm trong cùng khoảng thời gian. Với ca mẫu, công tơ đích luôn bị che ba ngày. Mức 0% còn mười công tơ hỗ trợ, 50% còn năm và 100% không còn công tơ nào trong nhóm đã chọn. Mỗi công tơ có thể thiếu sẵn vài ô nên che nửa số công tơ chưa chắc mất đúng nửa số ô.

**Chọn công tơ hỗ trợ thế nào?**

Nhóm xét lịch sử để tìm những công tơ có biến động liên quan đến công tơ đích. Cụ thể, nhóm trừ đi mức điển hình theo thứ và giờ, tính tương quan Spearman trên ít nhất 1.000 mốc chung rồi chọn tối đa mười kênh theo độ lớn tương quan.

**Mất hỗ trợ có luôn làm dự đoán kém đi không?**

Không. Ca H3.Z46 chỉ là một ví dụ. BoostResidual vẫn còn thông tin về thời gian và hai đầu khoảng trống. Trên cả nhóm 24 giờ, khi chuyển từ 0% sang 100%, nMAE của phương pháp này giảm từ 0,6070 xuống 0,5940. Với nhóm 72 giờ, nó tăng từ 0,8604 lên 0,8857.

**Cùng một ca, công suất sát hơn thì tổng điện năng có sát hơn không?**

Ở ca mẫu, chọn 0%, bật **Hiện tham chiếu**, rồi mở **Cách chọn kênh, sai số điện năng và mã ca**. BoostResidual lệch ít hơn tính theo từng điểm, nhưng khi cộng cả ba ngày, sai số điện năng của nó là 16,595 kWh, cao hơn 8,861 kWh của Linear. Chênh lệch thừa và thiếu ở các thời điểm có thể bù nhau khi tính tổng.

### 6. Kết quả

**Linear tốt rồi, thử tám cách để làm gì?**

Trước khi đo, nhóm chưa biết nối hai điểm có đủ tốt không. Nhóm thử thêm đường cong, lịch sử dùng điện cùng thứ cùng giờ và dữ liệu từ công tơ khác. Có thể mở **Vì sao thử 8 phương pháp?** để chỉ từng câu hỏi và thời gian dự đoán.

**Giảm sai số một chút có đáng không?**

Còn tùy người quản lý cần tính gì. Ở nhóm 15 phút, che 0%, PCHIP chỉ giảm nMAE khoảng 0,5% so với Linear. Khi xét tổng điện năng ở nhóm 24 giờ, che 0%, SeasonalAdjusted giảm sai số từ 58,54 xuống 52,30 kWh, tương đương 10,7%, trên 819 ca của 37 công tơ. Muốn biết có đáng triển khai không, nhóm còn cần kiểm tra trên kỳ mới và so chi phí thực tế.

**Vì sao có thể thắng nhiều lần hơn mà điểm tổng hợp lại kém?**

Mở **Đối chiếu từng ca**, chọn BoostResidual, 72 giờ, 0%. BoostResidual có sai số nhỏ hơn ở 80 trên 154 ca. Nhưng thắng một chút và thắng rất nhiều đều chỉ được đếm là một lần. Khi tính điểm, nhóm còn xét mức chênh lệch và cho mỗi công tơ trọng số bằng nhau. Theo cách tính này, Linear đạt 0,8187 và BoostResidual đạt 0,8604.

**Vì sao 4/15 lại đổi thành 8/15?**

Năm độ dài nhân ba mức che tạo ra 15 nhóm. Có phương pháp vượt Linear ở 4 nhóm nếu so nMAE và 8 nhóm nếu so sai số điện năng. Bảng màu chỉ hiện phương pháp tốt nhất từng nhóm. Mở **Xem đủ 8 phương pháp trong một nhóm** để so tất cả.

**0,4849 có phải là tỷ lệ dự đoán đúng không?**

Không. MAE cho biết trung bình mỗi điểm lệch bao nhiêu watt. Nhóm chia MAE cho mức công suất điển hình của công tơ để được nMAE. Mẫu số là trung bình trị tuyệt đối công suất trong giai đoạn huấn luyện, lấy tối thiểu 1 W. Điểm tổng hợp lấy trung bình các ca của từng công tơ, rồi trung bình đều giữa các công tơ và cuối cùng giữa 15 nhóm.

**Mô hình phức tạp có luôn chậm hơn không?**

Không. Nếu chỉ tính bước dự đoán, RidgeResidual mất khoảng 0,098 giây, Linear khoảng 0,133 giây và BoostResidual khoảng 1,164 giây. RidgeResidual còn cần huấn luyện và có sai số tổng hợp cao hơn Linear. Cần xem cả thời gian lẫn sai số.

**Có thể kết luận Linear luôn tốt nhất không?**

Nhóm chỉ chấm các đoạn có số đo thật và đủ hai đầu. Quý IV cũng đã được xem ở bước xử lý trước. Vì vậy nhóm xem đây là kết quả ban đầu trên bộ dữ liệu Honda, cần kiểm tra lại ở thời gian khác.
