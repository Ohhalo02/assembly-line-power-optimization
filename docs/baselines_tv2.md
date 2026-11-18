# Baseline TV2 cho SALB-3PM

Phần này hiện thực bốn baseline: `GurobiMIPSolver` (`MIP-Gurobi`), `CplexMIPSolver` (`MIP-CPLEX`), `CPSATSolver` (`CP-SAT`) và `CplexCPSolver` (`CP-CPLEX`). Solver nhận dict Python đã parse; không tự đọc file hay chạy benchmark.

## Môi trường và chạy kiểm tra

Lệnh cài/chạy, phiên bản và nhật ký kiểm tra được tập trung tại [DEMO_AND_TEST.md](DEMO_AND_TEST.md). Ngày 05/11/2026 đã chạy trên Python 3.14.4, OR-Tools 9.15.6755, gurobipy 13.0.3, cplex 22.2.0.1 và docplex 2.32.264. Khuyến nghị Python 3.12 trong bản hướng dẫn trước chưa được kiểm chứng ở lần rà soát này; chưa kiểm tra một bản cài sạch.

Test dùng `unittest`, không cần pytest. `requirements.txt` là danh sách chung dùng cận dưới; chưa liệt kê package thương mại và chưa chứng minh mọi version OR-Tools được cho phép đều có các API interval hiện dùng. Dùng phần demo để chọn môi trường đã kiểm chứng, không tự nâng cấp package của máy đang chạy được.

Gurobi cần license hợp lệ. Với WLS, máy phải kết nối được máy chủ license. CPLEX Community có giới hạn kích thước, nên có thể chạy ví dụ nhỏ nhưng từ chối mô hình lớn. Không đưa file license hay thông tin xác thực vào repository.

Nếu thiếu package hoặc native runtime CPLEX, solver trả `MISSING_DEPENDENCY`. Exception được heuristic nhận diện license/giới hạn kích thước trả `LICENSE_LIMIT`; DNS/WLS có thể thành `ERROR`. Bộ test native ghi skip khi thiếu phụ thuộc/license; skip không tính là solver đã kiểm chứng thành công. Ba test lỗi/limit còn giả định dependency thương mại có mặt, nên chỉ cài OR-Tools chưa đủ để toàn suite đạt. Lệnh lọc CP-SAT và kết quả đầy đủ ở tài liệu demo.

## Giao diện đầu vào và gọi solver

```python
from salbpm.baselines import GurobiMIPSolver, CplexMIPSolver, CPSATSolver, CplexCPSolver

instance = {
    'name': 'py_ex2',
    'n': 4, 'm': 3, 'c': 5,
    'tasks': [
        {'id': 1, 'duration': 5, 'power': 4},
        {'id': 2, 'duration': 2, 'power': 4},
        {'id': 3, 'duration': 3, 'power': 2},
        {'id': 4, 'duration': 3, 'power': 4},
    ],
    'precedences': [[1, 2], [2, 3], [3, 4]],
}

result = CPSATSolver().solve(instance, time_limit=300)
print(result['status'], result['objective'], result['solution'])
```

Tác vụ/trạm đánh số từ 1; thời gian từ 0. Task ID phải duy nhất từ 1 đến n. Thứ tự phần tử trong `tasks` có thể khác thứ tự ID; solver chuẩn hóa một bản sao, không thay đổi input. Thời lượng là số nguyên dương, công suất là số nguyên không âm. Nếu TV3 thay schema, cần điều chỉnh `prepare_instance()` trong `baselines/common.py` và các test liên quan.

Kết quả giữ các key: `status`, `native_status`, `satisfiable`, `objective`, `best_bound`, `solution`, `num_vars`, `num_constraints`, `encoding_time`, `solving_time`, `decode_time`, `total_time`, `wall_total`, `solver_name`.

Solution gồm `peak_power` và `assignments`; mỗi assignment có `task`, `station`, `start`. Đỉnh được tính lại từ lịch đã decode trên khoảng nửa mở `[b,b+t)`.

## Mô hình đã hiện thực

**Gurobi/CPLEX MIP:** hai API hiện dựng cùng mô hình time-indexed. Dùng biến nhị phân X cho trạm, B cho bắt đầu, Y cho tác vụ đang chạy trên trạm; A liên tục trong [0,1] và bằng tổng B phủ từng mốc. Exactly-One của B làm A có giá trị 0/1 ở nghiệm nguyên. Ba bất đẳng thức channeling Y biểu diễn tích X×A; tổng Y trên trạm/thời điểm không vượt 1. P là biến nguyên được tối thiểu hóa. Công thức đầy đủ và chứng minh A/Y/big-M nằm tại [CODE_GUIDE.md](CODE_GUIDE.md).

Tiền thứ tự giữa trạm dùng số thứ tự trạm; tiền thứ tự thời gian chỉ bật khi cùng trạm bằng big-M c. Giá trị c đủ để nới điều kiện khi khác trạm vì mỗi tác vụ kết thúc không muộn hơn c và bắt đầu không sớm hơn 0.

**CP-SAT:** mỗi tác vụ có biến trạm, start và mandatory fixed-size interval. Mỗi trạm có một optional interval cho từng tác vụ và NoOverlap. Boolean chọn trạm được liên kết hai chiều với biến trạm; Boolean cùng trạm cũng liên kết hai chiều trước khi áp dụng finish-before-start. AddCumulative trên các mandatory interval giữ tổng công suất không vượt peak.

**CPLEX CP Optimizer:** mỗi tác vụ có một mandatory fixed-size interval `task_itv` và các optional interval `station_itv` cho từng trạm. Ràng buộc `alternative` đảm bảo mỗi tác vụ được gán cho đúng một trạm với cùng start/end. Ràng buộc `no_overlap` và giới hạn tổng thời lượng trên từng trạm bảo đảm không trùng lặp và không vượt chu kỳ. Tiền thứ tự giữa các trạm dùng biểu thức `presence_of`, và `end_before_start` trên các optional interval cùng trạm bảo đảm thứ tự thực thi trong trạm. Hàm cumulative `pulse` trên `task_itv` giới hạn công suất tức thời không vượt biến nguyên `peak` được tối thiểu hóa.

Hai cận thực sự dùng trong `common.power_bounds()` là LB=max(power) và UB=tổng min(m,n) power lớn nhất. Cận năng lượng được chứng minh trong CODE_GUIDE chưa được dùng ở baseline hiện tại. MIP và CP chạy một thread/worker, tắt solver log và đặt optimality gap bằng 0; chưa đặt search seed hay có runner ghi metadata.

## Trạng thái và thời gian

- `OPTIMAL`: solver chứng minh tối ưu.
- `FEASIBLE`: có lịch hợp lệ nhưng chưa chứng minh tối ưu, kể cả khi hết thời gian mà có incumbent.
- `INFEASIBLE`: đã chứng minh không có lịch; tác vụ dài hơn chu kỳ cũng được loại bằng chứng minh trực tiếp.
- `TIMEOUT`: hết thời gian mà chưa có nghiệm trả về.
- `UNKNOWN`: solver chưa xác định được khả thi/vô nghiệm và chưa xác nhận hết thời gian.
- `ERROR`: lỗi input, mô hình hoặc lỗi thực thi khác.
- `LICENSE_LIMIT`, `MISSING_DEPENDENCY`: lỗi môi trường, không phải vô nghiệm.

`satisfiable` là True khi có lịch, False khi chứng minh vô nghiệm, None nếu chưa biết. `best_bound` là cận dưới native khi có; không suy ra tối ưu chỉ từ validator hoặc timeout.

`encoding_time` đo dựng mô hình, `solving_time` đo lời gọi solver, `decode_time` đo trích lịch và tính đỉnh. `total_time` đúng bằng encoding_time + solving_time theo giao diện đã chốt. `wall_total` còn bao gồm chuẩn hóa input, khởi tạo môi trường, decode và cleanup MIP. Lỗi trước/khi giải trả thời gian thành phần 0 và vẫn ghi wall_total.

`time_limit` được truyền cho native solver, không phải deadline cho cả tiến trình và thời gian dựng mô hình. Việc áp deadline toàn tiến trình thuộc runner của TV3.

## Nội dung đã kiểm chứng

Suite có 40 phương thức native (bốn solver × 10 case) và 15 phương thức lỗi/validation/adapter (54 unit test gốc + 1 test adapter TV3). Toàn bộ 55 test đạt 55/55, 0 failure, 0 error, 0 skip khi chạy trên môi trường có đủ dependency/license.

`tests.check_schedule()` kiểm lịch độc lập với decoder. `common.decode_solution()` chỉ kiểm cửa sổ start và tính lại đỉnh, chưa kiểm đầy đủ task/trạm/overlap/precedence như một validator production. Các test MIP còn đối chiếu số biến/ràng buộc trước presolve. Chưa có oracle vét cạn hoặc benchmark lớn trong repository mới.
