# Tối ưu đỉnh công suất dây chuyền lắp ráp (SALBP-3PM)

Dự án nghiên cứu bài toán **Simple Assembly Line Balancing Problem with Power Peak Minimization (SALBP-3PM)**: phân công tác vụ vào các trạm làm việc và chọn thời điểm bắt đầu trong chu kỳ để tối thiểu hóa công suất đỉnh tức thời khi các trạm hoạt động đồng thời.

**Trạng thái dự án (đã tích hợp đầy đủ 8 cấu hình solver):**
- **TV1 (Doãn Minh Hải):** Lõi SAT/MaxSAT (`src/salbpm/sat.py`) gồm bốn phép mã hóa AMO của PySAT (Pairwise, Bitwise, Ladder, Sequential Counter), Unary MaxSAT (RC2 + Glucose 3) và SAT lặp Pseudo-Boolean (CaDiCaL 1.5.3 + Binary Merger PB).
- **TV2 (Vũ Minh Hoàng):** Bốn bộ giải chuẩn đối sánh (`src/salbpm/baselines/`) gồm Gurobi MIP, IBM CPLEX MIP, Google OR-Tools CP-SAT và IBM CPLEX CP Optimizer, cải tiến SAT thu gọn (`src/salbpm/sat_compact.py` — `Compact Order-SAT`), cùng báo cáo khoa học LaTeX (`report/main.tex`, `report/main.pdf`).
- **TV3 (Nguyễn Minh Khiêm):** Bộ kiểm chứng lịch độc lập $O(n+c)$ (`validation.py`), bộ giải vét cạn cho bài toán nhỏ (`exhaustive.py`), runner tách tiến trình con (`experiments.py`), và bộ tổng hợp kết quả/biểu đồ (`summary.py`).

## Tài liệu kỹ thuật

| Nội dung | Tài liệu |
|---|---|
| Báo cáo khoa học chuẩn Elsevier `cas-sc` | [report/main.tex](report/main.tex) / [report/main.pdf](report/main.pdf) |
| Giao diện và chi tiết 4 bộ baseline TV2 | [docs/baselines_tv2.md](docs/baselines_tv2.md) |
| Hướng dẫn validator, kiểm chứng và thực nghiệm TV3 | [docs/tv3-verification-and-experiments.md](docs/tv3-verification-and-experiments.md) |
| Đọc code theo luồng và công thức các backend | [docs/CODE_GUIDE.md](docs/CODE_GUIDE.md) |
| Hướng dẫn chuẩn bị môi trường và chạy test | [docs/DEMO_AND_TEST.md](docs/DEMO_AND_TEST.md) |

## Mô tả bài toán

Cho trước $n$ tác vụ, $m$ trạm làm việc, chu kỳ $c$, thời lượng $t_i$, công suất tiêu thụ $w_i$ của từng tác vụ và đồ thị quan hệ tiền thứ tự $E$. Cần chọn trạm $s_i \in \{1, \dots, m\}$ và thời điểm bắt đầu $b_i \in \{0, \dots, c - t_i\}$ cho mỗi tác vụ sao cho:

- Tác vụ chạy liên tục trong nửa khoảng $[b_i, b_i + t_i)$ và hoàn thành trong chu kỳ $c$.
- Hai tác vụ trên cùng một trạm không chồng lấn thời gian.
- Với mọi cạnh tiền thứ tự $(i, j) \in E$: $s_i < s_j$, hoặc nếu cùng trạm ($s_i = s_j$) thì $b_i + t_i \le b_j$.
- Đỉnh công suất tức thời trên toàn dây chuyền $P_{\text{peak}} = \max_{\tau \in \{0, \dots, c-1\}} W(\tau)$ đạt nhỏ nhất.

Lưu ý rằng quan hệ tiền thứ tự không áp đặt thứ tự thời gian toàn cục giữa hai tác vụ nằm trên hai trạm khác nhau, vì các trạm xử lý đồng thời các phôi sản phẩm khác nhau trong cùng một chu kỳ.

## Các cấu hình đã cài đặt

| Cấu hình (`configs/all-solvers.json`) | Nhóm phương pháp | Mô tả |
|---|---|---|
| `maxsat_unary_seq` | MaxSAT Unary | Mã hóa Unary + Binary Merger PB + AMO Sequential Counter (RC2 / Glucose 3) |
| `maxsat_unary_pw` | MaxSAT Unary | Mã hóa Unary + Binary Merger PB + AMO Pairwise (RC2 / Glucose 3) |
| `sat_iter_pb_seq` | SAT lặp PB | Siết cận công suất $K \leftarrow P - 1$ qua `PBEnc.leq` (CaDiCaL 1.5.3) |
| `sat_order_inc` | Compact Order-SAT | Cửa sổ trạm + Order Encoding + thứ tự cặp rời rạc + Incremental binary search (`CaDiCaL 1.9.5`) |
| `gurobi_mip` | Time-indexed MIP | Mô hình tuyến tính hóa McCormick + Big-$M$ chạy trên Gurobi Optimizer |
| `cplex_mip` | Time-indexed MIP | Cùng mô hình MIP với Gurobi; dùng IBM CPLEX Community/Studio (`cplex.exe` khi vượt ngưỡng CE) |
| `cp_sat` | Interval CP | Biến khoảng + `AddNoOverlap` + `AddCumulative` (Google OR-Tools CP-SAT) |
| `cplex_cp` | Interval CP | Biến khoảng + `alternative` + `no_overlap` + `pulse` (IBM CPLEX CP Optimizer) |

## Cấu trúc thư mục

```text
assembly-line-power-optimization/
├── README.md
├── requirements.txt
├── configs/                  # Cấu hình chạy solver (all-solvers.json, ablation_compact.json, baselines.json, tv1.json)
├── docs/                     # Tài liệu kỹ thuật và hướng dẫn chạy thử
├── src/salbpm/               # Mã nguồn SAT/MaxSAT, 4 baselines, validator, oracle, runner
├── tests/                    # Bộ unit test cho TV1, TV2 và TV3
├── instances/
│   ├── verification/         # 10 bộ kiểm chứng (7 khả thi, 3 vô nghiệm)
│   ├── pilot/                # 6 bộ dữ liệu pilot (Mertens -> Warnecke)
│   └── main/                 # 24 bộ dữ liệu thực nghiệm chính (Small / Medium / Large, tới Lutz2 n=89)
├── results/                  # Raw logs, CSV/JSON tổng hợp và biểu đồ kết quả
├── report/                   # Mã nguồn LaTeX (cas-sc), BibTeX, main.pdf và biểu đồ cnsplots
└── scripts/                  # Script chạy kiểm chứng, thực nghiệm, tổng hợp và vẽ hình
```

## Dữ liệu thực nghiệm

Bộ dữ liệu được xây dựng từ chuẩn **Scholl SALBP-1 (1993)** bổ sung công suất nguyên trong $[5, 50]$ theo seed cố định `2026` để đảm bảo khả năng tái lập:
- `instances/verification/`: 10 bộ kiểm chứng nhỏ kiểm tra đầy đủ các trường hợp biên và vô nghiệm (`01_plan_opt10` đến `10_infeasible_cycle`).
- `instances/pilot/`: 6 bộ dữ liệu đại diện (`mertens`, `jackson`, `mitchell`, `sawyer`, `buxey`, `warnecke`).
- `instances/main/`: 24 bộ dữ liệu chuẩn chia 3 nhóm **Small** (`mertens`, `jackson`, `mitchell`), **Medium** (`buxey`, `sawyer`, `gunther`) và **Large** (`warnecke`, `lutz2` lên tới $n=89, m=49$).

## Cài đặt môi trường và lệnh chạy nhanh

Cài đặt thư viện cơ bản:
```bash
pip install -r requirements.txt
```

> **Lưu ý về môi trường trên Windows:**
> - Gói `python-sat[pblib]` (`pypblib`) có sẵn wheel biên dịch sẵn cho **Python 3.10 – 3.12**; trên Python 3.14 cần MSVC C++ Build Tools để biên dịch từ mã nguồn.
> - Gurobi (`gurobipy`) và IBM CPLEX (`cplex`, `docplex` kèm tệp thực thi `cpoptimizer` trong bộ CPLEX Studio) yêu cầu cài đặt kèm license học thuật hợp lệ trên máy cá nhân. Không đưa tệp license vào repository.

Chạy kiểm thử và thực nghiệm (từ thư mục gốc repository, với `PYTHONPATH=src`):

```bash
# 1. Chạy toàn bộ unit tests (TV1, TV2, TV3)
pytest tests -q

# 2. Chạy kiểm chứng chéo 10 bộ verification với bộ vét cạn
python scripts/verify_suite.py --configs configs/all-solvers.json --output results/verify-run

# 3. Chạy thực nghiệm trên bộ 6 bài pilot hoặc 24 bài main (180s)
python scripts/run_experiments.py --instances instances/pilot --configs configs/all-solvers.json --output results/pilot-run --repeats 1 --timeout 180
python scripts/run_experiments.py --instances instances/main --configs configs/all-solvers.json --output results/main-run --repeats 1 --timeout 180
python scripts/run_experiments.py --instances instances/main --configs configs/ablation_compact.json --output results/ablation-run --repeats 1 --timeout 180

# 4. Tổng hợp bảng CSV và vẽ biểu đồ bằng cnsplots
python scripts/summarize_results.py results/main-run/results.csv --output results/main-summary --plots
python scripts/generate_report_figures.py --output report/figures
```

## Phân công thành viên

| Thành viên | Trách nhiệm chính |
|---|---|
| **TV1 — Đoàn Minh Hải** | Lõi SAT/MaxSAT (`sat.py`), 4 mã hóa AMO PySAT, Unary MaxSAT, SAT lặp PB và kiểm thử SAT |
| **TV2 — Vũ Minh Hoàng** | Bốn bộ baseline (`gurobi_mip.py`, `cplex_mip.py`, `cp_sat.py`, `cplex_cp.py`, `common.py`), cải tiến SAT thu gọn (`sat_compact.py`), unit test, chạy thực nghiệm, viết báo cáo LaTeX và trực quan hóa |
| **TV3 — Nguyễn Minh Khiêm** | Validator độc lập (`validation.py`), bộ vét cạn (`exhaustive.py`), data contracts (`contracts.py`), subprocess runner (`experiments.py`) và bộ tổng hợp kết quả (`summary.py`) |

## Tài liệu tham khảo

- Gianessi et al. (2019), [Simple Assembly Line Balancing Problem with Power Peak Minimization](https://doi.org/10.1007/978-3-030-30000-5_31).
- Zheng et al. (2024), [Optimizing Power Peaks in Simple Assembly Line Balancing Through Maximum Satisfiability](https://doi.org/10.1109/ICTAI62512.2024.00060).
- Py et al. (2024), [Application of SAT to the Simple Assembly Line Balancing Problem with Power Peak Minimization](https://hal.science/hal-04778733v1).
- Kieu et al. (2025), [Compact SAT Encoding for Power Peak Minimization](https://arxiv.org/abs/2512.11435).
- Scholl & Klein (1993), [SALBP Benchmark Data Sets](https://assembly-line-balancing.de/salbp/benchmark-data-sets-1993/).
