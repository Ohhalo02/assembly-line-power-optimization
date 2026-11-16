"""
Module: test_sat_verification.py
Owner: TV1
Purpose:
Kiểm chứng toàn diện (Verification Suite) cho toàn bộ Phần 1 của TV1 theo đúng yêu cầu nghiệm thu
trong 2 bản Kế hoạch BTL2 và 2 bài báo gốc (Zheng et al. 2024 & Py et al. 2024):
1. Kiểm tra 2 ví dụ chuẩn trong bài báo & kế hoạch:
   - Ví dụ chuẩn 1 (Py et al. 2024 & Kế hoạch trang 1-4): n=4, m=3, c=5, t=(5,2,3,3), w=(4,4,2,4),
     P={(1,2),(2,3),(3,4)} -> LB=10, UB=12, OPT=10.
   - Ví dụ chuẩn 2 (Zheng et al. 2024, Fig. 1): n=4, m=3, c=5, t=(3,2,2,5), w=(4,3,4,2),
     P={(1,2),(1,3),(2,4),(3,4)} -> OPT=9.
2. Kiểm tra tập 10 instance nhỏ (n <= 5, c <= 6, m <= 3, bao gồm cả các trường hợp vô nghiệm INFEASIBLE)
   và đối chiếu khớp tuyệt đối giữa:
   - MaxSAT Unary + Sequential Counter
   - MaxSAT Unary + Pairwise
   - SAT lặp PB (Iterative SAT PB)
   - Bộ vét cạn độc lập (Exhaustive Oracle)
3. Kiểm tra các điều kiện bắt buộc của Validator (Mục 5 Kế hoạch):
   - Hai tác vụ cùng trạm chồng lấn phải bị loại.
   - Tiền thứ tự cùng trạm bị đảo phải bị loại.
   - Tiền thứ tự khác trạm bị đảo (s_i > s_j) phải bị loại.
   - Hai tác vụ khác trạm cùng bắt đầu ở 0 có thể hợp lệ.
   - Tác vụ kết thúc quá chu kỳ phải bị loại.
   - Cost MaxSAT tối ưu phải bằng đỉnh lịch được tính lại.
"""

import os
import sys
from typing import List

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

# Đảm bảo import được module sat bất kể chạy từ thư mục gốc, thư mục tests hay dưới dạng package
_repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
_src_salbpm = os.path.join(_repo_root, "src", "salbpm")
_src = os.path.join(_repo_root, "src")
for _p in [_src_salbpm, _src, _repo_root]:
    if _p not in sys.path:
        sys.path.insert(0, _p)

try:
    from salbpm.sat import (
        STATUS_INFEASIBLE,
        STATUS_OPTIMAL,
        Instance,
        Solution,
        compute_bounds,
        solve_exhaustive_oracle,
        solve_feasibility_sat,
        solve_iterative_sat_pb,
        solve_maxsat_unary,
        validate_solution,
    )
except ImportError:
    from sat import (
        STATUS_INFEASIBLE,
        STATUS_OPTIMAL,
        Instance,
        Solution,
        compute_bounds,
        solve_exhaustive_oracle,
        solve_feasibility_sat,
        solve_iterative_sat_pb,
        solve_maxsat_unary,
        validate_solution,
    )


def build_verification_suite() -> List[Instance]:
    """
    Khởi tạo tập 10 instance kiểm chứng chuẩn (gồm 2 ví dụ chuẩn từ 2 bài báo + 8 instance nhỏ n<=5, c<=6, m<=3).
    """
    instances = [
        # 1. Ví dụ chuẩn 1 (Kế hoạch BTL2 trang 1 & Py et al. 2024 Example 2): OPT = 10
        Instance(
            n=4,
            m=3,
            c=5,
            durations=[5, 2, 3, 3],
            weights=[4, 4, 2, 4],
            precedences=[(1, 2), (2, 3), (3, 4)],
            name="StdEx1_Py2024_OPT10",
        ),
        # 2. Ví dụ chuẩn 2 (Zheng et al. 2024 Fig. 1): OPT = 9
        Instance(
            n=4,
            m=3,
            c=5,
            durations=[3, 2, 2, 5],
            weights=[4, 3, 4, 2],
            precedences=[(1, 2), (1, 3), (2, 4), (3, 4)],
            name="StdEx2_Zheng2024_OPT9",
        ),
        # 3. Instance nhỏ 3: Dịch chuyển cửa sổ thời gian giảm đỉnh trên 2 trạm
        Instance(
            n=4,
            m=2,
            c=6,
            durations=[3, 3, 2, 2],
            weights=[5, 4, 6, 3],
            precedences=[(1, 2), (3, 4)],
            name="Small3_ShiftPeak",
        ),
        # 4. Instance nhỏ 4: Chuỗi tiền thứ tự tuyến tính chặt trên 2 trạm
        Instance(
            n=4,
            m=2,
            c=5,
            durations=[2, 2, 2, 3],
            weights=[3, 7, 4, 5],
            precedences=[(1, 2), (2, 3), (3, 4)],
            name="Small4_Chain2Stations",
        ),
        # 5. Instance nhỏ 5: Đồ thị phân nhánh (Fork-Join) với 5 tác vụ, 3 trạm
        Instance(
            n=5,
            m=3,
            c=6,
            durations=[2, 3, 2, 2, 3],
            weights=[6, 5, 4, 7, 3],
            precedences=[(1, 2), (1, 3), (2, 5), (3, 5), (4, 5)],
            name="Small5_ForkJoin5Tasks",
        ),
        # 6. Instance nhỏ 6: Tất cả tác vụ độc lập (kiểm tra khả năng né đỉnh bằng thời gian chờ)
        Instance(
            n=4,
            m=3,
            c=6,
            durations=[2, 2, 2, 2],
            weights=[8, 7, 6, 5],
            precedences=[],
            name="Small6_NoPrecedence",
        ),
        # 7. Instance nhỏ 7: Một trạm duy nhất (m=1) -> mọi tác vụ phải nối tiếp không chồng lấn
        Instance(
            n=3,
            m=1,
            c=6,
            durations=[2, 2, 2],
            weights=[5, 9, 4],
            precedences=[(1, 2), (2, 3)],
            name="Small7_SingleStation",
        ),
        # 8. Instance nhỏ 8: 5 tác vụ trên 2 trạm, tối ưu đòi hỏi chờ (idle time) đầu chu kỳ
        Instance(
            n=5,
            m=2,
            c=6,
            durations=[2, 2, 2, 3, 2],
            weights=[9, 8, 3, 7, 4],
            precedences=[(1, 3), (2, 5)],
            name="Small8_IdleTimeOpt",
        ),
        # 9. Instance nhỏ 9 (VÔ NGHIỆM 1): Tổng thời lượng vượt quá tổng dung lượng m * c
        Instance(
            n=4,
            m=2,
            c=4,
            durations=[3, 3, 2, 2],
            weights=[4, 5, 3, 6],
            precedences=[(1, 2), (2, 3), (3, 4)],
            name="Small9_Infeasible_Capacity",
        ),
        # 10. Instance nhỏ 10 (VÔ NGHIỆM 2): Một tác vụ có thời lượng t_i > chu kỳ c
        Instance(
            n=3,
            m=2,
            c=4,
            durations=[2, 5, 2],
            weights=[3, 6, 4],
            precedences=[(1, 2)],
            name="Small10_Infeasible_DurationExceedsCycle",
        ),
    ]
    return instances


def test_mandatory_validator_rules() -> None:
    """Kiểm tra 5 quy tắc bắt buộc của Validator theo Mục 5 (Trang 9 Kế hoạch)."""
    print("=" * 88)
    print("PHẦN A: KIỂM TRA CÁC QUY TẮC BẮT BUỘC CỦA VALIDATOR & DECODER (MỤC 5 KẾ HOẠCH)")
    print("=" * 88)

    std1 = build_verification_suite()[0]  # m=3, c=5, t=(5,2,3,3), w=(4,4,2,4), 1<2<3<4

    # 1. Lịch hợp lệ chuẩn trong Kế hoạch (Trang 2):
    #    Task 1: trạm 1, b=0; Task 2: trạm 2, b=0; Task 3: trạm 2, b=2; Task 4: trạm 3, b=2 -> Đỉnh 10
    valid_sol = Solution(
        station={1: 1, 2: 2, 3: 2, 4: 3},
        start_time={1: 0, 2: 0, 3: 2, 4: 2},
        power_profile=[8, 8, 10, 10, 10],
        peak_power=10,
    )
    ok, errs = validate_solution(std1, valid_sol)
    assert ok, f"Valid schedule rejected: {errs}"
    print("[PASS] 1. Hai tác vụ khác trạm (Task 1 & 2) cùng bắt đầu ở 0 được xác nhận HỢP LỆ (Peak=10).")

    # 2. Hai tác vụ cùng trạm chồng lấn phải bị loại (Task 2 [0,2) và Task 3 [1,4) trên trạm 2)
    overlap_sol = Solution(
        station={1: 1, 2: 2, 3: 2, 4: 3},
        start_time={1: 0, 2: 0, 3: 1, 4: 2},
        power_profile=[8, 10, 10, 10, 8],
        peak_power=10,
    )
    ok, errs = validate_solution(std1, overlap_sol)
    assert not ok and any("Overlap" in e for e in errs), "Overlapping schedule was not rejected!"
    print(f"[PASS] 2. Hai tác vụ cùng trạm chồng lấn bị loại chính xác: {errs[0]}")

    # 3. Tiền thứ tự cùng trạm bị đảo phải bị loại (Task 2 < Task 3 cùng trạm 2 nhưng Task 3 chạy ở [0,3), Task 2 ở [3,5))
    rev_same_station_sol = Solution(
        station={1: 1, 2: 2, 3: 2, 4: 3},
        start_time={1: 0, 2: 3, 3: 0, 4: 2},
        power_profile=[6, 6, 10, 12, 12],
        peak_power=12,
    )
    ok, errs = validate_solution(std1, rev_same_station_sol)
    assert not ok and any("Precedence" in e for e in errs), "Reversed same-station precedence not rejected!"
    print(f"[PASS] 3. Tiền thứ tự cùng trạm bị đảo bị loại chính xác: {errs[0]}")

    # 4. Tiền thứ tự khác trạm bị đảo (s_2 = 3 > s_3 = 2 với 2 < 3) phải bị loại
    rev_diff_station_sol = Solution(
        station={1: 1, 2: 3, 3: 2, 4: 3},
        start_time={1: 0, 2: 0, 3: 0, 4: 2},
        power_profile=[10, 10, 10, 8, 8],
        peak_power=10,
    )
    ok, errs = validate_solution(std1, rev_diff_station_sol)
    assert not ok and any("across stations" in e for e in errs), "Reversed cross-station precedence not rejected!"
    print(f"[PASS] 4. Tiền thứ tự khác trạm bị đảo (s_i > s_j) bị loại chính xác: {errs[0]}")

    # 5. Tác vụ kết thúc quá chu kỳ phải bị loại (Task 4 có t_4 = 3 nhưng bắt đầu tại b_4 = 3 -> kết thúc tại 6 > c=5)
    exceed_cycle_sol = Solution(
        station={1: 1, 2: 2, 3: 2, 4: 3},
        start_time={1: 0, 2: 0, 3: 2, 4: 3},
        power_profile=[8, 8, 6, 10, 10],
        peak_power=10,
    )
    ok, errs = validate_solution(std1, exceed_cycle_sol)
    assert not ok and any("cycle time" in e for e in errs), "Exceeding cycle time was not rejected!"
    print(f"[PASS] 5. Tác vụ kết thúc quá chu kỳ bị loại chính xác: {errs[0]}\n")


def run_benchmark_verification() -> None:
    """Chạy toàn bộ các phương pháp của TV1 trên 10 instance kiểm chứng và đối chiếu với Vét cạn."""
    print("=" * 88)
    print("PHẦN B: KIỂM CHỨNG 4 CẤU HÌNH CỦA TV1 TRÊN 10 INSTANCE & ĐỐI CHIẾU VÉT CẠN (ORACLE)")
    print("=" * 88)

    instances = build_verification_suite()

    header = (
        f"{'Instance Name':<38} | {'LB/UB':<7} | {'Oracle':<6} | "
        f"{'MaxSAT-Seq (V/C)':<18} | {'MaxSAT-PW (V/C)':<18} | {'IterSAT-PB (It)':<15}"
    )
    print(header)
    print("-" * len(header))

    for inst in instances:
        lb, ub = compute_bounds(inst)
        oracle_opt, _ = solve_exhaustive_oracle(inst)

        # 1. Core SAT Feasibility
        res_feas = solve_feasibility_sat(inst, amo_encoding="seqcounter")
        if res_feas.solution is not None:
            ok, errs = validate_solution(inst, res_feas.solution)
            assert ok, f"[{inst.name}] Feasibility SAT produced invalid schedule: {errs}"

        # 2. MaxSAT Unary - Sequential Counter
        res_ms_seq = solve_maxsat_unary(inst, amo_encoding="seqcounter")
        if res_ms_seq.solution is not None:
            ok, errs = validate_solution(inst, res_ms_seq.solution)
            assert ok, f"[{inst.name}] MaxSAT-Seq produced invalid schedule: {errs}"

        # 3. MaxSAT Unary - Pairwise
        res_ms_pw = solve_maxsat_unary(inst, amo_encoding="pairwise")
        if res_ms_pw.solution is not None:
            ok, errs = validate_solution(inst, res_ms_pw.solution)
            assert ok, f"[{inst.name}] MaxSAT-PW produced invalid schedule: {errs}"

        # 4. Iterative SAT PB (Sequential Counter)
        res_iter_pb = solve_iterative_sat_pb(inst, amo_encoding="seqcounter")
        if res_iter_pb.solution is not None:
            ok, errs = validate_solution(inst, res_iter_pb.solution)
            assert ok, f"[{inst.name}] IterSAT-PB produced invalid schedule: {errs}"

        # Kiểm chứng đồng nhất kết quả tối ưu với Oracle vét cạn
        if oracle_opt is None:
            assert res_feas.status == STATUS_INFEASIBLE
            assert res_ms_seq.status == STATUS_INFEASIBLE
            assert res_ms_pw.status == STATUS_INFEASIBLE
            assert res_iter_pb.status == STATUS_INFEASIBLE
            oracle_str = "UNSAT"
            ms_seq_str = f"UNSAT ({res_ms_seq.num_vars}/{res_ms_seq.num_clauses})"
            ms_pw_str = f"UNSAT ({res_ms_pw.num_vars}/{res_ms_pw.num_clauses})"
            iter_str = f"UNSAT (it={res_iter_pb.iterations})"
        else:
            assert res_ms_seq.status == STATUS_OPTIMAL and res_ms_seq.objective == oracle_opt, (
                f"[{inst.name}] MaxSAT-Seq mismatch: got {res_ms_seq.objective}, oracle={oracle_opt}"
            )
            assert res_ms_pw.status == STATUS_OPTIMAL and res_ms_pw.objective == oracle_opt, (
                f"[{inst.name}] MaxSAT-PW mismatch: got {res_ms_pw.objective}, oracle={oracle_opt}"
            )
            assert res_iter_pb.status == STATUS_OPTIMAL and res_iter_pb.objective == oracle_opt, (
                f"[{inst.name}] IterSAT-PB mismatch: got {res_iter_pb.objective}, oracle={oracle_opt}"
            )
            oracle_str = f"OPT={oracle_opt}"
            ms_seq_str = f"{res_ms_seq.objective} ({res_ms_seq.num_vars}/{res_ms_seq.num_clauses})"
            ms_pw_str = f"{res_ms_pw.objective} ({res_ms_pw.num_vars}/{res_ms_pw.num_clauses})"
            iter_str = f"{res_iter_pb.objective} (it={res_iter_pb.iterations})"

        print(
            f"{inst.name:<38} | {f'{lb}/{ub}':<7} | {oracle_str:<6} | "
            f"{ms_seq_str:<18} | {ms_pw_str:<18} | {iter_str:<15}"
        )

    print("-" * len(header))
    print("[PASS] Tất cả 10 instance kiểm chứng đều khớp tuyệt đối giữa MaxSAT-Seq, MaxSAT-PW, SAT lặp PB và Vét cạn!\n")

    # In chi tiết lịch tối ưu của 2 ví dụ chuẩn
    print("=" * 88)
    print("PHẦN C: CHI TIẾT NGHIỆM TỐI ƯU CỦA 2 VÍ DỤ CHUẨN TRONG BÀI BÁO & KẾ HOẠCH")
    print("=" * 88)
    for idx in [0, 1]:
        inst = instances[idx]
        res_ms = solve_maxsat_unary(inst, amo_encoding="seqcounter")
        res_it = solve_iterative_sat_pb(inst, amo_encoding="seqcounter")
        sol = res_ms.solution
        assert sol is not None
        print(f"--- {inst.name} (n={inst.n}, m={inst.m}, c={inst.c}) ---")
        print(f"  + Cận dưới LB = {res_ms.lower_bound}, Cận trên UB = {res_ms.upper_bound}")
        print(f"  + Đỉnh tối ưu (MaxSAT Unary RC2 cost = {res_ms.metadata['rc2_cost']}): P_peak = {sol.peak_power}")
        print(f"  + Lịch phân công (Task i -> Trạm s_i, Thời gian [b_i, b_i + t_i), Công suất w_i):")
        for i in range(1, inst.n + 1):
            s_i = sol.station[i]
            b_i = sol.start_time[i]
            t_i = inst.durations[i]
            w_i = inst.weights[i]
            print(f"      Task {i}: Trạm {s_i}, chạy [{b_i}, {b_i + t_i}), w_{i} = {w_i}")
        print(f"  + Profile công suất theo từng mốc thời gian tau=0..{inst.c-1}: {sol.power_profile}")
        print(f"  + Lịch sử hội tụ của SAT lặp PB ({res_it.stop_reason}): {res_it.metadata['history']}\n")


def test_encoding_size_formulas() -> None:
    """
    Kiểm tra công thức giải tích về số biến/mệnh đề của từng nhóm trong Lõi SAT (cấu hình Pairwise)
    khớp đúng với số đếm thực tế của mã nguồn. Đây là căn cứ cho bảng kích thước mã hóa trong báo cáo.
    """
    from math import comb
    from sat import build_core_feasibility_cnf

    print("=" * 88)
    print("PHẦN D: KIỂM TRA CÔNG THỨC KÍCH THƯỚC MÃ HÓA THEO TỪNG NHÓM MỆNH ĐỀ (PAIRWISE vs SEQ)")
    print("=" * 88)
    print(f"{'Instance':<26} | {'cfg':<4} | {'prim':>5} | {'auxC':>5} | {'assign':>6} | {'link':>5} | "
          f"{'overlap':>7} | {'precSt':>6} | {'precT':>6} | {'total':>6}")
    for inst in build_verification_suite()[:8]:
        n, m, c = inst.n, inst.m, inst.c
        T = {i: len(inst.feasible_start_times(i)) for i in range(1, n + 1)}
        exp_prim = n * m + sum(T.values()) + n * c
        exp_assign_pw = sum(2 + comb(m, 2) + comb(T[i], 2) for i in range(1, n + 1))
        exp_link = sum(T[i] * inst.durations[i] + c for i in range(1, n + 1))
        exp_overlap = comb(n, 2) * m * c
        exp_prec_st = len(inst.precedences) * comb(m, 2)
        exp_prec_t = 0
        for i, j in inst.precedences:
            cnt = sum(1 for u in inst.feasible_start_times(i) for v in inst.feasible_start_times(j)
                      if v < u + inst.durations[i])
            exp_prec_t += m * cnt
        for amo in ("pairwise", "seqcounter"):
            cnf, vm = build_core_feasibility_cnf(inst, amo_encoding=amo)
            st = vm.component_clauses
            assert vm.num_primary_vars == exp_prim
            assert st["link"] == exp_link and st["overlap"] == exp_overlap
            assert st["prec_station"] == exp_prec_st and st["prec_time"] == exp_prec_t
            if amo == "pairwise":
                assert st["assign"] == exp_assign_pw, (inst.name, st["assign"], exp_assign_pw)
                assert vm.num_aux_card_vars == 0
            assert sum(st.values()) == len(cnf.clauses)
            print(f"{inst.name:<26} | {amo[:4]:<4} | {vm.num_primary_vars:>5} | {vm.num_aux_card_vars:>5} | "
                  f"{st['assign']:>6} | {st['link']:>5} | {st['overlap']:>7} | {st['prec_station']:>6} | "
                  f"{st['prec_time']:>6} | {len(cnf.clauses):>6}")
    print("[PASS] Số biến chính và số mệnh đề link/overlap/precSt/precT khớp công thức giải tích; "
          "assign(Pairwise) = sum_i [2 + C(m,2) + C(|T_i|,2)].\n")


def test_timeout_semantics() -> None:
    """Timeout không bao giờ được chuyển thành INFEASIBLE hoặc OPTIMAL-do-UNSAT."""
    print("=" * 88)
    print("PHẦN E: KIỂM TRA NGỮ NGHĨA TIMEOUT")
    print("=" * 88)
    inst = build_verification_suite()[4]
    for fn in (solve_iterative_sat_pb, solve_maxsat_unary):
        res = fn(inst, timeout_sec=1e-6)
        if res.stop_reason == "timeout":
            assert res.status in ("FEASIBLE", "UNKNOWN"), res.status
        print(f"[PASS] {fn.__name__}: status={res.status}, stop_reason={res.stop_reason}")
    print()


if __name__ == "__main__":
    test_mandatory_validator_rules()
    run_benchmark_verification()
    test_encoding_size_formulas()
    test_timeout_semantics()
