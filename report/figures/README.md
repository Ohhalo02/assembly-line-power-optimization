Figures for the SALBP-3PM BTL2 report, generated with `scripts/generate_report_figures.py` using `cnsplots`:

- `schedule.pdf` / `schedule.png`: Illustrative SALBP-3PM schedule ($n=4, m=3, c=5, P^*=10$).
- `power_profile.pdf` / `power_profile.png`: Illustrative cumulative power profile $W(\tau) = [8, 8, 10, 10, 10]$.
- `amo_clauses.pdf` / `amo_clauses.png`: Exactly-One (EXO) assignment clause scaling across four PySAT AMO encodings (`Pairwise`, `Bitwise`, `Ladder`, `SeqCounter`) on the 6 pilot instances.
- `amo_aux_vars.pdf` / `amo_aux_vars.png`: Auxiliary AMO variable scaling across `Bitwise`, `Ladder`, and `SeqCounter` (`Pairwise` uses 0 auxiliary variables).
- `ablation_cactus.pdf` / `ablation_cactus.png`: Log-scale cactus plot comparing the four SAT ablation configurations (`sat_order_inc`, `sat_order_non_inc`, `sat_order_no_win`, `sat_iter_pb_seq`) on in-process solving time (`total_time_sec`) across the 24 main instances (180s limit).
- `main_status_counts.pdf` / `main_status_counts.png`: Solver termination outcome distribution across the 24 main benchmark instances for all 8 configurations (180s time limit).
- `main_cactus.pdf` / `main_cactus.png`: Log-scale cactus plot of solved `OPTIMAL` instances ($x \in [1, 15]$) vs. in-process solving time (`total_time_sec`) across the 24 main instances (180s limit).
- `peak_shaving_profile.pdf` / `peak_shaving_profile.png`: Before vs. after peak-shaving power profile on `mitchell_c14_m8` ($279 \to 243$, $-12.9\%$, $LB=233$).
- `peak_shaving_convergence.pdf` / `peak_shaving_convergence.png`: 10-iteration Iterative PB SAT bound convergence on `mitchell_c14_m8` (9 feasible steps $279 \to 243$ plus 1 UNSAT proof at $K=242$).
