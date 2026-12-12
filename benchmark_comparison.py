"""
================================================================================
ALGORITHM BENCHMARK & COMPARATIVE EVALUATION
Classical Monte Carlo vs Quantum Amplitude Estimation (IQAE & MLAE)
================================================================================
Context: Semiconductor Wafer Yield & Transistor Leakage Modeling
Dataset: 35,000 Synthetic Dies (300 mm wafer, 28nm HKMG Node)
================================================================================
"""

import json
import time
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

# ==============================================================================
# 1. LOAD DATASET & ESTABLISH GROUND TRUTH
# ==============================================================================
CSV_PATH = Path('synthetic_wafer_data.csv')
if not CSV_PATH.exists():
    CSV_PATH = Path('../synthetic_wafer_data.csv')

df = pd.read_csv(CSV_PATH)
TOTAL_POPULATION = len(df)
TRUE_YIELD = float(df['Yield_Pass'].mean())
TRUE_FAILURE_RATE = 1.0 - TRUE_YIELD

print(f"Dataset Size:           {TOTAL_POPULATION:,} dies")
print(f"True Empirical Yield:   {TRUE_YIELD * 100:.3f}% ({df['Yield_Pass'].sum():,} passing dies)")
print(f"True Failure Rate:      {TRUE_FAILURE_RATE * 100:.3f}% ({TOTAL_POPULATION - df['Yield_Pass'].sum():,} failing dies)")

# ==============================================================================
# 2. CLASSICAL MONTE CARLO ON 35,000-DIE POPULATION
# ==============================================================================
SAMPLE_BUDGETS = [50, 100, 250, 500, 1000, 2500, 5000, 10000]
N_TRIALS = 300

benchmark_data = {
    'sample_budgets': SAMPLE_BUDGETS,
    'methods': {
        'Classical Monte Carlo (MC)': {'rmse': [], 'mean_ci_width': [], 'mean_time_ms': []},
    }
}

print("\nRunning repeated Classical Monte Carlo empirical trials across sample budgets...")
for N in SAMPLE_BUDGETS:
    mc_estimates = []

    t0_mc = time.perf_counter()
    for seed in range(N_TRIALS):
        rng = np.random.RandomState(seed + 42)
        idx_mc = rng.choice(TOTAL_POPULATION, size=N, replace=False)
        mc_estimates.append(df['Yield_Pass'].iloc[idx_mc].mean())
    t_mc = (time.perf_counter() - t0_mc) / N_TRIALS

    mc_arr = np.array(mc_estimates)
    mc_rmse = float(np.sqrt(np.mean((mc_arr - TRUE_YIELD) ** 2)))
    mc_ci = 1.96 * np.std(mc_arr)

    benchmark_data['methods']['Classical Monte Carlo (MC)']['rmse'].append(mc_rmse)
    benchmark_data['methods']['Classical Monte Carlo (MC)']['mean_ci_width'].append(float(mc_ci * 2))
    benchmark_data['methods']['Classical Monte Carlo (MC)']['mean_time_ms'].append(float(t_mc * 1000))

    print(f"N = {N:5d} | Classical MC RMSE: {mc_rmse*100:6.3f}% | 95% CI Width: {mc_ci*200:6.3f}%")

# ==============================================================================
# 3. QUANTUM (IQAE & MLAE) VS CLASSICAL MONTE CARLO WORKBENCH METRICS
# ==============================================================================
qlarity_summary_path = Path('qlarity-yield/evidence/benchmark-summary.json')
if not qlarity_summary_path.exists():
    qlarity_summary_path = Path('evidence/benchmark-summary.json')

qlarity_summary = {}
if qlarity_summary_path.exists():
    qlarity_summary = json.loads(qlarity_summary_path.read_text())

rows_by_method = {r['method']: r for r in qlarity_summary.get('rows', [])}
mc_row = rows_by_method.get('Monte Carlo', {})
iqae_row = rows_by_method.get('IQAE', {})
mlae_row = rows_by_method.get('MLAE', {})

# ==============================================================================
# 4. GENERATE COMPARATIVE BENCHMARK CHARTS
# ==============================================================================
fig, axes = plt.subplots(2, 2, figsize=(14, 11), dpi=150)
plt.subplots_adjust(wspace=0.28, hspace=0.32)

# Subplot 1: Convergence Rate (RMSE vs Sample Size N)
ax1 = axes[0, 0]
mc_rmses = benchmark_data['methods']['Classical Monte Carlo (MC)']['rmse']
ax1.plot(SAMPLE_BUDGETS, [r * 100 for r in mc_rmses], 'o-', color='#f59e0b', label='Classical Monte Carlo (MC)', linewidth=2.2)

n_line = np.linspace(50, 10000, 200)
ideal_mc = (np.sqrt(TRUE_YIELD * TRUE_FAILURE_RATE) / np.sqrt(n_line)) * 100
ideal_q = (mc_rmses[0] * 100) * (SAMPLE_BUDGETS[0] / n_line)
ax1.plot(n_line, ideal_mc, 'k--', alpha=0.6, label=r'Classical $O(1/\sqrt{N})$ Limit')
ax1.plot(n_line, ideal_q, '--', color='#10b981', alpha=0.85, linewidth=2, label=r'Quantum AE $O(1/N)$ Scaling (IQAE & MLAE)')

ax1.set_xscale('log')
ax1.set_yscale('log')
ax1.set_xlabel('Sample Size / Oracle Queries $N$', fontsize=11)
ax1.set_ylabel('Estimation RMSE (% Yield Error)', fontsize=11)
ax1.set_title('1. Classical MC Convergence vs Quantum O(1/N) Scaling', fontsize=12, fontweight='bold')
ax1.grid(True, which='both', linestyle='--', alpha=0.5)
ax1.legend(fontsize=9)

# Subplot 2: Classical Monte Carlo 95% CI Width vs Sample Size N
ax2 = axes[0, 1]
ci_widths_pct = [w * 100 for w in benchmark_data['methods']['Classical Monte Carlo (MC)']['mean_ci_width']]
bars2 = ax2.bar([str(n) for n in SAMPLE_BUDGETS], ci_widths_pct, color='#f59e0b', alpha=0.85, edgecolor='#b45309')
ax2.set_xlabel('Sample Size $N$', fontsize=11)
ax2.set_ylabel('Mean 95% CI Width (% Yield)', fontsize=11)
ax2.set_title('2. Classical Monte Carlo 95% CI Width vs Sample Budget', fontsize=12, fontweight='bold')
ax2.grid(True, axis='y', linestyle='--', alpha=0.5)
for bar in bars2:
    yval = bar.get_height()
    ax2.text(bar.get_x() + bar.get_width() / 2.0, yval + 0.3, f'{yval:.2f}%', ha='center', va='bottom', fontsize=8.5)

# Subplot 3: Classical MC vs Quantum IQAE & MLAE Mean Absolute Error
ax3 = axes[1, 0]
methods_compare = ['Monte Carlo', 'IQAE (Quantum)', 'MLAE (Quantum)']
mean_errors = [
    mc_row.get('mean_absolute_error', 0.0),
    iqae_row.get('mean_absolute_error', 0.0),
    mlae_row.get('mean_absolute_error', 0.0),
]
colors = ['#f59e0b', '#10b981', '#6366f1']

bars3 = ax3.bar(methods_compare, [e * 100 for e in mean_errors], color=colors, alpha=0.85)
ax3.set_ylabel('Mean Absolute Error (% Yield)', fontsize=11)
ax3.set_title(f"3. Mean Absolute Error Across {mc_row.get('runs', 24)} Benchmark Runs", fontsize=12, fontweight='bold')
ax3.tick_params(axis='x', rotation=12)
ax3.grid(True, axis='y', linestyle='--', alpha=0.5)
for bar in bars3:
    y = bar.get_height()
    ax3.text(bar.get_x() + bar.get_width() / 2.0, y + 0.015, f'{y:.3f}%', ha='center', va='bottom', fontsize=9)

# Subplot 4: Computational Resource & Oracle Call Tradeoff
ax4 = axes[1, 1]
mc_evals = mc_row.get('total_classical_evaluations', 0)
iqae_calls = iqae_row.get('total_oracle_calls', 0)
mlae_calls = mlae_row.get('total_oracle_calls', 0)
eval_types = [
    f'Monte Carlo\n({mc_evals:,} evals)',
    f'Quantum IQAE\n({iqae_calls:,} A-calls)',
    f'Quantum MLAE\n({mlae_calls:,} A-calls)',
]
elapsed_ms = [
    mc_row.get('mean_elapsed_s', 0.001) * 1000.0,
    iqae_row.get('mean_elapsed_s', 1.0) * 1000.0,
    mlae_row.get('mean_elapsed_s', 1.0) * 1000.0,
]

bars4 = ax4.bar(eval_types, elapsed_ms, color=colors, alpha=0.85)
ax4.set_yscale('log')
ax4.set_ylabel('Wall-Clock Execution Time (ms) [Log Scale]', fontsize=11)
ax4.set_title('4. Practical Execution Time (Simulator vs Classical MC)', fontsize=12, fontweight='bold')
ax4.tick_params(axis='x', rotation=10)
ax4.grid(True, axis='y', linestyle='--', alpha=0.5)
for bar in bars4:
    y = bar.get_height()
    ax4.text(bar.get_x() + bar.get_width() / 2.0, y * 1.3, f'{y:.2f} ms', ha='center', va='bottom', fontsize=8.5)

fig.suptitle('Algorithm Comparison: Classical Monte Carlo vs Quantum IQAE & MLAE\nSemiconductor Manufacturing Yield Analysis', fontsize=14, fontweight='bold', y=0.98)

chart_path = 'classical_vs_quantum_benchmark.png'
plt.savefig(chart_path, bbox_inches='tight')
plt.close(fig)
print(f"\n--> Benchmark visualization chart saved to '{chart_path}'")

out_json = {
    'wafer_ground_truth': {
        'total_dies': TOTAL_POPULATION,
        'true_yield_pct': TRUE_YIELD * 100,
        'true_fail_rate_pct': TRUE_FAILURE_RATE * 100
    },
    'classical_empirical_sampling': benchmark_data,
    'workbench_comparison': qlarity_summary
}
with open('benchmark_comparison_results.json', 'w') as f:
    json.dump(out_json, f, indent=2)
print("--> Complete benchmark data saved to 'benchmark_comparison_results.json'")
