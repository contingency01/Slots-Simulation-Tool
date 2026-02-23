import sys
import gameConfig
import random
import argparse
import math
import time


# Read configurable values with sensible defaults
num_reels = getattr(gameConfig, 'reel_count', 5)
rows = getattr(gameConfig, 'reel_rows', 3)


paylines = gameConfig.paylines
symbols = gameConfig.symbols
paytable = gameConfig.paytable
weights = gameConfig.symbolWeights

def validate_config():
    if not isinstance(num_reels, int) or num_reels <= 0:
        print(f"Error: gameConfig.reel_count must be a positive int (got {num_reels})")
        sys.exit(1)
    if not isinstance(rows, int) or rows <= 0:
        print(f"Error: gameConfig.reel_rows must be a positive int (got {rows})")
        sys.exit(1)

    if not isinstance(symbols, (list, tuple)) or not isinstance(weights, (list, tuple)):
        print("Error: gameConfig.symbols and gameConfig.symbolWeights must be lists/tuples")
        sys.exit(1)
    if len(symbols) == 0:
        print("Error: gameConfig.symbols is empty")
        sys.exit(1)
    if len(symbols) != len(weights):
        print(f"Error: symbols and symbolWeights length mismatch: {len(symbols)} != {len(weights)}")
        sys.exit(1)

    if not isinstance(paylines, (list, tuple)):
        print("Error: gameConfig.paylines must be a list/tuple")
        sys.exit(1)
    for pi, pl in enumerate(paylines):
        if not isinstance(pl, (list, tuple)):
            print(f"Error: payline {pi} is not a list/tuple")
            sys.exit(1)
        if len(pl) != num_reels:
            print(f"Error: payline {pi} length ({len(pl)}) does not match reel_count ({num_reels})")
            sys.exit(1)
        for idx in pl:
            if not isinstance(idx, int) or idx < 0 or idx >= rows:
                print(f"Error: payline {pi} contains invalid row index {idx} (allowed 0..{rows-1})")
                sys.exit(1)

    # Optional warning if paytable missing entries
    missing = [s for s in symbols if s not in paytable and s not in ('Wild', 'Bonus')]
    if missing:
        print(f"Warning: paytable missing entries for symbols: {missing}")

validate_config()

class Spin:
    def __init__(self, seed: int | None = None, rng: random.Random | None = None, symbol_weights: list[float] | None = None):
        # reels: list of columns, each column is a list of `rows` entries
        self.reels = [[None for _ in range(rows)] for _ in range(num_reels)]
        # Use a per-instance RNG for reproducibility and future multiprocessing friendliness
        self.rng = rng if rng is not None else random.Random(seed)
        # Allow overriding symbol weights per spin/simulation run
        self.symbol_weights = symbol_weights

    def generate_spin(self):
        # Use random.choices to pick symbols according to symbolWeights.
        # random.choices returns a list; k=1 so take [0].
        if not symbols:
            raise RuntimeError("No symbols configured")
        for i in range(num_reels):
            for j in range(rows):
                w = self.symbol_weights if self.symbol_weights is not None else weights
                self.reels[i][j] = self.rng.choices(symbols, weights=w, k=1)[0]

    def display_spin(self):
        for j in range(rows):
            print(' | '.join(self.reels[i][j] for i in range(num_reels)))

    # ...existing code...
    def evaluate_spin(self):
        total_win = 0
        for line in paylines:
            # Build symbols along the payline (left-to-right)
            line_symbols = [self.reels[i][line[i]] for i in range(num_reels)]

            # If the leftmost symbol is Bonus, no win on this line (Wild does NOT substitute Bonus)
            if line_symbols[0] == 'Bonus':
                continue

            # Find base symbol: first non-Wild non-Bonus from the left
            base = None
            for s in line_symbols:
                if s not in ('Wild', 'Bonus'):
                    base = s
                    break

            # If no base found:
            # - all Wild -> count as Wild wins
            # - mix of Wild and Bonus -> no win (Wild doesn't substitute Bonus)
            if base is None:
                if all(s == 'Wild' for s in line_symbols):
                    count = len(line_symbols)
                    total_win += paytable.get('Wild', {}).get(count, 0)
                continue

            # Count consecutive matches from the left (base or Wild). Stop on first non-matching symbol.
            count = 0
            for s in line_symbols:
                if s == base or s == 'Wild':
                    count += 1
                else:
                    break

            # Pay only for 3+ consecutive matches (adjust threshold if your paytable differs)
            if count >= 3:
                total_win += paytable.get(base, {}).get(count, 0)
        return total_win


def simulate(n_spins: int, seed: int | None = None, bet: float = 1.0, progress_every: int | None = None, symbol_weights: list[float] | None = None):
    """Run a Monte Carlo simulation and report RTP, win frequency, and volatility.

    Definitions used:
    - RTP = total_payout / total_bet
    - Win frequency = P(payout > 0)
    - Volatility = standard deviation of payout per spin (in bet units if paytable uses multipliers)

    Notes:
    - This is a simple baseline meant for correctness and easy iteration.
    - For large n_spins, consider multiprocessing + chunked reduction later.
    """
    if not isinstance(n_spins, int) or n_spins <= 0:
        raise ValueError("n_spins must be a positive integer")
    if bet <= 0:
        raise ValueError("bet must be positive")

    spin = Spin(seed=seed, symbol_weights=symbol_weights)

    total_payout = 0.0
    total_bet = float(n_spins) * float(bet)
    win_count = 0

    # Welford's online algorithm for mean/variance of payout per spin
    mean = 0.0
    m2 = 0.0
    k = 0

    t0 = time.time()
    for i in range(1, n_spins + 1):
        spin.generate_spin()
        payout = float(spin.evaluate_spin()) * float(bet)

        total_payout += payout
        if payout > 0:
            win_count += 1

        k += 1
        delta = payout - mean
        mean += delta / k
        delta2 = payout - mean
        m2 += delta * delta2

        if progress_every and (i % progress_every == 0):
            elapsed = time.time() - t0
            print(f"Simulated {i:,}/{n_spins:,} spins... ({elapsed:.1f}s)")

    # Population variance/std (divide by n). If you prefer sample std, divide by (n-1) when n>1.
    variance = (m2 / k) if k > 0 else 0.0
    std_dev = math.sqrt(variance)

    rtp = (total_payout / total_bet) if total_bet > 0 else 0.0
    win_freq = (win_count / n_spins) if n_spins > 0 else 0.0

    return {
        "spins": n_spins,
        "bet": bet,
        "total_bet": total_bet,
        "total_payout": total_payout,
        "rtp": rtp,
        "win_frequency": win_freq,
        "volatility_std": std_dev,
        "volatility_variance": variance,
        "mean_payout": mean,
    }


def _symbol_value(sym: str) -> float:
    """Heuristic 'value' for ordering symbols by paytable value.

    We use the maximum payout multiplier available in the paytable for that symbol.
    Symbols without entries are treated as 0. Bonus is treated as very high to keep it rare if tuned.
    """
    if sym == 'Bonus':
        # Bonus doesn't pay line wins in this prototype; treat as very high value to keep rare.
        return float('inf')
    entries = paytable.get(sym, {})
    if not isinstance(entries, dict) or not entries:
        return 0.0
    try:
        return float(max(entries.values()))
    except Exception:
        return 0.0


def _enforce_monotone_decreasing_by_value(symbols_ordered_low_to_high: list[str], candidate_weights_map: dict[str, float],
                                         min_weight: float = 1e-6, strict_ratio: float = 0.999) -> dict[str, float]:
    """Project weights to satisfy:

    - w(sym) > 0
    - w is strictly decreasing as symbol value increases (i.e., along low->high ordering)

    We enforce strictness by ensuring w[i] <= w[i-1] * strict_ratio.
    """
    out = dict(candidate_weights_map)
    prev = None
    for sym in symbols_ordered_low_to_high:
        w = float(out.get(sym, min_weight))
        if w <= 0:
            w = min_weight
        if prev is None:
            # First symbol in low->high ordering
            out[sym] = max(w, min_weight)
            prev = out[sym]
            continue
        # enforce w <= prev * strict_ratio
        upper = prev * strict_ratio
        if w > upper:
            w = upper
        if w < min_weight:
            w = min_weight
        out[sym] = w
        prev = w
    return out


def tune_weights_for_rtp(
    target_rtp: float = 0.96,
    n_iter: int = 400,
    n_spins: int = 10_000,
    seed: int = 123,
    bet: float = 1.0,
    step_scale: float = 0.15,
    min_weight: float = 1e-4,
    strict_ratio: float = 0.999,
    exclude_symbols: tuple[str, ...] = (),
    confirm_spins: int = 100_000,
    *,
    progress_callback=None,
) -> dict:
    """Self-tune symbol weights to approach a target RTP.

    Approach:
    - Order symbols by paytable value (low -> high).
    - Maintain a candidate weight per symbol.
    - Propose small multiplicative mutations in log-space.
    - Project back to constraints: positive + strictly decreasing by value.
    - Evaluate RTP via Monte Carlo using Common Random Numbers (same seed per evaluation) to reduce noise.
    - Keep best candidate; accept improvements (simple hill-climb).

    Returns a dict with best weights + quick/confirm stats.
    """
    if target_rtp <= 0 or target_rtp >= 2:
        raise ValueError("target_rtp should be a sensible fraction like 0.96")
    if n_iter <= 0 or n_spins <= 0:
        raise ValueError("n_iter and n_spins must be positive")

    # Symbols we will consider tuning
    sym_list = list(symbols)
    excl = set(exclude_symbols)

    # Determine ordering by paytable value (low->high)
    ordered = sorted([s for s in sym_list if s not in excl], key=_symbol_value)

    # Start from current weights (from gameConfig) as baseline
    current_map = {s: float(w) for s, w in zip(sym_list, weights)}
    for s in ordered:
        if current_map.get(s, 0.0) <= 0:
            current_map[s] = min_weight

    # Project baseline to satisfy monotonic constraint
    current_map = _enforce_monotone_decreasing_by_value(ordered, current_map, min_weight=min_weight, strict_ratio=strict_ratio)

    # Helper to build weights list in original symbol order
    def map_to_weight_list(m: dict[str, float]) -> list[float]:
        return [float(m[s]) for s in sym_list]

    # Score function
    def loss_from_stats(st: dict) -> float:
        # squared error on RTP
        return (st["rtp"] - target_rtp) ** 2

    # Evaluate baseline (CRN seed)
    best_stats = simulate(n_spins=n_spins, seed=seed, bet=bet, symbol_weights=map_to_weight_list(current_map))
    best_loss = loss_from_stats(best_stats)
    best_map = dict(current_map)

    # Hill-climb with decaying step
    rng = random.Random(seed + 99991)
    for it in range(1, n_iter + 1):
        # decay step slightly to stabilize
        temp = 1.0 - (it - 1) / max(1, n_iter)
        step = step_scale * (0.25 + 0.75 * temp)

        cand = dict(best_map)

        # Mutate a few symbols (excluding first one to keep scale somewhat stable)
        n_mut = 1 if len(ordered) < 8 else 2
        for _ in range(n_mut):
            sym = rng.choice(ordered)
            # multiplicative mutation in log-space
            factor = math.exp(rng.gauss(0.0, step))
            cand[sym] = max(min_weight, float(cand.get(sym, min_weight)) * factor)

        # Re-project to constraints
        cand = _enforce_monotone_decreasing_by_value(ordered, cand, min_weight=min_weight, strict_ratio=strict_ratio)

        cand_stats = simulate(n_spins=n_spins, seed=seed, bet=bet, symbol_weights=map_to_weight_list(cand))
        cand_loss = loss_from_stats(cand_stats)

        if cand_loss < best_loss:
            best_loss = cand_loss
            best_stats = cand_stats
            best_map = cand

        # Optional: early exit if we're already very close
        if abs(best_stats["rtp"] - target_rtp) < 0.0005:
            break

    # Confirm with a larger run to reduce Monte Carlo noise
    confirm_stats = simulate(n_spins=confirm_spins, seed=seed, bet=bet, symbol_weights=map_to_weight_list(best_map))

    return {
        "target_rtp": target_rtp,
        "ordered_by_value_low_to_high": ordered,
        "best_weights": map_to_weight_list(best_map),
        "best_weights_map": best_map,
        "quick_eval": best_stats,
        "confirm_eval": confirm_stats,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Thocky: simple slot prototype + simulator")
    parser.add_argument("--simulate", "-n", type=int, default=0, help="Run N simulated spins")
    parser.add_argument("--seed", type=int, default=None, help="Seed for RNG (reproducible simulation)")
    parser.add_argument("--bet", type=float, default=1.0, help="Bet per spin (default 1.0)")
    parser.add_argument("--progress", type=int, default=0, help="Print progress every K spins (0 = off)")
    parser.add_argument("--tune", action="store_true", help="Run self-tuning to target RTP")
    parser.add_argument("--target-rtp", type=float, default=0.96, help="Target RTP for tuning (default 0.96)")
    parser.add_argument("--iters", type=int, default=400, help="Tuning iterations (default 400)")
    parser.add_argument("--chunk", type=int, default=10000, help="Spins per tuning evaluation (default 10000)")
    parser.add_argument("--confirm", type=int, default=100000, help="Confirmation spins for best result (default 100000)")
    args = parser.parse_args()

    if args.tune:
        result = tune_weights_for_rtp(
            target_rtp=args.target_rtp,
            n_iter=args.iters,
            n_spins=args.chunk,
            seed=(args.seed if args.seed is not None else 123),
            bet=args.bet,
            confirm_spins=args.confirm,
        )

        quick = result["quick_eval"]
        conf = result["confirm_eval"]
        print("\n=== Tuning Result ===")
        print(f"Target RTP:     {result['target_rtp'] * 100:.4f}%")
        print(f"Quick RTP:      {quick['rtp'] * 100:.4f}%  (spins={quick['spins']:,})")
        print(f"Confirm RTP:    {conf['rtp'] * 100:.4f}%  (spins={conf['spins']:,})")
        print(f"Win freq (C):   {conf['win_frequency'] * 100:.4f}%")
        print(f"Volatility σ(C):{conf['volatility_std']:.6f}")
        print("\nWeights (symbol order):")
        for s, w in zip(symbols, result["best_weights"]):
            print(f"  {s:>8s}: {w:.6f}")

    elif args.simulate and args.simulate > 0:
        stats = simulate(
            n_spins=args.simulate,
            seed=args.seed,
            bet=args.bet,
            progress_every=(args.progress if args.progress > 0 else None),
        )

        print("\n=== Simulation Results ===")
        print(f"Spins:          {stats['spins']:,}")
        print(f"Bet:            {stats['bet']}")
        print(f"Total bet:      {stats['total_bet']:.4f}")
        print(f"Total payout:   {stats['total_payout']:.4f}")
        print(f"RTP:            {stats['rtp'] * 100:.4f}%")
        print(f"Win frequency:  {stats['win_frequency'] * 100:.4f}%")
        print(f"Mean payout:    {stats['mean_payout']:.6f}")
        print(f"Volatility (σ): {stats['volatility_std']:.6f}")
        print(f"Variance:       {stats['volatility_variance']:.6f}")
    else:
        # Single spin (quick sanity check / play)
        slot_machine = Spin(seed=args.seed)
        slot_machine.generate_spin()
        slot_machine.display_spin()
        winnings = slot_machine.evaluate_spin()
        print(f"Total winnings: {winnings}")