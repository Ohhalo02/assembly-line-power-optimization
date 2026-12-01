# Hướng dẫn chạy kiểm thử và demo (SALBP-3PM)

Tài liệu này hướng dẫn cài đặt môi trường, chạy bộ unit test, kiểm chứng chéo 10 cấu hình solver chính và tái tạo kết quả thực nghiệm/biểu đồ từ mã nguồn trong repository.

## 1. Yêu cầu môi trường

- **Python:** Khuyến nghị **Python 3.10–3.12** (trên Windows, `python-sat[pblib]` có wheel biên dịch sẵn cho 3.10–3.12; Python 3.14 cần MSVC C++ Build Tools để biên dịch từ mã nguồn).
- **Cài đặt thư viện cơ bản:**

```bash
pip install -r requirements.txt
```

- **Bộ giải thương mại (tùy chọn cho 3 baseline thương mại):**
  - `gurobipy` (Gurobi Optimizer kèm license học thuật/WLS hợp lệ).
  - `cplex` và `docplex` (nếu cài đầy đủ IBM ILOG CPLEX Optimization Studio, cả `cplex_cp` dùng `cpoptimizer` và `cplex_mip` khi vượt ngưỡng CE đều gọi trực tiếp tệp thực thi bản quyền Studio `cplex`).
  - Không đưa tệp license hoặc thông tin xác thực vào repository. Nếu máy không có license thương mại, `OR-Tools CP-SAT` và các bộ giải `PySAT` (`Iterative PB SAT`, `Unary MaxSAT`, `Direct/Compact Binary MaxSAT`, `Compact Order-SAT`) vẫn chạy độc lập hoàn toàn.

## 2. Thiết lập biến môi trường chạy từ gốc repository

Trên PowerShell (chạy tại thư mục gốc `assembly-line-power-optimization`):

```powershell
$env:PYTHONPATH = (Resolve-Path "src").Path
```

Trên Linux/macOS:

```bash
export PYTHONPATH="$(pwd)/src"
```

## 3. Chạy bộ kiểm thử tự động

Chạy toàn bộ unit test của cả 3 thành viên (92 tests và 95 subtests gồm SAT/MaxSAT, Direct/Compact Binary MaxSAT, Compact Order-SAT cùng các biến thể ablation, 4 baseline MIP/CP, validator độc lập, bộ vét cạn và subprocess runner):

```bash
pytest tests -q
```

Nếu chỉ muốn chạy riêng bộ kiểm thử 4 baseline của TV2 (57 tests) hoặc chỉ riêng `OR-Tools CP-SAT` (khi chưa cài Gurobi/CPLEX):

```bash
python -m unittest discover -s tests -p test_baselines.py -v
python -m unittest discover -s tests -p test_baselines.py -k CPSATSolver -v
```

## 4. Kiểm chứng chéo 10 bài verification

Lệnh sau chạy toàn bộ 10 cấu hình solver chính trong `configs/std_all_solvers.json` trên 10 bài `instances/verification/` (7 khả thi + 3 vô nghiệm) và đối chiếu 100% với bộ vét cạn độc lập (`exhaustive.py`) và bộ kiểm lịch (`validation.py`):

```bash
# Chạy kiểm chứng chéo 10 cấu hình solver chính trên 10 bài verification
python scripts/verify_suite.py --configs configs/std_all_solvers.json --output results/verify-std-all-v3
```

## 5. Demo giải nhanh một bài toán trong bộ nhớ

Đoạn ngắn dưới đây giải ví dụ chuẩn `01_plan_opt10` ($n=4, m=3, c=5, P^*=10$) bằng `OR-Tools CP-SAT` và kiểm tra lịch qua validator độc lập:

```python
from pathlib import Path
from salbpm.baselines.cp_sat import solve
from salbpm.contracts import load_problem
from salbpm.validation import validate_schedule

problem = load_problem(Path("instances/verification/01_plan_opt10.json"))
res = solve(problem.to_dict(), timeout_sec=30)
report = validate_schedule(problem, res["solution"], objective=res["objective"])

print(res["status"], res["objective"], report.valid, report.power_profile)
```

## 6. Tái chạy thực nghiệm 89 bài chuẩn và xuất biểu đồ báo cáo

```bash
# Tạo/tải 89 bài chuẩn từ salbp-3pm/cse (39 Easy + 50 Hard)
python scripts/fetch_salbp3pm_std.py

# Chạy toàn bộ 10 cấu hình chính + 1 biến thể ablation trên 89 bài (60s/lần chạy, 1 luồng)
python scripts/run_std_benchmark.py --timeout 60 --seed 2026 --threads 1 --repeats 1

# Tổng hợp CSV và phát hiện xung đột giữa các solver
python scripts/summarize_results.py results/std-all-60s/results.csv --output results/std-all-60s/summary-check

# Tái tạo toàn bộ hình vẽ báo cáo bằng cnsplots
python scripts/generate_report_figures.py --output report/figures
```

## 7. Xử lý một số lỗi thường gặp

| Tình huống | Nguyên nhân & cách xử lý |
|---|---|
| `ModuleNotFoundError: No module named 'salbpm'` | Chưa đặt `PYTHONPATH=src` hoặc chạy ngoài thư mục gốc repository. |
| `CPLEX MIP` báo `missing_license` ở bài vừa/lớn | Bản PyPI `cplex` Community Edition giới hạn $1{,}000$ biến/ràng buộc; cài IBM ILOG CPLEX Optimization Studio (hoặc thêm thư mục `cplex\bin\x64_win64` vào `PATH`) để `cplex_mip.py` tự gọi Interactive Optimizer bản quyền. |
| `Gurobi` báo `ERROR` khi khởi tạo môi trường | Máy chưa có license Gurobi hoặc mất kết nối tới máy chủ WLS. |
| Lỗi mã hóa tiếng Việt trên terminal Windows | Thêm cờ `-X utf8` khi gọi `python`. |
