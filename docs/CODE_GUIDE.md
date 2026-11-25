# Hướng dẫn đọc code baseline SALBP-3PM (TV2)

Tài liệu này mô tả cấu trúc mã nguồn, luồng xử lý và các công thức toán học của bốn bộ giải baseline trong `src/salbpm/baselines/`: **Gurobi MIP**, **CPLEX MIP**, **OR-Tools CP-SAT** và **IBM CPLEX CP Optimizer**.

## 1. Bản đồ module và thứ tự đọc

| Thứ tự | File và thành phần chính | Nội dung |
|---|---|---|
| 1 | [README.md](../README.md), [baselines_tv2.md](baselines_tv2.md) | Mô tả bài toán SALBP-3PM, ngữ nghĩa tiền thứ tự phụ thuộc trạm và giao diện chung |
| 2 | [common.py](../src/salbpm/baselines/common.py) | `prepare_instance`, `power_bounds`, `check_time_limit`, `early_result`, `decode_solution`, `failure_result`, `to_tv3_result` |
| 3 | [cp_sat.py](../src/salbpm/baselines/cp_sat.py) | `CPSATSolver`: mô hình biến khoảng + `AddNoOverlap` + `AddCumulative` |
| 4 | [cplex_cp.py](../src/salbpm/baselines/cplex_cp.py) | `CplexCPSolver`: mô hình biến khoảng + `alternative` + `no_overlap` + `pulse` |
| 5 | [gurobi_mip.py](../src/salbpm/baselines/gurobi_mip.py) | `GurobiMIPSolver`: mô hình MIP time-indexed ($X, B, A, Y, P$) và Big-$M$ |
| 6 | [cplex_mip.py](../src/salbpm/baselines/cplex_mip.py) | `CplexMIPSolver`: cùng mô hình MIP viết qua `docplex.mp` |
| 7 | [test_baselines.py](../tests/test_baselines.py) | 55 unit test (40 test native trên 4 solver × 10 bài nhỏ + 15 test xử lý lỗi, giới hạn và adapter TV3) |

Package [baselines/\_\_init\_\_.py](../src/salbpm/baselines/__init__.py) xuất bốn lớp solver chính (`GurobiMIPSolver`, `CplexMIPSolver`, `CPSATSolver`, `CplexCPSolver`). Mỗi module còn cung cấp hàm `solve(instance, timeout_sec=300, ...)` để runner của TV3 (`experiments.py`) gọi qua adapter `to_tv3_result()`.

## 2. Giao diện dữ liệu vào/ra

### Đầu vào (`prepare_instance`)
`solve(instance, time_limit=300)` nhận `dict` Python đã parse. `prepare_instance()` hỗ trợ cả hai định dạng:
- Định dạng TV2: `tasks: [{"id": 1..n, "duration": t_i, "power": w_i}, ...]`, `precedences: [[i, j], ...]`.
- Định dạng TV3: `durations: [t_1..t_n]`, `weights` (hoặc `powers`), `precedences`.

Hàm kiểm tra tính hợp lệ kiểu nguyên (từ chối `bool`), chuẩn hóa `tasks` theo ID `1..n`, loại cạnh tiền thứ tự trùng và trả về bản sao mới mà không sửa `instance` gốc.

### Đầu ra chuẩn hóa
- Giao diện lớp native trả về `dict` gồm 14 khóa: `status`, `native_status`, `satisfiable`, `objective`, `best_bound`, `solution`, `num_vars`, `num_constraints`, `encoding_time`, `solving_time`, `decode_time`, `total_time`, `wall_total`, `solver_name`.
- Khi gọi qua hàm cấp module `solve(...)`, `to_tv3_result()` chuyển sang định dạng JSON thống nhất của TV3 (`station`, `start_time`, `peak_power`, `lower_bound`, `upper_bound`, `build_time_sec`, `solve_time_sec`, `total_time_sec`, `wall_time_sec`) và gọi `report_incumbent()` nếu có lịch hợp lệ.

## 3. Luồng xử lý chung

1. **Kiểm tra dependency & nhánh dừng sớm:** Ghi mốc `t0` → kiểm tra thư viện solver (`MISSING_DEPENDENCY` nếu thiếu) → `prepare_instance()` → `check_time_limit()` → `early_result()`.
   - Nếu tồn tại tác vụ có $t_i > c$, trả `INFEASIBLE` ngay trước khi dựng mô hình.
   - Nếu `time_limit == 0`, trả `TIMEOUT` ngay với `num_vars = 0`.
2. **Dựng mô hình và giải:** Tất cả 4 solver chạy đơn luồng (`Threads = 1` / `Workers = 1`), tắt log và đặt gap tối ưu bằng `0` (`MIPGap = 0`, `MIPGapAbs = 0`, `relative_gap_limit = 0`) để mọi trạng thái `OPTIMAL` là tối ưu nguyên chính xác.
3. **Giải mã và dọn tài nguyên:** `decode_solution()` dựng lại mảng công suất theo từng mốc $\tau \in [0, c)$ và tính lại đỉnh `peak_power` trực tiếp từ lịch đã giải mã. Các backend MIP giải phóng model/environment trong khối `finally` để không giữ license sau khi thoát.

## 4. Công thức MIP (Gurobi & CPLEX MIP)

Với tập tác vụ $I=\{1,\dots,n\}$, trạm $S=\{1,\dots,m\}$, mốc thời gian $T=\{0,\dots,c-1\}$, thời lượng $d_i$, công suất $w_i$, cạnh tiền thứ tự $(i,j)\in E$ và tập thời điểm bắt đầu hợp lệ $U_i=\{0,\dots,c-d_i\}$:

| Biến toán | Biến code | Miền và ý nghĩa |
|---|---|---|
| $X_{is}$ | `x[i,s]` | Nhị phân: tác vụ $i$ gán vào trạm $s$ |
| $B_{iu}$ | `b[i,u]` | Nhị phân: tác vụ $i$ bắt đầu tại thời điểm $u$ |
| $A_{it}$ | `a[i,t]` | Liên tục trong $[0,1]$: tác vụ $i$ đang hoạt động tại mốc $t$ |
| $Y_{ist}$ | `y[i,s,t]` | Nhị phân: biểu diễn tích $X_{is} \cdot A_{it}$ |
| $P$ | `peak` | Số nguyên trong $[LB_0, UB]$ với $LB_0 = \max_i w_i$: công suất đỉnh cần tối thiểu hóa |

Các nhóm ràng buộc theo đúng thứ tự trong code:

1. Chọn đúng một trạm và một thời điểm bắt đầu:
   $$\sum_{s=1}^m X_{is} = 1, \qquad \sum_{u \in U_i} B_{iu} = 1, \qquad \forall i \in I.$$
2. Giới hạn tổng thời lượng mỗi trạm:
   $$\sum_{i=1}^n d_i X_{is} \le c, \qquad \forall s \in S.$$
3. Liên kết bắt đầu – hoạt động:
   $$A_{it} = \sum_{u=\max(0, t-d_i+1)}^{\min(t, c-d_i)} B_{iu}, \qquad \forall i \in I,\, t \in T.$$
4. Tiền thứ tự giữa trạm và trong cùng trạm với biểu thức tuyến tính $b_i = \sum_{u \in U_i} u B_{iu}$:
   $$\sum_{s=1}^m s X_{is} \le \sum_{s=1}^m s X_{js}, \qquad b_i + d_i \le b_j + c(2 - X_{is} - X_{js}), \qquad \forall (i,j)\in E,\, s\in S.$$
5. Tuyến tính hóa McCormick cho $Y_{ist} = X_{is} \cdot A_{it}$:
   $$Y_{ist} \le X_{is}, \qquad Y_{ist} \le A_{it}, \qquad Y_{ist} \ge X_{is} + A_{it} - 1, \qquad \forall i,s,t.$$
6. Không chồng lấn trên cùng trạm và giới hạn công suất đỉnh:
   $$\sum_{i=1}^n Y_{ist} \le 1 \quad (\forall s,t), \qquad \sum_{i=1}^n w_i A_{it} \le P \quad (\forall t), \qquad \min P.$$

## 5. Công thức CP (OR-Tools CP-SAT & CPLEX CP Optimizer)

### OR-Tools CP-SAT ([cp_sat.py](../src/salbpm/baselines/cp_sat.py))
- Mỗi tác vụ có biến nguyên `station[i]` $\in [1, m]$, `start[i]` $\in [0, c-d_i]$, và một khoảng cố định `interval[i]` độ dài $d_i$.
- Mỗi cạnh $(i,j) \in E$: ràng buộc `station[i] <= station[j]`, biến Boolean `same_station` liên kết hai chiều với `(station[i] == station[j])` qua `OnlyEnforceIf`, và khi `same_station = 1` thì `start[i] + d_i <= start[j]`.
- Mỗi cặp $(i, s)$: biến Boolean `is_in_s` liên kết hai chiều với `(station[i] == s)` điều khiển một `OptionalFixedSizeIntervalVar`. Ràng buộc toàn cục `AddNoOverlap` đặt trên từng trạm $s$, và `AddCumulative` đặt trên toàn bộ `interval[i]` với trọng số $w_i$ và dung lượng biến mục tiêu `peak`.

### IBM CPLEX CP Optimizer ([cplex_cp.py](../src/salbpm/baselines/cplex_cp.py))
- Mỗi tác vụ có một khoảng chính `task_itv[i]` và $m$ khoảng tùy chọn `station_itv[i, s]`, đồng bộ qua ràng buộc `alternative(task_itv[i], [station_itv[i, 1..m]])`.
- Trên mỗi trạm $s$: `no_overlap` và giới hạn tổng `d_i * presence_of(station_itv[i, s]) <= c`.
- Mỗi cạnh $(i,j) \in E$: `station_idx[i] <= station_idx[j]` (với `station_idx[i] = sum(s * presence_of(station_itv[i, s]))`) và `end_before_start(station_itv[i, s], station_itv[j, s])` cho mọi $s$ (tự thỏa mãn nếu một trong hai khoảng vắng mặt).
- Mục tiêu công suất đỉnh biểu diễn bằng tổng các xung hình chữ nhật: `sum(pulse(task_itv[i], w_i)) <= peak`.

## 6. Năm điểm thiết kế quan trọng

1. **Vì sao $A_{it}$ để biến liên tục trong MIP?** Do $\sum_{u \in U_i} B_{iu} = 1$ với $B_{iu} \in \{0,1\}$, tổng các $B_{iu}$ phủ mốc $t$ tự động chỉ nhận giá trị $0$ hoặc $1$ tại mọi nghiệm nguyên mà không cần khai báo biến nhị phân cho $A_{it}$.
2. **Vì sao cần đủ 3 bất đẳng thức McCormick cho $Y_{ist}$?** Hai cận trên $Y \le X$ và $Y \le A$ ép $Y = 0$ khi $X=0$ hoặc $A=0$; cận dưới $Y \ge X + A - 1$ ép $Y = 1$ khi $X = A = 1$ (nếu thiếu cận dưới, solver có thể gán $Y = 0$ để né ràng buộc không chồng lấn).
3. **Vì sao Big-$M = c$ là đủ?** Khi $X_{is} = X_{js} = 1$, số hạng $c(2 - X_{is} - X_{js}) = 0$ ép $b_i + d_i \le b_j$. Khi khác trạm ($X_{is} + X_{js} \le 1$), vế phải ít nhất bằng $b_j + c \ge c \ge b_i + d_i$, nên ràng buộc tự nới lỏng hoàn toàn.
4. **Vì sao CP-SAT phải liên kết hai chiều (`OnlyEnforceIf` cả `is_in_s` và `is_in_s.Not()`)?** Nếu chỉ viết một chiều `is_in_s => station == s`, solver có thể gán mọi `is_in_s = 0` để né `AddNoOverlap`.
5. **Kích thước mô hình theo chu kỳ $c$:** Mô hình MIP tạo đúng $V = nm + \sum_i(c - d_i + 1) + nc + nmc + 1 = O(nmc)$ biến và $R = 2n + m + nc + |E|(m+1) + 3nmc + mc + c = O(nmc + |E|m)$ ràng buộc (được kiểm tra bằng assertion chính xác trong `tests/test_baselines.py`). Ngược lại, số biến và ràng buộc của CP-SAT và CPLEX CP chỉ tăng theo $O(nm + |E|m)$, độc lập với độ lớn chu kỳ $c$.

## 7. Kiểm chứng độc lập và chạy thực nghiệm

`decode_solution()` trong `common.py` chỉ giải mã lịch và tính lại đỉnh công suất. Toàn bộ việc kiểm chứng lịch độc lập $O(n+c)$, bộ vét cạn cho bài toán nhỏ và runner tách tiến trình có deadline thuộc hệ thống kiểm định của TV3 — xem chi tiết tại [tv3-verification-and-experiments.md](tv3-verification-and-experiments.md) và hướng dẫn chạy tại [DEMO_AND_TEST.md](DEMO_AND_TEST.md).
