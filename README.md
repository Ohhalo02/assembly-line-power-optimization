# Tối ưu đỉnh công suất dây chuyền lắp ráp

Dự án nghiên cứu bài toán **Simple Assembly Line Balancing Problem with Power Peak Minimization (SALBP-3PM)**: phân công tác vụ vào các trạm và chọn thời điểm bắt đầu để giảm công suất lớn nhất khi các trạm hoạt động đồng thời.

**Trạng thái đã xác minh:** có bốn baseline TV2 gồm Gurobi MIP, CPLEX MIP, CP-SAT và CPLEX CP Optimizer. Bộ test hiện có đạt 55/55 khi đủ package và kết nối license; gồm hai ví dụ chuẩn objective 9 và 10. Tra cứu điều kiện và giới hạn trong tài liệu demo.

## Đọc code, demo và ôn vấn đáp

| Cần làm gì | Tài liệu |
|---|---|
| Nắm phạm vi đã có/còn thiếu, bảng kiểm kê và cách tiếp nhận | [HANDOFF.md](docs/HANDOFF.md) |
| Đọc theo luồng và hiểu công thức của từng backend | [CODE_GUIDE.md](docs/CODE_GUIDE.md) |
| Ôn 25 câu hỏi có đáp án ngắn, giải thích sâu và bằng chứng | [VIVA_QA.md](docs/VIVA_QA.md) |
| Chuẩn bị môi trường, chạy demo/test và đọc kết quả đã kiểm chứng | [DEMO_AND_TEST.md](docs/DEMO_AND_TEST.md) |
| Tra giao diện bàn giao bốn baseline | [baselines_tv2.md](docs/baselines_tv2.md) |

Bắt đầu bằng ví dụ `EXAMPLE_2` và `CPSATSolver.solve()`. Vai trò TV2 là hướng đã đề xuất; danh tính/tác giả code và mức độ tự thực hiện của mỗi thành viên cần nhóm xác nhận riêng.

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

Kế hoạch toàn nhóm gồm bảy cấu hình, bao gồm hai biến thể AMO của MaxSAT Unary; bảng trên là phạm vi dự kiến. Hiện chỉ ba baseline MIP/CP-SAT đã có code tại đây. MaxSAT Binary, incremental SAT, clause blocking và order encoding nằm ngoài phạm vi hiện thực ban đầu.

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

Các tệp `.gitkeep` chỉ giữ những thư mục rỗng trong Git. Có thư mục không đồng nghĩa module tương ứng đã hiện thực; xem cây code thực tế trong [CODE_GUIDE.md](docs/CODE_GUIDE.md).

## Dữ liệu đối chiếu trên máy

Bộ [SALBP-1 bổ sung công suất seed 2026](../topic9/local_data/salbp1_power_seed2026/README.md) lưu riêng ngoài repository: 268 JSON, công suất nguyên giả lập trong [5,50], giữ nguồn/hash và script tái tạo. Các cấu hình cùng đồ thị dùng chung vector công suất. Một cấu hình có số trạm tối ưu chỉ được ghi bằng khoảng bị bỏ qua.

Đây là pool đối chiếu cục bộ theo yêu cầu, chưa chia 24 main/6 pilot và chưa chạy benchmark. Thư mục `topic9/local_data` bị Git bỏ qua; người clone repo không tự có dữ liệu này. Không tự sao chép, thêm vào Git hay sinh lại công suất cho mỗi lần chạy. Dataset không chứa ngưỡng đỉnh ngẫu nhiên `K/H`; đó là đại lượng do solver tối ưu.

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

Ba baseline hiện dùng OR-Tools, gurobipy, cplex và docplex. Đã kiểm tra trên Python 3.14.4 với các phiên bản được ghi trong [DEMO_AND_TEST.md](docs/DEMO_AND_TEST.md); chưa xác minh cài sạch hoặc mọi phiên bản mà requirements cho phép. Hướng dẫn có lệnh chỉ chạy 10 test CP-SAT và lệnh chạy toàn suite khi đủ dependency/license. Full suite hiện có ba test xử lý lỗi chưa độc lập với dependency thương mại; không coi các skip là kiểm chứng native thành công.

PySAT/PB/RC2 và cnsplots thuộc các phần dự kiến tiếp theo. Danh sách thư viện hoặc mẫu thư mục hiện có không phải bằng chứng tính năng đó đã được viết.

Gurobi và CPLEX cần license phù hợp. CPLEX CP cần executable của IBM CP Optimizer; cài package `docplex` chưa đủ để chạy solver. Không đưa file license, khóa truy cập hoặc thông tin xác thực vào repository.

## Tài liệu tham khảo

- Zheng et al. (2024), [Optimizing Power Peaks in Simple Assembly Line Balancing Through Maximum Satisfiability](https://doi.org/10.1109/ICTAI62512.2024.00060).
- Py et al. (2024), [Application of SAT to the Simple Assembly Line Balancing Problem with Power Peak Minimization](https://hal.science/hal-04778733v1).
- Kieu et al. (2025), [Compact SAT Encoding for Power Peak Minimization](https://arxiv.org/abs/2512.11435).
- [SALBP benchmark data sets](https://assembly-line-balancing.de/salbp/benchmark-data-sets-1993/).

Các mô hình và kỹ thuật kế thừa sẽ được trích dẫn trong báo cáo. Nội dung đóng góp của nhóm là hiện thực, kiểm chứng và thực nghiệm tái lập.
