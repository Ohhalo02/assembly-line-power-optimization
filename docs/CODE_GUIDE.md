# Hướng dẫn đọc code baseline SALB-3PM

Đối chiếu code và bằng chứng suite ngày **05/11/2026**, hoàn thiện tài liệu ngày **06/11/2026**. Repository đã có ba baseline TV2: Gurobi MIP, CPLEX MIP và OR-Tools CP-SAT. Các giải thích dưới đây mô tả code đang chạy; phần suy luận toán học và đề xuất được ghi riêng. Nhật ký thực thi, môi trường và lệnh demo nằm ở [DEMO_AND_TEST.md](DEMO_AND_TEST.md); việc một test tồn tại trong source không tự chứng minh test đã chạy.

## 1. Bản đồ module và thứ tự đọc

| Thứ tự | File và symbol thật | Cần hiểu sau khi đọc |
|---|---|---|
| 1 | [README](../README.md), [hướng dẫn baseline](baselines_tv2.md) | Ngữ nghĩa trạm, chu kỳ, tiền thứ tự và phạm vi TV2 |
| 2 | [common.py](../src/salbpm/baselines/common.py): `prepare_instance`, `check_time_limit`, `early_result` | Hợp đồng đầu vào và các nhánh chưa cần dựng mô hình |
| 3 | [cp_sat.py](../src/salbpm/baselines/cp_sat.py): `CPSATSolver.solve` | Cách biểu diễn lịch bằng interval, presence và cumulative |
| 4 | [gurobi_mip.py](../src/salbpm/baselines/gurobi_mip.py): `GurobiMIPSolver.solve` | Mô hình time-indexed X/B/A/Y/P và big-M |
| 5 | [cplex_mip.py](../src/salbpm/baselines/cplex_mip.py): `CplexMIPSolver.solve` | Cùng công thức MIP, khác API và cách đọc native status |
| 6 | [common.py](../src/salbpm/baselines/common.py): `decode_solution`, `finite_bound`, `failure_result` | Trích lịch, tính lại đỉnh và chuẩn hóa lỗi |
| 7 | [test_baselines.py](../tests/test_baselines.py): `check_schedule`, `native_test`, `TestFailureHandling` | Kiểm lịch độc lập, ví dụ chuẩn và phạm vi kiểm thử |
| 8 | [baseline package](../src/salbpm/baselines/__init__.py) | Public import của ba solver |

`src/salbpm/__init__.py` chỉ có docstring. Package baseline import cả ba module khi được import; các package solver là dependency tùy chọn. Mỗi lớp chỉ giữ `self.name`; mô hình được tạo mới trong từng lời gọi `solve()`. Chưa có interface/abstract class chung ngoài quy ước cùng chữ ký và cùng result dict.

## 2. Dữ liệu vào, dữ liệu ra và dependency

### Đầu vào

`solve(instance, time_limit=300)` nhận **dict Python đã parse**, không nhận đường dẫn JSON. Schema mà `prepare_instance()` thực sự dùng:

| Trường | Điều kiện được kiểm tra |
|---|---|
| `n`, `m`, `c` | Đúng kiểu Python `int`, lớn hơn 0; `True`/`False` không được nhận |
| `tasks` | `list` có đúng `n` phần tử dict |
| `tasks[*].id` | Số nguyên duy nhất trong `1..n`; kết hợp số phần tử bảo đảm đủ mọi ID |
| `tasks[*].duration` | Số nguyên dương |
| `tasks[*].power` | Số nguyên không âm; cho phép toàn bộ công suất bằng 0 |
| `precedences` | Nếu thiếu thì dùng `[]`; mỗi cạnh là list/tuple hai ID hợp lệ |
| `name`, `provenance`, trường bổ sung | Được giữ trong bản sao nhưng không tham gia mô hình |
| `time_limit` | `int` hoặc `float` hữu hạn, không âm, không phải bool |

Thời gian bắt đầu là số nguyên từ 0; task/trạm đánh số từ 1. `m > n` được phép và không có yêu cầu mỗi trạm phải có task. `prepare_instance()` sắp tasks theo ID, sao chép từng task dict và loại cạnh trùng theo thứ tự xuất hiện. Đây là sao chép nông; metadata lồng nhau có thể vẫn chung tham chiếu, nhưng luồng solver hiện tại không sửa metadata hay input gốc.

Hàm không kiểm DAG và không loại self-loop. Với thời lượng dương, chu trình precedence sẽ làm mô hình vô nghiệm: station index quanh chu trình phải bằng nhau, rồi các điều kiện kết thúc-trước-bắt-đầu mâu thuẫn. Đây là **suy luận từ mô hình**, không phải một bước phát hiện chu trình trong `prepare_instance()`. Thiếu key bắt buộc có thể gây `KeyError`; `solve()` bắt lỗi và trả result `ERROR` nếu đã qua guard dependency.

### Đầu ra

Mọi result do giao diện xử lý có 14 key:

| Nhóm | Key và ý nghĩa |
|---|---|
| Kết luận | `status`, `native_status`, `satisfiable` |
| Nghiệm/cận | `objective`, `best_bound`, `solution` |
| Kích thước mô hình | `num_vars`, `num_constraints` trước presolve; không so sánh trực tiếp ý nghĩa constraint MIP với interval/global constraint CP |
| Thời gian | `encoding_time`, `solving_time`, `decode_time`, `total_time`, `wall_total` |
| Nhận diện | `solver_name`: `MIP-Gurobi`, `MIP-CPLEX`, `CP-SAT` |

Khi có nghiệm, `solution` chứa `peak_power` và `assignments`; mỗi assignment có `task`, `station`, `start`. `objective` bằng `solution['peak_power']` được tính lại từ lịch, không đọc trực tiếp giá trị biến P/peak. Khi chưa có nghiệm, các trường solution/objective là `None`. `best_bound` là cận native đã đi qua `finite_bound()`; giá trị `None`, NaN hoặc vô hạn được trả thành `None`.

### Dependency và ranh giới chương trình

| Backend | Import trong code | Điều kiện ngoài Python |
|---|---|---|
| Gurobi | `gurobipy as gp`, `GRB` | License phù hợp; WLS còn phụ thuộc kết nối license |
| CPLEX MIP | `docplex.mp.model.Model` và `cplex` | Native runtime CPLEX, license/giới hạn kích thước phù hợp |
| CP-SAT | `ortools.sat.python.cp_model` | Không cần license thương mại |

Các import tùy chọn chỉ bắt `ImportError`. Lỗi khác phát sinh ngay khi import package có thể thoát ra trước `solve()`; đây là **rủi ro suy ra từ cấu trúc import**, chưa phải lỗi load đã tái hiện. Version tối thiểu trong [requirements.txt](../requirements.txt) không thay thế bằng chứng đã thử mọi phiên bản thỏa điều kiện; xem môi trường đã chạy tại [DEMO_AND_TEST.md](DEMO_AND_TEST.md).

Đây là thư viện giải bài toán trong process Python cục bộ. Không có HTTP API, đăng nhập/phân quyền ứng dụng, database, transaction, hàng đợi hoặc luồng async. Cấp license solver là việc của môi trường, không phải chức năng xác thực do repository hiện thực. Backend được gọi đồng bộ; mỗi lần solve tạo và dùng một mô hình riêng.

## 3. Năm luồng thực tế

### Luồng 1 — chuẩn hóa và loại trường hợp sớm

`solve()` ghi mốc `t0` → kiểm package có import được không → `prepare_instance()` → `check_time_limit()` → `early_result()`.

Thứ tự này quyết định kết quả khi nhiều điều kiện cùng xảy ra:

1. Thiếu dependency: trả `MISSING_DEPENDENCY` ngay, chưa kiểm input/limit.
2. Có dependency nhưng input sai: exception thành result lỗi; chưa xét limit bằng 0.
3. Input hợp lệ nhưng limit sai: `ERROR`, kể cả khi có task dài hơn cycle.
4. Input/limit hợp lệ và có `duration > c`: `INFEASIBLE`, kể cả limit bằng 0.
5. Không có task quá dài và limit bằng 0: `TIMEOUT`, chưa dựng native model.
6. Còn lại: dựng mô hình và giải.

Hai kết quả sớm có `num_vars=num_constraints=0`. Không có precheck tổng duration hoặc DAG trong luồng này; native solver xử lý các trường hợp đó.

### Luồng 2 — giải CP-SAT

`CPSATSolver.solve()` tạo `CpModel` → dựng station/start/mandatory interval/peak → thêm precedence có điều kiện → tạo optional interval trên từng trạm và `AddNoOverlap` → `AddCumulative` toàn dây chuyền → `Minimize(peak)` → lấy số biến/ràng buộc từ `model.Proto()` → gọi `CpSolver.Solve(model)`.

Native solve dùng một worker, tắt log, gap tương đối và tuyệt đối bằng 0. Khi native trả `OPTIMAL` hoặc `FEASIBLE`, solver đọc station/start theo ID, chuyển sang `int`, rồi gọi `decode_solution()`. Không có bước gọi validator production sau decode.

### Luồng 3 — giải hai mô hình MIP

`GurobiMIPSolver.solve()` tạo `gp.Env(empty=True)`, tắt log và `env.start()`; sau đó tạo model và biến. `CplexMIPSolver.solve()` tạo `Model` trực tiếp. Cả hai dùng cùng công thức ở mục 4, đặt một thread và hai gap bằng 0; giới hạn thời gian áp vào native solve.

Sau `optimize()`/`solve()`, Gurobi đọc nghiệm nếu `SolCount > 0`, CPLEX đọc nếu answer khác `None`. Mỗi task phải có đúng một X và B vượt ngưỡng `0.5`; nếu không, decoder MIP ném `ValueError`. Hai backend sau đó tính lại peak và chuẩn hóa trạng thái.

`finally` giải phóng Gurobi model rồi environment, hoặc `model.end()` của CPLEX. Exception khi cleanup bị bỏ qua để không che result. `wall_total` được cập nhật trên chính dict được return sau cleanup. Cách xử lý này giữ kết quả giải, nhưng không đưa thông tin lỗi cleanup vào result.

### Luồng 4 — giải mã, tính đỉnh và gán trạng thái

Assignments → `decode_solution()` tra duration/power theo task ID → kiểm cận start → cộng power vào `profile[tau]` với `tau` trong `range(start,start+duration)` → lấy `max(profile)` → result objective.

Khoảng `[b,b+d)` cho phép task sau bắt đầu đúng lúc task trước kết thúc. Các trạm khác nhau có thể chạy cùng thời điểm; profile cộng tất cả trạm. Ví dụ hai task duration 2, power 3 và 4, cycle 2, ở hai trạm khác nhau đều bắt đầu 0: profile `[7,7]`, peak 7, kể cả có precedence từ trạm trước sang trạm sau. Case `cross_station` trong tests kiểm đúng ngữ nghĩa này.

Sau decode, native status được ánh xạ như mục 7. Có incumbent khi hết hạn thì trả `FEASIBLE`, không mất lịch chỉ vì native đã hết thời gian. Tính lại peak có thể cho giá trị thấp hơn biến P của một incumbent chưa tối ưu nếu P còn slack; đó vẫn là peak của lịch đã trả. Đây là **khả năng toán học**, không phải quan sát một run cụ thể.

### Luồng 5 — dữ liệu cục bộ ngoài repository đến giao diện solver

Nguồn đối chiếu ở [topic9/local_data/salbp1_power_seed2026](../../topic9/local_data/salbp1_power_seed2026/README.md), cùng cấp với repository này qua thư mục `topic9`. Đây là luồng chuẩn bị dữ liệu có sẵn **bên ngoài** baseline, chưa có runner tích hợp tự động.

Trong [prepare_salbp1_power.py](../../topic9/local_data/salbp1_power_seed2026/scripts/prepare_salbp1_power.py), `build_dataset()` đọc ZIP nguồn cục bộ, kiểm SHA-256, dùng `workbook_rows()` và `parse_graph()`, rồi tạo instance/manifest. `random.Random(2026)` sinh power nguyên đều trong `[5,50]` theo tên member đồ thị tăng dần rồi ID task; cùng đồ thị dùng lại vector power ở các cycle/station khác nhau. `prepare(check=True)` tái sinh trong bộ nhớ và đối chiếu manifest/byte JSON; chế độ ghi kiểm trước và từ chối ghi đè dữ liệu đã khác.

Manifest ghi 269 cấu hình nguồn, 25 đồ thị, 268 JSON đã tạo; bỏ Wee-mag `c=47` vì cột số trạm là `[32,33]`. `m` lấy từ số trạm tối ưu SALBP-1 được ghi trong bản nguồn; điều đó không chứng nhận objective power-peak tối ưu. Xem [manifest](../../topic9/local_data/salbp1_power_seed2026/instances/salbp1_power/manifest.json) và [Mertens c18 m2](../../topic9/local_data/salbp1_power_seed2026/instances/salbp1_power/mertens_c18_m2.json).

Người gọi đọc JSON thành dict bằng JSON parser rồi truyền dict cho `solve()`. Các key `name,n,m,c,tasks,precedences` khớp schema; `provenance` được giữ nhưng solver không tự xác minh hash/nguồn. Khi benchmark phải đọc lại power đã lưu, không sinh power mới mỗi lần chạy. Tập 268 chưa phải tập main 24/pilot 6 đã chốt và không khẳng định là bộ 97 của tác giả bài báo. `local_data` là dữ liệu đối chiếu cục bộ, chưa được đưa vào Git; không sao chép tự động vào repository này.

## 4. Công thức MIP đầy đủ và ánh xạ code

Đặt task $i\in I=\{1,\ldots,n\}$, station $s\in S=\{1,\ldots,m\}$, slot $t\in T=\{0,\ldots,c-1\}$, duration $d_i$, power $w_i$, cạnh precedence $(i,j)\in E$ đã loại trùng. Tập start hợp lệ $U_i=\{0,\ldots,c-d_i\}$. Các công thức bên dưới được dựng trong cả [Gurobi](../src/salbpm/baselines/gurobi_mip.py) và [CPLEX](../src/salbpm/baselines/cplex_mip.py).

| Biến toán | Biến code | Miền và nghĩa |
|---|---|---|
| $X_{is}$ | `x[i,s]` | Binary: task i ở station s |
| $B_{iu}$ | `b[i,u]` | Binary: task i bắt đầu tại u |
| $A_{it}$ | `a[i,t]` | Continuous `[0,1]`: task i hoạt động tại slot t |
| $Y_{ist}$ | `y[i,s,t]` | Binary: task i hoạt động tại station s ở t |
| $P$ | `peak`, tên native `P` | Integer trong `[LB,UB]`, công suất đỉnh |

Các nhóm ràng buộc theo thứ tự xuất hiện trong code:

1. Đúng một station và một start cho mỗi task:

   $$
   \sum_s X_{is}=1,\qquad \sum_{u\in U_i}B_{iu}=1\qquad\forall i.
   $$

2. Tổng workload station không vượt cycle:

   $$
   \sum_i d_iX_{is}\le c\qquad\forall s.
   $$

3. Channeling start sang hoạt động, với `covering` trong code:

   $$
   A_{it}=\sum_{u=\max(0,t-d_i+1)}^{\min(t,c-d_i)}B_{iu}\qquad\forall i,t.
   $$

4. Đặt `start_time[i]` là biểu thức $b_i=\sum_{u\in U_i}uB_{iu}$; đây không phải biến mới. Mỗi cạnh có:

   $$
   \sum_s sX_{is}\le\sum_s sX_{js},
   $$

   $$
   b_i+d_i\le b_j+c(2-X_{is}-X_{js})\qquad\forall s.
   $$

5. Tuyến tính hóa tích station × hoạt động:

   $$
   Y_{ist}\le X_{is},\quad Y_{ist}\le A_{it},\quad
   Y_{ist}\ge X_{is}+A_{it}-1\qquad\forall i,s,t.
   $$

6. Không chồng lấn trên cùng station:

   $$
   \sum_iY_{ist}\le1\qquad\forall s,t.
   $$

7. Công suất toàn dây chuyền và mục tiêu:

   $$
   \sum_iw_iA_{it}\le P\qquad\forall t,\qquad \min P.
   $$

Code đặt `LB=max(w_i)`; `UB` là tổng `min(m,n)` power lớn nhất. Task hoàn thành trong cycle nhờ miền $U_i$, không cần một constraint finish riêng. Cả hai mô hình dùng thời gian nguyên; không có task preemption hoặc chạy vượt biên cycle.

## 5. Công thức CP-SAT

Trong [CPSATSolver.solve](../src/salbpm/baselines/cp_sat.py):

$$
q_i\in\{1,\ldots,m\},\quad b_i\in\{0,\ldots,c-d_i\},\quad
J_i=[b_i,b_i+d_i),\quad P\in[LB,UB]\cap\mathbb Z.
$$

`station[i]` là $q_i$, `start[i]` là $b_i$, `interval[i]` là mandatory fixed-size $J_i$. Với mỗi cạnh:

$$
q_i\le q_j,\quad z_{ij}\iff(q_i=q_j),\quad
z_{ij}\Rightarrow b_i+d_i\le b_j.
$$

`same_station` là $z_{ij}$. Equality được enforce khi z đúng, inequality được enforce khi z sai; vì vậy đây là tương đương, không chỉ một chiều.

Với mỗi task/station, `is_in_s` là $h_{is}\iff(q_i=s)$. Optional interval $J_{is}$ dùng cùng start và duration với $J_i$, chỉ hiện diện khi $h_{is}=1$:

$$
\operatorname{NoOverlap}(\{J_{is}:i\in I\})\qquad\forall s.
$$

Công suất dùng mandatory intervals toàn dây chuyền:

$$
\operatorname{Cumulative}(\{J_i\},\{w_i\},P),\qquad\min P.
$$

Không thêm workload constraint tường minh trong CP-SAT. `NoOverlap` với mọi interval nằm trong `[0,c)` đã kéo theo tổng duration trên station không vượt c. `Cumulative` dùng capacity P thay đổi; đây là ràng buộc tổng power, khác với `NoOverlap` theo station.

## 6. Năm điểm khó: chứng minh và giới hạn

### 6.1 Vì sao A được để continuous?

Một task chọn đúng một start $u\in U_i$. Tổng B trong cửa sổ phủ slot t bằng 1 nếu start được chọn phủ t, bằng 0 nếu không. Do đó A buộc là 0/1 tại mọi nghiệm nguyên dù khai báo continuous. Lập luận này không nói A nguyên trong LP relaxation khi B còn phân số. Miền `[0,1]` và các equality vẫn được giữ trong code.

### 6.2 Vì sao ba inequality xác định đúng Y?

Nếu X hoặc A bằng 0, một trong hai cận trên buộc Y bằng 0. Nếu X=A=1, cận dưới buộc Y ít nhất 1, còn miền biến buộc Y=1. Vì vậy ΣY thật sự đếm task đang chạy trên station. Bỏ cận dưới sẽ cho phép Y=0 dù task đang chạy, làm `sum(Y)<=1` mất nghĩa.

Workload constraint MIP là **dư về tính khả thi** khi đã có start hợp lệ, channeling và giới hạn hoạt động theo slot: tổng thời gian task trên mỗi station không thể vượt c. Nó vẫn là một hàng riêng trong code và có thể giúp relaxation; chưa có thực nghiệm trong guide này để khẳng định tác động tốc độ.

### 6.3 Vì sao big-M bằng c là đủ?

Khi hai task cùng station s, $2-X_{is}-X_{js}=0$, nên phải finish-before-start. Khi khác station, hệ số này ít nhất 1 cho mọi s. Do $b_i+d_i\le c$ và $b_j\ge0$, bất đẳng thức với phần cộng c luôn đúng. Chọn M nhỏ hơn c có thể vô tình ràng buộc thời gian khác station; chọn M lớn hơn không cần thiết cho miền hiện tại. Không áp dụng chứng minh này nguyên xi nếu sau này thay horizon hoặc cho task vượt cycle.

### 6.4 Vì sao CP cần cả mandatory và optional interval, cùng channeling hai chiều?

Mandatory $J_i$ bảo đảm task luôn góp power vào cumulative. Optional $J_{is}$ cho phép phân chia tài nguyên station mà chỉ một bản sao được hiện diện. Với $q_i\in\{1,\ldots,m\}$ và $h_{is}\iff(q_i=s)$, đúng một optional interval của mỗi task hiện diện và có đúng start/duration gốc. Nếu chỉ viết `h => station==s`, solver có thể tắt mọi h để né `NoOverlap`. Nếu chỉ cộng power từ một tập optional không bảo đảm task được chọn, power cũng có thể bị mất.

### 6.5 Cận peak và chứng nhận tối ưu khác nhau thế nào?

Mọi task đều phải chạy nên peak ít nhất μ=`max(w_i)`. Tối đa m task chạy cùng lúc vì mỗi station không chồng lấn, nên tổng `min(m,n)` power lớn nhất là UB hợp lệ. Hai cận hợp lệ cả khi power bằng 0 hoặc `m>n`.

Cận năng lượng thường dùng khi mở rộng phần LB theo hướng kế hoạch là:

$$
E=\sum_iw_id_i,\qquad LB_{energy}=\left\lceil E/c\right\rceil,\qquad
LB_{strong}=\max\left(\max_iw_i,LB_{energy}\right).
$$

Chứng minh: tổng profile trên c slot bằng E; nếu mọi slot không vượt P thì $E\le cP$. **Code hiện hành chưa tính/dùng `LB_energy`**: `power_bounds()` chỉ trả μ và UB. Đây là phân biệt giữa baseline thực tế và hướng bổ sung cận, không phải thay đổi mô hình đã được thực hiện.

Với `EXAMPLE_2` trong tests, E=46, c=5 nên cận năng lượng là 10, còn LB thực sự truyền vào native model là 4 và UB=12. Lịch peak 10 đạt cận năng lượng sẽ chứng minh tối ưu về toán học, nhưng các wrapper hiện gán `OPTIMAL` từ native status, không có nhánh tự nâng `FEASIBLE` nhờ energy bound. Peak tính lại xác nhận objective của lịch; tự nó không chứng nhận tối ưu.

## 7. Trạng thái, lỗi và đồng hồ

### Ý nghĩa result chung

| `status` | `satisfiable` | Ý nghĩa và phạm vi |
|---|---|---|
| `OPTIMAL` | True | Wrapper nhận native status được ánh xạ tối ưu và có lịch |
| `FEASIBLE` | True | Có lịch, chưa có kết luận tối ưu theo mapping; gồm hết hạn có incumbent |
| `INFEASIBLE` | False | Native chứng minh vô nghiệm hoặc precheck duration > c |
| `TIMEOUT` | None | Nhánh hết hạn không có lịch, hoặc limit bằng 0 trước solve |
| `UNKNOWN` | None | Chưa có lịch/kết luận theo các nhánh được wrapper nhận diện |
| `ERROR` | None | Input/mô hình/thực thi gặp lỗi, hoặc CP-SAT `MODEL_INVALID`, Gurobi `NUMERIC` khi không có incumbent |
| `MISSING_DEPENDENCY` | None | Guard thiếu package/runtime import; hoặc exception kiểu ImportError trong luồng |
| `LICENSE_LIMIT` | None | Exception có thông báo khớp heuristic license/giới hạn kích thước |

Không dùng `TIMEOUT`, `UNKNOWN`, `ERROR` hoặc thiếu license như bằng chứng UNSAT. `native_status` giữ tên CP-SAT, mã số native MIP, chuỗi precheck hoặc chuỗi exception; kiểu dữ liệu của trường này vì vậy không cố định.

### Mapping đúng như code

| Backend | Khi có incumbent | Khi không có incumbent |
|---|---|---|
| Gurobi | `GRB.OPTIMAL` → `OPTIMAL`, mọi status khác → `FEASIBLE` | `INFEASIBLE` → `INFEASIBLE`; `TIME_LIMIT` → `TIMEOUT`; `NUMERIC` → `ERROR`; còn lại `UNKNOWN` |
| CPLEX | Mã 101 hoặc 102 → `OPTIMAL`, còn lại `FEASIBLE` | 103 → `INFEASIBLE`; 107/108 hoặc status text chứa `time limit` → `TIMEOUT`; còn lại `UNKNOWN` |
| CP-SAT | Native `OPTIMAL`/`FEASIBLE` giữ tương ứng | `INFEASIBLE` → `INFEASIBLE`; `MODEL_INVALID` → `ERROR`; `UNKNOWN` và `WallTime()>=time_limit` → `TIMEOUT`; còn lại `UNKNOWN` |

CP-SAT nhận diện timeout qua điều kiện đồng hồ, nên dừng gần limit nhưng chưa đạt phép so sánh vẫn có thể là `UNKNOWN`. CPLEX dùng số mã trực tiếp; guide ghi nhận mapping trong source, không thay bảng native status của một phiên bản CPLEX cụ thể. Hai gap bằng 0 là cấu hình thực tế; wrapper không kiểm riêng equality giữa objective và bound trước khi gán `OPTIMAL`.

`best_bound` được lấy ở các nhánh: Gurobi native optimal/time-limit hoặc có incumbent; CPLEX normalized optimal/feasible/timeout; CP-SAT optimal/feasible/timeout/unknown. `finite_bound()` chỉ lọc tính hữu hạn, không suy ra trạng thái tối ưu.

`failure_result()` xét thông báo chữ thường có một trong `license`, `licence`, `promotional`, `size limit`, `problem size limit`, `1016` thì trả `LICENSE_LIMIT`; `exc=None` hoặc `ImportError` ưu tiên `MISSING_DEPENDENCY`; còn lại `ERROR`. Đây là heuristic theo chuỗi, có thể phân loại nhầm một thông báo chứa token không thực sự do license. Wrapper bắt `Exception`, không phải mọi `BaseException` như ngắt bàn phím.

### Các mốc thời gian

| Trường | Phạm vi đo trong nhánh solve thành công |
|---|---|
| `encoding_time` | Dựng native model và constraint; Gurobi không tính khởi tạo/start environment vào mốc này |
| `solving_time` | Thời gian bao quanh lời gọi `optimize()`/`solve()`/`Solve()` |
| `decode_time` | Trích assignment, tính peak, mapping status và đọc bound |
| `total_time` | Đúng bằng `encoding_time + solving_time`; không gồm decode |
| `wall_total` | Từ đầu solve đến result, gồm input, overhead, decode và cleanup MIP |

Ở nhánh `early_result`, `encoding_time` được tính từ t0 dù chưa dựng native model; đó là thời gian tiền xử lý. Ở nhánh exception, ba thời gian thành phần và `total_time` là 0, chỉ `wall_total` ghi thời gian đã trôi qua. Do vậy không diễn giải timing lỗi như lời khẳng định solver chưa tiêu tốn thời gian.

`time_limit` là giới hạn native solve, không phải deadline toàn process. Việc bảo đảm deadline, lưu raw log, version, seed và metadata cho benchmark chưa có trong runner của repository. Một thread/gap 0 không tự bảo đảm thời gian chạy giống hệt trên mọi máy hay phiên bản.

## 8. Kích thước và chi phí

Với $e=|E|$ sau dedup và $L=\sum_i(c-d_i+1)$, số biến MIP chính xác là:

$$
V=nm+L+nc+nmc+1.
$$

Số hàng MIP được thêm là:

$$
R=2n+m+nc+e(m+1)+3nmc+mc+c.
$$

[native_test()](../tests/test_baselines.py) kiểm hai công thức cho các case khả thi. Đây là số đối tượng mô hình trước presolve; dữ liệu trùng cạnh đã được chuẩn hóa nên dùng e của dữ liệu đã dedup. Với `EXAMPLE_2`, n=4,m=3,c=5,e=3,L=11 cho V=104 và R=243.

Số biến/hàng MIP tăng theo $O(nmc+em)$, riêng biến không phụ thuộc e. Tuy nhiên, số hàng không phản ánh hết chi phí dựng biểu thức: tổng số B xuất hiện trong các equality A là $\sum_i d_i(c-d_i+1)$, có thể $O(nc^2)$. Các hàng big-M còn chứa biểu thức start; khi tính các hệ số mở rộng có thể có chi phí $O(emc)$. Vì vậy không suy ra toàn bộ thời gian dựng mô hình chỉ là $O(nmc)$. Đây là phân tích theo cấu trúc biểu thức, không phải số đo profiler. Sự phụ thuộc vào giá trị số c cũng có nghĩa đây là biểu diễn theo horizon, không phải một cận đa thức theo số bit mã hóa c.

CP-SAT tạo n mandatory intervals, nm optional intervals, nm Boolean chọn station, e Boolean cùng station, cùng 2n+1 biến station/start/peak. Số đối tượng dựng tăng theo $O(nm+e+n+m)$, không tạo một biến cho từng slot. Miền start vẫn phụ thuộc c, và bài toán tìm kiếm vẫn khó; kích thước biểu diễn gọn hơn không chứng minh CP-SAT luôn nhanh hơn MIP. Số `Proto().constraints` còn bao gồm interval/global constraint, khác ý nghĩa một hàng tuyến tính.

`prepare_instance()` cần sắp theo ID bằng cách truy cập 1..n, duyệt tasks/edges và dedup; không chạy topological sort. `power_bounds()` sắp power nên tốn $O(n\log n)$. Decoder tạo profile c phần tử rồi cộng duration của mỗi assignment: $O(c+\sum_i d_i)$ thời gian và $O(c+n)$ bộ nhớ phụ cho profile/tra task, chưa tính danh sách assignment đầu vào. `tests.check_schedule()` kiểm cặp task, cạnh và tự tính profile, có tổng chi phí $O(n^2+e+nc)$ theo các vòng lặp chính.

## 9. Khoảng trống kiểm chứng và bảo trì

`decode_solution()` là decoder tính peak, **chưa phải validator độc lập dùng trong production**. Hàm chỉ tra task, kiểm start trong cycle và cộng power. Nó không kiểm đủ/duy nhất task, station hợp lệ, kiểu start/station, non-overlap hay precedence. Các wrapper tạo assignments theo ID và tin native model, nên phần kiểm mạnh hiện nằm trong `tests.check_schedule()` chứ chưa được áp sau mọi lời gọi solve của người dùng.

`check_schedule()` trong tests tự kiểm schema lịch, phủ task, miền station/start, cặp overlap, precedence có xét station và profile mà không gọi decoder. Nó xác nhận tính hợp lệ/objective, không tự chứng minh tối ưu. Các ví dụ mong đợi 9/10 được hardcode thành oracle kiểm thử; không có brute-force oracle tổng quát trong repository.

Các điểm cần xử lý nếu phát triển tiếp, phân biệt với tính năng đã có:

- Test lỗi/limit chưa hoàn toàn độc lập môi trường: `test_exceptions_return_results`, `test_zero_limit_has_no_optimality_claim`, `test_negative_limit_is_error` đi qua guard dependency trước nhánh cần test. Khi chỉ cài CP-SAT, các assertion cho backend thương mại có thể nhận `MISSING_DEPENDENCY`. Xem bằng chứng môi trường cụ thể tại [DEMO_AND_TEST.md](DEMO_AND_TEST.md).
- Chưa có test mock đầy đủ cho mọi đường `FEASIBLE`, timeout không incumbent, `UNKNOWN` và mọi native status. Không dùng test ví dụ nhỏ để tuyên bố bao phủ toàn bộ mapping.
- Hai MIP lặp lại công thức trong hai API; khi sửa schema/constraint cần đối chiếu cả hai và test số biến/hàng. Đây là rủi ro đồng bộ trong tương lai, không phải kết luận hai mô hình hiện khác nhau.
- License classification theo chuỗi, magic number status CPLEX và mất timing thành phần khi exception là các giới hạn quan sát được từ code.
- Chưa hiện thực SAT/MaxSAT/PB/AMO, CPLEX CP Optimizer, parser dùng chung, validator production, brute-force oracle, runner và pipeline benchmark/biểu đồ trong repository này. Không có kết luận so sánh tốc độ các phương pháp từ code guide.

Xem [HANDOFF.md](HANDOFF.md) để tiếp nhận công việc, [VIVA_QA.md](VIVA_QA.md) để luyện giải thích và [DEMO_AND_TEST.md](DEMO_AND_TEST.md) cho thao tác chạy có bằng chứng. Phần công thức ở đây giải thích cơ chế của code; không suy đoán tác giả hay lý do lịch sử đằng sau lựa chọn triển khai.
