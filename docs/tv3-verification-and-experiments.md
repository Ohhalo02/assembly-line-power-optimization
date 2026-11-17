# Validator, kiểm chứng và thực nghiệm của TV3

Phần này hiện thực đặc tả lịch trong PLAN: tác vụ/trạm đánh số từ 1, thời gian
nguyên bắt đầu từ 0, khoảng hoạt động `[b, b+t)`, tiền thứ tự theo số trạm hoặc
thời gian kết thúc nếu cùng trạm. Cho phép thời gian trống và trạm rỗng.
`durations`, `weights`, `n`, `m`, `c` phải là số nguyên dương. Input sai định dạng
là lỗi dữ liệu; instance đúng định dạng có `t > c` hoặc chu trình tiền thứ tự là
bài toán vô nghiệm và vẫn được giữ để kiểm chứng.

## Tính độc lập

- `contracts.py`: chuẩn hóa input JSON và kiểm tra kiểu, không ép số thực thành số nguyên.
- `validation.py`: kiểm tra các khoảng trực tiếp; dựng lại công suất bằng mảng hiệu.
  Nhận lịch và objective khai báo, không đọc biến Boolean, CNF hay cost từ solver.
- `exhaustive.py`: tự liệt kê trạm/thời gian; dùng ô thời gian chiếm chỗ và cộng công
  suất. Không gọi validator, oracle, decoder hoặc cận của TV1. Khi không thể cải
  thiện incumbent thì cắt nhánh vì công suất của tác vụ còn lại luôn dương.
- `adapters.py`: nơi duy nhất kết nối các hàm solver của TV1. Chỉ chuyển đổi
  `Instance`, gọi API giải và chuyển `Result`/`Solution` thành dictionary.
- `__init__.py`: giữ API công khai TV1 nhưng tải PySAT khi API đó được gọi; các
  module kiểm chứng TV3 chạy được chỉ bằng thư viện chuẩn Python.

Tên `salbpm.sat.validate_solution` và `salbpm.sat.solve_exhaustive_oracle` cũ của
TV1 vẫn tồn tại. Runner và kiểm chứng TV3 sử dụng `salbpm.validation` và
`salbpm.exhaustive`, không gọi hai hàm cũ. File `sat.py` không được sửa.

Validator chỉ xác nhận lịch hợp lệ và objective/profile khai báo khớp với lịch.
Chứng nhận tối ưu/vô nghiệm trên tập nhỏ đến từ việc vét cạn hoàn tất. Runner giữ
nguyên tuyên bố OPTIMAL của solver nếu lịch hợp lệ; đó không phải một chứng minh
tối ưu độc lập cho benchmark lớn. Script tổng hợp phát hiện những tuyên bố mâu thuẫn.

## Cài và chạy

Chạy các lệnh từ thư mục repository, Python 3.10 trở lên. Không cần `pip install`
project; các script tự thêm `src` vào đường dẫn import.

```bash
# Kiểm tra validator/runner bằng thư viện chuẩn, không cần solver.
python3 -m unittest tests.test_tv3_independent -v

# Chỉ kiểm chứng reference và dữ liệu; thư mục output phải mới.
python3 scripts/verify_suite.py --output results/reference-01

# Cài môi trường TV1 nếu chưa có.
python3 -m venv .venv
source .venv/bin/activate
python -m pip install 'python-sat[pblib]'

# Đối chiếu ba cấu hình TV1 với reference, deadline mỗi lượt 30 giây.
python scripts/verify_suite.py --configs configs/tv1.json --timeout 30 --output results/verify-01

# Kiểm tra lại lịch từ một file result/reference JSON.
python scripts/validate_schedule.py instances/verification/01_plan_opt10.json results/verify-01/01-reference.json

# Chạy thử ma trận trên tập nhỏ: 10 x 3 x 3 = 90 lượt.
python scripts/run_experiments.py --instances instances/verification --configs configs/tv1.json --repeats 3 --timeout 300 --seed 2026 --threads 1 --output results/smoke-01

# Tổng hợp CSV; --plots là tùy chọn và cần matplotlib.
python scripts/summarize_results.py results/smoke-01/results.csv --output results/smoke-01-summary
python -m pip install matplotlib cnsplots
python scripts/summarize_results.py results/smoke-01/results.csv --output results/smoke-01-figures --plots
```

Không có lệnh chạy benchmark 42 giờ tự động khi import, cài hoặc kiểm chứng.
Các thư mục output có sẵn sẽ bị từ chối để tránh ghi đè kết quả.

## Bộ kiểm chứng

`instances/verification/` có 2 ví dụ chuẩn và 8 instance nhỏ, tất cả trong
`n <= 5, c <= 6, m <= 3`. Trường `source` ghi xuất xứ và cách suy ra kỳ vọng;
`expected` không được dùng làm input cho solver/reference.

| Fixture | Kỳ vọng | Mục đích |
|---|---:|---|
| 01_plan_opt10 | 10 | Ví dụ chuỗi trong PLAN, profile `[8,8,10,10,10]` |
| 02_zheng_opt9 | 9 | Zheng et al. 2024, mục II-A và hình 1 trong PDF được cung cấp |
| 03_single_task | 7 | Một tác vụ, có thời gian trống |
| 04_touching_intervals | 5 | Kết thúc và bắt đầu tại cùng mốc không chồng lấn |
| 05_cross_station_precedence | 9 | Hai trạm có thể cùng bắt đầu tại 0 dù có tiền thứ tự |
| 06_shift_peak | 8 | Dịch thời điểm có thể giảm đỉnh công suất |
| 07_reverse_task_ids | 9 | Thứ tự ID tác vụ không phải thứ tự topo |
| 08_infeasible_capacity | INFEASIBLE | Thời lượng không thể xếp đủ vào các trạm |
| 09_infeasible_duration | INFEASIBLE | Tác vụ dài hơn chu kỳ |
| 10_infeasible_cycle | INFEASIBLE | Chu trình tiền thứ tự |

`verify_suite.py` trả mã 0 khi reference hoàn tất, khớp expected và mọi solver
được yêu cầu có cùng OPT hoặc cùng kết luận INFEASIBLE. FEASIBLE/UNKNOWN/ERROR
chưa đạt nghiệm thu tập nhỏ, nên mã trả về là 1. Reference hết giờ hoặc hết
`--max-nodes` trả UNKNOWN/FEASIBLE với `complete=false`, không chứng nhận tối ưu.

## Định dạng input/output

Instance JSON tối thiểu:

```json
{
  "name": "example",
  "n": 2, "m": 2, "c": 3,
  "durations": [3, 3], "weights": [4, 5],
  "precedences": [[1, 2]]
}
```

Lịch JSON:

```json
{"station": {"1": 1, "2": 2}, "start_time": {"1": 0, "2": 0}}
```

Các trường `peak_power` và `power_profile` có thể bỏ qua; nếu solver cung cấp
thì phải đúng hoàn toàn. Validator từ chối ID thừa/thiếu, ID JSON trùng,
`true/false`, số thực và lịch ngoài chu kỳ. Instance chỉ nhận JSON, chưa đọc trực
tiếp định dạng benchmark SALBP gốc.

## Ghép solver TV2/TV3

`configs/tv1.json` có ba cấu hình thực thi được khi cài đủ PySAT/PB và backend.
`configs/all-solvers.template.json` dành chỗ cho bốn baseline chưa có; phải sửa
`callable` hoặc bổ sung module tương ứng trước khi chạy benchmark chính.
Thiếu module/dependency được ghi `ERROR/missing_dependency`, không thay bằng solver khác.

Adapter `generic` gọi hàm sau trong tiến trình con:

```python
def solve(instance, *, timeout_sec, seed, threads, report_incumbent, **params):
    # instance là dictionary theo JSON trên.
    # Cấu hình seed/threads/time limit trên solver thực tế tại đây.
    result = {
        "status": "FEASIBLE",
        "stop_reason": "timeout",
        "objective": 9,
        "lower_bound": 8,
        "solution": {"station": [1, 2], "start_time": [0, 0]},
    }
    report_incumbent(result)  # tùy chọn, lưu khi tìm thấy nghiệm mới
    return result
```

Trạng thái hợp lệ: OPTIMAL, FEASIBLE, INFEASIBLE, UNKNOWN, ERROR. Lỗi license nên
trả `ERROR` với `stop_reason="missing_license"`; thiếu executable trả
`stop_reason="missing_executable"`. Exception chưa xử lý được lưu cùng traceback
trong stderr, trạng thái ERROR. Chỉ trả INFEASIBLE khi có chứng minh; timeout có
nghiệm trả FEASIBLE và kèm lịch, chưa có nghiệm trả UNKNOWN.

TV1 không có tham số seed/thread trên API nên adapter chỉ truyền `timeout_sec`
và `params` tương ứng. Runner ghi rõ giới hạn này trong manifest; seed được giữ
nguyên giữa các lần lặp để đo biến động thời gian trên cùng cấu hình. Runner đặt
các biến môi trường OMP/BLAS, nhưng TV2/TV3 vẫn phải cấu hình threads trong API
solver. `--seed` của runner không sinh lại dữ liệu hoặc thay công suất instance.

## Artifacts thực nghiệm và timeout

Mỗi ma trận chạy tuần tự theo instance, cấu hình, lần lặp, lưu:

- `manifest.json`: thời điểm UTC, Python/máy, commit/branch/trạng thái Git, hash
  source, cấu hình, seed, threads, deadline và hash input.
- `inputs/`: bản sao input gốc, giữ metadata nguồn dữ liệu.
- `results.csv`: một hàng mỗi lượt; flush ngay sau lượt chạy.
- `runs/<id>/`: input chuẩn hóa, request, stdout/stderr thô, kết quả solver và kết
  quả đã được validator kiểm tra. Phiên bản package solver nằm trong kết quả.
- `completion.json`: chỉ xuất hiện khi ma trận kết thúc bình thường.

Deadline áp dụng từ lúc tạo tiến trình đến lúc kết thúc, gồm import, dựng mô
hình và giải. Hết giờ runner dừng cả process group trên POSIX. Checkpoint lịch
đã lưu sẽ được kiểm tra lại và chỉ được ghi FEASIBLE; không có lịch thì UNKNOWN.
API TV1 hiện chỉ trả kết quả cuối, nên khi bị dừng cứng giữa chừng không đảm bảo
giữ được incumbent bên trong TV1. Raw output riêng của thư viện vẫn nằm trong
stdout/stderr. Runner không diễn giải lại timeout thành UNSAT.

Runner đối chiếu thêm `rc2_cost`/`unary_sum` (nếu solver trả về trong metadata
của nghiệm OPTIMAL) với đỉnh công suất tính lại. Không đọc mã mô hình để làm việc này.

`summary.csv` đếm riêng từng trạng thái; thời gian trung vị trên mọi lượt và
trên các lượt có chứng minh được ghi riêng. Cactus chỉ gồm các lượt OPTIMAL có
lịch hợp lệ hoặc INFEASIBLE do solver báo, bao gồm các lần lặp. Không dùng lỗi
hoặc timeout để tính số lượt đã chứng minh. Các OPT khác nhau hoặc kết luận vô
nghiệm mâu thuẫn với lịch hợp lệ được ghi trong `conflicts.json` và làm script
trả mã 1. `by_instance.csv` ghi objective khả thi tốt nhất và thời gian trung vị
cho từng instance/cấu hình. Biểu đồ dùng matplotlib và gọi
`cnsplots.setup_matplotlib` khi cài cnsplots; `rendering.json` ghi cách vẽ thực tế.

Để thực nghiệm theo PLAN, chuẩn bị 6 instance pilot riêng, rồi 24 instance chính
(8 nhỏ/8 vừa/8 lớn) với số trạm SALBP-1 đã xác nhận, công suất `[5,50]` sinh bằng
seed dữ liệu 2026 và lưu vào JSON hoàn chỉnh. Chạy pilot để chốt cấu hình trước,
rồi chạy `--instances instances/main --configs <cấu hình bảy solver đã tích hợp>`
với 3 lần lặp, timeout 300 giây, một máy, một thread. Tập kiểm chứng có công suất
nhỏ phục vụ tính đúng; không dùng nó thay cho benchmark chính.
