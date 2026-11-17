# Tối ưu đỉnh công suất dây chuyền lắp ráp

Dự án nghiên cứu bài toán **Simple Assembly Line Balancing Problem with Power Peak Minimization (SALBP-3PM)**: phân công tác vụ vào các trạm và chọn thời điểm bắt đầu để giảm công suất lớn nhất khi các trạm hoạt động đồng thời.

**Trạng thái:** branch TV1 có lõi SAT, MaxSAT Unary (hai AMO) và SAT lặp PB. Phần TV3 đã bổ sung validator độc lập, bộ vét cạn cho instance nhỏ, 10 instance kiểm chứng và script runner/thực nghiệm. Bốn baseline và bộ benchmark chính chưa được tích hợp; kết quả kiểm chứng không phải kết quả benchmark chính.

Hướng dẫn chạy phần TV3: [Validator, kiểm chứng và thực nghiệm](docs/tv3-verification-and-experiments.md).

## Bài toán

Cho trước số tác vụ, số trạm, chu kỳ, thời lượng và công suất của từng tác vụ, cùng các quan hệ tiền thứ tự. Cần chọn một trạm và một thời điểm bắt đầu cho mỗi tác vụ sao cho:

- Tác vụ chạy liên tục và hoàn thành trong chu kỳ.
- Hai tác vụ trên cùng trạm không chồng lấn.
- Tác vụ trước nằm ở trạm có số thứ tự nhỏ hơn, hoặc nếu cùng trạm thì phải kết thúc trước khi tác vụ sau bắt đầu.
- Đỉnh công suất trên toàn bộ dây chuyền được tối thiểu hóa.

Tiền thứ tự không áp đặt thứ tự thời gian toàn cục giữa các tác vụ ở hai trạm khác nhau. Các trạm có thể xử lý đồng thời những sản phẩm khác nhau.

Khoảng hoạt động của tác vụ là `[b, b+t)`: thời điểm bắt đầu được tính, thời điểm kết thúc không được tính. Tổng năng lượng của các tác vụ cố định; mục tiêu của dự án là giảm **đỉnh công suất**.

## Phạm vi triển khai

| Nhóm phương pháp | Nội dung dự kiến |
|---|---|
| MaxSAT Unary | Mô hình Boolean, PB encoding, tối ưu bằng RC2; so sánh AMO Pairwise và Sequential Counter |
| SAT lặp PB | Tìm lịch khả thi, siết cận công suất và kiểm tra khả thi bằng SAT |
| MIP | Cùng mô hình time-indexed cho Gurobi và CPLEX MIP |
| CP | Mô hình interval cho OR-Tools CP-SAT và IBM CPLEX CP Optimizer |
| Kiểm chứng | Validator độc lập và vét cạn trên các instance rất nhỏ |
| Thực nghiệm | Dữ liệu tái lập, raw log, metadata, bảng và biểu đồ cnsplots |

Tổng cộng bảy cấu hình, bao gồm hai biến thể AMO của MaxSAT Unary. MaxSAT Binary, incremental SAT, clause blocking và order encoding nằm ngoài phạm vi hiện thực ban đầu.

## Cấu trúc thư mục

```text
assembly-line-power-optimization/
├── README.md
├── requirements.txt
├── .gitignore
├── docs/
├── src/
│   └── salbpm/
├── tests/
├── data/
│   └── raw/
├── instances/
│   ├── verification/
│   ├── pilot/
│   └── main/
├── results/
├── report/
│   └── figures/
├── slides/
└── scripts/
```

| Thư mục | Mục đích |
|---|---|
| `docs/` | Đặc tả bài toán, công thức, môi trường và ghi chú kỹ thuật |
| `src/salbpm/` | Các mô hình, giao diện dữ liệu, decoder, validator và runner khi được triển khai |
| `tests/` | Kiểm tra mô hình, lịch, objective và trạng thái solver |
| `data/raw/` | Dữ liệu gốc và thông tin nguồn |
| `instances/verification/` | Ví dụ chuẩn và dữ liệu rất nhỏ để kiểm chứng |
| `instances/pilot/` | Dữ liệu chạy thử trước khi chốt cấu hình |
| `instances/main/` | Bộ dữ liệu thực nghiệm chính |
| `results/` | Raw log, CSV/JSON, metadata và số liệu tổng hợp theo lượt chạy |
| `report/` | Source báo cáo và tài liệu phục vụ báo cáo |
| `report/figures/` | Hình sử dụng trong báo cáo |
| `slides/` | Slide thuyết trình và tài liệu trình bày |
| `scripts/` | Các tiện ích chuẩn bị dữ liệu, thực nghiệm và tạo hình khi cần |

Các tệp `.gitkeep` chỉ giữ những thư mục rỗng trong Git.

## Phân công nhóm

| Thành viên | Trách nhiệm chính |
|---|---|
| TV1 | Lõi SAT, decoder, MaxSAT Unary, SAT lặp PB và hai cấu hình AMO |
| TV2 | Môi trường và license; Gurobi MIP, CPLEX MIP, CP-SAT; review mô hình CPLEX CP |
| TV3 | Validator, dữ liệu, runner, thực nghiệm và biểu đồ; CPLEX CP với TV2 review; tổng hợp báo cáo và slide |

Mỗi thành viên viết phần báo cáo thuộc công việc mình phụ trách. Cả nhóm cùng kiểm tra ngữ nghĩa bài toán, tính đúng của mô hình và kết quả.

## Quy ước kiểm chứng và thực nghiệm

- Tác vụ và trạm đánh số từ 1; thời gian bắt đầu từ 0.
- Validator tự tính lại tính hợp lệ và profile công suất từ lịch được giải mã.
- Validator xác nhận tính hợp lệ và objective; chứng nhận tối ưu phải đến từ solver, UNSAT ở cận tốt hơn hoặc lịch đạt một cận dưới hợp lệ.
- Phân biệt OPTIMAL, FEASIBLE, INFEASIBLE, UNKNOWN và ERROR. Thiếu phụ thuộc, executable hoặc license được ghi riêng.
- Timeout không được xem là UNSAT hoặc bằng chứng vô nghiệm.
- Lưu dữ liệu đầu vào, seed, cấu hình, phiên bản solver, thời gian, bound và raw log để có thể tái lập.
- So sánh các phương pháp trên cùng dữ liệu, máy và giới hạn thời gian.

## Môi trường dự kiến

Python, PySAT với hỗ trợ PB/RC2, OR-Tools, gurobipy, cplex, docplex và cnsplots. Hướng dẫn cài đặt và chạy sẽ được bổ sung khi các module được triển khai và kiểm tra.

Gurobi và CPLEX cần license phù hợp. CPLEX CP cần executable của IBM CP Optimizer; cài package `docplex` chưa đủ để chạy solver. Không đưa file license, khóa truy cập hoặc thông tin xác thực vào repository.

## Tài liệu tham khảo

- Zheng et al. (2024), [Optimizing Power Peaks in Simple Assembly Line Balancing Through Maximum Satisfiability](https://doi.org/10.1109/ICTAI62512.2024.00060).
- Py et al. (2024), [Application of SAT to the Simple Assembly Line Balancing Problem with Power Peak Minimization](https://hal.science/hal-04778733v1).
- Kieu et al. (2025), [Compact SAT Encoding for Power Peak Minimization](https://arxiv.org/abs/2512.11435).
- [SALBP benchmark data sets](https://assembly-line-balancing.de/salbp/benchmark-data-sets-1993/).

Các mô hình và kỹ thuật kế thừa sẽ được trích dẫn trong báo cáo. Nội dung đóng góp của nhóm là hiện thực, kiểm chứng và thực nghiệm tái lập.
