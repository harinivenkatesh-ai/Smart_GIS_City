# Measured benchmark results

*Generated automatically from `giscore/benchmarks/results/benchmarks.json`*

* Run: 2026-09-11T03:54:57+00:00
* Python 3.13.14 on Linux-6.1.158+-x86_64-with-glibc2.41
* Trials per query set: **3**, queries per size: **30**, k = **5**
* Quad Tree capacity C = 4, R-Tree max entries M = 8
* Timer: `time.perf_counter`. Correctness re-verified against brute force on every row.

## Uniform distribution

### kNN, k = 5 — mean milliseconds per query

| n | Linear Scan | 1D Index (X) | Quad Tree | R-Tree | Quad speed-up | R-Tree speed-up | points examined lin / quad / rtree |
|---|---|---|---|---|---|---|---|
| 100 | 0.0221 | 0.0171 | 0.0126 | 0.0109 | 1.8× | 2.0× | 100 / 11 / 14 |
| 500 | 0.1297 | 0.0335 | 0.0156 | 0.0149 | 8.3× | 8.7× | 500 / 13 / 19 |
| 1000 | 0.2552 | 0.0440 | 0.0171 | 0.0178 | 15.0× | 14.4× | 1000 / 12 / 20 |
| 5000 | 2.3873 | 0.0858 | 0.0231 | 0.0289 | 103.5× | 82.5× | 5000 / 14 / 28 |
| 10000 | 4.8342 | 0.1116 | 0.0186 | 0.0290 | 260.1× | 166.5× | 10000 / 13 / 32 |
| 20000 | 9.1311 | 0.1576 | 0.0197 | 0.0396 | 462.5× | 230.5× | 20000 / 13 / 40 |
| 50000 | 39.1573 | 0.3753 | 0.0212 | 0.0549 | 1842.9× | 713.8× | 50000 / 12 / 42 |
| 100000 | 144.1518 | 0.6854 | 0.0483 | 0.1166 | 2984.7× | 1236.0× | 100000 / 13 / 47 |

### Range query — window = 0.1% of the data area (mean ms per query)

| n | Linear Scan | 1D Index (X) | Quad Tree | R-Tree | Quad speed-up | R-Tree speed-up | results/query |
|---|---|---|---|---|---|---|---|
| 100 | 0.0030 | 0.0007 | 0.0041 | 0.0029 | 0.7× ⚠ | 1.0× | 0 |
| 500 | 0.0144 | 0.0012 | 0.0046 | 0.0049 | 3.2× | 2.9× | 2 |
| 1000 | 0.0279 | 0.0018 | 0.0062 | 0.0064 | 4.5× | 4.4× | 2 |
| 5000 | 0.1385 | 0.0072 | 0.0119 | 0.0144 | 11.7× | 9.6× | 6 |
| 10000 | 0.3550 | 0.0172 | 0.0174 | 0.0265 | 20.4× | 13.4× | 11 |
| 20000 | 0.6532 | 0.0449 | 0.0286 | 0.0448 | 22.8× | 14.6× | 20 |
| 50000 | 1.3098 | 0.1093 | 0.0528 | 0.0865 | 24.8× | 15.1× | 47 |
| 100000 | 2.6705 | 0.2451 | 0.1103 | 0.1652 | 24.2× | 16.2× | 97 |

⚠ = the tree was *slower* than the linear scan for that row (see the note below).

### Range query — window = 1% of the data area (mean ms per query)

| n | Linear Scan | 1D Index (X) | Quad Tree | R-Tree | Quad speed-up | R-Tree speed-up | results/query |
|---|---|---|---|---|---|---|---|
| 100 | 0.0031 | 0.0009 | 0.0039 | 0.0034 | 0.8× ⚠ | 0.9× ⚠ | 1 |
| 500 | 0.0163 | 0.0026 | 0.0093 | 0.0079 | 1.8× | 2.1× | 6 |
| 1000 | 0.0305 | 0.0048 | 0.0129 | 0.0116 | 2.4× | 2.6× | 11 |
| 5000 | 0.1599 | 0.0218 | 0.0427 | 0.0401 | 3.7× | 4.0× | 46 |
| 10000 | 0.3732 | 0.0565 | 0.0816 | 0.0837 | 4.6× | 4.5× | 95 |
| 20000 | 0.6136 | 0.1250 | 0.1502 | 0.1439 | 4.1× | 4.3× | 186 |
| 50000 | 1.5040 | 0.3696 | 0.3464 | 0.3528 | 4.3× | 4.3× | 475 |
| 100000 | 2.9990 | 0.7734 | 0.8088 | 0.7596 | 3.7× | 3.9× | 952 |

⚠ = the tree was *slower* than the linear scan for that row (see the note below).

### Range query — window = 5% of the data area (mean ms per query)

| n | Linear Scan | 1D Index (X) | Quad Tree | R-Tree | Quad speed-up | R-Tree speed-up | results/query |
|---|---|---|---|---|---|---|---|
| 100 | 0.0039 | 0.0013 | 0.0066 | 0.0051 | 0.6× ⚠ | 0.8× ⚠ | 5 |
| 500 | 0.0194 | 0.0048 | 0.0215 | 0.0164 | 0.9× ⚠ | 1.2× | 24 |
| 1000 | 0.0373 | 0.0090 | 0.0334 | 0.0272 | 1.1× | 1.4× | 47 |
| 5000 | 0.1983 | 0.0486 | 0.1617 | 0.1259 | 1.2× | 1.6× | 226 |
| 10000 | 0.3733 | 0.1167 | 0.2798 | 0.2288 | 1.3× | 1.6× | 456 |
| 20000 | 0.7131 | 0.2941 | 0.6120 | 0.4896 | 1.2× | 1.5× | 910 |
| 50000 | 1.7528 | 0.8659 | 1.5230 | 1.2774 | 1.2× | 1.4× | 2299 |
| 100000 | 4.2054 | 2.2080 | 4.1932 | 3.6692 | 1.0× | 1.1× | 4582 |

⚠ = the tree was *slower* than the linear scan for that row (see the note below).

### Index build time (one-off, milliseconds)

| n | Linear Scan | 1D Index (X) | Quad Tree | R-Tree |
|---|---|---|---|---|
| 100 | 0.0 | 0.0 | 0.3 | 3.0  |
| 500 | 0.0 | 0.1 | 1.7 | 17.4  |
| 1000 | 0.0 | 0.2 | 3.6 | 38.1  |
| 5000 | 0.1 | 0.9 | 26.1 | 235.2  |
| 10000 | 0.1 | 1.9 | 39.0 | 406.1  |
| 20000 | 0.2 | 4.4 | 84.9 | 1029.7  |
| 50000 | 0.6 | 11.9 | 242.2 | 2683.3  |
| 100000 | 1.3 | 30.4 | 1280.7 | 7096.8  |

## Clustered distribution

### kNN, k = 5 — mean milliseconds per query

| n | Linear Scan | 1D Index (X) | Quad Tree | R-Tree | Quad speed-up | R-Tree speed-up | points examined lin / quad / rtree |
|---|---|---|---|---|---|---|---|
| 100 | 0.0167 | 0.0172 | 0.0143 | 0.0076 | 1.2× | 2.2× | 100 / 10 / 12 |
| 500 | 0.1642 | 0.0647 | 0.0532 | 0.0199 | 3.1× | 8.3× | 500 / 13 / 17 |
| 1000 | 0.1960 | 0.1183 | 0.0206 | 0.0129 | 9.5× | 15.2× | 1000 / 12 / 18 |
| 5000 | 1.8581 | 0.6561 | 0.0297 | 0.0308 | 62.6× | 60.3× | 5000 / 15 / 21 |
| 10000 | 5.7888 | 0.9464 | 0.0335 | 0.0508 | 172.7× | 114.0× | 10000 / 16 / 37 |
| 20000 | 12.4973 | 1.5275 | 0.0333 | 0.0475 | 375.7× | 263.2× | 20000 / 16 / 33 |
| 50000 | 45.0685 | 1.8400 | 0.0238 | 0.0405 | 1892.3× | 1112.4× | 50000 / 16 / 33 |
| 100000 | 136.3498 | 2.4427 | 0.0296 | 0.1453 | 4607.7× | 938.5× | 100000 / 14 / 59 |

### Range query — window = 0.1% of the data area (mean ms per query)

| n | Linear Scan | 1D Index (X) | Quad Tree | R-Tree | Quad speed-up | R-Tree speed-up | results/query |
|---|---|---|---|---|---|---|---|
| 100 | 0.0021 | 0.0004 | 0.0019 | 0.0010 | 1.1× | 2.0× | 0 |
| 500 | 0.0096 | 0.0007 | 0.0022 | 0.0013 | 4.4× | 7.3× | 0 |
| 1000 | 0.0186 | 0.0011 | 0.0020 | 0.0012 | 9.1× | 15.0× | 0 |
| 5000 | 0.0969 | 0.0042 | 0.0033 | 0.0023 | 29.2× | 42.8× | 1 |
| 10000 | 0.4005 | 0.0109 | 0.0075 | 0.0083 | 53.6× | 48.0× | 2 |
| 20000 | 0.5960 | 0.0376 | 0.0152 | 0.0166 | 39.2× | 35.9× | 12 |
| 50000 | 1.7039 | 0.2238 | 0.0454 | 0.0532 | 37.5× | 32.0× | 33 |
| 100000 | 2.9465 | 0.2112 | 0.0847 | 0.1367 | 34.8× | 21.6× | 61 |

⚠ = the tree was *slower* than the linear scan for that row (see the note below).

### Range query — window = 1% of the data area (mean ms per query)

| n | Linear Scan | 1D Index (X) | Quad Tree | R-Tree | Quad speed-up | R-Tree speed-up | results/query |
|---|---|---|---|---|---|---|---|
| 100 | 0.0052 | 0.0006 | 0.0025 | 0.0012 | 2.1× | 4.5× | 0 |
| 500 | 0.0102 | 0.0014 | 0.0042 | 0.0019 | 2.4× | 5.2× | 2 |
| 1000 | 0.0200 | 0.0023 | 0.0048 | 0.0029 | 4.2× | 6.9× | 4 |
| 5000 | 0.1102 | 0.0145 | 0.0138 | 0.0089 | 8.0× | 12.4× | 21 |
| 10000 | 0.4030 | 0.0400 | 0.0461 | 0.0361 | 8.7× | 11.2× | 47 |
| 20000 | 0.6361 | 0.1225 | 0.1203 | 0.0884 | 5.3× | 7.2× | 110 |
| 50000 | 1.5800 | 0.4364 | 0.3441 | 0.2949 | 4.6× | 5.4× | 347 |
| 100000 | 2.8709 | 0.8952 | 0.7016 | 0.6271 | 4.1× | 4.6× | 650 |

⚠ = the tree was *slower* than the linear scan for that row (see the note below).

### Range query — window = 5% of the data area (mean ms per query)

| n | Linear Scan | 1D Index (X) | Quad Tree | R-Tree | Quad speed-up | R-Tree speed-up | results/query |
|---|---|---|---|---|---|---|---|
| 100 | 0.0026 | 0.0008 | 0.0045 | 0.0022 | 0.6× ⚠ | 1.2× | 2 |
| 500 | 0.0113 | 0.0026 | 0.0098 | 0.0046 | 1.2× | 2.5× | 12 |
| 1000 | 0.0223 | 0.0049 | 0.0174 | 0.0077 | 1.3× | 2.9× | 23 |
| 5000 | 0.1509 | 0.0323 | 0.0917 | 0.0566 | 1.6× | 2.7× | 117 |
| 10000 | 0.4878 | 0.1051 | 0.2978 | 0.1861 | 1.6× | 2.6× | 337 |
| 20000 | 0.7816 | 0.3620 | 0.5850 | 0.4314 | 1.3× | 1.8× | 728 |
| 50000 | 1.4712 | 1.1902 | 1.6180 | 1.3294 | 0.9× ⚠ | 1.1× | 2164 |
| 100000 | 3.6159 | 2.0292 | 4.4874 | 3.3052 | 0.8× ⚠ | 1.1× | 4061 |

⚠ = the tree was *slower* than the linear scan for that row (see the note below).

### Index build time (one-off, milliseconds)

| n | Linear Scan | 1D Index (X) | Quad Tree | R-Tree |
|---|---|---|---|---|
| 100 | 0.0 | 0.0 | 0.3 | 2.0  |
| 500 | 0.0 | 0.1 | 1.8 | 15.2  |
| 1000 | 0.0 | 0.1 | 9.0 | 30.9  |
| 5000 | 0.1 | 0.9 | 30.9 | 233.8  |
| 10000 | 0.1 | 2.1 | 65.9 | 499.1  |
| 20000 | 0.2 | 4.5 | 110.8 | 923.8  |
| 50000 | 0.4 | 10.8 | 448.5 | 2711.0  |
| 100000 | 1.1 | 25.1 | 1016.0 | 5984.1  |

## Dynamic insertion (500 inserts into an index of n = 10 000)

| distribution | Linear Scan | 1D Index (X) | Quad Tree | R-Tree | all searchable |
|---|---|---|---|---|---|
| uniform | 0.0001 ms | 0.0023 ms | 0.0087 ms | 0.0548 ms | yes |
| clustered | 0.0001 ms | 0.0016 ms | 0.0069 ms | 0.0524 ms | yes |

## How to read these tables honestly

1. **kNN is where spatial indexing wins.** At n = 100 000 the Quad Tree examines roughly a dozen POIs instead of 100 000 — that is the whole reason it is thousands of times faster, and the 'points examined' column shows it directly rather than asking you to trust the timing.
2. **Range queries win less, and sometimes lose.** Building the answer costs O(r) no matter which structure you use. With a window covering 5% of the area, that fixed cost dominates and the trees' bookkeeping can make them *slower* than a plain scan (marked ⚠). With a 0.1% window the trees win by 15–25×. Both regimes are reported; neither is hidden.
3. **Small n favours the linear scan.** At n = 100 the trees are often slower — constant factors dominate and there is nothing to prune. Spatial indexing only pays off once there is data worth skipping.
4. **Clustered data helps the R-Tree and can hurt the Quad Tree** at large windows: the Quad Tree's height grows with local density, which is exactly the behaviour discussed in `COMPLEXITY_ANALYSIS.md`.
5. **Every row was correctness-checked** against brute force at run time; a failed check prints `FAIL` and invalidates the row.

