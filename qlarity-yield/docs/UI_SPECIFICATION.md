# 🎨 Qlarity UI & Frontend Specification for Lovable / v0 / Cursor

Welcome to the frontend codebase for **Qlarity** — an advanced **Semiconductor Yield Intelligence & Quantum Risk Engine**.

This directory contains the complete HTML, CSS, JavaScript, 3D graphics, SVG assets, and mock API data for the Qlarity application. Use this document and the included code to generate or upgrade the user interface into an ultra-modern, publication-grade **React + TypeScript + Tailwind CSS + shadcn/ui + Framer Motion** web application.

---

## 🚀 Project Overview & Concept

Qlarity solves atomic-scale subthreshold leakage current ($I_{\text{off}}$) defect prediction across 35,000-die semiconductor wafers using **Iterative Quantum Amplitude Estimation (IQAE)**, replacing classical Monte Carlo with a provable quadratic speedup.

The frontend is divided into two core experiences:
1. **The 3D Glassmorphic Landing Page (`landing.html`):** High-end modern tech aesthetic featuring real-time Three.js 3D floating glass geometry, mouse parallax, dynamic lighting, and floating HUD glass cards.
2. **The Yield Intelligence Studio (`index.html`):** An interactive research workspace featuring a 35,000-die circular silicon wafer digital twin, interactive 3D process population orbit, and live quantum-vs-classical benchmark analytics.

---

## 🎨 Design System & Color Palette

| Token / Element | Color Value | Description / Usage |
|---|---|---|
| **Primary Background (Landing)** | `#F8F9FC` to `#FFFFFF` | Soft ambient light gradient with clean typography |
| **Wafer Silicon Substrate** | `#0F172A` (Slate-900) | Deep high-contrast dark silicon disc for defect visualization |
| **Passing Transistors (Yield)** | `#22C55E` / `#10B981` | Bright neon emerald green ($I_{\text{off}} \le 30\text{ nA}$) |
| **Failing Transistors (Defect)** | `#EF4444` / `#DC2626` | Bright electric scarlet red ($I_{\text{off}} > 30\text{ nA}$) |
| **Quantum IQAE Theme** | `#10B981` to `#059669` | Vibrant emerald gradient with dark forest error bars |
| **Classical Monte Carlo Theme** | `#8B5CF6` to `#6366F1` | Electric violet/indigo gradient with deep indigo error bars |
| **Target Specification Line** | `#F59E0B` (Amber) | High-visibility dashed threshold line |
| **Glassmorphic Cards** | `rgba(255, 255, 255, 0.65)` | `backdrop-filter: blur(20px)` with `1px solid rgba(255, 255, 255, 0.4)` |
| **Typography** | `Inter`, `SF Pro Display`, sans-serif | Crisp hierarchy with monospace data callouts |

---

## 🧱 Component Breakdown & Architecture

### 1. Header & Navigation (`Navbar`)
* **Left:** Brand mark: `Qlarity` with a sleek minimal semiconductor spark icon + badge `YIELD INTELLIGENCE`.
* **Center (Landing):** Dropdowns: `Why Qlarity` ▾, `Products` ▾, `Solutions` ▾, `Resources` ▾, `Partners` ▾.
* **Right:**
  * **Landing Page:** Dark pill button: **`Open Workspace ➔`** (smoothly routes to `/workspace`).
  * **Workspace Header:** Quantum Oracle Status Badge with pulsing verified indicator:
    * `Oracle: Mathematically Verified · 64/64 States · Reversible (dev < 1e-14)`
    * Clicking opens a verification modal showing the unitary reversibility ledger.

---

### 2. Landing Page Hero Section (`HeroSection`)
* **Left Column (Value Proposition & CTAs):**
  * Eyebrow: `QLARITY / NEXT-GEN SEMICONDUCTOR ANALYTICS`
  * H1 Headline: `Explore data → deliver insights, and take action with Qlarity AI.`
  * Body copy: Accelerate nanoscale fab decision-making and eliminate repetitive TCAD simulations with Qlarity's Quantum Yield Engine.
  * Primary Action: `[ Open Workspace ➔ ]` (Dark high-contrast pill with subtle hover scale).
  * Secondary Action: `[ Watch Demo ▶ ]` (Translucent frosted glass button).
  * Bottom announcement banner: Glass pill with spark icon: *"Harness the full value of quantum yield analytics with Qlarity 2026.2"* linked to release notes.
* **Right Column (3D Fluid Glass Canvas & Overlaid HUD):**
  * **3D Canvas:** Three.js / React Three Fiber scene with floating iridescent glass geometry (Torus Knot, Sphere, Icosahedron, and Orbiting Ring) reacting to mouse parallax.
  * **Overlaid Glass HUD Cards:**
    1. **Metric Card:** `10.7M Dies Analyzed` with green badge `▲ +27% Last Month` and interactive sparkline.
    2. **Feature Tile:** `Data Analysis Reimagined ↗` with frosted glass reflections.
    3. **Progress Gauge:** Radial circular progress ring featuring `82% Wafer Yield`.
    4. **Live Indicator:** `Live Analysis Active` glowing green pulse.

---

### 3. Spatial Wafer Digital Twin (`WaferOverview`)
* **300 mm Silicon Wafer Map:**
  * Rendered on Canvas / WebGL representing **35,000 spatial dies**.
  * Outer border with orientation notch at 6 o'clock.
  * Each die rendered as a crisp 4.0px marker:
    * 🟢 `#22c55e` for passed transistors ($I_{\text{off}} \le 30\text{ nA}$).
    * 🔴 `#ef4444` for failed leakage defects ($I_{\text{off}} > 30\text{ nA}$).
  * **Hover Tooltip:** Shows Die `#ID`, coordinates `(X, Y) mm`, Gate Length $L_g$, Oxide Thickness $T_{ox}$, Threshold Voltage $V_{th}$, Standby Leakage $I_{\text{leak}}$ in nA, and `PASS`/`FAIL` status.
* **Fab Process Regime Switcher:**
  1. `1. Nominal Wafer` (~81.8% Yield — Baseline fab conditions)
  2. `2. Equipment Drift` (~19.9% Yield — Etch microloading & threshold implantation shifts)
  3. `3. Localized Defect` (~78.1% Yield — Displays dashed red bounding box around defect scratch/quadrant)
  4. `4. High Variance` (~70.5% Yield — 2x nominal process sigma)
* **Display Mode Selector:**
  * Toggle buttons: `Yield (Pass/Fail)` | `Vth` (plasma colormap) | `Lg` (cool colormap) | `Ileak` (plasma log-leakage)
* **Regional Metrics Rail:**
  * Overall Wafer Yield percentage.
  * Inner Core ($\rho < 0.60$), Mid-Wafer ($0.60 \le \rho < 0.85$), and Outer Edge ($\rho \ge 0.85$) yield breakdown.
  * Median Standby Leakage vs Spec limit (30.0 nA).

---

### 4. Parameter Studio & 3D Process Orbit (`ParameterStudio`)
* **Left Controls Panel:**
  * Form inputs with sliders: Gate length variance ($\sigma_L$), oxide thickness variance ($\sigma_{tox}$), threshold voltage variance ($\sigma_{vth}$), operating temperature ($T$), and leakage limit ($I_{\text{spec}}$).
  * Checkbox: Adaptive decision rules.
  * CTA: `Execute Quantum Experiment` & `Cancel`.
* **Right 3D Population Orbit:**
  * 3D point cloud of the $2^n$ process space corners.
  * Green dots for pass, red dots for failure.
  * Interactive orbit rotation (mouse drag) and click-to-inspect detail banner.

---

### 5. Yield & Scaling Benchmarks (`BenchmarkAnalytics`)
* **Comparative Bar Charts (Classical vs. Quantum):**
  * Side-by-side grouped bars:
    * Left bar: Classical Monte Carlo (Electric Violet gradient).
    * Right bar: Quantum IQAE (Bright Emerald gradient).
  * 95% Confidence Interval error bars (Clopper-Pearson / Beta distribution).
  * Dashed Target Spec threshold line (Amber `#f59e0b`).
  * Automated `MEETS` (green pill) / `MISSES` (red pill) certification badges.
  * Interactive tooltip displaying margin to target and certification decision.
* **View Toggles:**
  * `Scenario Comparison` (Baseline vs Tighter Lg vs Tighter Vth vs Combined).
  * `Estimator Resolution` (Exact Ref vs Conditional CDF vs Monte Carlo vs Importance Sampling vs IQAE).

---

### 6. Verification Modal (`OracleModal`)
* Displays the mathematical verification of the 64-state reversible arithmetic oracle:
  * Maximum Unitary Deviation: $< 9.74 \times 10^{-15}$ (machine epsilon).
  * Reversibility: 100% Verified.
  * Calibrated Node: 28nm HKMG Planar CMOS.

---

## 📡 API Contract & Mock Data

The `mock-api/` folder contains pre-rendered responses so the UI can run standalone without the Python backend:

| Endpoint | Mock File | Description |
|---|---|---|
| `GET /api/wafer/summary?wafer_type=nominal` | `mock-api/wafer_summary_nominal.json` | 35,000 dies data, sampled points, regional yields |
| `GET /api/wafer/summary?wafer_type=equipment_drift` | `mock-api/wafer_summary_equipment_drift.json` | Drift regime wafer statistics |
| `GET /api/wafer/summary?wafer_type=localized_defect` | `mock-api/wafer_summary_localized_defect.json` | Scratch/quadrant defect data |
| `GET /api/wafer/summary?wafer_type=high_variance` | `mock-api/wafer_summary_high_variance.json` | 2x sigma wafer data |
| `GET /api/oracle/verification` | `mock-api/oracle_verification.json` | Oracle unitary proof |
| `GET /api/runs/{id}` | `mock-api/recorded_example.json` | Full simulation run with 4 scenarios & IQAE results |
| `GET /api/benchmarks` | `mock-api/benchmark_comparison_results.json` | 24-run benchmark accuracy & timing |

---

## 💡 Suggested Lovable Implementation Stack

* **Framework:** React / Next.js with Vite
* **Styling:** Tailwind CSS with custom glassmorphic classes (`backdrop-blur-md`, `bg-white/70`, `border-white/20`)
* **3D Visuals:** Three.js / `@react-three/fiber` / `@react-three/drei`
* **Icons:** `lucide-react`
* **Charts:** Recharts / HTML5 Canvas / WebGL
* **Motion:** `framer-motion` for fluid transitions and card hovering
* **Components:** `shadcn/ui` (Tabs, Dialog, Tooltip, Select, Slider, Badge, Card, Button)
