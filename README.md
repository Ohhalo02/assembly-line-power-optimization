# Tối ưu đỉnh công suất dây chuyền lắp ráp (SALBP-3PM)

Dự án nghiên cứu bài toán **Simple Assembly Line Balancing Problem with Power Peak Minimization (SALBP-3PM)**: phân công tác vụ vào các trạm làm việc và chọn thời điểm bắt đầu trong chu kỳ để tối thiểu hóa công suất đỉnh tức thời khi các trạm hoạt động đồng thời.

**Trạng thái dự án (đã tích hợp đầy đủ 11 cấu hình solver chính + 3 biến thể ablation trên bộ chuẩn 89 bài):**
- **TV1 (Doãn Minh Hải):** Lõi SAT/MaxSAT (`src/salbpm/sat.py`) gồm bốn phép mã hóa AMO của PySAT (Pairwise, Bitwise, Ladder, Sequential Counter), Unary MaxSAT (`RC2` + `Glucose3`) và SAT lặp Pseudo-Boolean (`CaDiCaL 1.9.5` + `Binary Merger` PB kèm checkpoint nghiệm).
- **TV2 (Vũ Minh Hoàng):** Bốn bộ giải chuẩn đối sánh (`src/salbpm/baselines/`) gồm Gurobi MIP, IBM CPLEX MIP, Google OR-Tools CP-SAT và IBM CPLEX CP Optimizer; hai mở rộng SAT/MaxSAT thu gọn và nhị phân (`src/salbpm/sat_compact.py` — `Compact Order-SAT`, `src/salbpm/maxsat_binary.py` — `Direct/Compact Binary MaxSAT`); cài đặt tham chiếu `CSE_INC` (`src/salbpm/cse_kieu.py`) đối chiếu với Kiều Văn Tuyên et al. (2025); script chuẩn hóa 89 bài từ `salbp-3pm/cse` (`scripts/fetch_salbp3pm_std.py`); thực nghiệm 89 bài 60s, vẽ biểu đồ `cnsplots` và báo cáo khoa học LaTeX (`report/main.tex`, `report/main.pdf`).
- **TV3 (Nguyễn Minh Khiêm):** Bộ kiểm chứng lịch độc lập $O(n^2 + \lvert E \rvert + c)$ với mảng hiệu $O(n+c)$ (`validation.py`), bộ giải vét cạn cho bài toán nhỏ ($n \le 5, c \le 6, m \le 3$, `exhaustive.py`), runner tách tiến trình con (`experiments.py`), và bộ tổng hợp kết quả/biểu đồ (`summary.py`).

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

| Cấu hình (`configs/std_all_solvers.json`) | Nhóm phương pháp | Mục báo cáo | Mô tả |
|---|---|---|---|
| `maxsat_unary_seq` | MaxSAT Unary | Mục 4.2 | Mã hóa Unary + Binary Merger PB + AMO Sequential Counter (RC2 / Glucose 3) |
| `maxsat_bin_direct` | MaxSAT Binary (Direct) | Mục 4.2 | Mã hóa nhị phân Zheng et al. (2024) trên lõi $\Phi_{\text{base}}$ + Binary Merger PB (RC2 / Glucose 3) |
| `maxsat_bin_compact` | MaxSAT Binary (Compact) | Mục 5.4 | Mã hóa nhị phân kết hợp lõi Order-SAT thu gọn có cửa sổ trạm (RC2 / Glucose 3) |
| `sat_iter_pb_seq` | SAT lặp PB | Mục 4.2 | Siết cận công suất $K \leftarrow P - 1$ qua `PBEnc.leq` (`CaDiCaL 1.9.5`) |
| `cse_inc` | Compact SAT (`CSE_INC`) | Mục 5.4 / 7.4 | Mã hóa tuần tự Kiều Văn Tuyên et al. (2025) chạy đối chứng cùng chuẩn (`CaDiCaL 1.9.5`) |
| `sat_order_inc` | Compact Order-SAT (Inc) | Mục 5.4 | Cửa sổ trạm + Order Encoding + thứ tự cặp rời rạc + Incremental binary search (`CaDiCaL 1.9.5`) |
| `sat_order_non_inc` | Order-SAT (Non-Inc) | Mục 5.4 | Cửa sổ trạm + Order Encoding + thứ tự cặp rời rạc + Binary search khởi động sạch (`CaDiCaL 1.9.5`) |
| `gurobi_mip` | Time-indexed MIP | Mục 6.1 | Mô hình tuyến tính hóa McCormick + Big-$M$ chạy trên Gurobi Optimizer |
| `cplex_mip` | Time-indexed MIP | Mục 6.1 | Cùng mô hình MIP với Gurobi; dùng IBM CPLEX Community/Studio (`cplex.exe` khi vượt ngưỡng CE) |
| `cp_sat` | Interval CP | Mục 6.2 | Biến khoảng + `AddNoOverlap` + `AddCumulative` (Google OR-Tools CP-SAT) |
| `cplex_cp` | Interval CP | Mục 6.2 | Biến khoảng + `alternative` + `no_overlap` + `pulse` (IBM CPLEX CP Optimizer) |

## Cấu trúc thư mục

```text
assembly-line-power-optimization/
├── README.md
├── requirements.txt
├── configs/                  # Cấu hình chạy solver (std_all_solvers.json, std_ablation.json, all-solvers.json, tv1.json)
├── docs/                     # Tài liệu kỹ thuật và hướng dẫn chạy thử
├── src/salbpm/               # Mã nguồn SAT/MaxSAT (sat.py, sat_compact.py, maxsat_binary.py, cse_kieu.py), 4 baselines, validator, oracle, runner
├── tests/                    # Bộ unit test cho TV1, TV2, TV3 và CSE_INC (96 tests + 111 subtests)
├── instances/
│   ├── verification/         # 10 bộ kiểm chứng (7 khả thi, 3 vô nghiệm)
│   ├── salbp3pm_std/         # 89 bộ dữ liệu chuẩn Scholl / salbp-3pm/cse (39 Easy + 50 Hard)
│   ├── pilot/                # 6 bộ dữ liệu pilot mở rộng
│   └── main/                 # 24 bộ dữ liệu đối sánh bổ sung
├── results/                  # Raw logs, CSV/JSON tổng hợp (std-all-60s, std-ablation-60s) và biểu đồ kết quả
├── report/                   # Mã nguồn LaTeX (cas-sc), BibTeX, main.pdf (20 trang) và biểu đồ cnsplots
└── scripts/                  # Script tải chuẩn 89 bài, chạy kiểm chứng, thực nghiệm, tổng hợp và vẽ hình
```

## Dữ liệu thực nghiệm

Bộ dữ liệu thực nghiệm chính (`instances/salbp3pm_std/`, 89 bài) sử dụng đúng các đồ thị tiền thứ tự chuẩn **Scholl SALBP-1 (1993)** và tệp công suất tác vụ công khai `task_power/` từ [salbp-3pm/cse](https://github.com/salbp-3pm/cse) (Kieu et al., 2025), khớp 100% 12/13 họ (`82/89` bài, dùng `SAWYER2.txt`, `WARNECKER.txt`, `Lutz2.txt`) với bảng công bố `ORG_Eval`/`CSE_INC` cùng tệp công khai `GUNTHER.txt`:
- **Easy (39 bài across 8 họ):** `Mertens` (6), `Bowman` (1), `Jaeschke` (5), `Jackson` (6), `Mansoor` (3), `Mitchell` (6), `Roszieg` (6), `Heskia` (6, chu kỳ tới $c=342$).
- **Hard (50 bài across 5 họ):** `Buxey` (7), `Sawyer` (9), `Gunther` (7), `Warnecke` (16), `Lutz2` (11, $n=89, m$ tới $49$).
- `instances/verification/`: 10 bộ kiểm chứng nhỏ kiểm tra đầy đủ các trường hợp biên và vô nghiệm (`01_plan_opt10` đến `10_infeasible_cycle`).

Cấu hình máy chạy thực nghiệm tham chiếu trong báo cáo: AMD Ryzen 7 8845H, 16 GB RAM, Windows 11, Python 3.12, đơn luồng, giới hạn 60 giây/bài.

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
# 1. Chạy toàn bộ unit tests (96 tests + 111 subtests)
pytest tests -q

# 2. Chạy kiểm chứng chéo 11 solver chính trên 10 bộ verification
python scripts/verify_suite.py --configs configs/std_all_solvers.json --output results/verify-run

# 3. Tải/tạo lại 89 bài chuẩn salbp3pm_std và chạy thực nghiệm 60s
python scripts/fetch_salbp3pm_std.py
python scripts/run_std_benchmark.py --timeout 60 --seed 2026 --threads 1 --repeats 1

# 4. Tổng hợp bảng CSV và vẽ biểu đồ bằng cnsplots
python scripts/summarize_results.py results/std-all-60s/results.csv --output results/std-all-60s/summary-check --plots
python scripts/generate_report_figures.py --output report/figures
```

## Phân công thành viên

| Thành viên | Trách nhiệm chính |
|---|---|
| **TV1 — Doãn Minh Hải** | Lõi SAT/MaxSAT (`sat.py`), 4 mã hóa AMO PySAT, Unary MaxSAT, SAT lặp PB và kiểm thử SAT |
| **TV2 — Vũ Minh Hoàng** | Bốn bộ baseline (`gurobi.py`, `cplex_mip.py`, `cp_sat.py`, `cplex_cp.py`, `common.py`), cải tiến `Compact Order-SAT` (`sat_compact.py`), Binary MaxSAT (`maxsat_binary.py`), chuẩn hóa 89 bài, chạy thực nghiệm 60s, viết báo cáo LaTeX và trực quan hóa |
| **TV3 — Nguyễn Minh Khiêm** | Validator độc lập $O(n^2 + \lvert E \rvert + c)$ (`validation.py`), bộ vét cạn (`exhaustive.py`), data contracts (`contracts.py`), subprocess runner (`experiments.py`), bộ tổng hợp kết quả (`summary.py`) và thuyết trình slide |

## Tài liệu tham khảo

- Gianessi et al. (2019), [Simple Assembly Line Balancing Problem with Power Peak Minimization](https://doi.org/10.1007/978-3-030-30000-5_31).
- Zheng et al. (2024), [Optimizing Power Peaks in Simple Assembly Line Balancing Through Maximum Satisfiability](https://doi.org/10.1109/ICTAI62512.2024.00060).
- Py et al. (2024), [Application of SAT to the Simple Assembly Line Balancing Problem with Power Peak Minimization](https://hal.science/hal-04778733v1).
- Kieu et al. (2025), [Compact SAT Encoding for Power Peak Minimization](https://arxiv.org/abs/2512.11435).
- Scholl & Klein (1993), [SALBP Benchmark Data Sets](https://assembly-line-balancing.de/salbp/benchmark-data-sets-1993/).
