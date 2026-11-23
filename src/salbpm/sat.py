"""
Module: sat.py
Owner: TV1 (SAT/MaxSAT Modeling & Algorithms)
Topic 9: Simple Assembly Line Balancing Problem with Power Peak Minimization (SALB3PM)

Implements:
1. Shared data structures (Instance, Solution, Result) & independent Validator check.
2. Variable management via PySAT IDPool & bound calculation (LB, UB).
3. Core Feasibility SAT model (hard clauses) with configurable AMO encoding:
   - Sequential Counter (EncType.seqcounter, default)
   - Pairwise (EncType.pairwise)
4. Solution Decoder (1-indexed tasks/stations, 0-indexed start times, active interval [b, b+t)).
5. Method 1: MaxSAT Unary model using PBEnc.leq and RC2 solver.
6. Method 2: Iterative SAT PB (SAT lặp bằng PB, rebuilding solver at each iteration).

References:
- Zheng et al. (ICTAI 2024): "Optimizing Power Peaks in Simple Assembly Line Balancing through Maximum Satisfiability"
- Py et al. (SAT Pragmatics 2024): "Application of SAT to the Simple Assembly Line Balancing Problem with Power Peak Minimization"
- Gianessi et al. (APMS 2019): "Simple Assembly Line Balancing Problem with Power Peak Minimization"
"""

from __future__ import annotations

import math
import sys
import threading
import time
import types
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

try:
    import six  # noqa: F401
except ModuleNotFoundError:
    _six = types.ModuleType("six")
    _six.moves = types.SimpleNamespace(range=range)
    _six.iteritems = lambda d: iter(d.items())
    _six.itervalues = lambda d: iter(d.values())
    _six.iterkeys = lambda d: iter(d.keys())
    sys.modules["six"] = _six
    sys.modules["six.moves"] = _six.moves

from pysat.card import CardEnc, EncType
from pysat.examples.rc2 import RC2
from pysat.formula import CNF, WCNF, IDPool
from pysat.pb import EncType as PBEncType
from pysat.pb import PBEnc
from pysat.solvers import Solver


# ==============================================================================
# 0. GIAO DIỆN DÙNG CHUNG (SHARED INTERFACES: INSTANCE / SOLUTION / RESULT)
# ==============================================================================

# Trạng thái chuẩn theo Mục 5 của Kế hoạch BTL2
STATUS_OPTIMAL = "OPTIMAL"
STATUS_FEASIBLE = "FEASIBLE"
STATUS_INFEASIBLE = "INFEASIBLE"
STATUS_UNKNOWN = "UNKNOWN"
STATUS_ERROR = "ERROR"

AMO_ENCODINGS: Dict[str, int] = {
    "seqcounter": EncType.seqcounter,
    "sequential": EncType.seqcounter,
    "pairwise": EncType.pairwise,
    "bitwise": EncType.bitwise,
    "binary": EncType.bitwise,
    "ladder": EncType.ladder,
}

# PB encoding mặc định: Binary Merger (Manthey et al., KI 2014) — đúng chế độ mà
# Zheng et al. (ICTAI 2024, Mục IV-A) dùng qua PBEnc của PySAT. Bảo toàn GAC.
# Kế hoạch: "không khảo sát nhiều PB encoding" -> cố định một encoding cho mọi cấu hình.
DEFAULT_PB_ENCODING = PBEncType.binmerge
DEFAULT_SAT_SOLVER = "cadical153"   # CaDiCaL: solver Zheng et al. dùng cho mô hình SAT của Py et al.
DEFAULT_RC2_ORACLE = "g3"           # Oracle mặc định của RC2 trong PySAT (Glucose 3)


def _arm_timer(target, timeout_sec: Optional[float]) -> Optional[threading.Timer]:
    """Khởi động bộ hẹn giờ gọi target.interrupt() khi hết ngân sách thời gian."""
    if timeout_sec is None:
        return None
    fired = threading.Event()

    def _trigger() -> None:
        fired.set()
        try:
            target.interrupt()
        except NotImplementedError:
            pass

    timer = threading.Timer(max(0.0, timeout_sec), _trigger)
    timer.daemon = True
    timer.fired = fired
    timer.start()
    return timer


@dataclass
class Instance:
    """
    Đặc tả một instance của bài toán SALB3PM (Topic 9).
    Quy ước chỉ số:
    - Tác vụ (tasks): 1 .. n
    - Trạm (stations): 1 .. m
    - Chu kỳ (cycle time): c (các mốc thời gian rời rạc tau in {0, ..., c - 1})
    - durations: dict {i: t_i} hoặc list độ dài n (sẽ được chuẩn hóa về dict 1-indexed)
    - weights: dict {i: w_i} hoặc list độ dài n (công suất tiêu thụ của từng tác vụ)
    - precedences: danh sách các cặp (i, j) biểu diễn i < j (i tiền thứ tự của j)
    """
    n: int
    m: int
    c: int
    durations: Dict[int, int]
    weights: Dict[int, int]
    precedences: List[Tuple[int, int]] = field(default_factory=list)
    name: str = "unnamed_instance"

    def __init__(
        self,
        n: int,
        m: int,
        c: int,
        durations: Dict[int, int] | List[int],
        weights: Dict[int, int] | List[int],
        precedences: Optional[List[Tuple[int, int]]] = None,
        name: str = "unnamed_instance",
    ) -> None:
        self.n = int(n)
        self.m = int(m)
        self.c = int(c)
        if isinstance(durations, list):
            if len(durations) != self.n:
                raise ValueError(f"Expected {self.n} durations, got {len(durations)}")
            self.durations = {i + 1: int(durations[i]) for i in range(self.n)}
        else:
            self.durations = {int(k): int(v) for k, v in durations.items()}

        if isinstance(weights, list):
            if len(weights) != self.n:
                raise ValueError(f"Expected {self.n} weights, got {len(weights)}")
            self.weights = {i + 1: int(weights[i]) for i in range(self.n)}
        else:
            self.weights = {int(k): int(v) for k, v in weights.items()}

        self.precedences = [(int(u), int(v)) for u, v in (precedences or [])]
        self.name = name

    def feasible_start_times(self, i: int) -> List[int]:
        """Tập cửa sổ thời điểm bắt đầu hợp lệ T_i = {0, ..., c - t_i}."""
        t_i = self.durations[i]
        if t_i > self.c or t_i <= 0:
            return []
        return list(range(0, self.c - t_i + 1))


@dataclass
class Solution:
    """
    Biểu diễn một lịch (schedule) của bài toán SALB3PM:
    - station: {i: s_i} với i in 1..n, s_i in 1..m
    - start_time: {i: b_i} với i in 1..n, b_i in 0..c - t_i
    - power_profile: danh sách công suất W_tau tại từng mốc tau = 0..c-1
    - peak_power: đỉnh công suất P_peak = max_{tau} W_tau
    """
    station: Dict[int, int]
    start_time: Dict[int, int]
    power_profile: List[int] = field(default_factory=list)
    peak_power: int = 0


@dataclass
class Result:
    """
    Kết quả chuẩn trả về từ mọi phương pháp giải (SAT, MaxSAT, MIP, CP):
    - status: OPTIMAL | FEASIBLE | INFEASIBLE | UNKNOWN | ERROR
    - stop_reason: lý do dừng (e.g., "proved_optimal_unsat", "reached_lower_bound", "rc2_optimal", "timeout", "infeasible", ...)
    - objective: giá trị đỉnh công suất tốt nhất tìm được (hoặc None nếu không có nghiệm)
    - lower_bound: cận dưới hợp lệ (LB)
    - upper_bound: cận trên ban đầu (UB)
    - solution: đối tượng Solution (hoặc None)
    - build_time_sec: thời gian dựng mô hình (giây)
    - solve_time_sec: thời gian giải của solver (giây)
    - total_time_sec: tổng thời gian thực thi (giây)
    - config_name: tên cấu hình (e.g., "maxsat_unary_seq", "maxsat_unary_pw", "sat_iter_pb_seq")
    - num_vars: tổng số biến Boolean trong mô hình cuối
    - num_clauses: tổng số mệnh đề trong mô hình cuối
    - iterations: số vòng lặp SAT (với SAT lặp PB, bằng 1 với MaxSAT/Feasibility)
    - metadata: thông tin bổ sung (lịch sử hội tụ, cost RC2, ...)
    """
    status: str
    stop_reason: str
    objective: Optional[int]
    lower_bound: int
    upper_bound: int
    solution: Optional[Solution]
    build_time_sec: float
    solve_time_sec: float
    total_time_sec: float
    config_name: str
    num_vars: int = 0
    num_clauses: int = 0
    iterations: int = 0
    metadata: Dict[str, object] = field(default_factory=dict)


# ==============================================================================
# 1. TÍNH CẬN (LOWER BOUND / UPPER BOUND) & QUẢN LÝ BIẾN (IDPOOL)
# ==============================================================================

def compute_bounds(inst: Instance) -> Tuple[int, int]:
    """
    Đầu việc 1a: Tính cận dưới (LB) và cận trên ban đầu (UB) theo Nhóm công thức D (Trang 4 Kế hoạch).
    - Cận dưới:
        LB = max( max_i w_i, ceil( sum_i (w_i * t_i) / c ) )
    - Cận trên ban đầu:
        UB = tổng của min(m, n) giá trị công suất w_i lớn nhất
        (vì tại mỗi thời điểm tau có tối đa min(m, n) tác vụ chạy đồng thời trên m trạm).
    """
    if inst.n == 0 or inst.m <= 0 or inst.c <= 0:
        return 0, 0

    max_w = max(inst.weights.values())
    total_energy = sum(inst.weights[i] * inst.durations[i] for i in range(1, inst.n + 1))
    avg_power_lb = math.ceil(total_energy / inst.c)
    lb = max(max_w, avg_power_lb)

    k = min(inst.m, inst.n)
    sorted_weights = sorted(inst.weights.values(), reverse=True)
    ub = sum(sorted_weights[:k])

    return lb, ub


class SALB3PMVariableManager:
    """
    Đầu việc 1b: Quản lý ID biến Boolean thông qua PySAT IDPool.
    Đảm bảo không xung đột ID giữa các biến quyết định chính (X, B, A, U) và các biến phụ
    (auxiliary variables) do CardEnc / PBEnc tự động sinh ra.
    """

    def __init__(self, inst: Instance, vpool: Optional[IDPool] = None) -> None:
        self.inst = inst
        self.vpool = vpool if vpool is not None else IDPool()

    def x(self, i: int, s: int) -> int:
        """Biến gán trạm: X_{i,s} = 1 <=> tác vụ i (1..n) được gán vào trạm s (1..m)."""
        return self.vpool.id(("X", i, s))

    def b(self, i: int, u: int) -> int:
        """Biến thời điểm bắt đầu: B_{i,u} = 1 <=> tác vụ i (1..n) bắt đầu tại mốc u (0..c-t_i)."""
        return self.vpool.id(("B", i, u))

    def a(self, i: int, tau: int) -> int:
        """Biến hoạt động: A_{i,tau} = 1 <=> tác vụ i (1..n) đang chạy tại mốc tau (0..c-1)."""
        return self.vpool.id(("A", i, tau))

    def u(self, j: int) -> int:
        """Biến mục tiêu Unary: U_j = 1 <=> đỉnh công suất >= j (với j in 1..UB)."""
        return self.vpool.id(("U", j))


# ==============================================================================
# 2. LÕI SAT KHẢ THI (CORE FEASIBILITY SAT) & 2 CẤU HÌNH AMO
# ==============================================================================

def build_core_feasibility_cnf(
    inst: Instance,
    amo_encoding: str = "seqcounter",
    vm: Optional[SALB3PMVariableManager] = None,
) -> Tuple[CNF, SALB3PMVariableManager]:
    """
    Đầu việc 2: Xây dựng Lõi SAT khả thi (Nhóm công thức C — Trang 3 & 4 Kế hoạch).
    Bao gồm các mệnh đề cứng (Hard Clauses) giữ cho lịch hợp lệ:
      (C1) Mỗi tác vụ đúng 1 trạm (Exactly-One trên X_{i,s}) và đúng 1 thời điểm bắt đầu hợp lệ (Exactly-One trên B_{i,u}).
      (C2) Liên kết hai chiều giữa bắt đầu và hoạt động:
           A_{i,tau} <-> OR_{u in T_i : u <= tau < u + t_i} B_{i,u}
      (C3) Không chồng lấn trên cùng trạm:
           ~X_{i,s} v ~X_{j,s} v ~A_{i,tau} v ~A_{j,tau}   (với mọi i < j, mọi s, mọi tau)
      (C4) Tiền thứ tự giữa các trạm:
           Với mọi (i, j) in P (tức i < j), cấm s_i > s_j:
           ~X_{i,s_i} v ~X_{j,s_j}   (với mọi s_i > s_j)
      (C5) Tiền thứ tự trong cùng một trạm:
           Với mọi (i, j) in P, nếu cùng trạm s, cấm các cặp bắt đầu (u, v) có v < u + t_i:
           ~X_{i,s} v ~X_{j,s} v ~B_{i,u} v ~B_{j,v}
    """
    if amo_encoding.lower() not in AMO_ENCODINGS:
        raise ValueError(
            f"Unsupported amo_encoding='{amo_encoding}'. Choose from {list(AMO_ENCODINGS.keys())}."
        )
    enc_type = AMO_ENCODINGS[amo_encoding.lower()]

    if vm is None:
        vm = SALB3PMVariableManager(inst)
    cnf = CNF()

    # Kiểm tra điều kiện cơ bản: nếu m <= 0 hoặc c <= 0 khi n > 0 -> vô nghiệm ngay
    if inst.n > 0 and (inst.m <= 0 or inst.c <= 0):
        cnf.append([])  # Mệnh đề rỗng (UNSAT)
        return cnf, vm

    # Khởi tạo trước các biến quyết định chính theo thứ tự để dễ theo dõi ID
    for i in range(1, inst.n + 1):
        for s in range(1, inst.m + 1):
            vm.x(i, s)
    for i in range(1, inst.n + 1):
        for u in inst.feasible_start_times(i):
            vm.b(i, u)
    for i in range(1, inst.n + 1):
        for tau in range(inst.c):
            vm.a(i, tau)
    vm.num_primary_vars = vm.vpool.top  # |X| + |B| + |A| (trước khi CardEnc sinh biến phụ)

    # Thống kê số mệnh đề theo từng nhóm (phục vụ bảng kích thước mã hóa trong báo cáo)
    stats: Dict[str, int] = {}
    vm.component_clauses = stats

    # --------------------------------------------------------------------------
    # (C1) Mỗi tác vụ đúng 1 trạm và đúng 1 thời điểm bắt đầu trong T_i
    # --------------------------------------------------------------------------
    for i in range(1, inst.n + 1):
        t_i = inst.durations[i]
        # Nếu thời lượng tác vụ vượt quá chu kỳ c hoặc <= 0 -> không có cửa sổ bắt đầu hợp lệ
        valid_starts = inst.feasible_start_times(i)
        if not valid_starts or t_i > inst.c or t_i <= 0:
            cnf.append([])  # Vô nghiệm
            return cnf, vm

        # Đúng một trạm: sum_{s=1..m} X_{i,s} = 1
        station_lits = [vm.x(i, s) for s in range(1, inst.m + 1)]
        eq_station = CardEnc.equals(
            lits=station_lits,
            bound=1,
            vpool=vm.vpool,
            encoding=enc_type,
        )
        cnf.extend(eq_station.clauses)

        # Đúng một thời điểm bắt đầu trong T_i = {0, ..., c - t_i}: sum_{u in T_i} B_{i,u} = 1
        start_lits = [vm.b(i, u) for u in valid_starts]
        eq_start = CardEnc.equals(
            lits=start_lits,
            bound=1,
            vpool=vm.vpool,
            encoding=enc_type,
        )
        cnf.extend(eq_start.clauses)

    stats["assign"] = len(cnf.clauses)
    vm.num_aux_card_vars = vm.vpool.top - vm.num_primary_vars

    # --------------------------------------------------------------------------
    # (C2) Liên kết hai chiều giữa bắt đầu và hoạt động:
    #      A_{i,tau} <-> OR_{u in T_i : u <= tau < u + t_i} B_{i,u}
    # --------------------------------------------------------------------------
    for i in range(1, inst.n + 1):
        t_i = inst.durations[i]
        valid_starts = inst.feasible_start_times(i)
        for tau in range(inst.c):
            covering_starts = [u for u in valid_starts if u <= tau < u + t_i]
            a_lit = vm.a(i, tau)
            if not covering_starts:
                # Nếu không có thời điểm bắt đầu nào phủ tau thì A_{i,tau} = 0
                cnf.append([-a_lit])
            else:
                # Chiều thuận (B_{i,u} -> A_{i,tau}): (~B_{i,u} v A_{i,tau})
                for u in covering_starts:
                    cnf.append([-vm.b(i, u), a_lit])
                # Chiều ngược (A_{i,tau} -> OR_{u} B_{i,u}): (~A_{i,tau} v B_{i,u_1} v ...)
                cnf.append([-a_lit] + [vm.b(i, u) for u in covering_starts])

    stats["link"] = len(cnf.clauses) - stats["assign"]
    _mark = len(cnf.clauses)

    # --------------------------------------------------------------------------
    # (C3) Không chồng lấn trên cùng trạm:
    #      ~X_{i,s} v ~X_{j,s} v ~A_{i,tau} v ~A_{j,tau}   (với mọi i < j, s, tau)
    # --------------------------------------------------------------------------
    for i in range(1, inst.n + 1):
        for j in range(i + 1, inst.n + 1):
            for s in range(1, inst.m + 1):
                neg_xi_s = -vm.x(i, s)
                neg_xj_s = -vm.x(j, s)
                for tau in range(inst.c):
                    cnf.append([neg_xi_s, neg_xj_s, -vm.a(i, tau), -vm.a(j, tau)])

    stats["overlap"] = len(cnf.clauses) - _mark
    _mark = len(cnf.clauses)

    # --------------------------------------------------------------------------
    # (C4) Tiền thứ tự giữa các trạm: cấm mọi tổ hợp s_i > s_j
    # --------------------------------------------------------------------------
    for i, j in inst.precedences:
        if i == j:
            # Chu trình tự thân -> vô nghiệm
            cnf.append([])
            return cnf, vm
        for s_i in range(1, inst.m + 1):
            for s_j in range(1, s_i):
                cnf.append([-vm.x(i, s_i), -vm.x(j, s_j)])

    stats["prec_station"] = len(cnf.clauses) - _mark
    _mark = len(cnf.clauses)

    # --------------------------------------------------------------------------
    # (C5) Tiền thứ tự trong cùng trạm: nếu cùng ở trạm s, cấm v < u + t_i.
    # Ghi chú: Py et al. (2024, ràng buộc 9) và Zheng et al. (2024, ràng buộc 4) chỉ cấm
    # t1 > t2 (i không được bắt đầu sau j); kết hợp với không chồng lấn (C3) thì tương
    # đương. Dạng v < u + t_i ở đây mã hóa trực tiếp "j chỉ bắt đầu khi i đã kết thúc".
    # --------------------------------------------------------------------------
    for i, j in inst.precedences:
        t_i = inst.durations[i]
        starts_i = inst.feasible_start_times(i)
        starts_j = inst.feasible_start_times(j)
        for s in range(1, inst.m + 1):
            neg_xi_s = -vm.x(i, s)
            neg_xj_s = -vm.x(j, s)
            for u in starts_i:
                neg_bi_u = -vm.b(i, u)
                for v in starts_j:
                    if v < u + t_i:
                        cnf.append([neg_xi_s, neg_xj_s, neg_bi_u, -vm.b(j, v)])

    stats["prec_time"] = len(cnf.clauses) - _mark
    return cnf, vm


# ==============================================================================
# 3. BỘ GIẢI MÃ NGHIỆM (DECODER) & KIỂM CHỨNG NỘI BỘ (VALIDATOR)
# ==============================================================================

def decode_solution(
    inst: Instance,
    model: List[int],
    vm: SALB3PMVariableManager,
) -> Solution:
    """
    Đầu việc 3: Giải mã vector nghiệm Boolean (model) từ SAT/MaxSAT solver thành Solution.
    - Trích xuất s_i duy nhất có X_{i,s} > 0 cho mỗi tác vụ i in 1..n.
    - Trích xuất b_i duy nhất có B_{i,u} > 0 cho mỗi tác vụ i in 1..n.
    - Tính lại profile công suất W_tau = sum_{i: b_i <= tau < b_i + t_i} w_i và P_peak = max_tau W_tau.
    """
    true_lits = {lit for lit in model if lit > 0}

    station_map: Dict[int, int] = {}
    start_map: Dict[int, int] = {}

    for i in range(1, inst.n + 1):
        assigned_stations = [
            s for s in range(1, inst.m + 1) if vm.x(i, s) in true_lits
        ]
        if len(assigned_stations) != 1:
            raise ValueError(
                f"Decoder error: Task {i} assigned to {len(assigned_stations)} stations: {assigned_stations}"
            )
        station_map[i] = assigned_stations[0]

        valid_starts = inst.feasible_start_times(i)
        assigned_starts = [u for u in valid_starts if vm.b(i, u) in true_lits]
        if len(assigned_starts) != 1:
            raise ValueError(
                f"Decoder error: Task {i} has {len(assigned_starts)} start times: {assigned_starts}"
            )
        start_map[i] = assigned_starts[0]

    # Tính lại công suất theo thời gian từ lịch đã giải mã (không phụ thuộc vào biến A_{i,tau})
    power_profile: List[int] = [0] * inst.c
    for tau in range(inst.c):
        w_tau = 0
        for i in range(1, inst.n + 1):
            b_i = start_map[i]
            t_i = inst.durations[i]
            if b_i <= tau < b_i + t_i:
                w_tau += inst.weights[i]
        power_profile[tau] = w_tau

    peak_power = max(power_profile) if power_profile else 0

    return Solution(
        station=station_map,
        start_time=start_map,
        power_profile=power_profile,
        peak_power=peak_power,
    )


def validate_solution(inst: Instance, sol: Solution) -> Tuple[bool, List[str]]:
    """
    Hàm kiểm chứng độc lập (tương thích hoàn toàn với quy tắc Validator của TV3 ở Mục 5):
    Kiểm tra bắt buộc:
    1. Đủ n tác vụ, trạm thuộc {1..m}, thời điểm bắt đầu thuộc {0..c - t_i} (tác vụ kết thúc quá chu kỳ bị loại).
    2. Hai tác vụ cùng trạm chồng lấn phải bị loại.
    3. Tiền thứ tự giữa trạm (s_i > s_j) hoặc cùng trạm bị đảo (b_i + t_i > b_j) phải bị loại.
    4. Hai tác vụ khác trạm cùng bắt đầu ở 0 vẫn hợp lệ (nếu không vi phạm trạm).
    5. Tính lại profile công suất và xác nhận peak_power khớp chính xác.
    """
    errors: List[str] = []

    # 1. Kiểm tra miền giá trị của trạm và cửa sổ bắt đầu
    for i in range(1, inst.n + 1):
        if i not in sol.station:
            errors.append(f"Missing station assignment for task {i}.")
            continue
        if i not in sol.start_time:
            errors.append(f"Missing start_time assignment for task {i}.")
            continue

        s_i = sol.station[i]
        b_i = sol.start_time[i]
        t_i = inst.durations[i]

        if not (1 <= s_i <= inst.m):
            errors.append(f"Task {i}: invalid station {s_i} (must be in 1..{inst.m}).")
        if b_i < 0:
            errors.append(f"Task {i}: negative start time {b_i}.")
        if b_i + t_i > inst.c:
            errors.append(
                f"Task {i}: finishes at {b_i + t_i} > cycle time {inst.c} (start={b_i}, duration={t_i})."
            )

    if errors:
        return False, errors

    # 2. Kiểm tra không chồng lấn trên cùng trạm
    for i in range(1, inst.n + 1):
        for j in range(i + 1, inst.n + 1):
            if sol.station[i] == sol.station[j]:
                bi, ti = sol.start_time[i], inst.durations[i]
                bj, tj = sol.start_time[j], inst.durations[j]
                if not (bi + ti <= bj or bj + tj <= bi):
                    errors.append(
                        f"Overlap on station {sol.station[i]} between task {i} [{bi}, {bi+ti}) and task {j} [{bj}, {bj+tj})."
                    )

    # 3. Kiểm tra tiền thứ tự i < j
    for i, j in inst.precedences:
        si, sj = sol.station[i], sol.station[j]
        bi, ti = sol.start_time[i], inst.durations[i]
        bj = sol.start_time[j]
        if si > sj:
            errors.append(
                f"Precedence ({i} < {j}) violated across stations: s_{i}={si} > s_{j}={sj}."
            )
        elif si == sj and bi + ti > bj:
            errors.append(
                f"Precedence ({i} < {j}) violated on same station {si}: b_{i}+t_{i}={bi+ti} > b_{j}={bj}."
            )

    # 4. Tính lại đỉnh công suất
    recomputed_profile = [0] * inst.c
    for tau in range(inst.c):
        recomputed_profile[tau] = sum(
            inst.weights[i]
            for i in range(1, inst.n + 1)
            if sol.start_time[i] <= tau < sol.start_time[i] + inst.durations[i]
        )
    recomputed_peak = max(recomputed_profile) if recomputed_profile else 0

    if sol.peak_power != recomputed_peak:
        errors.append(
            f"Peak power mismatch: solution reports {sol.peak_power}, recomputed is {recomputed_peak}."
        )

    return len(errors) == 0, errors


def solve_feasibility_sat(
    inst: Instance,
    amo_encoding: str = "seqcounter",
    solver_name: str = DEFAULT_SAT_SOLVER,
    timeout_sec: Optional[float] = None,
) -> Result:
    """
    Giải bài toán kiểm tra khả thi (Core SAT) trên một instance để tìm 1 lịch hợp lệ bất kỳ.
    Dùng cho nghiệm thu Tuần 1 (Ngày 5-7). Tương đương SALBP-F có thêm lịch chi tiết.
    """
    t0 = time.perf_counter()
    lb, ub = compute_bounds(inst)
    cnf, vm = build_core_feasibility_cnf(inst, amo_encoding=amo_encoding)
    t_build = time.perf_counter() - t0

    config_name = f"sat_feasibility_{amo_encoding.lower()}"
    t_solve_start = time.perf_counter()
    with Solver(name=solver_name, bootstrap_with=cnf.clauses) as solver:
        remaining = None if timeout_sec is None else timeout_sec - t_build
        timer = _arm_timer(solver, remaining)
        is_sat = solver.solve_limited(expect_interrupt=True)
        if timer is not None:
            timer.cancel()
        model = solver.get_model() if is_sat else None
    t_solve = time.perf_counter() - t_solve_start
    t_total = time.perf_counter() - t0

    if is_sat is None:  # bị ngắt do hết thời gian -> KHÔNG được coi là UNSAT
        return Result(
            status=STATUS_UNKNOWN,
            stop_reason="timeout",
            objective=None,
            lower_bound=lb,
            upper_bound=ub,
            solution=None,
            build_time_sec=t_build,
            solve_time_sec=t_solve,
            total_time_sec=t_total,
            config_name=config_name,
            num_vars=cnf.nv,
            num_clauses=len(cnf.clauses),
            iterations=1,
        )

    if not is_sat or model is None:
        return Result(
            status=STATUS_INFEASIBLE,
            stop_reason="unsat",
            objective=None,
            lower_bound=lb,
            upper_bound=ub,
            solution=None,
            build_time_sec=t_build,
            solve_time_sec=t_solve,
            total_time_sec=t_total,
            config_name=config_name,
            num_vars=cnf.nv,
            num_clauses=len(cnf.clauses),
            iterations=1,
        )

    sol = decode_solution(inst, model, vm)
    status = STATUS_OPTIMAL if sol.peak_power == lb else STATUS_FEASIBLE
    stop_reason = "reached_lower_bound" if status == STATUS_OPTIMAL else "feasible_found"

    return Result(
        status=status,
        stop_reason=stop_reason,
        objective=sol.peak_power,
        lower_bound=lb,
        upper_bound=ub,
        solution=sol,
        build_time_sec=t_build,
        solve_time_sec=t_solve,
        total_time_sec=t_total,
        config_name=config_name,
        num_vars=cnf.nv,
        num_clauses=len(cnf.clauses),
        iterations=1,
    )


# ==============================================================================
# 4. PHƯƠNG PHÁP 1: MÔ HÌNH MAXSAT UNARY (DÙNG PBEnc.leq & RC2)
# ==============================================================================

def build_maxsat_unary_wcnf(
    inst: Instance,
    amo_encoding: str = "seqcounter",
    pb_encoding: int = DEFAULT_PB_ENCODING,
) -> Tuple[WCNF, SALB3PMVariableManager, int, int]:
    """
    Đầu việc 4: Xây dựng công thức WCNF cho mô hình MaxSAT Unary (Nhóm công thức E — Trang 5 Kế hoạch
    & Mục III-A "Inaugural Model" trong bài báo của Zheng et al. 2024).

    Chi tiết công thức:
    - Hard clauses (2)-(8): Toàn bộ mệnh đề của Lõi SAT khả thi (với Sequential Counter hoặc Pairwise).
    - Biến Unary U_j với j in {1, ..., UB}: U_j = 1 nếu đỉnh công suất cho phép >= j.
    - Hard clause (9) — Ép cận dưới LB:
          (U_j)   với mọi j in {1, ..., LB}
    - Hard clause (10) — Thứ tự chuỗi Unary (U_j -> U_{j-1}):
          (~U_j v U_{j-1})   với mọi j in {2, ..., UB}
    - Hard clause (11) — Giới hạn công suất tại mọi thời điểm tau in {0, ..., c - 1}:
          sum_{i=1}^n w_i * A_{i,tau} <= sum_{j=1}^{UB} U_j
      Đưa về vế phải hằng số cho PBEnc.leq bằng phép thế U_j = 1 - ~U_j:
          sum_{i=1}^n w_i * A_{i,tau} + sum_{j=1}^{UB} 1 * (~U_j) <= UB
    - Soft clause (1):
          (~U_j) với trọng số weight = 1 cho mọi j in {1, ..., UB}.
      Khi U_j = 1, mệnh đề mềm (~U_j) bị vi phạm và trả chi phí 1.
      Do đó: Tổng chi phí (cost) của RC2 = sum_{j=1}^{UB} U_j = H = P_peak.
    """
    lb, ub = compute_bounds(inst)
    core_cnf, vm = build_core_feasibility_cnf(inst, amo_encoding=amo_encoding)

    wcnf = WCNF()

    # Đưa toàn bộ mệnh đề cứng của lõi khả thi vào WCNF
    for clause in core_cnf.clauses:
        wcnf.append(clause)

    # Nếu lõi khả thi đã chứa mệnh đề rỗng (vô nghiệm), trả về ngay
    if any(len(c) == 0 for c in core_cnf.clauses):
        return wcnf, vm, lb, ub

    # Khởi tạo biến Unary U_1 .. U_{UB}
    u_lits = [vm.u(j) for j in range(1, ub + 1)]

    # (9) Hard clauses ép cận dưới LB: U_j = 1 với mọi j in {1, ..., LB}
    for j in range(1, min(lb, ub) + 1):
        wcnf.append([vm.u(j)])

    # (10) Hard clauses thứ tự chuỗi Unary: U_j -> U_{j-1} <=> (~U_j v U_{j-1}) với j in {2, ..., UB}
    for j in range(2, ub + 1):
        wcnf.append([-vm.u(j), vm.u(j - 1)])

    # (11) Hard clauses giới hạn công suất tại từng thời điểm tau bằng PBEnc.leq:
    #      sum_{i=1}^n w_i A_{i,tau} + sum_{j=1}^{UB} (~U_j) <= UB
    neg_u_lits = [-lit for lit in u_lits]
    neg_u_weights = [1] * ub
    task_weights = [inst.weights[i] for i in range(1, inst.n + 1)]

    for tau in range(inst.c):
        a_tau_lits = [vm.a(i, tau) for i in range(1, inst.n + 1)]
        pb_lits = a_tau_lits + neg_u_lits
        pb_weights = task_weights + neg_u_weights

        pb_cnf = PBEnc.leq(
            lits=pb_lits,
            weights=pb_weights,
            bound=ub,
            vpool=vm.vpool,
            encoding=pb_encoding,
        )
        for clause in pb_cnf.clauses:
            wcnf.append(clause)

    # (1) Soft clauses: (~U_j) với weight = 1 cho mọi j in {1, ..., UB}
    for j in range(1, ub + 1):
        wcnf.append([-vm.u(j)], weight=1)

    return wcnf, vm, lb, ub


def solve_maxsat_unary(
    inst: Instance,
    amo_encoding: str = "seqcounter",
    pb_encoding: int = DEFAULT_PB_ENCODING,
    solver_name: str = DEFAULT_RC2_ORACLE,
    timeout_sec: Optional[float] = None,
) -> Result:
    """
    Giải bài toán SALB3PM bằng mô hình MaxSAT Unary kết hợp bộ giải RC2 của PySAT.
    Hỗ trợ cả 2 cấu hình AMO:
      - amo_encoding="seqcounter" -> cấu hình "maxsat_unary_seq"
      - amo_encoding="pairwise"   -> cấu hình "maxsat_unary_pw"
    Timeout: dùng RC2.interrupt() + compute(expect_interrupt=True). RC2 là thuật toán
    core-guided (tìm từ cận dưới lên), nên khi bị ngắt sẽ không có nghiệm khả thi trung gian
    -> trả về UNKNOWN (không bao giờ kết luận INFEASIBLE từ timeout).
    """
    t0 = time.perf_counter()
    wcnf, vm, lb, ub = build_maxsat_unary_wcnf(
        inst=inst,
        amo_encoding=amo_encoding,
        pb_encoding=pb_encoding,
    )
    t_build = time.perf_counter() - t0

    short_amo = "seq" if amo_encoding.lower().startswith("seq") else "pw"
    config_name = f"maxsat_unary_{short_amo}"
    total_clauses = len(wcnf.hard) + len(wcnf.soft)

    # Nếu phát hiện mệnh đề rỗng ngay lúc build
    if any(len(c) == 0 for c in wcnf.hard):
        return Result(
            status=STATUS_INFEASIBLE,
            stop_reason="unsat_at_build",
            objective=None,
            lower_bound=lb,
            upper_bound=ub,
            solution=None,
            build_time_sec=t_build,
            solve_time_sec=0.0,
            total_time_sec=time.perf_counter() - t0,
            config_name=config_name,
            num_vars=wcnf.nv,
            num_clauses=total_clauses,
            iterations=1,
        )

    if timeout_sec is not None and (time.perf_counter() - t0) >= timeout_sec:
        return Result(
            status=STATUS_UNKNOWN,
            stop_reason="timeout",
            objective=None,
            lower_bound=lb,
            upper_bound=ub,
            solution=None,
            build_time_sec=t_build,
            solve_time_sec=0.0,
            total_time_sec=time.perf_counter() - t0,
            config_name=config_name,
            num_vars=wcnf.nv,
            num_clauses=total_clauses,
            iterations=1,
        )

    t_solve_start = time.perf_counter()
    with RC2(wcnf, solver=solver_name) as rc2:
        remaining = None if timeout_sec is None else timeout_sec - (time.perf_counter() - t0)
        timer = _arm_timer(rc2, remaining)
        model = rc2.compute(expect_interrupt=True)
        if timer is not None:
            timer.cancel()
        interrupted = bool(getattr(rc2, "interrupted", False)) or (
            timer is not None and timer.fired.is_set()
        )
        rc2_cost = rc2.cost if model is not None else None
    t_solve = time.perf_counter() - t_solve_start
    t_total = time.perf_counter() - t0

    if model is None and interrupted:
        return Result(
            status=STATUS_UNKNOWN,
            stop_reason="timeout",
            objective=None,
            lower_bound=lb,
            upper_bound=ub,
            solution=None,
            build_time_sec=t_build,
            solve_time_sec=t_solve,
            total_time_sec=t_total,
            config_name=config_name,
            num_vars=wcnf.nv,
            num_clauses=total_clauses,
            iterations=1,
        )

    if model is None or rc2_cost is None:
        return Result(
            status=STATUS_INFEASIBLE,
            stop_reason="rc2_unsat",
            objective=None,
            lower_bound=lb,
            upper_bound=ub,
            solution=None,
            build_time_sec=t_build,
            solve_time_sec=t_solve,
            total_time_sec=t_total,
            config_name=config_name,
            num_vars=wcnf.nv,
            num_clauses=total_clauses,
            iterations=1,
        )

    sol = decode_solution(inst, model, vm)

    # Kiểm tra bắt buộc (Mục 5 Kế hoạch): Cost MaxSAT tối ưu phải bằng đỉnh lịch được tính lại
    true_set = {lit for lit in model if lit > 0}
    unary_sum = sum(1 for j in range(1, ub + 1) if vm.u(j) in true_set)
    if rc2_cost != sol.peak_power or unary_sum != sol.peak_power:
        raise AssertionError(
            f"MaxSAT cost consistency check failed: RC2 cost={rc2_cost}, "
            f"sum(U_j)={unary_sum}, recomputed peak={sol.peak_power}"
        )

    return Result(
        status=STATUS_OPTIMAL,
        stop_reason="rc2_optimal",
        objective=sol.peak_power,
        lower_bound=lb,
        upper_bound=ub,
        solution=sol,
        build_time_sec=t_build,
        solve_time_sec=t_solve,
        total_time_sec=t_total,
        config_name=config_name,
        num_vars=wcnf.nv,
        num_clauses=total_clauses,
        iterations=1,
        metadata={
            "rc2_cost": rc2_cost,
            "unary_sum": unary_sum,
            "hard_clauses": len(wcnf.hard),
            "soft_clauses": len(wcnf.soft),
            "pb_encoding": pb_encoding,
            "rc2_oracle": solver_name,
        },
    )


# ==============================================================================
# 5. PHƯƠNG PHÁP 2: SAT LẶP BẰNG PB (ITERATIVE SAT WITH PB CONSTRAINTS)
# ==============================================================================

def solve_iterative_sat_pb(
    inst: Instance,
    amo_encoding: str = "seqcounter",
    pb_encoding: int = DEFAULT_PB_ENCODING,
    solver_name: str = DEFAULT_SAT_SOLVER,
    timeout_sec: Optional[float] = None,
) -> Result:
    """
    Đầu việc 5: Phương pháp SAT lặp bằng PB (Nhóm công thức D — Trang 4 & 5 Kế hoạch).
    Thuật toán hoạt động chính xác theo 5 bước trong kế hoạch:
      1. Tìm lịch khả thi đầu tiên có đỉnh công suất thực tế P. (Nếu UNSAT -> INFEASIBLE).
      2. Nếu P <= LB, dừng ngay và chứng nhận OPTIMAL (do đạt cận dưới hợp lệ).
      3. Ngược lại, ở mỗi vòng lặp: dựng lại solver với Lõi SAT khả thi + ràng buộc giới hạn công suất
         tại mọi thời điểm tau in {0, ..., c-1}:
             sum_{i=1}^n w_i * A_{i,tau} <= P - 1
         bằng PBEnc.leq.
      4. Nếu SAT: cập nhật lịch mới tốt hơn (có đỉnh P_new <= P - 1), gán P = P_new và tiếp tục.
      5. Nếu UNSAT: nghiệm tốt nhất trước đó (đỉnh P) là OPTIMAL.
      * Lưu ý: Dựng lại solver ở mỗi vòng để tránh phức tạp về quản lý cận.
        Timeout (nếu vượt timeout_sec) KHÔNG được coi là UNSAT mà trả về FEASIBLE kèm nghiệm tốt nhất.
    """
    t0 = time.perf_counter()
    lb, ub = compute_bounds(inst)

    short_amo = "seq" if amo_encoding.lower().startswith("seq") else "pw"
    config_name = f"sat_iter_pb_{short_amo}"

    total_build_time = 0.0
    total_solve_time = 0.0
    iterations = 0
    history: List[Dict[str, object]] = []

    best_sol: Optional[Solution] = None
    best_peak: Optional[int] = None
    last_nv = 0
    last_nclauses = 0

    task_weights = [inst.weights[i] for i in range(1, inst.n + 1)]

    # Vòng lặp: vòng đầu (target_bound = None) chỉ kiểm tra khả thi;
    # các vòng sau siết cận target_bound = best_peak - 1
    target_bound: Optional[int] = None

    while True:
        # Kiểm tra ngân sách thời gian trước khi bắt đầu vòng mới
        elapsed = time.perf_counter() - t0
        if timeout_sec is not None and elapsed >= timeout_sec:
            status = STATUS_FEASIBLE if best_sol is not None else STATUS_UNKNOWN
            return Result(
                status=status,
                stop_reason="timeout",
                objective=best_peak,
                lower_bound=lb,
                upper_bound=ub,
                solution=best_sol,
                build_time_sec=total_build_time,
                solve_time_sec=total_solve_time,
                total_time_sec=time.perf_counter() - t0,
                config_name=config_name,
                num_vars=last_nv,
                num_clauses=last_nclauses,
                iterations=iterations,
                metadata={"history": history},
            )

        # Dựng lại mô hình cho vòng hiện tại
        tb0 = time.perf_counter()
        cnf, vm = build_core_feasibility_cnf(inst, amo_encoding=amo_encoding)

        if target_bound is not None and not any(len(c) == 0 for c in cnf.clauses):
            for tau in range(inst.c):
                a_tau_lits = [vm.a(i, tau) for i in range(1, inst.n + 1)]
                pb_cnf = PBEnc.leq(
                    lits=a_tau_lits,
                    weights=task_weights,
                    bound=target_bound,
                    vpool=vm.vpool,
                    encoding=pb_encoding,
                )
                cnf.extend(pb_cnf.clauses)

        tb = time.perf_counter() - tb0
        total_build_time += tb
        last_nv = cnf.nv
        last_nclauses = len(cnf.clauses)

        # Giải công thức SAT của vòng hiện tại
        iterations += 1
        ts0 = time.perf_counter()
        if any(len(c) == 0 for c in cnf.clauses):
            is_sat = False
            model = None
        else:
            with Solver(name=solver_name, bootstrap_with=cnf.clauses) as solver:
                remaining = None if timeout_sec is None else timeout_sec - (time.perf_counter() - t0)
                timer = _arm_timer(solver, remaining)
                is_sat = solver.solve_limited(expect_interrupt=True)
                if timer is not None:
                    timer.cancel()
                model = solver.get_model() if is_sat else None
        ts = time.perf_counter() - ts0
        total_solve_time += ts

        if is_sat is None:
            # Lời gọi SAT bị ngắt do hết thời gian: KHÔNG phải UNSAT -> không chứng nhận tối ưu
            history.append(
                {
                    "iter": iterations,
                    "bound": target_bound,
                    "result": "INTERRUPTED",
                    "build_sec": round(tb, 6),
                    "solve_sec": round(ts, 6),
                }
            )
            return Result(
                status=STATUS_FEASIBLE if best_sol is not None else STATUS_UNKNOWN,
                stop_reason="timeout",
                objective=best_peak,
                lower_bound=lb,
                upper_bound=ub,
                solution=best_sol,
                build_time_sec=total_build_time,
                solve_time_sec=total_solve_time,
                total_time_sec=time.perf_counter() - t0,
                config_name=config_name,
                num_vars=last_nv,
                num_clauses=last_nclauses,
                iterations=iterations,
                metadata={"history": history},
            )

        if not is_sat or model is None:
            # Nếu ngay vòng 1 (chưa ép cận công suất) đã UNSAT -> bài toán vô nghiệm
            if best_sol is None:
                history.append(
                    {
                        "iter": iterations,
                        "bound": target_bound,
                        "result": "UNSAT",
                        "build_sec": round(tb, 6),
                        "solve_sec": round(ts, 6),
                    }
                )
                return Result(
                    status=STATUS_INFEASIBLE,
                    stop_reason="unsat_initial",
                    objective=None,
                    lower_bound=lb,
                    upper_bound=ub,
                    solution=None,
                    build_time_sec=total_build_time,
                    solve_time_sec=total_solve_time,
                    total_time_sec=time.perf_counter() - t0,
                    config_name=config_name,
                    num_vars=last_nv,
                    num_clauses=last_nclauses,
                    iterations=iterations,
                    metadata={"history": history},
                )
            else:
                # UNSAT ở cận P - 1 -> Nghiệm tốt nhất trước đó (đỉnh P) là tối ưu!
                history.append(
                    {
                        "iter": iterations,
                        "bound": target_bound,
                        "result": "UNSAT_PROVED_OPTIMAL",
                        "build_sec": round(tb, 6),
                        "solve_sec": round(ts, 6),
                    }
                )
                return Result(
                    status=STATUS_OPTIMAL,
                    stop_reason="proved_optimal_unsat",
                    objective=best_peak,
                    lower_bound=lb,
                    upper_bound=ub,
                    solution=best_sol,
                    build_time_sec=total_build_time,
                    solve_time_sec=total_solve_time,
                    total_time_sec=time.perf_counter() - t0,
                    config_name=config_name,
                    num_vars=last_nv,
                    num_clauses=last_nclauses,
                    iterations=iterations,
                    metadata={"history": history},
                )

        # Nếu SAT: giải mã lịch mới và cập nhật cận
        sol = decode_solution(inst, model, vm)
        if target_bound is not None and sol.peak_power > target_bound:
            raise AssertionError(
                f"Iterative SAT PB violation: decoded peak {sol.peak_power} > bound {target_bound}"
            )

        best_sol = sol
        best_peak = sol.peak_power
        history.append(
            {
                "iter": iterations,
                "bound": target_bound,
                "result": "SAT",
                "peak": best_peak,
                "build_sec": round(tb, 6),
                "solve_sec": round(ts, 6),
            }
        )

        # Bước 5: Nếu nghiệm đạt cận dưới LB, dừng ngay và kết luận tối ưu
        if best_peak <= lb:
            return Result(
                status=STATUS_OPTIMAL,
                stop_reason="reached_lower_bound",
                objective=best_peak,
                lower_bound=lb,
                upper_bound=ub,
                solution=best_sol,
                build_time_sec=total_build_time,
                solve_time_sec=total_solve_time,
                total_time_sec=time.perf_counter() - t0,
                config_name=config_name,
                num_vars=last_nv,
                num_clauses=last_nclauses,
                iterations=iterations,
                metadata={"history": history},
            )

        # Siết cận cho vòng tiếp theo: P - 1
        target_bound = best_peak - 1


# ==============================================================================
# 6. BỘ VÉT CẠN NHỎ ĐỐI CHỨNG (EXHAUSTIVE ORACLE CHO INSTANCE NHỎ)
# ==============================================================================

def solve_exhaustive_oracle(inst: Instance) -> Tuple[Optional[int], Optional[Solution]]:
    """
    Bộ vét cạn đệ quy độc lập hoàn toàn với SAT/MaxSAT dùng để kiểm chứng tính đúng
    của các phương pháp SAT/MaxSAT trên tập instance nhỏ (n <= 6).
    """
    best_peak: Optional[int] = None
    best_sol: Optional[Solution] = None

    station_assign: Dict[int, int] = {}
    start_assign: Dict[int, int] = {}

    def is_partial_valid(task_idx: int) -> bool:
        s_curr = station_assign[task_idx]
        b_curr = start_assign[task_idx]
        t_curr = inst.durations[task_idx]

        # Kiểm tra không chồng lấn với các tác vụ đã gán trước đó
        for prev in range(1, task_idx):
            if station_assign[prev] == s_curr:
                b_prev = start_assign[prev]
                t_prev = inst.durations[prev]
                if not (b_prev + t_prev <= b_curr or b_curr + t_curr <= b_prev):
                    return False

        # Kiểm tra các ràng buộc tiền thứ tự liên quan đến task_idx
        for u, v in inst.precedences:
            if u == task_idx and v <= task_idx:
                su, sv = station_assign[u], station_assign[v]
                if su > sv:
                    return False
                if su == sv and start_assign[u] + inst.durations[u] > start_assign[v]:
                    return False
            elif v == task_idx and u <= task_idx:
                su, sv = station_assign[u], station_assign[v]
                if su > sv:
                    return False
                if su == sv and start_assign[u] + inst.durations[u] > start_assign[v]:
                    return False
        return True

    def backtrack(task_idx: int) -> None:
        nonlocal best_peak, best_sol
        if task_idx > inst.n:
            profile = [0] * inst.c
            for tau in range(inst.c):
                profile[tau] = sum(
                    inst.weights[i]
                    for i in range(1, inst.n + 1)
                    if start_assign[i] <= tau < start_assign[i] + inst.durations[i]
                )
            peak = max(profile) if profile else 0
            if best_peak is None or peak < best_peak:
                best_peak = peak
                best_sol = Solution(
                    station=dict(station_assign),
                    start_time=dict(start_assign),
                    power_profile=profile,
                    peak_power=peak,
                )
            return

        valid_starts = inst.feasible_start_times(task_idx)
        for s in range(1, inst.m + 1):
            station_assign[task_idx] = s
            for b in valid_starts:
                start_assign[task_idx] = b
                if is_partial_valid(task_idx):
                    backtrack(task_idx + 1)

    if inst.n == 0:
        return 0, Solution({}, {}, [0] * inst.c, 0)

    backtrack(1)
    return best_peak, best_sol
