# Chạy demo và tái tạo kết quả

<a id="demo"></a>

## Mở demo độc lập

[Tải gói ZIP T23](https://github.com/duck091256/honda-power-reconstruction/raw/refs/heads/dev/runs/t23_delivery_r4/honda-phase3-demo.zip) và giải nén. Mở terminal tại thư mục chứa `verify_demo.py` và dùng Python 3.12. Gói này đã có sẵn dữ liệu hiển thị và dự đoán.

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-demo.txt
.venv/bin/python verify_demo.py
.venv/bin/python -m streamlit run app/main.py --server.address=127.0.0.1
```

Trên Windows, dùng `py -3.12` ở dòng đầu và `.venv\Scripts\python.exe` ở ba dòng sau. Trong ứng dụng, chọn công tơ **H3.Z46**, khoảng **72 giờ** và phương pháp **BoostResidual**. Đổi mức che từ 0% sang 100% rồi bật đường tham chiếu để so sánh.

## Kiểm tra từ mã nguồn

Các lệnh tiếp theo chạy từ thư mục gốc của repo trên Linux hoặc macOS. Nhánh `main` chứa mã nguồn và kết quả tổng hợp. Dùng nhánh [`dev`](https://github.com/duck091256/honda-power-reconstruction/tree/dev) khi cần chấm lại dự đoán, chạy demo trực tiếp hoặc dựng lại các bước từ bảng công suất đã lưu.

```bash
git clone --depth 1 --branch dev https://github.com/duck091256/honda-power-reconstruction.git
cd honda-power-reconstruction
```

Cài Python 3.12 và `uv`. Spark cần Java 17 hoặc 21. Đặt `JAVA_HOME` hoặc thêm `java` vào `PATH`.

```bash
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python scripts/verify_results.py
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -v
```

Lệnh kiểm tra SHA-256 đọc [danh sách tệp](../results/checksums.json) và chỉ cần thư viện chuẩn Python 3.11 trở lên. Trên `main`, hai kiểm thử cần dữ liệu demo sẽ tự bỏ qua.

## Chấm lại trên nhánh `dev`

Các tệp mô hình `.joblib` được lưu trên máy huấn luyện. Git giữ chỉ mục và SHA-256 trong các manifest gốc. Demo và hai lệnh chấm lại dưới đây chỉ cần dữ liệu đã xuất. Chế độ `--scores-only` đối chiếu hash đã ghi giữa các manifest cho mô hình vắng mặt và kiểm trực tiếp các tệp dùng để tính điểm.

```bash
.venv/bin/python scripts/audit/q4metrics.py t21_test_r2 --scores-only
.venv/bin/python scripts/audit/q4metrics.py e02_test --scores-only
```

Để huấn luyện lại và so sánh với kết quả lưu sẵn, chạy T22 trên `dev` với tên run mới. Lệnh này tự dựng ca, mặt nạ, mô hình và dự đoán từ panel T14. Dùng một tên khác nếu đã có thư mục `runs/t22_local` hoặc các thư mục khác cùng tiền tố.

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONPATH=src .venv/bin/python -u -m honda.phase3 T22 --run runs/t22_local
```

Các lệnh theo từng bước bên dưới ghi lại tên run đã dùng. Với những tên đã có trên `dev`, chọn tên mới và chỉ định đường dẫn đầu vào tương ứng. T21 và E02 chạy riêng cần đúng các tệp mô hình đã khóa. T22 tạo giao thức E02 riêng cho lượt tái tạo.

## Pilot và chuẩn bị môi trường

Các bước từ nguồn cần [dữ liệu Honda đã giải nén](project/feasibility.md). Thay hai đường dẫn mẫu bằng vị trí Java và dữ liệu trên máy. Dùng môi trường đã cài ở trên. Nếu chỉ chạy T02–T08, có thể cài riêng `src/requirements.txt`.

```bash
export UV_CACHE_DIR="$PWD/.runtime/uv-cache"
export JAVA_HOME=/path/to/java-21
export SPARK_LOCAL_IP=127.0.0.1
export PYSPARK_PYTHON="$PWD/.venv/bin/python"
export PYTHONPATH="$PWD/src"
export HONDA_SOURCE='/path/to/Honda_Dataset'
.venv/bin/python -m honda T02 --run runs/sample --source-root "$HONDA_SOURCE"
.venv/bin/python -m honda T03 --run runs/fixture
```

Spark local cần loopback TCP. Dùng tên run mới mỗi lần chạy. Có thể thêm `--prior <run_id>` khi thử lại.

```bash
.venv/bin/python -m honda T04 --run runs/one_meter --source-root "$HONDA_SOURCE"
.venv/bin/python -m honda T05 --run runs/pilot_panel --source-root "$HONDA_SOURCE"
```

```bash
.venv/bin/python -m honda T06 --run runs/locked --panel-run runs/pilot_panel
.venv/bin/python -m honda T07 --run runs/evaluated --eval-run runs/locked
.venv/bin/python -m honda T08 --run runs/parquet_cost --panel-run runs/pilot_panel --eval-run runs/locked
```

## Demo từ kết quả đã lưu

```bash
uv pip install --python .venv/bin/python -r app/requirements.txt
.venv/bin/python -m honda T09 --run runs/demo --panel-run runs/pilot_panel --eval-run runs/locked --score-run runs/evaluated --cost-run runs/parquet_cost
.venv/bin/python -m streamlit run app/main.py --server.address=127.0.0.1 --browser.gatherUsageStats=false -- --bundle runs/demo/bundle
```

Trên `dev`, lệnh `.venv/bin/python -m streamlit run app/main.py` mặc định mở gói T23. Thêm `-- --bundle runs/t15_delivery/bundle` để xem gói T15. Trong thư mục giải nén ZIP, ứng dụng ưu tiên thư mục `bundle` đi kèm. Khi chạy từ mã nguồn, cài `app/requirements.txt`. Trong ZIP T15 và T23, tệp tương ứng có tên `requirements-demo.txt`. Dữ liệu Honda gốc cần cho quy trình dòng lệnh T02–T08 của dự án.

Biểu đồ phân biệt ô che và thiếu tự nhiên. Chọn công tơ, độ dài và ca theo UTC. Dùng ba ô chọn để hiện tham chiếu và từng phương pháp. Xem sai số từng ca và thống kê ghép cặp theo độ dài bên dưới.

## Đối chiếu hai lần chạy

T10 so khóa, bộ ca, giá trị trong dung sai và số hàng truy vấn. Thời gian đo phụ thuộc trạng thái máy và được ghi riêng theo lượt. Ví dụ dưới đây tiếp nối các tên run dùng trong hướng dẫn trên.

```bash
.venv/bin/python -m honda T05 --run runs/repeat_panel --prior pilot_panel --source-root "$HONDA_SOURCE"
.venv/bin/python -m honda T06 --run runs/repeat_eval --prior locked --panel-run runs/repeat_panel --evaluation runs/locked/evaluation_config.json
.venv/bin/python -m honda T07 --run runs/repeat_score --prior evaluated --eval-run runs/repeat_eval
.venv/bin/python -m honda T08 --run runs/repeat_cost --prior parquet_cost --panel-run runs/repeat_panel --eval-run runs/repeat_eval
.venv/bin/python -m honda T09 --run runs/repeat_demo --prior demo --panel-run runs/repeat_panel --eval-run runs/repeat_eval --score-run runs/repeat_score --cost-run runs/repeat_cost
.venv/bin/python -m honda T10 --run runs/handoff --demo-run runs/demo --repeat-demo-run runs/repeat_demo
```

[Lượt đo và phân tích](archive/pilot.md). T10 ghi `verification.json` cùng ZIP bàn giao. ZIP có mã nguồn, cấu hình, báo cáo và một gói demo đã xuất.

## Giai đoạn mở rộng · T11–T15

Cài đủ thư viện với `uv pip install --python .venv/bin/python -r requirements.txt`.
Giữ các biến `JAVA_HOME`, `PYSPARK_PYTHON`, `PYTHONPATH`, `SPARK_LOCAL_IP` ở phần chuẩn bị.

Trên workspace mới, tạo ba run đối chứng trước T12 nếu chúng chưa có.

```bash
.venv/bin/python -m honda T05 --run runs/t05_pilot --source-root "$HONDA_SOURCE"
.venv/bin/python -m honda T06 --run runs/t06_locked --panel-run runs/t05_pilot
.venv/bin/python -m honda T07 --run runs/t07_honda --eval-run runs/t06_locked
```

```bash
.venv/bin/python -m honda.inventory runs/t11_local "$HONDA_SOURCE"
.venv/bin/python -m honda.scale T12 runs/t12_local --inventory runs/t11_local
.venv/bin/python -m honda.scale T13 runs/t13_local --inventory runs/t11_local
.venv/bin/python -m honda.scale T14 runs/t14_local --inventory runs/t11_local
.venv/bin/python -m honda.scale T15 runs/t15_local --inventory runs/t11_local --previous runs/t14_local --benchmark runs/t13_local
.venv/bin/python -m streamlit run app/main.py -- --bundle runs/t15_local/bundle
```

T12 đối chiếu các run pilot đã lưu. T14 có thể dùng `--resume-from runs/<lượt_trước> --prior <lượt_trước>` với thư mục đích mới,
cùng manifest nguồn và mã dựng panel. Điểm tiếp tục được ghi sau mỗi lô và kiểm hash khi nạp.
T15 xuất ZIP chứa kết quả, app và báo cáo. Máy mở ZIP chỉ cần cài `requirements-demo.txt`.

## Bản đồ chất lượng · Q01–Q05

Nhánh `dev` lưu các lượt chạy và gói demo đã bàn giao. Dùng bản checkout của `dev` để mở demo hoặc chạy lại các bước dưới đây từ panel đã xuất.

Nhánh này đọc panel 15 phút đã xuất ở T14 và khoảng nhật ký đã ánh xạ ở T11. Giữ môi trường Python/Java và biến Spark của giai đoạn mở rộng. Dùng `--inventory` và `--full` nếu hai run nguồn có tên khác.

```bash
.venv/bin/python -m honda.quality Q01 --run runs/quality_lock
.venv/bin/python -m honda.quality Q02 --run runs/quality_fixture --lock runs/quality_lock
.venv/bin/python -m honda.quality Q03 --run runs/quality_map --lock runs/quality_lock --fixture runs/quality_fixture
.venv/bin/python -m honda.quality Q04 --run runs/quality_benchmark --lock runs/quality_lock --fixture runs/quality_fixture --map runs/quality_map
.venv/bin/python -m honda.quality Q05 --run runs/quality_delivery --lock runs/quality_lock --fixture runs/quality_fixture --map runs/quality_map --benchmark runs/quality_benchmark
```

Chạy tuần tự và chọn nhóm tên run mới khi tái tạo. Mỗi bước kiểm SHA-256 của đầu vào đã đăng ký và ghi `checks.json`. Q04 sử dụng hai luồng cho mỗi công cụ và ghi thời gian, tài nguyên, chi tiết truy vấn cùng bằng chứng đối soát. Q05 dựng lại 71 kênh trong thư mục mới trước khi đóng ZIP.

Bật bản đồ đã bàn giao từ thư mục dự án. Cài phụ thuộc trong cùng môi trường Python dùng để chạy Streamlit.

```bash
uv pip install --python .venv/bin/python -r runs/q05_delivery_r2/bundle/requirements.txt
.venv/bin/python -m streamlit run runs/q05_delivery_r2/bundle/app.py --server.address 127.0.0.1 --server.port 8519 --browser.gatherUsageStats=false
```

Trong gói đã giải nén, `python verify_demo.py` kiểm SHA-256 và chạy thử một đợt thực cùng một tháng không có đợt. `python -m streamlit run app.py --server.address 127.0.0.1` mở bản đồ từ các tệp đi kèm. Xem [đề xuất và tiêu chí nghiệm thu](archive/de_xuat_ban_do_chat_luong.md).

## Giai đoạn 3 · Kiểm tra độ phủ khoảng trống dài (T17)

Đọc panel `runs/t14_full`, danh mục `runs/t11_inventory` và các bảng bản đồ chất lượng `runs/q01_lock_r2`, `runs/q03_map_r2`, `runs/q05_delivery_r2` với cấu hình `configs/evaluation_v3.json`:

```bash
SPARK_LOCAL_IP=127.0.0.1 PYTHONPATH=src .venv/bin/python -m honda.phase3 T17 --run runs/t17_local
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -v
```

## Giai đoạn 3 · Tạo ca hồi cứu (T18)

T18 dùng cấu hình [v3.1](../configs/evaluation_v3_1.json) với miền kiểm định từ 01/04 đến trước 24/09/2023 UTC. Chạy từ gốc repo, chọn tên run mới.

```bash
PYTHONPATH=src .venv/bin/python -m honda.phase3 T18 --run runs/t18_cases
PYTHONPATH=src .venv/bin/python -m honda.phase3 T18 --run runs/t18_cases_r2 --prior t18_cases
```

`cases.csv` khóa miền, công tơ và cửa sổ theo `case_id`. Trong `masked.parquet`, mỗi ô có thời điểm, công suất quan sát và trạng thái `observed`, `missing` hoặc `hidden`. Giá trị công suất để trống ở hai trạng thái sau. Bộ chấm đọc `truth.parquet` qua khóa `(case_id, bin_us)`. `candidate_counts.csv` ghi đủ các nhóm, số mốc bắt đầu bị loại do chạm biên, thiếu tham chiếu, trùng khoảng đã chọn hoặc đạt hạn mức. T20 dùng phiên bản scikit-learn ghi trong `requirements.txt`.

## Giai đoạn 3 · Công tơ hỗ trợ và mức che (T19)

T19 đọc panel T14 và danh mục ca T18 đã khóa. Chạy từ gốc repo và chọn tên run mới.

```bash
OPENBLAS_NUM_THREADS=1 PYTHONPATH=src .venv/bin/python -m honda.phase3 T19 --run runs/t19_support
OPENBLAS_NUM_THREADS=1 PYTHONPATH=src .venv/bin/python -m honda.phase3 T19 --run runs/t19_support_r2 --prior t19_support
```

- `scales.csv` ghi số ô fit, thang công suất (W) và lý do thiếu theo công tơ. `support_graph.csv` ghi hạng từ 1, mã công tơ hỗ trợ, Spearman có dấu và số mốc fit hợp lệ chung.
- `masks.parquet` có một dòng cho mỗi cặp `(case_id, level_pct)`. Danh sách kênh còn quan sát và kênh bị che đi theo thứ hạng. Tỷ lệ mất thực tế chia số quan sát bị che cho số quan sát còn có ở mức 0%. Khi mẫu số bằng 0, tỷ lệ để trống. `canonical_level_pct` là mức nhỏ nhất cho cùng mặt nạ trong ca.
- `mask_bins.parquet` có một dòng cho mỗi `(case_id, bin_us)` trong khoảng đích. `observed_ranks` chứa hạng của các công tơ còn quan sát tại thời điểm đó, tra theo công tơ đích trong đồ thị. Để dựng mặt nạ tại một thời điểm và mức che, lấy giao của các kênh còn quan sát với `masked_donors` của ca và mức đó. Các cột `removed_at_*` đếm số quan sát mất tại từng mốc.
- `pair_counts.csv` ghi số ca và số công tơ có mặt nạ thực sự thay đổi cho mỗi cặp mức, chia theo miền và độ dài. Các tệp quan sát ngữ cảnh đích và đáp án dùng chung theo khóa T18.

## Giai đoạn 3 · Huấn luyện và khóa mô hình (T20)

Chạy từ gốc repo với các run T14, T18 và T19 đã khóa. Dùng tên thư mục mới cho mỗi lượt.

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONPATH=src .venv/bin/python -u -m honda.phase3 T20 --run runs/t20_training
```

- T20 chạy bốn công tơ pilot trước. Mỗi mốc fit được lấy mẫu đóng góp đủ ba mức che. Với seed 42, chương trình lấy mẫu đều các mốc trong từng ca rồi trong từng công tơ, tuân hạn mức 256 ví dụ/ca và 12.000 ví dụ/công tơ. Công tơ có ca fit và thiếu ca val vẫn có thể học cấu hình được chọn chung.
- `validation_cases.csv` ghi MAE theo W và nMAE cho từng ứng viên. Ba phương pháp chỉ dùng đích chia sẻ một luồng dự đoán giữa các mức che, lưu ở mức 0. `validation_groups.csv` lấy trung bình theo ca trong mỗi công tơ rồi cho mỗi công tơ trọng số bằng nhau. `selection.json` ghi α theo độ dài, lưới ExtraTrees và cấu hình thắng trên kiểm định.
- `pilot.json` và `costs.csv` ghi chi phí thực đo. Các dòng `ET_*` ghi thời gian fit tăng thêm khi mở rộng rừng từ 100 lên 200 cây cùng kích thước lá. `selected_refit` ghi thời gian huấn luyện lại cấu hình thắng. RSS là đỉnh tích lũy của tiến trình. `seasonal_usage.csv` đếm từng mức tra hồ sơ trên các ô kiểm định.
- `model_lock.json` ghi hash cấu hình, lựa chọn, hồ sơ fit và chỉ mục mô hình. `model_index.json` ghi hash mô hình theo công tơ, danh sách kênh theo thứ hạng, thang W hoặc lý do dự phòng. Giá trị điền cho kênh thiếu là trung vị fit trong `profiles.json`. Nạp các mô hình cục bộ bằng đúng phiên bản scikit-learn trong manifest.

## E01 · So thêm phương pháp sau T20

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONPATH=src .venv/bin/python -m honda.phase3_extension --run runs/e01_methods_r3 --prior e01_methods_r2
```

Dùng tên run mới khi lặp lại. Cấu hình cố định nằm trong `configs/extension_e01.json`. `predictions.parquet` chứa dự đoán từng ô kiểm định ở ba mức che. `validation_cases.csv` chứa MAE (W), nMAE và sai số điện năng tuyệt đối (kWh) của Linear cùng bốn phương pháp mới. `validation_groups.csv` ghép thêm ba phương pháp còn lại của T20, ghi mẫu số và số ca có MAE thấp hơn Linear vượt dung sai 10⁻⁸ W + 10⁻¹² × |MAE Linear|. `comparison.csv` tổng hợp đều giữa 15 nhóm độ dài × mức che. Hai bảng tổng hợp có kết quả toàn bộ công tơ và hai lượt lần lượt bỏ H2.Z62, H1.Z20.

## Q4 · T21 và E02

Chạy từ gốc repo, chọn tên run mới. Lượt T21 dùng khóa T20. Lượt E02 dùng thêm khóa chuyển kỳ và bộ mô hình E01 r3 đã audit. Mỗi lượt ghi dự đoán xuống Parquet trước khi bộ chấm nối đáp án Q4.

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONPATH=src .venv/bin/python -m honda.phase3 T21 --run runs/t21_test_r2 --prior t21_test
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONPATH=src .venv/bin/python -m honda.phase3 E02 --run runs/e02_test
```

- `predictions.parquet` có khóa ca, mốc UTC, mức che và phương pháp. `case_scores.csv` ghi MAE (W), nMAE, sai số điện năng tuyệt đối (kWh), độ phủ và dự phòng.
- `summary.csv` ghi hai cách lấy trung bình trên các ca ghép cặp, đều theo ca và đều theo công tơ. `by_meter.csv` cho phép xem từng công tơ. `comparison.csv` lấy trung bình đều giữa 15 nhóm độ dài × mức che.
- `mask_deltas.csv` cho biết từng ca thay đổi bao nhiêu so với mức che 0% và so với Linear. `mask_effect.csv` tổng hợp chênh lệch nMAE trên các ca có thay đổi mặt nạ thực tế. Giá trị dương nghĩa là sai số tăng.
- Trên máy có mô hình gốc, chạy `OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/bin/python scripts/audit/replay_e01.py e01_methods_r3` để phát lại E01 và `OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/bin/python scripts/audit/q4model.py e02_test` để phát lại E02. [Log E01](https://github.com/duck091256/honda-power-reconstruction/blob/dev/output/audit_e01_r3/replay.log) · [Log E02](https://github.com/duck091256/honda-power-reconstruction/blob/dev/output/q4_audit/e02-model.log)

## Giai đoạn 3 · Tái tạo, chi phí và bàn giao demo (T22–T23)

T22 dựng lại toàn bộ chuỗi `T18 → T19 → T20 → T21 → E01 → E02` vào các thư mục run mới (`runs/<run>_t18..e02`), đối chiếu SHA-256 và dung sai `abs=10⁻⁸, rel=10⁻¹²`, tính lại độc lập điểm Q4 bằng pandas và đo thời gian/RSS sống cho từng công đoạn và 8 phương pháp.

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONPATH=src .venv/bin/python -u -m honda.phase3 T22 --run runs/t22_repro
# Khi chỉ chạy lại bước đối soát và benchmark phương pháp trên các run tái tạo đã có:
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONPATH=src .venv/bin/python -u -m honda.phase3 T22 --run runs/t22_repro_r2 --prior t22_repro --repro-cases runs/t22_repro_t18 --repro-support runs/t22_repro_t19 --repro-training runs/t22_repro_t20 --repro-test runs/t22_repro_t21 --repro-extension runs/t22_repro_e01 --repro-e02 runs/t22_repro_e02
```

T23 đóng gói demo hợp nhất Giai đoạn 3 (4.460 ca Q4 × 8 phương pháp × 3 mức che + 136.514 đợt thật Q03 + 4 biểu đồ SVG + báo cáo đối soát và quyết định BRITS), giải nén sang thư mục tạm sạch và chạy tự động `verify_demo.py`.

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONPATH=src .venv/bin/python -u -m honda.phase3 T23 --run runs/t23_delivery_r4 --prior t23_delivery_r3
.venv/bin/python -m streamlit run app/main.py --server.address=127.0.0.1 --browser.gatherUsageStats=false
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -v
```

- Mặc định `app/main.py` tự mở gói Giai đoạn 3 mới nhất (`runs/t23_delivery_r4/bundle`) và vẫn tương thích với các gói cũ qua `-- --bundle runs/t15_delivery/bundle` hoặc `runs/t09_demo/bundle`.
- Từ bản giải nén `runs/t23_delivery_r4/honda-phase3-demo.zip`, chạy `.venv/bin/python verify_demo.py` rồi `.venv/bin/python -m streamlit run app/main.py --server.address=127.0.0.1`. [Báo cáo tổng hợp](../results/report.md).
