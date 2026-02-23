import time
import math
import pandas as pd
import streamlit as st
import numpy as np

import threading
import queue

# Import your existing code/config
import gameConfig
import main as core  # main.py (Spin, simulate, tune_weights_for_rtp, helpers)

st.set_page_config(page_title="Thocky Slot Tuner", layout="wide")

st.title("🎰 Thocky — Slot Math Cockpit (Streamlit)")

# -----------------------------
# Background worker infra
# -----------------------------

def _ensure_state():
    st.session_state.setdefault("sim_running", False)
    st.session_state.setdefault("tune_running", False)
    st.session_state.setdefault("sim_points", [])
    st.session_state.setdefault("sim_payouts_mult", [])
    st.session_state.setdefault("sim_pct", 0)
    st.session_state.setdefault("sim_status", "")
    st.session_state.setdefault("tune_pct", 0)
    st.session_state.setdefault("tune_status", "")
    st.session_state.setdefault("tune_iter", "0")
    st.session_state.setdefault("tune_best_rtp", "—")

    # Queues and stop events (kept across reruns)
    if "sim_q" not in st.session_state:
        st.session_state["sim_q"] = queue.Queue()
    if "tune_q" not in st.session_state:
        st.session_state["tune_q"] = queue.Queue()
    if "sim_stop" not in st.session_state:
        st.session_state["sim_stop"] = threading.Event()
    if "tune_stop" not in st.session_state:
        st.session_state["tune_stop"] = threading.Event()

_ensure_state()


def _drain_queue(q: queue.Queue, max_items: int = 500):
    items = []
    for _ in range(max_items):
        try:
            items.append(q.get_nowait())
        except queue.Empty:
            break
    return items


# -----------------------------
# Helpers (live simulation)
# -----------------------------

def _sim_worker(args: dict, out_q: queue.Queue, stop_event: threading.Event):
    """Run simulation in a background thread and stream updates via queue."""
    try:
        out_q.put({"type": "sim_update", "pct": 0, "status": "Simulation thread started.", "point": None})
        res = run_live_sim(out_q=out_q, stop_event=stop_event, **args)
        out_q.put({"type": "sim_result", "result": res})
    except Exception as e:
        out_q.put({"type": "sim_error", "error": repr(e)})
    finally:
        out_q.put({"type": "sim_done"})

def run_live_sim(
    total_spins: int,
    report_every: int,
    seed: int | None,
    bet: float,
    symbol_weights: list[float] | None,
    out_q: queue.Queue,
    stop_event: threading.Event,
):
    """Live simulation loop using core.Spin + Welford updates."""

    spin = core.Spin(seed=seed, symbol_weights=symbol_weights)

    total_payout = 0.0
    win_count = 0

    # Welford
    mean = 0.0
    m2 = 0.0
    k = 0

    t0 = time.time()

    points: list[dict] = []
    payouts_mult: list[float] = []  # payout per spin in bet-multipliers

    for i in range(1, total_spins + 1):
        if stop_event.is_set():
            break

        spin.generate_spin()
        payout = float(spin.evaluate_spin()) * float(bet)
        payouts_mult.append(payout / float(bet))

        total_payout += payout
        if payout > 0:
            win_count += 1

        k += 1
        delta = payout - mean
        mean += delta / k
        delta2 = payout - mean
        m2 += delta * delta2

        if (i % report_every == 0) or (i == total_spins):
            variance = (m2 / k) if k > 0 else 0.0
            std_dev = math.sqrt(variance)

            # RTP up to i spins
            rtp = (total_payout / (float(i) * float(bet))) if i > 0 else 0.0
            win_freq = (win_count / i) if i > 0 else 0.0
            elapsed = time.time() - t0

            pct = int(min(100, max(0, round(100.0 * i / float(total_spins)))))
            out_q.put({
                "type": "sim_update",
                "pct": pct,
                "status": f"Spins: {i:,}/{total_spins:,} • RTP: {rtp*100:.4f}% • Win%: {win_freq*100:.2f}% • σ: {std_dev:.4f} • Elapsed: {elapsed:.1f}s",
                "point": {
                    "spins": i,
                    "rtp": rtp,
                    "win_freq": win_freq,
                    "volatility": std_dev,
                    "elapsed_s": elapsed,
                },
            })

            points.append(
                {
                    "spins": i,
                    "rtp": rtp,
                    "win_freq": win_freq,
                    "volatility": std_dev,
                    "elapsed_s": elapsed,
                }
            )

    return {"points": points, "payouts_mult": payouts_mult}


# -----------------------------
# Sidebar: config & controls
# -----------------------------

st.sidebar.header("Config")

st.sidebar.caption(f"Using core module: {getattr(core, '__file__', 'unknown')}")

symbols = list(gameConfig.symbols)
base_weights = list(gameConfig.symbolWeights)
paytable = gameConfig.paytable

# Symbol values via core helper
symbol_values = {s: core._symbol_value(s) for s in symbols}
ordered_low_to_high = sorted(symbols, key=lambda s: symbol_values[s])

st.sidebar.caption("Symbols ordered by paytable value (low → high):")
st.sidebar.write(ordered_low_to_high)

st.sidebar.divider()
st.sidebar.subheader("Simulation")

total_spins = st.sidebar.number_input(
    "Total spins", min_value=1_000, max_value=200_000_000, value=200_000, step=10_000
)
report_every = st.sidebar.number_input(
    "Report every N spins", min_value=100, max_value=5_000_000, value=2_000, step=100
)
seed = st.sidebar.number_input("Seed (reproducible)", value=123, step=1)
bet = st.sidebar.number_input("Bet", min_value=0.01, value=1.0, step=0.1)

st.sidebar.divider()
st.sidebar.subheader("Tuning")

target_rtp = st.sidebar.number_input(
    "Target RTP", min_value=0.01, max_value=1.50, value=0.96, step=0.01, format="%.4f"
)
iters = st.sidebar.number_input("Iterations", min_value=10, max_value=50_000, value=400, step=50)
chunk = st.sidebar.number_input(
    "Spins per eval (chunk)", min_value=1_000, max_value=5_000_000, value=10_000, step=1_000
)
confirm = st.sidebar.number_input(
    "Confirm spins", min_value=10_000, max_value=50_000_000, value=100_000, step=10_000
)

exclude_bonus = st.sidebar.checkbox("Exclude Bonus from tuning", value=True)
exclude_wild = st.sidebar.checkbox("Exclude Wild from tuning", value=False)

exclude_symbols: list[str] = []
if exclude_bonus:
    exclude_symbols.append("Bonus")
if exclude_wild:
    exclude_symbols.append("Wild")


# -----------------------------
# Main: weight editor
# -----------------------------

st.subheader("Symbol Weights (editable)")

weights_df = pd.DataFrame(
    {
        "symbol": symbols,
        "paytable_value(max)": [
            symbol_values[s] if math.isfinite(symbol_values[s]) else None for s in symbols
        ],
        "weight": base_weights,
    }
)

edited_df = st.data_editor(
    weights_df,
    use_container_width=True,
    num_rows="fixed",
    hide_index=True,
)

edited_weights_map = {row["symbol"]: float(row["weight"]) for _, row in edited_df.iterrows()}
edited_weights_list = [edited_weights_map[s] for s in symbols]

colA, colB, colC = st.columns(3)

with colA:
    if st.button("✅ Enforce monotone constraint (by paytable value)", use_container_width=True):
        projected = core._enforce_monotone_decreasing_by_value(
            symbols_ordered_low_to_high=[s for s in ordered_low_to_high if s in edited_weights_map],
            candidate_weights_map=dict(edited_weights_map),
            min_weight=1e-4,
            strict_ratio=0.999,
        )
        proj_list = [projected[s] for s in symbols]
        st.session_state["projected_weights"] = proj_list

with colB:
    if st.button("🔁 Reset to gameConfig.py", use_container_width=True):
        st.session_state.pop("projected_weights", None)

with colC:
    st.caption("Tip: The monotone rule is applied in the **paytable-value order** shown in the sidebar.")

if "projected_weights" in st.session_state:
    st.info("Projected weights (constraint-satisfying) are active for simulation/tuning below.")
    active_weights = st.session_state["projected_weights"]
else:
    active_weights = edited_weights_list

st.write("Active weights used now:")
st.code(dict(zip(symbols, active_weights)))


# -----------------------------
# Actions: simulate live + tune
# -----------------------------

st.divider()
left, right = st.columns(2)

with left:
    st.subheader("▶️ Live Simulation")

    sim_col1, sim_col2 = st.columns(2)
    with sim_col1:
        run_sim = st.button("Run live simulation", type="primary", use_container_width=True)
    with sim_col2:
        stop_sim = st.button("Stop", use_container_width=True)
        if stop_sim:
            st.session_state["sim_stop"].set()
            st.session_state["sim_status"] = "Stopping simulation..."

    m_rtp = st.empty().metric
    m_wf = st.empty().metric
    m_vol = st.empty().metric

    chart_placeholder = st.empty()
    table_placeholder = st.empty()

    if run_sim and not st.session_state["sim_running"]:
        st.session_state["sim_points"] = []
        st.session_state["sim_payouts_mult"] = []
        st.session_state["sim_pct"] = 0
        st.session_state["sim_status"] = "Starting simulation..."
        st.session_state["sim_stop"].clear()
        # Clear any stale queue items
        _drain_queue(st.session_state["sim_q"], max_items=10_000)
        st.session_state["sim_running"] = True

        sim_args = dict(
            total_spins=int(total_spins),
            report_every=int(report_every),
            seed=int(seed) if seed is not None else None,
            bet=float(bet),
            symbol_weights=active_weights,
        )

        t = threading.Thread(
            target=_sim_worker,
            kwargs=dict(args=sim_args, out_q=st.session_state["sim_q"], stop_event=st.session_state["sim_stop"]),
            daemon=True,
        )
        st.session_state["sim_thread"] = t
        t.start()

    # Drain sim updates
    for msg in _drain_queue(st.session_state["sim_q"], max_items=2000):
        if msg.get("type") == "sim_update":
            st.session_state["sim_pct"] = int(msg.get("pct", st.session_state["sim_pct"]))
            st.session_state["sim_status"] = str(msg.get("status", ""))
            pt = msg.get("point")
            if pt:
                st.session_state["sim_points"].append(pt)
        elif msg.get("type") == "sim_result":
            res = msg.get("result") or {}
            st.session_state["sim_points"] = res.get("points", st.session_state["sim_points"])
            st.session_state["sim_payouts_mult"] = res.get("payouts_mult", [])
        elif msg.get("type") == "sim_done":
            st.session_state["sim_running"] = False
            if st.session_state.get("sim_status") != "Simulation error.":
                if st.session_state["sim_stop"].is_set():
                    st.session_state["sim_status"] = "Simulation stopped."
                else:
                    st.session_state["sim_status"] = "Simulation complete."
        elif msg.get("type") == "sim_error":
            st.session_state["sim_running"] = False
            st.session_state["sim_status"] = "Simulation error."
            st.error(msg.get("error"))

    # Render current sim state
    sim_progress = st.progress(int(st.session_state["sim_pct"]))
    sim_status = st.empty()
    sim_status.write(st.session_state["sim_status"])

    pts = st.session_state["sim_points"]
    if pts:
        df = pd.DataFrame(pts)
        last = df.iloc[-1]
        m_rtp("RTP", f"{last['rtp']*100:.4f}%")
        m_wf("Win frequency", f"{last['win_freq']*100:.4f}%")
        m_vol("Volatility (σ)", f"{last['volatility']:.6f}")
        chart_placeholder.line_chart(df.set_index("spins")[["rtp", "win_freq", "volatility"]])
        table_placeholder.dataframe(df.tail(20), use_container_width=True)

        st.subheader("📊 Win Distribution Histogram")
        payouts_mult = st.session_state.get("sim_payouts_mult", [])

        if payouts_mult:
            hcol1, hcol2, hcol3 = st.columns(3)
            with hcol1:
                bins = st.number_input("Bins", min_value=5, max_value=200, value=40, step=5)
            with hcol2:
                cap = st.number_input("Cap multiplier (wins above go into last bin)", min_value=1.0, value=200.0, step=10.0)
            with hcol3:
                show_zeros = st.checkbox("Include 0x (losses)", value=False)

            arr = np.asarray(payouts_mult, dtype=float)
            if not show_zeros:
                arr = arr[arr > 0]

            if arr.size == 0:
                st.info("No winning spins in the collected data (or 0x excluded).")
            else:
                arr = np.clip(arr, 0, float(cap))
                counts, edges = np.histogram(arr, bins=int(bins), range=(0.0, float(cap)))
                labels = [f"{edges[i]:.2f}–{edges[i+1]:.2f}" for i in range(len(edges) - 1)]
                hist_df = pd.DataFrame({"bin": labels, "count": counts}).set_index("bin")
                st.bar_chart(hist_df)

            zeros = float(np.sum(np.asarray(payouts_mult) == 0.0))
            total = float(len(payouts_mult))
            hit_rate = 1.0 - (zeros / total if total else 0.0)
            st.caption(f"Collected spins: {int(total):,} • Hit rate: {hit_rate*100:.2f}% • Zero outcomes: {int(zeros):,}")
        else:
            st.info("Run a simulation first to see the win distribution histogram.")

def _tune_worker(args: dict, out_q: queue.Queue, stop_event: threading.Event):
    # Callback pushes progress messages
    def _cb(it: int, n_iter: int, best_rtp: float, best_loss: float):
        if stop_event.is_set():
            raise RuntimeError("stopped")
        pct = int(min(100, max(0, round(100.0 * it / float(n_iter))))) if n_iter > 0 else 0
        out_q.put({
            "type": "tune_update",
            "pct": pct,
            "iter": f"{it}/{n_iter}",
            "best_rtp": best_rtp,
            "best_loss": best_loss,
        })

    try:
        # Ensure the UI gets at least one message even if the tuner exits quickly
        out_q.put({"type": "tune_update", "pct": 0, "iter": "0/0", "best_rtp": None, "best_loss": None})
        res = core.tune_weights_for_rtp(progress_callback=_cb, **args)
        out_q.put({"type": "tune_done", "result": res})
    except Exception as e:
        if str(e) == "stopped":
            out_q.put({"type": "tune_done", "stopped": True})
        else:
            out_q.put({"type": "tune_error", "error": repr(e)})
            out_q.put({"type": "tune_done", "stopped": True})

with right:
    st.subheader("🧠 Self-Tuning (Target RTP)")

    run_tune = st.button("Run tuner", type="primary", use_container_width=True)

    if run_tune and not st.session_state["tune_running"]:
        st.session_state["tune_pct"] = 0
        st.session_state["tune_status"] = "Starting tuner..."
        st.session_state["tune_iter"] = "0"
        st.session_state["tune_best_rtp"] = "—"
        st.session_state["tune_stop"].clear()
        _drain_queue(st.session_state["tune_q"], max_items=10_000)
        st.session_state["tune_running"] = True

        args = dict(
            target_rtp=float(target_rtp),
            n_iter=int(iters),
            n_spins=int(chunk),
            seed=int(seed) if seed is not None else 123,
            bet=float(bet),
            confirm_spins=int(confirm),
            exclude_symbols=tuple(exclude_symbols),
        )

        t = threading.Thread(
            target=_tune_worker,
            kwargs=dict(args=args, out_q=st.session_state["tune_q"], stop_event=st.session_state["tune_stop"]),
            daemon=True,
        )
        st.session_state["tune_thread"] = t
        t.start()

    stop_tune = st.button("Stop tuning", use_container_width=True, disabled=not st.session_state["tune_running"])
    if stop_tune and st.session_state["tune_running"]:
        st.session_state["tune_stop"].set()
        st.session_state["tune_status"] = "Stopping tuner..."

    # Drain tuning updates
    tune_result = None
    for msg in _drain_queue(st.session_state["tune_q"], max_items=2000):
        if msg.get("type") == "tune_update":
            st.session_state["tune_pct"] = int(msg.get("pct", st.session_state["tune_pct"]))
            st.session_state["tune_iter"] = str(msg.get("iter", st.session_state["tune_iter"]))
            br = msg.get("best_rtp")
            if br is not None:
                st.session_state["tune_best_rtp"] = f"{float(br)*100:.4f}%"
            st.session_state["tune_status"] = f"Iter {st.session_state['tune_iter']} • best RTP {st.session_state['tune_best_rtp']}"
        elif msg.get("type") == "tune_done":
            st.session_state["tune_running"] = False
            if msg.get("stopped"):
                st.session_state["tune_status"] = "Tuning stopped."
            else:
                st.session_state["tune_status"] = "Tuning complete."
                tune_result = msg.get("result")
        elif msg.get("type") == "tune_error":
            st.session_state["tune_running"] = False
            st.session_state["tune_status"] = "Tuning error."
            st.error(msg.get("error"))

    # Render tuning status/progress
    st.progress(int(st.session_state["tune_pct"]))
    st.write(st.session_state["tune_status"])
    cols = st.columns(2)
    cols[0].metric("Tuning iteration", st.session_state["tune_iter"])
    cols[1].metric("Best RTP so far", st.session_state["tune_best_rtp"])

    if tune_result:
        quick = tune_result["quick_eval"]
        conf = tune_result["confirm_eval"]
        st.success("Tuning complete.")
        st.write(
            {
                "Target RTP": f"{tune_result['target_rtp']*100:.4f}%",
                "Quick RTP": f"{quick['rtp']*100:.4f}%",
                "Confirm RTP": f"{conf['rtp']*100:.4f}%",
                "Win freq (confirm)": f"{conf['win_frequency']*100:.4f}%",
                "Volatility σ (confirm)": f"{conf['volatility_std']:.6f}",
            }
        )
        tuned_weights = tune_result["best_weights"]
        tuned_df = pd.DataFrame({"symbol": symbols, "weight": tuned_weights})
        st.dataframe(tuned_df, use_container_width=True)

# Auto-refresh while background work is running (sim only)
if st.session_state.get("sim_running"):
    time.sleep(0.2)
    st.rerun()