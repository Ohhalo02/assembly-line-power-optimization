# Demo và kiểm tra BTL2

Tài liệu hoàn thiện ngày **06/11/2026**; nhật ký suite và demo cơ bản là các lượt kiểm tra ngày **05/11/2026**, còn demo tình huống biên được chạy ngày **06/11/2026**. Phạm vi hiện có là ba lớp Python `GurobiMIPSolver`, `CplexMIPSolver`, `CPSATSolver` và bộ `unittest` trong [test_baselines.py](../tests/test_baselines.py). Repository chưa có CLI nhận file, runner nhiều instance hay lệnh benchmark; demo dưới đây gọi `solve()` với một dict trong bộ nhớ.

## 1. Môi trường đã kiểm chứng

Hai executable có sẵn trên máy đều là **Python 3.14.4**:

| Môi trường | Executable | Các package solver tìm thấy bằng `importlib.metadata` |
|---|---|---|
| Đầy đủ package | `C:\Users\Phuc Minh Hoang\AppData\Local\Python\pythoncore-3.14-64\python.exe` | `ortools 9.15.6755`, `gurobipy 13.0.3`, `cplex 22.2.0.1`, `docplex 2.32.264` |
| Venv chỉ có solver nguồn mở | `C:\Users\Phuc Minh Hoang\Downloads\nqueens-sat-optimization-01\.venv\Scripts\python.exe` | `ortools 9.15.6755`; không tìm thấy metadata của `gurobipy`, `cplex`, `docplex` |

Đây là bằng chứng trên hai môi trường **đang có sẵn**, chưa phải kiểm tra cài mới từ đầu. Khuyến nghị tái lập trước bằng Python **3.14.4** và phiên bản package đã kiểm chứng ở trên. Khuyến nghị Python 3.12 từng có trong tài liệu baseline đã được cập nhật; Python 3.12 chưa được kiểm tra trong lần rà soát này.

[requirements.txt](../requirements.txt) dùng các cận dưới, gồm `ortools>=9.7`, và chưa liệt kê ba package thương mại. Cận dưới này không bảo đảm mọi phiên bản OR-Tools được phép đều hỗ trợ toàn bộ API interval mà code hiện tại sử dụng, chẳng hạn `NewFixedSizeIntervalVar` và `NewOptionalFixedSizeIntervalVar`. Lần kiểm tra này xác nhận **9.15.6755**, không xác nhận toàn bộ dải phiên bản trong requirements. Các package như Python-SAT, pandas và thư viện vẽ trong requirements không có nghĩa repository đã hiện thực SAT hay benchmark.

## 2. Chuẩn bị PowerShell

Chạy khối sau trong PowerShell. `$repo` và `PYTHONPATH` đều dùng đường dẫn tuyệt đối để không phụ thuộc thư mục mở terminal ban đầu:

```powershell
$repo = 'C:\Users\Phuc Minh Hoang\Downloads\Các vấn đề hiện đại trong khmt\assembly-line-power-optimization'
$python = 'C:\Users\Phuc Minh Hoang\AppData\Local\Python\pythoncore-3.14-64\python.exe'
Set-Location -LiteralPath $repo
$env:PYTHONPATH = Join-Path $repo 'src'
$env:PYTHONDONTWRITEBYTECODE = '1'
& $python -X utf8 -B --version
```

Để chạy bằng môi trường chỉ có OR-Tools đã kiểm chứng, thay giá trị `$python` rồi giữ nguyên các thiết lập khác:

```powershell
$python = 'C:\Users\Phuc Minh Hoang\Downloads\nqueens-sat-optimization-01\.venv\Scripts\python.exe'
& $python -X utf8 -B --version
```

Hai đường dẫn trên là đường dẫn cục bộ của máy đã kiểm tra. Người nhận trên máy khác cần trỏ `$repo` và `$python` tới bản checkout và interpreter của mình. `-X utf8` bật UTF-8; `-B` cùng `PYTHONDONTWRITEBYTECODE=1` ngăn tạo cache bytecode khi kiểm tra.

Lần rà soát này **không cài hoặc nâng cấp package**. Nếu cần dựng môi trường riêng, các lệnh dưới đây chỉ là hướng dẫn tùy chọn và chưa được thực thi để xác nhận một bản cài sạch:

```powershell
# Chỉ chạy khi muốn tạo một venv mới, riêng cho demo.
$demoVenv = Join-Path $repo '.venv'
& $python -X utf8 -B -m venv $demoVenv
$python = Join-Path $demoVenv 'Scripts\python.exe'
& $python -X utf8 -B -m pip install 'ortools==9.15.6755'

# Tùy chọn cho hai baseline MIP, khi có quyền sử dụng/license tương ứng.
& $python -X utf8 -B -m pip install 'gurobipy==13.0.3' 'cplex==22.2.0.1' 'docplex==2.32.264'
```

Package được import thành công chưa đủ chứng minh license và native runtime hoạt động. Gurobi WLS còn cần kết nối tới dịch vụ license; CPLEX có thể chịu giới hạn kích thước theo edition. Không đưa file license hoặc thông tin xác thực vào repository.

## 3. Kiểm tra nhanh chỉ với CP-SAT

Sau khối chuẩn bị PowerShell, chạy:

```powershell
& $python -X utf8 -B -m unittest discover -s tests -p test_baselines.py -k CPSATSolver -v
```

Lệnh chọn **10 phương thức native CP-SAT** theo tên. Ngày 05/11/2026, chính lệnh này đã chạy thành công trên **cả hai interpreter** trong bảng: `Ran 10 tests`, `OK`, exit code **0**. Nó không chạy 12 phương thức xử lý lỗi và không xác nhận Gurobi/CPLEX.

## 4. Demo trong bộ nhớ: ví dụ có OPT = 10

Khối PowerShell dưới đây nạp `EXAMPLE_2` và bộ kiểm lịch `check_schedule()` từ file test, rồi gọi CP-SAT. Nó không tạo file dữ liệu, log hay kết quả:

```powershell
@'
import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path.cwd() / "tests"))
from test_baselines import EXAMPLE_2, check_schedule
from salbpm.baselines import CPSATSolver

instance = copy.deepcopy(EXAMPLE_2)
result = CPSATSolver().solve(instance, time_limit=30)
print("result_keys =", sorted(result))
safe_keys = ("solver_name", "status", "satisfiable", "objective", "best_bound")
print({key: result[key] for key in safe_keys})
if result["status"] != "OPTIMAL" or result["objective"] != 10:
    raise SystemExit("Demo expectation failed; status=" + str(result["status"]))
check_schedule(unittest.TestCase(), instance, result)
print("schedule_check=PASS")
'@ | & $python -X utf8 -B -
```

Khối này đã được thực thi bằng venv chỉ có OR-Tools và cho kết quả:

```text
result_keys = ['best_bound', 'decode_time', 'encoding_time', 'native_status', 'num_constraints', 'num_vars', 'objective', 'satisfiable', 'solution', 'solver_name', 'solving_time', 'status', 'total_time', 'wall_total']
{'solver_name': 'CP-SAT', 'status': 'OPTIMAL', 'satisfiable': True, 'objective': 10, 'best_bound': 10.0}
schedule_check=PASS
```

Điều cần đối chiếu là **OPTIMAL, objective 10, best_bound 10 và lịch vượt qua kiểm tra**, không phải một bộ assignment cố định. Có thể có nhiều lịch tối ưu; lịch và số đo thời gian có thể thay đổi giữa các lần chạy. Demo chỉ in danh sách key và các giá trị được chọn, không in `native_status` hay toàn bộ dict lỗi.

`check_schedule()` là helper của test, độc lập với phép tính đỉnh trong decoder: kiểm đủ tác vụ, miền trạm/start, không chồng lấn trên cùng trạm, tiền thứ tự và tính lại đỉnh trên khoảng `[start, start + duration)`. Đây chưa phải một module validator production được runner dùng chung. [common.py](../src/salbpm/baselines/common.py) chứa decoder, nhưng decoder hiện tại không tự thay thế mọi kiểm tra của helper này.

Muốn trình diễn MIP trên cùng instance, thay lớp được import và gọi bằng `GurobiMIPSolver` hoặc `CplexMIPSolver`; vẫn giữ kiểm tra lịch và kỳ vọng objective 10. Chỉ thực hiện khi package, runtime và license tương ứng hoạt động. Ba baseline đã vượt qua bộ native nhỏ trong lần chạy đầy đủ có license ở mục 6.

### Demo tình huống biên

Sau khối chuẩn bị PowerShell, dùng CP-SAT đã cài để trình diễn ba nhánh dừng trước model và một lịch khác trạm. Mỗi dòng in kết quả là bằng chứng của thao tác gọi `solve()`, không cần tạo file mới:

```powershell
@'
import copy
from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path.cwd() / "tests"))
from test_baselines import EXAMPLE_2, CASES, check_schedule
from salbpm.baselines import CPSATSolver

too_long = copy.deepcopy(EXAMPLE_2)
too_long["tasks"][0]["duration"] = 6
cases = [("zero_limit", EXAMPLE_2, 0, "TIMEOUT"),
         ("negative_limit", EXAMPLE_2, -1, "ERROR"),
         ("too_long_even_at_zero_limit", too_long, 0, "INFEASIBLE")]
for label, instance, limit, expected in cases:
    result = CPSATSolver().solve(instance, time_limit=limit)
    print(label, result["status"], result["satisfiable"])
    assert result["status"] == expected
cross = next(instance for name, instance, _ in CASES if name == "cross_station")
result = CPSATSolver().solve(cross, time_limit=30)
assert result["status"] == "OPTIMAL" and result["objective"] == 7
check_schedule(unittest.TestCase(), cross, result)
print("cross_station", result["status"], result["objective"], "schedule_check=PASS")
'@ | & $python -X utf8 -B -
```

Đã chạy khối trên với venv OR-Tools ngày 06/11/2026, cho kết quả:

```text
zero_limit TIMEOUT None
negative_limit ERROR None
too_long_even_at_zero_limit INFEASIBLE False
cross_station OPTIMAL 7 schedule_check=PASS
```

Đối chiếu code: `check_time_limit()` loại limit âm; `early_result()` ưu tiên chứng minh task quá dài trước limit=0; `CPSATSolver.solve()` cho phép chạy đồng thời ở hai trạm và giữ tổng công suất qua cumulative. Phần dựng dữ liệu không sửa fixture gốc nhờ `deepcopy`.

## 5. Toàn bộ bộ test và các trạng thái dễ nhầm

Lệnh thông thường chạy toàn bộ suite:

```powershell
& $python -X utf8 -B -m unittest discover -s tests -p test_baselines.py -v
```

Suite hiện có **42 phương thức**: 30 phương thức native được sinh từ **3 solver × 10 trường hợp**, cộng 12 phương thức xử lý lỗi/validation. Các phương thức có `subTest` có thể ghi nhiều failure trong một phương thức. Khi chia sẻ log, chỉ giữ tên test, loại lỗi, trạng thái và số lượng; traceback/skip reason có thể chứa `native_status` từ thư viện license.

Chỉ cài OR-Tools đủ để chạy lệnh CP-SAT ở mục 3, nhưng **chưa đủ để toàn bộ suite xanh**. Trong suite hiện tại, ba phương thức `test_exceptions_return_results`, `test_negative_limit_is_error`, `test_zero_limit_has_no_optimality_claim` vẫn giả định dependency thương mại đã được import. Khi thiếu Gurobi và CPLEX, mỗi phương thức có hai subtest thất bại vì solver trả `MISSING_DEPENDENCY` trước khi tới nhánh mà test muốn kiểm tra. Đây là giới hạn hiện hành của suite, chưa được sửa trong đợt bổ sung tài liệu.

| Tình huống gọi `solve()` | Kết quả hiện hành và điều kiện |
|---|---|
| Input hợp lệ, không có duration > c, `time_limit=0` | Khi dependency có mặt: `TIMEOUT`, `satisfiable=None`, không có solution; chưa gọi native solver. |
| `time_limit=-1` | Khi dependency có mặt: `ERROR` do kiểm tra tham số; không phải vô nghiệm. |
| Một duration lớn hơn `c` | Với time limit hợp lệ và dependency có mặt: `INFEASIBLE`, `satisfiable=False`, không có solution; đây là chứng minh trực tiếp trước khi dựng mô hình. |
| Vừa duration lớn hơn `c`, vừa limit bằng 0 | `INFEASIBLE` được ưu tiên trong `early_result()`; limit âm vẫn bị loại thành `ERROR` trước đó. |
| Thiếu package hoặc thiếu native runtime CPLEX | `MISSING_DEPENDENCY` được kiểm tra trước chuẩn hóa input và kiểm tra time limit; vì vậy có thể che cả trường hợp limit 0, limit âm hoặc input sai. |
| Lỗi được nhận diện là license/giới hạn kích thước | `LICENSE_LIMIT`, `satisfiable=None`; không được kết luận vô nghiệm. Việc phân loại hiện dùng chuỗi thông báo trong `failure_result()`. |
| DNS/WLS không truy cập được | Có thể trả `ERROR` thay vì `LICENSE_LIMIT`; đây đã xảy ra trong môi trường hạn chế ở mục 6. |

`time_limit` là giới hạn truyền tới native solver, không phải deadline bao trùm chuẩn hóa input, dựng mô hình, decode và cleanup. `total_time = encoding_time + solving_time`; `wall_total` ghi phạm vi rộng hơn. Chưa có runner đặt deadline cho cả tiến trình.

## 6. Bằng chứng chạy ngày 05/11/2026

Các lần audit full suite dùng `unittest.TestLoader().discover('tests', pattern='test_baselines.py')`, `unittest.TestResult`/lớp kết quả an toàn và thu giữ stdout/stderr để chỉ xuất thống kê, tên test và loại exception. Mỗi interpreter dùng `-B`, `PYTHONDONTWRITEBYTECODE=1`, `PYTHONPATH` tuyệt đối tới `src`, cwd là repository này. Lần ngoài môi trường hạn chế còn dùng `-X utf8`. Không cài thêm package, không sửa code/config, không chạy benchmark.

| Lần chạy | Phương thức đã chạy | Phương thức pass | Skip | Phương thức có lỗi assertion | Failure ghi nhận | Error |
|---|---:|---:|---:|---:|---:|---:|
| Python đầy đủ, môi trường hạn chế DNS/WLS | 42 | 33 | 0 | 9 | 9 | 0 |
| Venv chỉ có OR-Tools | 42 | 19 | 20 | 3 | 6 subtest | 0 |
| Python đầy đủ, ngoài môi trường hạn chế, license truy cập được | 42 | **42** | **0** | **0** | **0** | **0** |

**Lần có license truy cập được là bằng chứng full suite hiện hành:** `wasSuccessful()=True`, exit code 0. Cả Gurobi, CPLEX và CP-SAT đều pass **10/10 phương thức native**; 12 phương thức xử lý lỗi/validation cũng pass. Điều này kiểm chứng các mô hình nhỏ trong suite trên máy và license hiện có, chưa kiểm chứng mô hình lớn, edition CPLEX khác hoặc một bản cài mới.

Trong lần hạn chế DNS/WLS, CP-SAT và CPLEX đều pass 10/10. Gurobi chỉ pass `duration_infeasible` nhờ nhánh chứng minh trực tiếp; **9 trường hợp còn lại thất bại với `AssertionError`**, do kết quả là `ERROR` với dấu hiệu lỗi phân giải DNS liên quan WLS. Đây không phải bằng chứng 9 instance vô nghiệm. Lần chạy này không đủ để tách riêng nguyên nhân sandbox với các hạn chế DNS khác; lần ngoài môi trường hạn chế sau đó đã pass toàn bộ.

Trong venv chỉ có OR-Tools, CP-SAT pass 10/10; 20 phương thức native thương mại skip vì `MISSING_DEPENDENCY`. Chín phương thức xử lý lỗi/validation pass; ba phương thức nêu ở mục 5 có tổng **6 subtest `AssertionError`**. Vì vậy phải ghi **19 phương thức pass + 20 skip + 3 phương thức thất bại**, không cộng 6 subtest như thể có 45 phương thức.

Hai lần audit đầu có `wasSuccessful()=False`. Process wrapper dùng để lọc thông báo vẫn thoát với code 0; **exit code của wrapper không chứng minh suite xanh**. Kết luận dựa trên đối tượng kết quả unittest và các số đếm trong bảng. Lệnh `unittest` trực tiếp ở mục 5 là cách chạy thông thường; nó không phải chính wrapper lọc output đã dùng trong audit.

Phạm vi trạng thái được kiểm chứng:

| Nhánh | Bằng chứng hiện có | Giới hạn |
|---|---|---|
| `OPTIMAL`, `INFEASIBLE` | Các native case nhỏ trên ba solver; các ví dụ chuẩn có objective 9 và 10. | Trường hợp duration vượt chu kỳ là early proof, không gọi native. |
| `TIMEOUT` | `time_limit=0` trước khi giải. | Chưa ép native solver hết thời gian, chưa kiểm tra timeout với incumbent. |
| `ERROR` | Input/time limit lỗi và exception được mock. | Chưa kiểm chứng mọi lỗi số học hoặc mô hình native. |
| `MISSING_DEPENDENCY` | Mock dependency/runtime và môi trường thực thiếu package thương mại. | Skip không tính là native solver đã được kiểm chứng. |
| `LICENSE_LIMIT` | Thông báo lỗi giả lập và cleanup CPLEX giả lập. | Chưa kiểm tra thực nghiệm mô hình lớn vượt giới hạn edition. |
| `FEASIBLE`, `UNKNOWN` | Có nhánh trả kết quả trong code. | Chưa có test ép hai trạng thái này. |

## 7. Dataset cục bộ và giới hạn của demo

Bộ [SALBP-1 bổ sung công suất seed 2026](../../topic9/local_data/salbp1_power_seed2026/README.md) là **pool 268 instance JSON lưu riêng trên máy**, nằm trong `topic9/local_data` đang được Git bỏ qua. Công suất là số nguyên giả lập trong `[5,50]`, seed 2026; không phải công suất đo thực tế. Pool chưa được chia thành 24 main/6 pilot và không được đồng nhất với bộ 97 instance của bài tham khảo.

Các lệnh trong tài liệu này chỉ dùng fixture nhỏ trong `tests/test_baselines.py`. Chúng **không tự import, sao chép, tái tạo hoặc chạy benchmark trên pool 268 instance**. Khi một runner được hiện thực và phạm vi benchmark được chốt sau này, cần đọc lại JSON đã lưu thay vì sinh lại công suất. Giữ dữ liệu riêng và ZIP nguồn tham chiếu nguyên trạng; không thêm chúng vào Git để chạy demo.

Sau demo, người tiếp nhận có thể giải thích ba điều bằng bằng chứng cụ thể: solver trả tối ưu 10 trên `EXAMPLE_2`, một bộ kiểm lịch độc lập đã xác nhận lịch đó, và kết quả toàn suite phụ thuộc cả dependency lẫn môi trường license. Bản đồ phần đã có và phần còn thiếu nằm trong [HANDOFF.md](HANDOFF.md).

## 8. Lỗi thường gặp khi chạy demo

| Biểu hiện | Cách kiểm tra và xử lý |
|---|---|
| Không tìm thấy `salbpm` | Kiểm `$repo`, cwd và `PYTHONPATH` đã trỏ tới `src` của BTL2; dùng đúng interpreter đã chọn. Repo chưa có bước cài package ứng dụng bằng `pip install -e .`. |
| Không tìm thấy `test_baselines` trong demo | Chạy từ root repository; khối demo thêm `Path.cwd()/tests` vào import path. |
| `UnicodeEncodeError` khi in đường dẫn tiếng Việt | Dùng `-X utf8` như lệnh mẫu. Lỗi stdout này đã gặp khi chạy CLI dataset mà thiếu UTF-8 mode. |
| `MISSING_DEPENDENCY` hoặc native test bị skip | Kiểm package trong đúng interpreter; nếu chỉ demo CP-SAT thì dùng lệnh lọc ở mục 3. Skip không chứng nhận backend thương mại đã chạy. |
| `ERROR` khi Gurobi khởi tạo WLS | Kiểm kết nối license theo cấu hình hợp lệ của máy; không dùng lỗi này để kết luận input vô nghiệm. Không chia sẻ raw exception hoặc thông tin license. |
| Full suite chỉ lỗi ở ba test limit/exception khi thiếu package | Đối chiếu mục 5: đây là giả định dependency của test, không phải bằng chứng CP-SAT sai. Sửa test là công việc sau khi được giao, không nằm trong đợt tài liệu này. |
| Lịch tối ưu khác lịch minh họa | Kiểm profile, precedence, trạm/start và objective bằng `check_schedule()`, không đối chiếu một assignment duy nhất. |

Các biến môi trường do lệnh demo thiết lập là `PYTHONPATH` và `PYTHONDONTWRITEBYTECODE`; UTF-8 được bật bằng cờ CLI. Code ứng dụng không tự đọc file `.env` hay một bộ biến cấu hình dịch vụ. Cấu hình license thuộc SDK/runtime của máy, không chứa trong các khối lệnh bàn giao.
