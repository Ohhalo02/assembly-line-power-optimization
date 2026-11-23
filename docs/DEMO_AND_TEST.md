# Hướng dẫn chạy kiểm thử và demo (SALBP-3PM)

Tài liệu này hướng dẫn cài đặt môi trường, chạy bộ unit test, kiểm chứng chéo 7 cấu hình solver và tái tạo kết quả thực nghiệm/biểu đồ từ mã nguồn trong repository.

## 1. Yêu cầu môi trường

- **Python:** Khuyến nghị **Python 3.10–3.12** (trên Windows, `python-sat[pblib]` có wheel biên dịch sẵn cho 3.10–3.12; Python 3.14 cần MSVC C++ Build Tools để biên dịch từ mã nguồn).
- **Cài đặt thư viện cơ bản:**

```bash
pip install -r requirements.txt
```

- **Bộ giải thương mại (tùy chọn cho 3 baseline thương mại):**
  - `gurobipy` (Gurobi Optimizer kèm license học thuật/WLS hợp lệ).
  - `cplex` và `docplex` (IBM ILOG CPLEX Optimization Studio + thực thi `cpoptimizer` cho CPLEX CP).
  - Không đưa tệp license hoặc thông tin xác thực vào repository. Nếu máy không có license thương mại, `OR-Tools CP-SAT` và các bộ giải `PySAT` (`Iterative PB SAT`, `Unary MaxSAT`) vẫn chạy độc lập hoàn toàn.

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

Chạy toàn bộ unit test của cả 3 thành viên (75 tests gồm SAT/MaxSAT, 4 baseline MIP/CP, validator độc lập, bộ vét cạn và subprocess runner):

```bash
pytest tests -q
```

Nếu chỉ muốn chạy riêng bộ kiểm thử 4 baseline của TV2 (55 tests) hoặc chỉ riêng `OR-Tools CP-SAT` (khi chưa cài Gurobi/CPLEX):

```bash
python -m unittest discover -s tests -p test_baselines.py -v
python -m unittest discover -s tests -p test_baselines.py -k CPSATSolver -v
```

## 4. Kiểm chứng chéo 10 bài verification

Lệnh sau chạy toàn bộ 7 cấu hình solver trong `configs/all-solvers.json` trên 10 bài `instances/verification/` (7 khả thi + 3 vô nghiệm) và đối chiếu 100% với bộ vét cạn độc lập (`exhaustive.py`) và bộ kiểm lịch (`validation.py`):

```bash
python scripts/verify_suite.py --configs configs/all-solvers.json --output results/verify-run
```

## 5. Demo giải nhanh một bài toán trong bộ nhớ

Đoạn ngắn dưới đây giải ví dụ chuẩn `01_plan_opt10` ($n=4, m=3, c=5, P^*=10$) bằng `OR-Tools CP-SAT` và kiểm tra lịch qua validator độc lập:

```python
from pathlib import Path
from salbpm.baselines import CPSATSolver
from salbpm.contracts import load_problem
from salbpm.validation import validate_schedule

problem = load_problem(Path("instances/verification/01_plan_opt10.json"))
res = CPSATSolver().solve({
    "name": problem.name, "n": problem.n, "m": problem.m, "c": problem.c,
    "durations": list(problem.durations), "weights": list(problem.weights),
    "precedences": [list(e) for e in problem.precedences],
}, time_limit=30)

print(res["status"], res["objective"], res["solution"])
```

## 6. Tái chạy thực nghiệm và xuất biểu đồ báo cáo

```bash
# Chạy bộ 24 bài main (Small / Medium / Large, giới hạn 30s/lần chạy)
python scripts/run_experiments.py --instances instances/main --configs configs/all-solvers.json --output results/main-run --repeats 1 --timeout 30

# Tổng hợp CSV và phát hiện xung đột giữa các solver
python scripts/summarize_results.py --input results/main-run --output results/main-summary

# Tái tạo toàn bộ hình vẽ báo cáo bằng cnsplots
python scripts/generate_report_figures.py --output report/figures
```

## 7. Xử lý một số lỗi thường gặp

| Tình huống | Nguyên nhân & cách xử lý |
|---|---|
| `ModuleNotFoundError: No module named 'salbpm'` | Chưa đặt `PYTHONPATH=src` hoặc chạy ngoài thư mục gốc repository. |
| `CPLEX MIP` báo `missing_license` ở bài vừa/lớn | Bản CPLEX Community Edition giới hạn $1{,}000$ biến/ràng buộc (chỉ giải được 3 bài `mertens` nhỏ nhất trong bộ 24 bài main). |
| `Gurobi` báo `ERROR` khi khởi tạo môi trường | Máy chưa có license Gurobi hoặc mất kết nối tới máy chủ WLS. |
| Lỗi mã hóa tiếng Việt trên terminal Windows | Thêm cờ `-X utf8` khi gọi `python`. |
