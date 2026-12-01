# Hướng dẫn đọc code baseline và Compact Order-SAT (TV2)

Tài liệu này mô tả cấu trúc mã nguồn, luồng xử lý và các công thức toán học của bốn bộ giải baseline trong `src/salbpm/baselines/` (**Gurobi MIP**, **CPLEX MIP**, **OR-Tools CP-SAT**, **IBM CPLEX CP Optimizer**) và bộ giải cải tiến **Compact Order-SAT** trong `src/salbpm/sat_compact.py`.

## 1. Bản đồ module và thứ tự đọc

| Thứ tự | File và thành phần chính | Nội dung |
|---|---|---|
| 1 | [README.md](../README.md), [baselines_tv2.md](baselines_tv2.md) | Mô tả bài toán SALBP-3PM, ngữ nghĩa tiền thứ tự phụ thuộc trạm và giao diện chung |
| 2 | [common.py](../src/salbpm/baselines/common.py) | `prepare_instance`, `power_bounds`, `check_time_limit`, `early_result`, `decode_solution`, `failure_result`, `to_tv3_result` |
| 3 | [cp_sat.py](../src/salbpm/baselines/cp_sat.py) | `CPSATSolver`: mô hình biến khoảng + `AddNoOverlap` + `AddCumulative` |
| 4 | [cplex_cp.py](../src/salbpm/baselines/cplex_cp.py) | `CplexCPSolver`: mô hình biến khoảng + `alternative` + `no_overlap` + `pulse` |
| 5 | [gurobi_mip.py](../src/salbpm/baselines/gurobi_mip.py) | `GurobiMIPSolver`: mô hình MIP time-indexed ($X, B, A, Y, P$) và Big-$M$ |
| 6 | [cplex_mip.py](../src/salbpm/baselines/cplex_mip.py) | `CplexMIPSolver`: cùng mô hình MIP viết qua `docplex.mp`, tự chuyển sang gọi `cplex.exe` Studio + `_classify_cplex_cli_status` khi vượt ngưỡng CE |
| 7 | [sat_compact.py](../src/salbpm/sat_compact.py) | `compute_station_windows`, `build_compact_cnf`, `solve`: Compact Order-SAT (`use_windows`, `incremental` cho ablation) kết hợp cửa sổ trạm, Order Encoding, thứ tự cặp rời rạc và tìm kiếm nhị phân |
| 8 | [maxsat_binary.py](../src/salbpm/maxsat_binary.py) | `solve_direct_binary_maxsat`, `solve_compact_binary_maxsat`: Binary MaxSAT (Zheng et al., 2024) dùng $\lceil\log_2(UB+1)\rceil$ biến bit trọng số $2^j$, kết hợp cả lõi trực tiếp lẫn lõi Order-SAT thu gọn qua `RC2`/`Glucose3` |
| 9 | [test_baselines.py](../tests/test_baselines.py), [test_sat_compact.py](../tests/test_sat_compact.py), [test_maxsat_binary.py](../tests/test_maxsat_binary.py) | Unit test cho 4 baseline, Compact Order-SAT và Binary MaxSAT (92 tests + 95 subtests) |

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

## 6. Mô hình Compact Order-SAT (`src/salbpm/sat_compact.py`)

Bộ giải cải tiến hỗ trợ cả hai chế độ tìm kiếm nhị phân (`incremental=True` cho `sat_order_inc` và `incremental=False` cho `sat_order_non_inc`) trên PySAT (`CaDiCaL 1.9.5`) qua bốn thành phần phối hợp:

1. **Cửa sổ trạm $[E_i, L_i]$ (`compute_station_windows`):** Với mỗi tác vụ $i$, tính tập tiền nhiệm bắc cầu `anc[i]` và hậu nhiệm bắc cầu `desc[i]` để rút ra $E_i = \max\{1, \lceil (d_i + \sum_{p \in \text{anc}(i)} d_p)/c \rceil\}$ và $L_i = \min\{m, m + 1 - \lceil (d_i + \sum_{q \in \text{desc}(i)} d_q)/c \rceil\}$, đồng thời lan truyền đơn điệu theo thứ tự tô-pô để mọi cạnh $(u, v) \in E$ thỏa $E_u \le E_v$ và $L_u \le L_v$. Nếu $d_i > c$, $\sum_i d_i > mc$, đồ thị có chu trình hoặc $E_i > L_i$, hàm báo vô nghiệm ngay trước khi tạo biến.
2. **Order Encoding cho trạm và thời điểm bắt đầu:** Khai báo biến bậc thang `ge[i, s]` $\leftrightarrow (s_i \ge s)$ trong $(E_i, L_i]$ và `sa[i, u]` $\leftrightarrow (b_i \ge u)$ trong $[1, c - d_i]$, kèm mệnh đề đơn điệu $(\neg \text{ge}_{i,s} \vee \text{ge}_{i,s-1})$ và $(\neg \text{sa}_{i,u} \vee \text{sa}_{i,u-1})$. Biến gán trạm `x[i, s]` và biến hoạt động `a[i, \tau]` được liên kết chính xác bằng tối đa 3 mệnh đề cho mỗi phần tử (không cần biến/mệnh đề AMO cho giờ bắt đầu). Ràng buộc tiền thứ tự khác trạm rút gọn thành $(\neg \text{ge}_{u,s} \vee \text{ge}_{v,s})$ hoặc $(\neg \text{ge}_{u,s})$ khi $s > L_v$ (kích thước $O(|E|\bar{w})$), kết hợp ràng buộc tải trạm $\sum d_i X_{i,s} \le c$ qua `PBEnc.leq(..., encoding=PBEncType.binmerge)` khi $\sum_{i \in [E_i,L_i]} d_i > c$.
3. **Thứ tự cặp rời rạc thay thế C3 (`add_guarded_order`):** Với $K_{\mathrm{ov}}$ cặp $(i, j)$ có cửa sổ trạm giao nhau $[l_o, h_i] \neq \emptyset$: nếu $d_i + d_j > c$, cấm trực tiếp $(\neg X_{i,s} \vee \neg X_{j,s})$ trên mọi trạm chung; ngược lại dùng biến `same[i, j]` và các biến thứ tự cặp `pr[i, j]`, `pr[j, i]` (bỏ qua `pr` nếu một tác vụ đã thuộc tập hậu nhiệm bắc cầu `desc` của tác vụ kia) để ép đẩy bậc thang $\text{pr}_{i,j} \wedge \text{sa}_{i,u} \rightarrow \text{sa}_{j, u+d_i}$, loại bỏ hoàn toàn nhóm mệnh đề slot $O(n^2mc)$.
4. **Tìm kiếm nhị phân (`Inc` và `Non-Inc` trong `solve`):** Từ $LB = \max\{\max_i w_i, \lceil \sum w_i d_i / c \rceil\}$, sau vòng đầu không ràng buộc công suất để lấy $P_1$, solver chặt nhị phân trên $[LB, P_1 - 1]$. Bản `Inc` giữ một `Solver(name="cadical195")` duy nhất với mệnh đề `PBEnc.leq` có tiền tố giả định $(\neg \text{act}_{\text{mid}})$, giải với `assumptions=[act]`, giải mã trước khi chốt `[act]`/`[-act]`; bản `Non-Inc` khởi tạo solver mới kèm `PBEnc.leq` không giả định cho mỗi ngưỡng `mid`. Cả hai đều gọi `report_incumbent()` sau mỗi cập nhật để bảo toàn nghiệm `FEASIBLE`.

## 7. Sáu điểm thiết kế quan trọng

1. **Vì sao $A_{it}$ để biến liên tục trong MIP?** Do $\sum_{u \in U_i} B_{iu} = 1$ với $B_{iu} \in \{0,1\}$, tổng các $B_{iu}$ phủ mốc $t$ tự động chỉ nhận giá trị $0$ hoặc $1$ tại mọi nghiệm nguyên mà không cần khai báo biến nhị phân cho $A_{it}$.
2. **Vì sao cần đủ 3 bất đẳng thức McCormick cho $Y_{ist}$?** Hai cận trên $Y \le X$ và $Y \le A$ ép $Y = 0$ khi $X=0$ hoặc $A=0$; cận dưới $Y \ge X + A - 1$ ép $Y = 1$ khi $X = A = 1$ (nếu thiếu cận dưới, solver có thể gán $Y = 0$ để né ràng buộc không chồng lấn).
3. **Vì sao Big-$M = c$ là đủ?** Khi $X_{is} = X_{js} = 1$, số hạng $c(2 - X_{is} - X_{js}) = 0$ ép $b_i + d_i \le b_j$. Khi khác trạm ($X_{is} + X_{js} \le 1$), vế phải ít nhất bằng $b_j + c \ge c \ge b_i + d_i$, nên ràng buộc tự nới lỏng hoàn toàn.
4. **Vì sao CP-SAT phải liên kết hai chiều (`OnlyEnforceIf` cả `is_in_s` và `is_in_s.Not()`)?** Nếu chỉ viết một chiều `is_in_s => station == s`, solver có thể gán mọi `is_in_s = 0` để né `AddNoOverlap`.
5. **Kích thước mô hình theo chu kỳ $c$:** Mô hình MIP tạo đúng $V = nm + \sum_i(c - d_i + 1) + nc + nmc + 1 = O(nmc)$ biến và $R = 2n + m + nc + |E|(m+1) + 3nmc + mc + c = O(nmc + |E|m)$ ràng buộc (được kiểm tra bằng assertion chính xác trong `tests/test_baselines.py`). Ngược lại, kích thước CP-SAT là $O(nm + |E|)$ biến/ràng buộc và CPLEX CP là $O(nm)$ biến / $O(n + m + |E|m)$ ràng buộc (đều độc lập với độ lớn chu kỳ $c$), còn `Compact Core` có $O(n(\bar{w} + c) + K_{\mathrm{ov}})$ biến và $O(K_{\mathrm{ov}}(\bar{w} + c) + |E|\bar{w})$ mệnh đề lõi (cộng PB tải trạm, bỏ hoàn toàn số hạng $O(n^2mc)$).
6. **Vì sao `Compact Order-SAT` gọi `get_model()` trước `add_clause([act])` và gọi `report_incumbent()` liên tục?** Trên PySAT `cadical195`, việc gọi `solver.add_clause(...)` sau khi `solve()` trả `True` làm solver rời khỏi trạng thái `SATISFIED` và gây lỗi khi gọi `get_model()`, nên cần giải mã nghiệm trước khi chốt unit clause. Đồng thời, vì `cadical195` không hỗ trợ `interrupt()` nội bộ, việc gọi `report_incumbent()` ngay sau mỗi lần siết cận bảo đảm runner tách tiến trình vẫn giữ được nghiệm `FEASIBLE` mới nhất nếu chạm hạn thời gian.

## 8. Kiểm chứng độc lập và chạy thực nghiệm

`decode_solution()` trong `common.py` chỉ giải mã lịch và tính lại đỉnh công suất. Toàn bộ việc kiểm chứng lịch độc lập $O(n^2 + |E| + c)$ (dùng mảng hiệu $O(n+c)$ dựng lại công suất), bộ vét cạn cho bài toán nhỏ ($n \le 5, c \le 6, m \le 3$) và runner tách tiến trình có deadline thuộc hệ thống kiểm định của TV3 — xem chi tiết tại [tv3-verification-and-experiments.md](tv3-verification-and-experiments.md) và hướng dẫn chạy tại [DEMO_AND_TEST.md](DEMO_AND_TEST.md).
