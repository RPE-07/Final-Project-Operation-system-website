# OpenStack System Log Analysis — Quantitative Results Summary

- **Dataset Mode**: `SAMPLE_2K`
- **Total Parsed Log Records**: `2,000` lines
- **Sampling Period**: `2017-05-16 00:00:00.008000` to `2017-05-16 00:14:47.687000` (Span: `0:14:47.679000`)
- **Unique Components**: `10` | **Unique Templates**: `48`
- **Log Level Breakdown**: `{'INFO': 1969, 'WARNING': 31}`
- **Burst Threshold (95th Percentile)**: `163.00` (events / min), detected `1` burst intervals.
- **Instance-Level Anomaly Detection (Heuristic vs. Ground Truth)**:
  - Evaluated VM Instances: `45` (Known Anomaly Labels: `0`)
  - Confusion Counts: `TP=0`, `FP=5`, `TN=40`, `FN=0`
  - Metrics: `Precision = 0.0000`, `Recall = 0.0000`, `F1 = 0.0000`
