"""Project-wide constants.

These are algorithm defaults and fixed values (Steam fees, rate limits, trade
ban) - NOT runtime configuration, so they live here instead of env settings.
"""

# --- Stage 4: realistic-price algorithm ---
#: Window (days) for the realistic sell price (median of recent history).
WINDOW_DAYS = 14
#: If the median of the last 3 days is more than this fraction above the
#: 7-day median, treat it as a fresh up-spike and use the 7-day median.
FRESH_SPIKE_PCT = 0.10
#: If the upper cluster median is more than this many times the window
#: median, the item has spike days - use the plain median (ignore spikes).
UPPER_SPIKE_RATIO = 1.42
#: If the current level (last-3-day median) is more than this many times the
#: 90-day median, the item is at a fresh price peak - cap at the 90-day level.
PEAK_THRESHOLD = 1.40
#: Spike-passed: the 14-day median is more than this many times the 90-day
#: median while the last-3-day level fell back to the 90-day level.
SPIKE_PASSED_RATIO = 1.15
#: Steep-fall forecast: relative daily slope below this in BOTH the 30-day and
#: 14-day windows means the item is falling.
FORECAST_SLOPE_PCT = 0.01
#: How many days ahead the steep-fall forecast projects.
FORECAST_HORIZON_DAYS = 11
#: Minimum history length (days) for the steep-fall forecast.
FORECAST_MIN_DAYS = 30
#: If the last-7-day level is more than this fraction below the realistic,
#: the realistic is stale - use the current level.
STALE_PCT = 0.05
#: Bimodal items: the upper cluster must be more than this many times the
#: realistic to raise the realistic to the upper cluster.
BIMOD_OVER = 1.10
#: Bimodal items: min days (of the last 14) spent in the upper cluster half
#: for the raise to apply (a fresh 2-3 day spike is not an established level).
BIMOD_MIN_DAYS = 5
#: Spike-inflated: the 14-day median is more than this many times the 90-day
#: median while the 30-day median is still at the 90-day level.
SPIKE_INFLATED_RATIO = 1.25
#: Spike-inflated: the 30-day median must be at most this many times the
#: 90-day median.
SPIKE_INFLATED_MED30 = 1.05
#: Fresh-wave: the last-7-day level is more than this many times the 90-day
#: median AND more than ``FRESH_WAVE_PREV_RATIO`` times the previous week.
FRESH_WAVE_RATIO = 1.25
#: Fresh-wave: the last-7-day level is more than this many times the previous
#: week (the elevation started this week).
FRESH_WAVE_PREV_RATIO = 1.15
#: Spike-fade: the 14-day median is more than this many times the 90-day
#: median on an otherwise stable history.
SPIKE_FADE_RATIO = 1.15
#: Spike-fade: max coefficient of variation of the 90-day history (a stable
#: base, not a volatile item).
STABLE_BASE_CV = 0.20
#: Spike-fade realistic is the 90-day level raised by this fraction (the item
#: settles slightly above its old base after a spike).
SPIKE_FADE_BUFFER = 0.11
#: Largest gap in the recent prices (fraction of the median) that splits the
#: chart into two clusters (bimodal items use the cluster midpoint).
BIMODAL_GAP_THRESHOLD = 0.08
#: Min ratio recent/prior window medians; below this = significant falling trend.
MIN_TREND_RATIO = 0.7
#: Max ratio recent/prior window medians (a sharp spike up over the horizon).
MAX_TREND_RATIO = 2.5
#: Horizon (days) for the falling-trend check (last 14 days).
TREND_HORIZON_DAYS = 14
#: Exclude items whose price changed more than this % over the last 3 days.
MAX_3D_CHANGE_PCT = 60.0

# --- Trading ---
#: Sell fee (Steam 5% + publisher 10% for Rust = 0.15).
SELL_FEE_RATE = 0.15
#: Max acceptable loss before the item is flagged MANUAL.
MAX_LOSS_PCT = 10.0
#: How far above the current highest buy order to bid (UAH) - the minimum
#: Steam increment is 0.01.
BUY_ORDER_MARGIN_UAH = 0.01
#: History snapshot length (entries) stored in the buy-order meta.
HISTORY_SNAPSHOT_LEN = 60
#: 7-day market hold after a purchase (cannot list before it expires).
TRADE_BAN_DAYS = 7
#: Min relative price jump between consecutive sell levels to count as a
#: strong gap (a "strong level" worth standing in front of).
SELL_GAP_THRESHOLD = 0.10

# --- Collection ---
#: How many days of price history to keep/fetch - the realistic formula only
#: uses a 90-day window.
PRICE_HISTORY_DAYS = 90
#: Flush batch size; also the progress-log interval.
BATCH_SIZE = 100

# --- Steam ---
#: Steam currency code for UAH (the account currency).
STEAM_CURRENCY_UAH = 18

# --- Retry / circuit breaker ---
#: Max attempts on a persistent 429.
MAX_429_ATTEMPTS = 100
#: Max attempts on transient connection errors.
MAX_CONNECTION_ATTEMPTS = 6
#: Consecutive failures before the circuit breaker opens.
MAX_CONSECUTIVE_FAILURES = 5
#: How long the circuit stays open (seconds).
CIRCUIT_COOLDOWN = 300.0
#: First 429 backoff (seconds); doubles up to MAX_429_BACKOFF.
RETRY_429_BACKOFF_START = 5.0
#: Max 429 backoff (seconds).
RETRY_429_BACKOFF_MAX = 300.0
