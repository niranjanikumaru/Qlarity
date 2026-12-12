"""
================================================================================
SEMICONDUCTOR YIELD & BENCHMARK GRAPH GENERATOR
Exports High-Resolution PNGs of Classical MC vs Quantum (IQAE & MLAE) & Wafer Maps
================================================================================
Output: Individual publication-ready PNG figures (300 DPI) + Combined Dashboard
Location: ./output_charts/
================================================================================
"""

import json
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.patches as patches
import matplotlib.colors as mcolors

# ==============================================================================
# GLOBAL STYLING & DIRECTORY SETUP
# ==============================================================================
OUTPUT_DIR = Path('output_charts')
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

plt.rcParams['font.family'] = 'sans-serif'
plt.rcParams['font.sans-serif'] = ['DejaVu Sans', 'Arial', 'Helvetica']
plt.rcParams['axes.edgecolor'] = '#cccccc'
plt.rcParams['axes.linewidth'] = 0.8
plt.rcParams['grid.color'] = '#e2e2e2'
plt.rcParams['grid.linestyle'] = '--'
plt.rcParams['grid.alpha'] = 0.7

COLORS = {
    'mc': '#f39c12',        # Golden amber for Classical Monte Carlo
    'iqae': '#10b981',      # Emerald green for Quantum IQAE
    'mlae': '#06b6d4',      # Cyan-teal for Quantum MLAE
    'pass': '#27ae60',      # Green
    'fail': '#c0392b',      # Dark red
    'bg_dark': '#1a2520',   # Dark wafer background
    'wafer_rim': '#4e6d58'  # Wafer edge border
}

# ==============================================================================
# 1. LOAD WAFER DATASET & BENCHMARK SUMMARY
# ==============================================================================
csv_candidates = [
    Path('synthetic_wafer_data.csv'),
    Path('../synthetic_wafer_data.csv'),
]
csv_path = next((p for p in csv_candidates if p.exists()), None)
if not csv_path:
    raise FileNotFoundError("Could not find synthetic_wafer_data.csv")

print(f"Loading wafer dataset from '{csv_path}'...")
df = pd.read_csv(csv_path)
TOTAL_DIES = len(df)
TRUE_YIELD = float(df['Yield_Pass'].mean())
TRUE_FAIL = 1.0 - TRUE_YIELD

print(f"Loaded {TOTAL_DIES:,} dies. True Yield = {TRUE_YIELD*100:.2f}%, Failure Rate = {TRUE_FAIL*100:.2f}%")

summary_candidates = [
    Path('qlarity-yield/evidence/benchmark-summary.json'),
    Path('evidence/benchmark-summary.json'),
    Path('../qlarity-yield/evidence/benchmark-summary.json'),
]
bench_path = next((p for p in summary_candidates if p.exists()), None)
bench_data = json.loads(bench_path.read_text()) if bench_path else {}
rows_by_method = {r['method']: r for r in bench_data.get('rows', [])}
mc_row = rows_by_method.get('Monte Carlo', {})
iqae_row = rows_by_method.get('IQAE', {})
mlae_row = rows_by_method.get('MLAE', {})

# ==============================================================================
# 2. RUN REPEATED CLASSICAL MONTE CARLO SAMPLING EXPERIMENTS
# ==============================================================================
SAMPLE_SIZES = [50, 100, 250, 500, 1000, 2500, 5000, 10000]
N_TRIALS = 300

mc_rmse_list, mc_ci_list = [], []

print("Simulating Classical Monte Carlo sampling across sample budgets...")
for N in SAMPLE_SIZES:
    mc_ests = []
    for trial in range(N_TRIALS):
        rng = np.random.RandomState(trial + 100)
        idx_mc = rng.choice(TOTAL_DIES, size=N, replace=False)
        mc_ests.append(df['Yield_Pass'].iloc[idx_mc].mean())

    mc_rmse_list.append(float(np.sqrt(np.mean((np.array(mc_ests) - TRUE_YIELD) ** 2))))
    mc_ci_list.append(float(1.96 * np.std(mc_ests)))

# ==============================================================================
# GRAPH 1: CONVERGENCE RATES (CLASSICAL MC VS QUANTUM O(1/N) SCALING)
# ==============================================================================
print("Generating Graph 1: Convergence Rates...")
fig, ax = plt.subplots(figsize=(8, 6), dpi=300)
ax.plot(SAMPLE_SIZES, [e * 100 for e in mc_rmse_list], 'o-', color=COLORS['mc'], label='Classical Monte Carlo (MC)', linewidth=2.2, markersize=6)

n_fine = np.linspace(40, 12000, 300)
theoretical_mc = (np.sqrt(TRUE_YIELD * TRUE_FAIL) / np.sqrt(n_fine)) * 100
theoretical_q = (mc_rmse_list[0] * 100) * (SAMPLE_SIZES[0] / n_fine)
ax.plot(n_fine, theoretical_mc, 'k--', alpha=0.6, linewidth=1.8, label=r'Classical $O(1/\sqrt{N})$ Limit')
ax.plot(n_fine, theoretical_q, '--', color=COLORS['iqae'], alpha=0.85, linewidth=2.0, label=r'Quantum AE $O(1/N)$ Scaling (IQAE & MLAE)')

ax.set_xscale('log')
ax.set_yscale('log')
ax.set_xlabel('Sample Size / Oracle Queries $N$', fontsize=12, fontweight='bold', labelpad=8)
ax.set_ylabel('Estimation RMSE (% Yield Error)', fontsize=12, fontweight='bold', labelpad=8)
ax.set_title('Classical Monte Carlo Convergence vs Quantum O(1/N) Scaling\n(35,000-Die Silicon Wafer Ground Truth: 81.80% Yield)', fontsize=13, fontweight='bold', pad=12)
ax.grid(True, which='both', linestyle='--', alpha=0.5)
ax.legend(frameon=True, facecolor='white', framealpha=0.9, fontsize=10, loc='upper right')

plt.tight_layout()
g1_path = OUTPUT_DIR / 'chart_1_convergence_rates.png'
plt.savefig(g1_path, dpi=300)
plt.close(fig)
print(f"  -> Saved: {g1_path}")

# ==============================================================================
# GRAPH 2: QUERY COMPLEXITY & 95% CI WIDTH COMPARISON (MC VS IQAE & MLAE)
# ==============================================================================
print("Generating Graph 2: Query Complexity & 95% CI Width...")
fig, (ax_l, ax_r) = plt.subplots(1, 2, figsize=(11, 5.2), dpi=300)

ax_l.bar([f"{n:,}" for n in SAMPLE_SIZES], [c * 200 for c in mc_ci_list], color=COLORS['mc'], alpha=0.85, edgecolor='#9a6700')
ax_l.set_xlabel('Classical Monte Carlo Sample Size $N$', fontsize=11, fontweight='bold')
ax_l.set_ylabel('Mean 95% CI Width (% Yield)', fontsize=11, fontweight='bold')
ax_l.set_title('Classical MC 95% CI Width vs Sample Budget', fontsize=11.5, fontweight='bold')
ax_l.tick_params(axis='x', rotation=25)
ax_l.grid(True, axis='y', linestyle='--', alpha=0.5)

q_methods = ['Monte Carlo', 'Quantum IQAE', 'Quantum MLAE']
q_queries = [
    mc_row.get('total_classical_evaluations', 0),
    iqae_row.get('total_oracle_calls', 0),
    mlae_row.get('total_oracle_calls', 0),
]
bars_q = ax_r.bar(q_methods, q_queries, color=[COLORS['mc'], COLORS['iqae'], COLORS['mlae']], alpha=0.88, edgecolor='#333333')
ax_r.set_ylabel('Total Evaluations / Oracle Calls (24 Runs)', fontsize=11, fontweight='bold')
ax_r.set_title('Total Query Cost: Classical MC vs IQAE vs MLAE', fontsize=11.5, fontweight='bold')
ax_r.grid(True, axis='y', linestyle='--', alpha=0.5)
for bar, val in zip(bars_q, q_queries):
    ax_r.text(bar.get_x() + bar.get_width() / 2.0, val + max(q_queries) * 0.02, f'{val:,}', ha='center', va='bottom', fontsize=9, fontweight='bold')

plt.tight_layout()
g2_path = OUTPUT_DIR / 'chart_2_variance_reduction.png'
plt.savefig(g2_path, dpi=300)
plt.close(fig)
print(f"  -> Saved: {g2_path}")

# ==============================================================================
# GRAPH 3: ESTIMATOR ERROR COMPARISON (MC VS IQAE VS MLAE)
# ==============================================================================
print("Generating Graph 3: Estimator Error Comparison...")
methods = ['Monte Carlo', 'Quantum IQAE', 'Quantum MLAE']
mean_err = [
    mc_row.get('mean_absolute_error', 0.0) * 100,
    iqae_row.get('mean_absolute_error', 0.0) * 100,
    mlae_row.get('mean_absolute_error', 0.0) * 100,
]
max_err = [
    mc_row.get('max_absolute_error', 0.0) * 100,
    iqae_row.get('max_absolute_error', 0.0) * 100,
    mlae_row.get('max_absolute_error', 0.0) * 100,
]
colors_m = [COLORS['mc'], COLORS['iqae'], COLORS['mlae']]

fig, ax = plt.subplots(figsize=(8.5, 5.5), dpi=300)
x = np.arange(len(methods))
w = 0.35

bar_mean = ax.bar(x - w / 2, mean_err, width=w, label='Mean Absolute Error (% Yield)', color=colors_m, alpha=0.85, edgecolor='#333333', linewidth=0.8)
bar_max = ax.bar(x + w / 2, max_err, width=w, label='Maximum Absolute Error (% Yield)', color=colors_m, alpha=0.4, hatch='//', edgecolor='#333333', linewidth=0.8)

ax.set_xticks(x)
ax.set_xticklabels(methods, fontsize=10.5, fontweight='bold')
ax.set_ylabel('Estimation Absolute Error (% Yield)', fontsize=12, fontweight='bold', labelpad=8)
ax.set_title(f"Yield Estimation Accuracy Across {mc_row.get('runs', 24)} Benchmark Executions\n(Classical Monte Carlo vs Quantum IQAE & MLAE)", fontsize=13, fontweight='bold', pad=12)
ax.grid(True, axis='y', linestyle='--', alpha=0.5)
ax.legend(frameon=True, facecolor='white', framealpha=0.9, fontsize=10, loc='upper left')

for bar in bar_mean:
    y = bar.get_height()
    ax.text(bar.get_x() + bar.get_width() / 2.0, y + 0.03, f'{y:.3f}%', ha='center', va='bottom', fontsize=8.5, fontweight='bold')
for bar in bar_max:
    y = bar.get_height()
    ax.text(bar.get_x() + bar.get_width() / 2.0, y + 0.03, f'{y:.3f}%', ha='center', va='bottom', fontsize=8.5)

plt.tight_layout()
g3_path = OUTPUT_DIR / 'chart_3_estimator_error_comparison.png'
plt.savefig(g3_path, dpi=300)
plt.close(fig)
print(f"  -> Saved: {g3_path}")

# ==============================================================================
# GRAPH 4: PRACTICAL RUNTIME & RESOURCE COMPLEXITY
# ==============================================================================
print("Generating Graph 4: Practical Runtime & Resource Scaling...")
eval_labels = [
    f"Monte Carlo\n({mc_row.get('total_classical_evaluations', 0):,} Evals)",
    f"Quantum IQAE\n({iqae_row.get('total_oracle_calls', 0):,} A-Calls)",
    f"Quantum MLAE\n({mlae_row.get('total_oracle_calls', 0):,} A-Calls)",
]
runtimes_ms = [
    max(mc_row.get('mean_elapsed_s', 0.001) * 1000.0, 1e-3),
    max(iqae_row.get('mean_elapsed_s', 1.0) * 1000.0, 1e-3),
    max(mlae_row.get('mean_elapsed_s', 1.0) * 1000.0, 1e-3),
]
colors_res = [COLORS['mc'], COLORS['iqae'], COLORS['mlae']]

fig, ax = plt.subplots(figsize=(8.5, 5.5), dpi=300)
bars = ax.bar(eval_labels, runtimes_ms, color=colors_res, alpha=0.88, edgecolor='#333333', linewidth=0.8)
ax.set_yscale('log')
ax.set_ylabel('Wall-Clock Computation Time (Milliseconds) [Log Scale]', fontsize=11, fontweight='bold', labelpad=8)
ax.set_title('Execution Runtime Comparison (Simulator vs Classical Monte Carlo)\nHighlighting Practical Circuit Synthesis & Depth Overhead', fontsize=12.5, fontweight='bold', pad=12)
ax.grid(True, which='both', axis='y', linestyle='--', alpha=0.5)

for bar, val in zip(bars, runtimes_ms):
    if val >= 1000:
        label = f"{val/1000:.2f} s"
    elif val >= 1:
        label = f"{val:.2f} ms"
    else:
        label = f"{val*1000:.0f} µs"
    ax.text(bar.get_x() + bar.get_width() / 2.0, val * 1.35, label, ha='center', va='bottom', fontsize=9, fontweight='bold')

plt.tight_layout()
g4_path = OUTPUT_DIR / 'chart_4_execution_time_resources.png'
plt.savefig(g4_path, dpi=300)
plt.close(fig)
print(f"  -> Saved: {g4_path}")

# ==============================================================================
# GRAPH 5: CIRCULAR 300 MM WAFER YIELD MAP (PASS/FAIL)
# ==============================================================================
print("Generating Graph 5: Spatial Wafer Yield Map...")
fig, ax = plt.subplots(figsize=(8, 8), dpi=300)
ax.set_facecolor(COLORS['bg_dark'])
fig.patch.set_facecolor('#ffffff')

cmap_pf = mcolors.ListedColormap([COLORS['fail'], COLORS['pass']])
ax.scatter(df['Wafer_X_mm'], df['Wafer_Y_mm'], c=df['Yield_Pass'], cmap=cmap_pf, s=2.2, alpha=0.92, edgecolors='none')

wafer_rim = plt.Circle((0, 0), 150.0, fill=False, color=COLORS['wafer_rim'], linewidth=2.5, linestyle='-')
ax.add_patch(wafer_rim)
notch = plt.Circle((0, -150.0), 4.5, fill=True, facecolor='#111814', edgecolor=COLORS['wafer_rim'], linewidth=1.5)
ax.add_patch(notch)

core_ring = plt.Circle((0, 0), 150.0 * 0.60, fill=False, color='#7a9482', linewidth=1.2, linestyle=':')
mid_ring = plt.Circle((0, 0), 150.0 * 0.85, fill=False, color='#7a9482', linewidth=1.2, linestyle='--')
ax.add_patch(core_ring)
ax.add_patch(mid_ring)

ax.annotate('Cluster 1: Particle Pinhole\nYield = 15.49%', xy=(45, 50), xytext=(65, 80),
            arrowprops=dict(arrowstyle='->', color='#ffffff', lw=1.2),
            bbox=dict(boxstyle='round,pad=0.3', facecolor='#2b1a1a', edgecolor='#e74c3c', alpha=0.9),
            color='#ffffff', fontsize=8.5)
ax.annotate('Cluster 2: Litho Defocus\nYield = 0.64%', xy=(-60, -40), xytext=(-130, -75),
            arrowprops=dict(arrowstyle='->', color='#ffffff', lw=1.2),
            bbox=dict(boxstyle='round,pad=0.3', facecolor='#2b1a1a', edgecolor='#e74c3c', alpha=0.9),
            color='#ffffff', fontsize=8.5)
ax.annotate('Cluster 3: Thermal Slip\nYield = 75.38%', xy=(-35, 110), xytext=(-125, 120),
            arrowprops=dict(arrowstyle='->', color='#ffffff', lw=1.2),
            bbox=dict(boxstyle='round,pad=0.3', facecolor='#2b1a1a', edgecolor='#e74c3c', alpha=0.9),
            color='#ffffff', fontsize=8.5)

ax.set_xlim(-165, 165)
ax.set_ylim(-165, 165)
ax.set_aspect('equal')
ax.set_xlabel('Wafer X Coordinate (mm)', fontsize=11, fontweight='bold', labelpad=8)
ax.set_ylabel('Wafer Y Coordinate (mm)', fontsize=11, fontweight='bold', labelpad=8)
ax.set_title('300 mm Silicon Wafer Parametric Die Yield Map\n(35,000 Dies · 28nm HKMG Node · Overall Yield = 81.80%)', fontsize=12.5, fontweight='bold', pad=12)

pass_patch = patches.Patch(color=COLORS['pass'], label=f"Pass (I_leak ≤ 30 nA): 28,630 dies ({TRUE_YIELD*100:.1f}%)")
fail_patch = patches.Patch(color=COLORS['fail'], label=f"Fail (I_leak > 30 nA): 6,370 dies ({TRUE_FAIL*100:.1f}%)")
ax.legend(handles=[pass_patch, fail_patch], loc='lower left', frameon=True, facecolor='#19241d', edgecolor='#52654b', labelcolor='#ffffff', fontsize=9.5)

plt.tight_layout()
g5_path = OUTPUT_DIR / 'chart_5_spatial_wafer_yield_map.png'
plt.savefig(g5_path, dpi=300)
plt.close(fig)
print(f"  -> Saved: {g5_path}")

# ==============================================================================
# GRAPH 6: PARAMETRIC HEATMAPS (Vth, Lg, Tox, Log Ileak)
# ==============================================================================
print("Generating Graph 6: Parametric Heatmaps...")
fig, axes = plt.subplots(2, 2, figsize=(13, 12), dpi=300)
plt.subplots_adjust(wspace=0.25, hspace=0.25)

params_to_plot = [
    ('Threshold_Voltage_V', 'Threshold Voltage $V_{th}$ (V)', 'plasma', axes[0, 0]),
    ('Gate_Length_nm', 'Gate Length $L_g$ (nm)', 'viridis', axes[0, 1]),
    ('Oxide_Thickness_nm', 'Oxide Thickness $T_{ox}$ (nm)', 'cividis', axes[1, 0]),
    ('Log10_Leakage_Current', r'Log Standby Leakage $\log_{10}(I_{leak} \text{ [A]})$', 'inferno', axes[1, 1])
]

for col, title, cmap_name, ax in params_to_plot:
    ax.set_facecolor(COLORS['bg_dark'])
    sc = ax.scatter(df['Wafer_X_mm'], df['Wafer_Y_mm'], c=df[col], cmap=cmap_name, s=1.6, alpha=0.9, edgecolors='none')
    rim = plt.Circle((0, 0), 150.0, fill=False, color=COLORS['wafer_rim'], linewidth=1.5)
    ax.add_patch(rim)
    cbar = plt.colorbar(sc, ax=ax, fraction=0.046, pad=0.04)
    cbar.ax.tick_params(labelsize=9)
    ax.set_xlim(-160, 160)
    ax.set_ylim(-160, 160)
    ax.set_aspect('equal')
    ax.set_title(title, fontsize=11.5, fontweight='bold')
    ax.set_xlabel('Wafer X (mm)', fontsize=9.5)
    ax.set_ylabel('Wafer Y (mm)', fontsize=9.5)

fig.suptitle('Within-Wafer Systematic & Random Parametric Distributions (35,000 Dies)\n28nm High-k Metal Gate CMOS Subthreshold Characteristics', fontsize=13.5, fontweight='bold', y=0.98)
plt.tight_layout()
g6_path = OUTPUT_DIR / 'chart_6_parametric_heatmaps.png'
plt.savefig(g6_path, dpi=300)
plt.close(fig)
print(f"  -> Saved: {g6_path}")

# ==============================================================================
# GRAPH 7: RADIAL YIELD PROFILE & EDGE ROLL-OFF
# ==============================================================================
print("Generating Graph 7: Radial Yield Profile...")
fig, ax1 = plt.subplots(figsize=(8.5, 5.5), dpi=300)

r_bins = np.linspace(0, 1.0, 26)
bin_centers = 0.5 * (r_bins[:-1] + r_bins[1:]) * 150.0
radial_yield = []
radial_std_leak = []

for i in range(len(r_bins) - 1):
    mask = (df['Normalized_Radius'] >= r_bins[i]) & (df['Normalized_Radius'] < r_bins[i + 1])
    radial_yield.append(df.loc[mask, 'Yield_Pass'].mean() * 100)
    radial_std_leak.append(df.loc[mask, 'Leakage_Current_nA'].std())

ax1.plot(bin_centers, radial_yield, 'o-', color='#27ae60', linewidth=2.5, markersize=6, label='Die Yield (%)')
ax1.axhline(81.80, color='#888888', linestyle='--', alpha=0.7, label='Wafer Average Yield (81.80%)')
ax1.set_xlabel('Radial Distance from Wafer Center (mm)', fontsize=11.5, fontweight='bold', labelpad=8)
ax1.set_ylabel('Die Yield (%)', color='#27ae60', fontsize=11.5, fontweight='bold', labelpad=8)
ax1.tick_params(axis='y', labelcolor='#27ae60')
ax1.set_ylim(30, 102)
ax1.grid(True, linestyle='--', alpha=0.5)

ax2 = ax1.twinx()
ax2.plot(bin_centers, radial_std_leak, 's--', color='#e74c3c', linewidth=2.0, markersize=5.5, label='Leakage Current Std Dev (nA)')
ax2.set_ylabel('Standby Leakage Current Std Dev (nA)', color='#e74c3c', fontsize=11.5, fontweight='bold', labelpad=8)
ax2.tick_params(axis='y', labelcolor='#e74c3c')
ax2.set_ylim(0, max(radial_std_leak) * 1.25)

ax1.axvspan(150.0 * 0.85, 150.0, color='#fce4e4', alpha=0.45, label='Edge Roll-off Zone (CMP & Etch Loss)')
ax1.set_title('Radial Yield Profile & Edge Variance Expansion\nSevere Yield Degradation Beyond Bevel Threshold (Radius > 127.5 mm)', fontsize=12.5, fontweight='bold', pad=12)

lines1, labels1 = ax1.get_legend_handles_labels()
lines2, labels2 = ax2.get_legend_handles_labels()
ax1.legend(lines1 + lines2, labels1 + labels2, loc='lower left', frameon=True, facecolor='white', framealpha=0.9, fontsize=9.5)

plt.tight_layout()
g7_path = OUTPUT_DIR / 'chart_7_radial_yield_profile.png'
plt.savefig(g7_path, dpi=300)
plt.close(fig)
print(f"  -> Saved: {g7_path}")

# ==============================================================================
# GRAPH 8: COMPREHENSIVE MASTER EXECUTIVE DASHBOARD
# ==============================================================================
print("Generating Graph 8: Comprehensive Executive Dashboard...")
fig = plt.figure(figsize=(18, 12), dpi=300)
gs = fig.add_gridspec(2, 3, wspace=0.28, hspace=0.32)

ax_a = fig.add_subplot(gs[0, 0])
ax_a.set_facecolor(COLORS['bg_dark'])
ax_a.scatter(df['Wafer_X_mm'], df['Wafer_Y_mm'], c=df['Yield_Pass'], cmap=cmap_pf, s=1.2, alpha=0.9, edgecolors='none')
ax_a.add_patch(plt.Circle((0, 0), 150.0, fill=False, color=COLORS['wafer_rim'], linewidth=1.5))
ax_a.set_xlim(-160, 160); ax_a.set_ylim(-160, 160); ax_a.set_aspect('equal')
ax_a.set_title('A. 300 mm Wafer Die Yield Map (81.8% Yield)', fontsize=11, fontweight='bold')
ax_a.set_xlabel('X (mm)', fontsize=9); ax_a.set_ylabel('Y (mm)', fontsize=9)

ax_b = fig.add_subplot(gs[0, 1])
ax_b.plot(SAMPLE_SIZES, [e * 100 for e in mc_rmse_list], 'o-', color=COLORS['mc'], label='Classical Monte Carlo', lw=1.8)
ax_b.plot(n_fine, theoretical_mc, 'k--', alpha=0.5, label='O(1/√N) MC Limit')
ax_b.plot(n_fine, theoretical_q, '--', color=COLORS['iqae'], label='O(1/N) Quantum AE')
ax_b.set_xscale('log'); ax_b.set_yscale('log')
ax_b.set_title('B. Classical MC Convergence vs Quantum O(1/N)', fontsize=11, fontweight='bold')
ax_b.set_xlabel('Sample Size / Queries $N$', fontsize=9); ax_b.set_ylabel('RMSE (% Yield)', fontsize=9)
ax_b.grid(True, which='both', linestyle='--', alpha=0.4); ax_b.legend(fontsize=8)

ax_c = fig.add_subplot(gs[0, 2])
bars_c = ax_c.bar(methods, mean_err, color=colors_m, alpha=0.85, edgecolor='#333333', lw=0.8)
ax_c.set_title('C. Estimator Mean Error (Qlarity Suite)', fontsize=11, fontweight='bold')
ax_c.set_ylabel('Mean Absolute Error (%)', fontsize=9)
ax_c.tick_params(axis='x', rotation=12, labelsize=9)
ax_c.grid(True, axis='y', linestyle='--', alpha=0.4)
for b in bars_c:
    y = b.get_height()
    ax_c.text(b.get_x() + b.get_width() / 2.0, y + 0.015, f'{y:.3f}%', ha='center', va='bottom', fontsize=8, fontweight='bold')

ax_d = fig.add_subplot(gs[1, 0])
ax_d.plot(bin_centers, radial_yield, 'o-', color='#27ae60', lw=2.0, ms=5)
ax_d.axvspan(150.0 * 0.85, 150.0, color='#fce4e4', alpha=0.5)
ax_d.axhline(81.80, color='#888888', linestyle='--', alpha=0.6)
ax_d.set_title('D. Radial Die Yield Profile & Edge Loss', fontsize=11, fontweight='bold')
ax_d.set_xlabel('Radius from Center (mm)', fontsize=9); ax_d.set_ylabel('Die Yield (%)', fontsize=9)
ax_d.set_ylim(35, 102); ax_d.grid(True, linestyle='--', alpha=0.4)

ax_e = fig.add_subplot(gs[1, 1])
bars_e = ax_e.bar(eval_labels, runtimes_ms, color=colors_res, alpha=0.85, edgecolor='#333333', lw=0.8)
ax_e.set_yscale('log')
ax_e.set_title('E. Practical Runtime (Simulator vs Classical MC)', fontsize=11, fontweight='bold')
ax_e.set_ylabel('Time (ms) [Log Scale]', fontsize=9)
ax_e.tick_params(axis='x', rotation=10, labelsize=8.5)
ax_e.grid(True, which='both', axis='y', linestyle='--', alpha=0.4)
for b, val in zip(bars_e, runtimes_ms):
    lbl = f"{val/1000:.2f}s" if val >= 1000 else f"{val:.1f}ms" if val >= 1 else f"{val*1000:.0f}µs"
    ax_e.text(b.get_x() + b.get_width() / 2.0, val * 1.3, lbl, ha='center', va='bottom', fontsize=8, fontweight='bold')

ax_f = fig.add_subplot(gs[1, 2])
bars_f = ax_f.bar(q_methods, q_queries, color=colors_m, alpha=0.85, edgecolor='#333333', lw=0.8)
ax_f.set_title('F. Total Evaluations / Oracle Calls (24 Runs)', fontsize=11, fontweight='bold')
ax_f.set_ylabel('Evaluations / A-Calls', fontsize=9)
ax_f.grid(True, axis='y', linestyle='--', alpha=0.4)
for b, val in zip(bars_f, q_queries):
    ax_f.text(b.get_x() + b.get_width() / 2.0, val + max(q_queries) * 0.02, f'{val:,}', ha='center', va='bottom', fontsize=8, fontweight='bold')

fig.suptitle(
    'Executive Dashboard: Classical Monte Carlo vs Quantum Amplitude Estimation (IQAE & MLAE)',
    fontsize=14.5, fontweight='bold', y=0.98
)

plt.tight_layout()
g8_path = OUTPUT_DIR / 'chart_8_comprehensive_dashboard.png'
plt.savefig(g8_path, dpi=300)
plt.close(fig)
print(f"  -> Saved: {g8_path}")
