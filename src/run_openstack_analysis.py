import csv
import html
import re
import statistics
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

# ==============================================================================
# [全域設定] 資料夾路徑與正則表達式 (Regular Expressions) 規則定義
# ==============================================================================
DATA_DIR = Path("data")       # 存放下載與解壓縮後的 OpenStack 原始資料集
OUTPUT_DIR = Path("outputs")  # 存放分析產出的 CSV 統計表、SVG 圖表與摘要報告
DATA_DIR.mkdir(exist_ok=True)
OUTPUT_DIR.mkdir(exist_ok=True)

# 1. 解析 OpenStack 單行原始日誌的正則表達式
# 原始日誌格式範例：
# nova-api.log.1.2017-05-16_13:53:08 2017-05-16 00:00:00.008 25746 INFO nova.osapi_compute.wsgi.server [req-...] Content...
LOG_PATTERN = re.compile(
    r"^(?P<Logrecord>\S+)\s+"             # 來源日誌檔名 (如 nova-api.log.1...)
    r"(?P<Date>\d{4}-\d{2}-\d{2})\s+"     # 日期 (YYYY-MM-DD)
    r"(?P<Time>\d{2}:\d{2}:\d{2}\.\d+)\s+" # 時間含毫秒 (HH:MM:SS.mmm)
    r"(?P<Pid>\d+)\s+"                    # 作業系統行程 ID (Process ID)
    r"(?P<Level>[A-Z]+)\s+"               # 日誌嚴重等級 (INFO, WARNING, ERROR, CRITICAL)
    r"(?P<Component>\S+)\s+"              # OpenStack 系統服務元件名稱
    r"\[(?P<ADDR>[^\]]*)\]\s+"            # 請求追蹤識別碼 (Request ID / Context)
    r"(?P<Content>.*)$"                   # 實際事件訊息內容
)

# 2. 萃取虛擬機實例識別碼 (VM Instance UUID) 的正則表達式
# 用途：將日誌事件對應到特定的 VM，以便與官方 anomaly_labels.txt 真實故障標籤比對
INSTANCE_UUID_PATTERN = re.compile(
    r"instance:\s*([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})",
    re.IGNORECASE,
)
GENERIC_UUID_PATTERN = re.compile(
    r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b",
    re.IGNORECASE,
)


# ==============================================================================
# [資料前處理函式] 訊息樣板萃取 (Log Parsing / Template Extraction)
# ==============================================================================
def extract_template(content: str) -> str:
    """
    將日誌訊息中的動態變數（如 UUID、IP 位址、檔案路徑、十六進位碼、數字）
    統一替換為萬用字元 '<*>'，還原出固定的系統事件樣板 (EventTemplate)。
    例如：'Took 0.52 seconds to build instance 1234' -> 'Took <*> seconds to build instance <*>'
    """
    text = GENERIC_UUID_PATTERN.sub("<*>", content)
    text = re.sub(r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b", "<*>", text)  # 替換 IPv4 與 Port
    text = re.sub(r"/[\w./-]+", "<*>", text)                            # 替換 Linux 檔案路徑
    text = re.sub(r"\b0x[0-9a-fA-F]+\b", "<*>", text)                   # 替換記憶體/十六進位位址
    text = re.sub(r"\b\d+(?:\.\d+)?\b", "<*>", text)                    # 替換一般數值與耗時秒數
    text = re.sub(r"\s+", " ", text).strip()                            # 合併多餘空白
    return text


# ==============================================================================
# [Task 1 輔助函式] 讀取資料集與官方異常標籤 (Ground-Truth Labels)
# ==============================================================================
def load_anomaly_labels(data_dir: Path) -> set:
    """
    遞迴搜尋 data/ 資料夾下的異常標籤檔 (anomaly_labels.txt)，
    只擷取符合標準 UUID 格式的字串，自動忽略檔案開頭的英文說明文字。
    """
    label_files = [
        p for p in data_dir.rglob("*")
        if p.is_file() and "label" in p.name.lower()
    ]
    anomaly_ids = set()
    if not label_files:
        return anomaly_ids

    with label_files[0].open("r", encoding="utf-8", errors="replace") as f:
        for line in f:
            m = GENERIC_UUID_PATTERN.search(line)
            if m:
                anomaly_ids.add(m.group(0).lower())
    return anomaly_ids


def detect_dataset_files(data_dir: Path):
    """
    自動偵測本機 data/ 資料夾內是否有完整版 OpenStack 資料集
    (normal1, normal2, abnormal)；若無則自動下載 GitHub 的 2,000 行測試樣本。
    """
    all_logs = [p for p in data_dir.rglob("*.log") if p.is_file()]
    full_files = []

    for p in sorted(all_logs):
        name_lower = p.name.lower()
        if "normal1" in name_lower:
            full_files.append(("Normal_1", p))
        elif "normal2" in name_lower:
            full_files.append(("Normal_2", p))
        elif "abnormal" in name_lower:
            full_files.append(("Abnormal_Injected", p))

    if full_files:
        return "FULL", full_files

    sample_file = data_dir / "OpenStack_2k.log"
    if not sample_file.exists():
        print("找不到完整資料集，自動下載 OpenStack_2k.log 測試樣本...")
        url = "https://raw.githubusercontent.com/logpai/loghub/master/OpenStack/OpenStack_2k.log"
        urllib.request.urlretrieve(url, sample_file)
    return "SAMPLE_2K", [("Sample_2k", sample_file)]


# ==============================================================================
# [Task 1 核心函式] 資料集探索與結構化解析 (Dataset Exploration & Parsing)
# ==============================================================================
def parse_all_logs(file_list, anomaly_uuids: set):
    """
    逐行讀取原始日誌，執行正則解析、時間格式轉換、樣板萃取與標籤比對。
    注意：嚴重錯誤產生的多行 Python Stack Trace 因無時間戳記開頭，會計入 UnmatchedLines。
    """
    records = []
    file_stats = []

    for source_tag, file_path in file_list:
        raw_count = 0
        parsed_count = 0
        unmatched_count = 0

        with file_path.open("r", encoding="utf-8", errors="replace") as f:
            for line_no, raw_line in enumerate(f, start=1):
                line = raw_line.rstrip("\n")
                if not line.strip():
                    continue
                raw_count += 1
                m = LOG_PATTERN.match(line)
                if not m:
                    unmatched_count += 1
                    continue

                parsed_count += 1
                row = m.groupdict()
                row["Source"] = source_tag
                row["FileName"] = file_path.name
                row["LineId"] = line_no

                # 將日期與時間字串轉為 Python datetime 物件，便於後續時間序列分析
                try:
                    row["Timestamp"] = datetime.strptime(
                        f"{row['Date']} {row['Time']}", "%Y-%m-%d %H:%M:%S.%f"
                    )
                except ValueError:
                    row["Timestamp"] = None

                # 萃取訊息樣板 (Template)
                row["Template"] = extract_template(row["Content"])

                # 萃取 VM Instance UUID 並標記是否為真實故障實例
                inst_match = INSTANCE_UUID_PATTERN.search(row["Content"])
                if not inst_match:
                    inst_match = GENERIC_UUID_PATTERN.search(row["Content"])
                inst_id = (
                    inst_match.group(1).lower()
                    if (inst_match and inst_match.lastindex)
                    else (inst_match.group(0).lower() if inst_match else "")
                )
                row["InstanceId"] = inst_id
                row["GroundTruth"] = "Anomaly" if (inst_id and inst_id in anomaly_uuids) else "Normal"
                records.append(row)

        # 記錄每個檔案的解析統計（用於產出 Table 1 資料集概況表）
        file_stats.append({
            "Source": source_tag,
            "FileName": file_path.name,
            "RawLines": raw_count,
            "ParsedLines": parsed_count,
            "UnmatchedLines": unmatched_count,
            "ParseRate(%)": f"{(parsed_count / raw_count * 100):.2f}" if raw_count else "0.00",
        })

    return records, file_stats


# ==============================================================================
# [視覺化繪圖函式] 產出高解析度 SVG 向量圖表（不依賴外部套件，可直接嵌入網站）
# ==============================================================================
def save_bar_svg(items, title, subtitle, x_label, y_label, out_path: Path, color="#2563eb"):
    """繪製水平長條圖 (用於 Figure 1 系統元件分布 & Figure 3 訊息樣板頻率)"""
    width, height = 920, 480
    margin_left, margin_right, margin_top, margin_bottom = 300, 70, 80, 60
    plot_w = width - margin_left - margin_right
    plot_h = height - margin_top - margin_bottom

    max_val = max((v for _, v in items), default=1)
    n = max(len(items), 1)
    bar_step = plot_h / n
    bar_h = min(bar_step * 0.65, 28)

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="24" y="34" font-family="Arial, sans-serif" font-size="18" font-weight="bold" fill="#111827">{html.escape(title)}</text>',
        f'<text x="24" y="56" font-family="Arial, sans-serif" font-size="12" fill="#4b5563">{html.escape(subtitle)}</text>',
        f'<line x1="{margin_left}" y1="{margin_top}" x2="{margin_left}" y2="{margin_top + plot_h}" stroke="#9ca3af" stroke-width="1"/>',
        f'<line x1="{margin_left}" y1="{margin_top + plot_h}" x2="{margin_left + plot_w}" y2="{margin_top + plot_h}" stroke="#9ca3af" stroke-width="1"/>',
    ]

    for idx, (label, val) in enumerate(items):
        cy = margin_top + idx * bar_step + bar_step / 2
        bw = (val / max_val) * plot_w if max_val > 0 else 0
        short_label = label if len(label) <= 42 else label[:39] + "..."
        lines.append(
            f'<text x="{margin_left - 10}" y="{cy + 4:.1f}" text-anchor="end" font-family="Consolas, monospace" font-size="11" fill="#1f2937">{html.escape(short_label)}</text>'
        )
        lines.append(
            f'<rect x="{margin_left}" y="{cy - bar_h / 2:.1f}" width="{bw:.1f}" height="{bar_h:.1f}" fill="{color}" rx="3"/>'
        )
        lines.append(
            f'<text x="{margin_left + bw + 8:.1f}" y="{cy + 4:.1f}" font-family="Arial, sans-serif" font-size="11" fill="#111827">{val:,}</text>'
        )

    lines.append(
        f'<text x="{margin_left + plot_w / 2}" y="{height - 16}" text-anchor="middle" font-family="Arial, sans-serif" font-size="12" fill="#374151">{html.escape(x_label)} ({html.escape(y_label)})</text>'
    )
    lines.append("</svg>")
    out_path.write_text("\n".join(lines), encoding="utf-8")


def save_timeline_svg(buckets, counts, threshold, title, subtitle, y_unit, out_path: Path):
    """繪製時間序列折線圖，並可選擇加上紅色突波警戒線與異常高峰標記點 (Figure 2 & Figure 4)"""
    width, height = 960, 440
    margin_left, margin_right, margin_top, margin_bottom = 75, 40, 80, 75
    plot_w = width - margin_left - margin_right
    plot_h = height - margin_top - margin_bottom

    max_val = max(max(counts, default=1), threshold or 0, 1)
    n = len(counts)

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="24" y="34" font-family="Arial, sans-serif" font-size="18" font-weight="bold" fill="#111827">{html.escape(title)}</text>',
        f'<text x="24" y="56" font-family="Arial, sans-serif" font-size="12" fill="#4b5563">{html.escape(subtitle)}</text>',
        f'<line x1="{margin_left}" y1="{margin_top}" x2="{margin_left}" y2="{margin_top + plot_h}" stroke="#9ca3af" stroke-width="1"/>',
        f'<line x1="{margin_left}" y1="{margin_top + plot_h}" x2="{margin_left + plot_w}" y2="{margin_top + plot_h}" stroke="#9ca3af" stroke-width="1"/>',
    ]

    for step in range(5):
        val = max_val * step / 4
        y = margin_top + plot_h - (step / 4) * plot_h
        lines.append(f'<line x1="{margin_left}" y1="{y:.1f}" x2="{margin_left + plot_w}" y2="{y:.1f}" stroke="#e5e7eb" stroke-width="1"/>')
        lines.append(f'<text x="{margin_left - 8}" y="{y + 4:.1f}" text-anchor="end" font-family="Arial, sans-serif" font-size="11" fill="#4b5563">{int(val):,}</text>')

    pts = []
    for i, c in enumerate(counts):
        x = margin_left + (i / max(n - 1, 1)) * plot_w
        y = margin_top + plot_h - (c / max_val) * plot_h
        pts.append((x, y, c, buckets[i]))

    if pts:
        poly = " ".join(f"{x:.1f},{y:.1f}" for x, y, _, _ in pts)
        lines.append(f'<polyline fill="none" stroke="#2563eb" stroke-width="2" points="{poly}"/>')

    # 若有設定突波門檻，繪製紅色虛線並標記超過門檻的紅點
    if threshold is not None and threshold <= max_val:
        ty = margin_top + plot_h - (threshold / max_val) * plot_h
        lines.append(f'<line x1="{margin_left}" y1="{ty:.1f}" x2="{margin_left + plot_w}" y2="{ty:.1f}" stroke="#dc2626" stroke-dasharray="6,4" stroke-width="1.5"/>')
        lines.append(f'<text x="{margin_left + plot_w - 6}" y="{ty - 6:.1f}" text-anchor="end" font-family="Arial, sans-serif" font-size="11" fill="#dc2626">P95 Burst Threshold = {threshold:.1f}</text>')

    for x, y, c, _ in pts:
        if threshold is not None and c >= threshold and c > 0:
            lines.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="#dc2626"/>')

    if n > 0:
        tick_indices = sorted(set(int(round(i * (n - 1) / min(5, max(n - 1, 1)))) for i in range(min(6, n))))
        for idx in tick_indices:
            x = margin_left + (idx / max(n - 1, 1)) * plot_w
            lines.append(f'<text x="{x:.1f}" y="{margin_top + plot_h + 22}" text-anchor="middle" font-family="Consolas, monospace" font-size="10" fill="#374151">{html.escape(buckets[idx])}</text>')

    lines.append(f'<text x="18" y="{margin_top + plot_h / 2}" transform="rotate(-90 18,{margin_top + plot_h / 2})" text-anchor="middle" font-family="Arial, sans-serif" font-size="12" fill="#374151">Event Count ({html.escape(y_unit)})</text>')
    lines.append("</svg>")
    out_path.write_text("\n".join(lines), encoding="utf-8")


# ==============================================================================
# [主程式流程] 依序執行 Task 1 -> Task 2 -> Task 3 並輸出所有報告圖表
# ==============================================================================
def main():
    # --------------------------------------------------------------------------
    # 階段 1：Task 1 — 資料集探索、結構化解析與基礎統計輸出
    # --------------------------------------------------------------------------
    mode, file_list = detect_dataset_files(DATA_DIR)
    anomaly_uuids = load_anomaly_labels(DATA_DIR)
    print(f"=== [Task 1] 執行模式: {mode} | 載入異常實例標籤數: {len(anomaly_uuids)} ===")

    records, file_stats = parse_all_logs(file_list, anomaly_uuids)
    total_records = len(records)
    valid_ts = [r["Timestamp"] for r in records if r["Timestamp"] is not None]
    min_ts, max_ts = min(valid_ts), max(valid_ts)

    # 輸出 Table 1：各檔案原始行數、成功解析行數與解析率統計
    with (OUTPUT_DIR / "table1_dataset_profile.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(
            f, fieldnames=["Source", "FileName", "RawLines", "ParsedLines", "UnmatchedLines", "ParseRate(%)"]
        )
        writer.writeheader()
        writer.writerows(file_stats)

    # 輸出 Table 2：前 15 筆結構化解析紀錄範例（展示解析前後欄位對應）
    rep_fields = ["Source", "LineId", "Date", "Time", "Pid", "Level", "Component", "InstanceId", "GroundTruth", "Template"]
    with (OUTPUT_DIR / "table2_representative_records.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=rep_fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(records[:15])

    # --------------------------------------------------------------------------
    # 階段 2：Task 2 — 系統活動分析 (元件分布、時間軸變化、高頻樣板統計)
    # --------------------------------------------------------------------------
    print("=== [Task 2] 計算系統元件分布、時間序列活動與訊息樣板頻率 ===")
    comp_counts = Counter(r["Component"] for r in records)
    level_counts = Counter(r["Level"] for r in records)
    template_counts = Counter(r["Template"] for r in records)

    # 依據取樣時間跨度自動決定時間分箱粒度（大於 10 分鐘以「分鐘」為單位，否則以「秒」為單位）
    span_seconds = (max_ts - min_ts).total_seconds()
    bucket_fmt = "%m-%d %H:%M" if span_seconds > 600 else "%H:%M:%S"
    y_unit = "events / min" if span_seconds > 600 else "events / sec"

    time_counter = Counter()
    for r in records:
        if r["Timestamp"]:
            key = r["Timestamp"].strftime(bucket_fmt) if span_seconds > 600 else r["Timestamp"].strftime("%H:%M:%S")
            time_counter[key] += 1

    sorted_buckets = sorted(time_counter.keys())
    bucket_values = [time_counter[b] for b in sorted_buckets]

    # 輸出 Figure 1：Top 10 OpenStack 服務元件事件計數長條圖
    save_bar_svg(
        comp_counts.most_common(10),
        title="Figure 1. Top 10 OpenStack Components by Log Event Count",
        subtitle=f"Total parsed logs: {total_records:,} | Unique components: {len(comp_counts)}",
        x_label="Log Event Count",
        y_label="events",
        out_path=OUTPUT_DIR / "fig1_component_distribution.svg",
        color="#2563eb",
    )

    # 輸出 Figure 2：整體系統日誌活動時間序列折線圖
    save_timeline_svg(
        sorted_buckets,
        bucket_values,
        threshold=None,
        title="Figure 2. System Log Activity Timeline Across Sampling Period",
        subtitle=f"Sampling range: {min_ts} to {max_ts} (Duration: {max_ts - min_ts})",
        y_unit=y_unit,
        out_path=OUTPUT_DIR / "fig2_activity_timeline.svg",
    )

    # 輸出 Figure 3：Top 10 重複出現的系統訊息樣板頻率圖
    save_bar_svg(
        template_counts.most_common(10),
        title="Figure 3. Top 10 Recurring Log Message Templates",
        subtitle=f"Total unique extracted templates: {len(template_counts):,}",
        x_label="Template Occurrence Count",
        y_label="events",
        out_path=OUTPUT_DIR / "fig3_template_frequency.svg",
        color="#0d9488",
    )

    # --------------------------------------------------------------------------
    # 階段 3：Task 3 — 異常事件調查 (突波偵測、真實標籤比對與事件序列追蹤)
    # --------------------------------------------------------------------------
    print("=== [Task 3] 執行異常突波偵測與真實標籤 Precision / Recall 評估 ===")
    # 排除完全無活動的閒置分鐘，取有效活動時段的第 95 百分位數 (P95) 作為突波門檻
    active_values = sorted(v for v in bucket_values if v > 0)
    mean_rate = statistics.mean(active_values) if active_values else 0
    std_rate = statistics.stdev(active_values) if len(active_values) > 1 else 0
    p95_idx = int(len(active_values) * 0.95)
    burst_threshold = active_values[min(p95_idx, len(active_values) - 1)] if active_values else 0
    burst_buckets = {b for b, v in zip(sorted_buckets, bucket_values) if v >= burst_threshold and v > 0}

    # 輸出 Figure 4：標示 P95 突波警戒線與異常高峰點的活動時間軸圖
    save_timeline_svg(
        sorted_buckets,
        bucket_values,
        threshold=burst_threshold,
        title="Figure 4. Anomaly Burst Detection Timeline (Threshold = 95th Percentile)",
        subtitle=f"Active Mean = {mean_rate:.1f}, SD = {std_rate:.1f}, P95 Threshold = {burst_threshold:.1f} ({len(burst_buckets)} burst intervals)",
        y_unit=y_unit,
        out_path=OUTPUT_DIR / "fig4_anomaly_burst_timeline.svg",
    )

    # 定義稀有樣板門檻（出現次數 <= 總筆數的 0.05% 且至少 <= 2 次）
    rare_templates = {t for t, c in template_counts.items() if c <= max(2, int(total_records * 0.0005))}

    # 依虛擬機實例 (VM Instance UUID) 分組所有日誌事件
    instance_events = defaultdict(list)
    for r in records:
        if r["InstanceId"]:
            instance_events[r["InstanceId"]].append(r)

    # 計算混淆矩陣 (TP, FP, TN, FN) 並擷取代表性事件序列
    tp = fp = tn = fn = 0
    example_tp_seq = []  # 真實故障案例的事件序列 (True Positive)
    example_fp_seq = []  # 正常系統波動被誤判的序列 (False Positive)

    for inst_id, evs in instance_events.items():
        actual_anom = (inst_id in anomaly_uuids)  # 嚴格對照官方 anomaly_labels.txt
        # 啟發式偵測條件：觸發稀有樣板、出現 WARNING/ERROR/CRITICAL 等級，或落在突波時段內
        has_rare = any(e["Template"] in rare_templates for e in evs)
        has_err = any(e["Level"] in {"WARNING", "ERROR", "CRITICAL"} for e in evs)
        in_burst = any(
            (e["Timestamp"].strftime(bucket_fmt) if span_seconds > 600 else e["Timestamp"].strftime("%H:%M:%S")) in burst_buckets
            for e in evs if e["Timestamp"]
        )
        pred_anom = has_rare or has_err or in_burst

        if pred_anom and actual_anom:
            tp += 1
            if not example_tp_seq and len(evs) >= 3:
                example_tp_seq = evs[:8]
        elif pred_anom and not actual_anom:
            fp += 1
            if not example_fp_seq and len(evs) >= 3:
                example_fp_seq = evs[:8]
        elif not pred_anom and actual_anom:
            fn += 1
        else:
            tn += 1

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0

    # 輸出 Table 3：異常偵測規則評估指標表 (Precision, Recall, F1)
    with (OUTPUT_DIR / "table3_detection_metrics.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["Evaluation_Unit", "Total_Instances", "TP", "FP", "TN", "FN", "Precision", "Recall", "F1_Score"])
        writer.writerow([
            "VM_Instance_UUID",
            len(instance_events),
            tp,
            fp,
            tn,
            fn,
            f"{precision:.4f}",
            f"{recall:.4f}",
            f"{f1:.4f}",
        ])

    # 輸出 Table 4：具體異常事件序列 vs. 正常誤報序列追蹤表
    with (OUTPUT_DIR / "table4_anomaly_event_sequences.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["Case_Type", "Step", "Timestamp", "Pid", "Level", "Component", "InstanceId", "Template"])
        for case_label, seq in [("Confirmed_Failure_TP", example_tp_seq), ("False_Positive_Fluctuation", example_fp_seq)]:
            for idx, e in enumerate(seq, start=1):
                writer.writerow([
                    case_label,
                    idx,
                    f"{e['Date']} {e['Time']}",
                    e["Pid"],
                    e["Level"],
                    e["Component"],
                    e["InstanceId"],
                    e["Template"],
                ])

    # --------------------------------------------------------------------------
    # 階段 4：自動彙整量化結果摘要至 report_summary.md
    # --------------------------------------------------------------------------
    summary_md = f"""# OpenStack System Log Analysis — Quantitative Results Summary

- **Dataset Mode**: `{mode}`
- **Total Parsed Log Records**: `{total_records:,}` lines
- **Sampling Period**: `{min_ts}` to `{max_ts}` (Span: `{max_ts - min_ts}`)
- **Unique Components**: `{len(comp_counts)}` | **Unique Templates**: `{len(template_counts):,}`
- **Log Level Breakdown**: `{dict(level_counts)}`
- **Burst Threshold (95th Percentile)**: `{burst_threshold:.2f}` ({y_unit}), detected `{len(burst_buckets)}` burst intervals.
- **Instance-Level Anomaly Detection (Heuristic vs. Ground Truth)**:
  - Evaluated VM Instances: `{len(instance_events)}` (Known Anomaly Labels: `{len(anomaly_uuids)}`)
  - Confusion Counts: `TP={tp}`, `FP={fp}`, `TN={tn}`, `FN={fn}`
  - Metrics: `Precision = {precision:.4f}`, `Recall = {recall:.4f}`, `F1 = {f1:.4f}`
"""
    (OUTPUT_DIR / "report_summary.md").write_text(summary_md, encoding="utf-8")
    print("\n" + summary_md)


if __name__ == "__main__":
    main()