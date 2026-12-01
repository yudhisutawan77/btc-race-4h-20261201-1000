# VALIDATION — btc-race-4h-20261201-1000

Semua angka di bawah dari simulator offline `/tmp/race-sim/sim.py`
(model fill sesuai RULES: fee 4 bps, slippage 2 bps, impact
constant-product vs open depth, fill di open bar berikutnya, flatten
akhir di last close) KECUALI yang ditandai "grade-local resmi".
Simulator tervalidasi melawan grade-local resmi untuk baseline
buy-and-hold: sim +$25.3151 vs resmi +$25.315108.

## Dev window (kit fresh, 1.440 bar, drift +290 bps)

| Varian | PnL (USDC) | Trade | Rolling-240 min/p10/med | Max DD | Keputusan |
|---|---|---|---|---|---|
| v1 trend-rider (EMA-12/48 cross exit, trail 80, stop −60) | −10,99 | 32 | 0 / 0 / 0 | 1,27% | DITOLAK: rugi + macet* |
| v1 diperbaiki (dust guard + sim integer) | −25,87 | 273 | 15 / 24 / 46 | 2,76% | DITOLAK: churn merugi |
| v2 core + sleeve dip SDIP=10 COOL=8 | +5,42 | 84 | 8 / 9 / 13 | 3,23% | count kurang |
| v2 dip SDIP=6 COOL=3 SMAXH=12 | +6,17 | 135 | 12 / 16 / 22 | 3,19% | count kurang |
| v2 dip SDIP=5 SMAXH=5 STAKE=25 | +2,86 | 195 | 22 / 25 / 32 | 3,43% | kandidat |
| v2 dip SDIP=6 SMAXH=5 STAKE=30 | +5,22 | 176 | 19 / 20 / 30 | 3,34% | min 19, tipis |
| v2 dip SDIP=6 SMAXH=5 STAKE=30 Q1=15 Q2=25 | **+3,75** | **197** | **24 / 26 / 34** | **3,35%** | **DIPILIH** |
| v2 dip SDIP=5 SMAXH=5 STAKE=25 Q1=20 Q2=35 | +3,01 | 197 | 23 / 26 / 33 | 3,43% | alternatif |
| v2 dip SDIP=6 SMAXH=6 STAKE=30 Q1=15 Q2=25 | +2,23 | 181 | 23 / 26 / 31 | 3,45% | alternatif |
| v2 reclaim SDIP=5 (strict, value-core) | +8,59 | 113 | 9 / 13 / 18 | 3,15% | count gagal |
| v2 reclaim SDIP=3 | +4,64 | 170 | 16 / 20 / 27 | 3,40% | OOS 29 Nov −$3,27 |
| v2 reclaim + latch | −1,80 | 147 | 16 / 18 / 24 | 3,23% | DITOLAK |
| core-only (tanpa sleeve) | +19,97 | 10 | 0 / 0 / 0 | 3,32% | gagal guardrail |
| buy-and-hold (baseline kit) | +25,32 | 1 | 0 / 0 / 0 | 3,33% | gagal guardrail |

\* v1 awal macet sesudah bar 293: order sell qty 0 (posisi dust dari
pembulatan float simulator) tidak pernah dapat fill → `_pending`
macet → bot diam 1.146 bar. Diperbaiki dengan dust guard
(qty ≤ 0 dianggap flat) + simulator memakai integer raw units seperti
harness asli. Bug kedua yang ditemukan lewat trace: fill qty buy di
simulator sempat dikali 1e8 dua kali → sleeve mengira qty 167.933 BTC
dan melikuidasi core; diperbaiki, sim lalu cocok dengan grade-local.

## Grade-local resmi (final)

```
status    finished
net PnL   3.750375 USDC
trading   197 trades, win rate 1.0, max drawdown 0.033457299,
          exposure 0.840851313, sharpe 0.004310687, 1 rejected
fees      8.403228 USDC; at 2x fees net PnL -6.965269 USDC
guardrails met (trades ok, symbols ok, drawdown ok)
L1 regrade  reproduced byte for byte
action_log_sha256 c1702114eb3d4a7b592bee41d5b08a78c529c415dfc6d3dcbfd5583a4e39338a
```

1 rejected = order buy di batch terakhir (seq 1439, `after_end`).

## Determinisme

Dua run simulator penuh: reply-log sha256 identik
`1ccef81e8127b8ad44ef5074dc4f99f09c79c7ee62eb6329d56a86bb09f83d18`
(PnL +3.7505, 197 trade, keduanya). Grade-local L1 regrade juga
"reproduced byte for byte".

## Out-of-sample (jendela dev kit lain, main.py final)

| Jendela | Drift | PnL | Trade | Rolling-240 min |
|---|---|---|---|---|
| 29 Nov 2026 (kit btc-race-4h-1500) | +104 bps | −$8,09 | 142 | 18 |
| 23 Nov 2026 (kit btc-race-24h-0511) | +364 bps | +$14,82 | 184 | 19 |

Kesimpulan jujur: PnL race sangat tergantung drift jendela race.
Di jendela drift rendah bot ini merugi; di jendela drift tinggi
untung besar. Dev gate (jendela ini, +290 bps) lolos +$3,75.

## Fakta pasar dari dev window (yang membentuk strategi)

- Drift +290 bps / 1.440 bar; 1-menit return SD 7,5 bps; 113 bar flat.
- Autokorelasi lag-1 return +0,11; lag ≥ 2 ≈ 0/negatif.
- Sinyal diukur: momentum 1-bar → +1,3 bps/bar berikutnya;
  dip >10 bps di bawah EMA-10 → +3,4 bps/10 bar; dip >15 bps →
  +4,9 bps/10 bar. Semua di bawah biaya round trip ~14 bps per
  $100 — jadi sleeve TIDAK BISA profit; ia dibeli sebagai biaya
  trade count (~$0,20/siklus).
- Rolling 240-bar drift: min −210, p10 −126, median +43, max +291 bps.

## Uji grader-style ENTRY_OUT

| Kondisi | Exit | entry.txt |
|---|---|---|
| Normal, MAKEFUN_OUTPUT_DIR ter-set | 0 | terisi, `pnl_usdc=+3.750464 trades=197 maxdd_bps=334` |
| cwd read-only, ENTRY_OUT unset, MAKEFUN_OUTPUT_DIR ter-set | 0 | byte-identik dengan run normal |
| ENTRY_OUT sebagai direktori | 0 | entry.txt di dalamnya, byte-identik |
| Tanpa env, cwd read-only | 0 | tidak crash, tidak ada file (best-effort) |

## Parameter final (main.py)

FAST_SPAN=12, SLOW_SPAN=48, DIP_SPAN=10, SETUP_BARS=25,
SLICE=$100, CORE_TARGET=$900, CORE_BAND=$50,
SLEEVE=$100, SLEEVE_DIP_BPS=6, SLEEVE_TAKE_BPS=30,
SLEEVE_MAX_HOLD=5, SLEEVE_COOLDOWN=3, SLEEVE_EXIT_MIN=$105,
QUIET_LOOSEN_BARS=15 (dip → 3 bps),
QUIET_PROBE_BARS=25 (probe close > EMA-12), MAX_SLIP_BPS=100.
