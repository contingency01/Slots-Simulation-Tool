# Adjustable slot configuration

# Grid size
reel_count = 5     # number of reels (columns)
reel_rows = 3      # number of rows per reel (0..reel_rows-1)

# Symbols and parallel weights (higher = more common)
symbols = ['A', 'K', 'Q', 'J', '10', '9', 'Wild', 'Bonus']
symbolWeights = [9.732842, 11.875506, 12.778515, 12.943503, 16.232086, 17.029137, 0.555804, 0.527726]

# Paytable: payouts for N-of-a-kind (keyed by symbol -> {count: payout})
paytable = {
    'A':    {3: 10, 4: 50, 5: 200},
    'K':    {3: 8,  4: 40, 5: 150},
    'Q':    {3: 6,  4: 30, 5: 120},
    'J':    {3: 5,  4: 20, 5: 100},
    '10':   {3: 4,  4: 15, 5: 80},
    '9':    {3: 3,  4: 10, 5: 50},
    'Wild': {3: 50, 4: 200, 5: 1000},   # Wild pays if all wilds
    'Bonus':{3: 0,  4: 0,   5: 0},      # set as-needed
}

# Paylines: each payline is a list of `reel_count` row indices (0..reel_rows-1)
# Update these if you change reel_count or reel_rows.
paylines = [
    # Simple 5-reel, 3-row example set
    [1, 1, 1, 1, 1],  # middle row across
    [0, 0, 0, 0, 0],  # top row across
    [2, 2, 2, 2, 2],  # bottom row across
    [0, 1, 2, 1, 0],  # V pattern
    [2, 1, 0, 1, 2],  # inverted V
]

#