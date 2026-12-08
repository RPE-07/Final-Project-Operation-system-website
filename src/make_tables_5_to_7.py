import re
from datetime import datetime
from pathlib import Path
import matplotlib.pyplot as plt
import pandas as pd

# 1. 路徑設定
BASE_DIR = Path(__file__).resolve().parent
LOG_PATH = BASE_DIR / "data" / "OpenStack_2k.log"
OUTPUT_DIR = BASE_DIR / "outputs"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# 2. 解析 OpenStack_2k.log
LOG_RE = re.compile(
    r"^(?P<Logrecord>\S+)\s+"
    r"(?P<Date>\d{4}-\d{2}-\d{2})\s+"
    r"(?P<Time>\d{2}:\d{2}:\d{2}\.\d+)\s+"
    r"(?P<Pid>\d+)\s+"
    r"(?P<Level>[A-Z]+)\s+"
    r"(?P<Component>\S+)\s+"
    r"\[(?P<ADDR>[^\]]*)\]\s+"
    r"(?P<Content>.*)$"
)


def load_openstack_logs(log_path: Path) -> pd.DataFrame:
    rows = []
    with log_path.open("r", encoding="utf-8", errors="replace") as f:
        for idx, line in enumerate(f, start=1):
            line = line.rstrip("\r\n")
            m = LOG_RE.match(line)
            if not m:
                continue
            d = m.groupdict()
            d["LineId"] = idx
            d["Timestamp"] = datetime.strptime(f"{d['Date']} {d['Time']}", "%Y-%m-%d %H:%M:%S.%f")
            rows.append(d)

    df = pd.DataFrame(rows)
    df["Minute"] = df["Timestamp"].dt.floor("1min")

    # 依元件與內容對應 RQ1 / RQ2 / RQ3（非互斥）
    comp_lower = df["Component"].str.lower()
    content_lower = df["Content"].str.lower()

    df["is_metadata"] = comp_lower.str.contains("metadata", na=False) | content_lower.str.contains("/openstack/|meta-data|user-data", na=False)
    df["is_nova_api"] = (~df["is_metadata"]) & (
        comp_lower.str.contains("api|osapi", na=False)
    )
    df["is_rq1"] = df["is_nova_api"] | df["is_metadata"]

    df["is_rq2"] = comp_lower.str.contains(
        r"compute\.manager|claims|resource_tracker|libvirt\.driver|imagecache",
        na=False,
    )

    df["is_warning"] = df["Level"] == "WARNING"
    df["is_http_404"] = content_lower.str.contains(r"\b404\b|not found", na=False)
    df["is_http_exception"] = content_lower.str.contains(r"exception|traceback|error", na=False) & (~df["is_http_404"])
    df["is_rq3"] = df["is_warning"] | df["is_http_404"] | df["is_http_exception"]
    return df


def make_tables(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    # Table 5: RQ1 隨時間每分鐘變化（API vs Metadata vs 其他元件）
    t5 = (
        df.groupby("Minute", as_index=False)
        .agg(
            total_logs=("LineId", "count"),
            rq1_total=("is_rq1", "sum"),
            nova_api_logs=("is_nova_api", "sum"),
            metadata_logs=("is_metadata", "sum"),
            rq2_vm_logs=("is_rq2", "sum"),
        )
    )
    t5["Minute_Label"] = t5["Minute"].dt.strftime("%H:%M")

    # Table 6: RQ2 虛擬機與資源管理元件分佈
    rq2_df = df[df["is_rq2"]]
    t6 = (
        rq2_df.groupby("Component", as_index=False)
        .agg(record_count=("LineId", "count"))
        .sort_values("record_count", ascending=False)
    )
    t6["share_pct_of_rq2"] = (t6["record_count"] / max(len(rq2_df), 1) * 100).round(2)

    # Table 7: RQ3 警告、HTTP 404 與例外事件統計
    t7 = pd.DataFrame(
        [
            {"Category": "HTTP 404 / Not Found", "Count": int(df["is_http_404"].sum())},
            {"Category": "WARNING Level", "Count": int(df["is_warning"].sum())},
            {"Category": "HTTP / Runtime Exception", "Count": int(df["is_http_exception"].sum())},
            {"Category": "RQ3 Combined (Unique Logs)", "Count": int(df["is_rq3"].sum())},
            {"Category": "Raw Level: ERROR", "Count": int((df["Level"] == "ERROR").sum())},
        ]
    )

    t5.to_csv(OUTPUT_DIR / "table5_rq1_timeline.csv", index=False, encoding="utf-8-sig")
    t6.to_csv(OUTPUT_DIR / "table6_rq2_vm_resources.csv", index=False, encoding="utf-8-sig")
    t7.to_csv(OUTPUT_DIR / "table7_rq3_anomalies.csv", index=False, encoding="utf-8-sig")
    return t5, t6, t7


def make_charts(t5: pd.DataFrame, t6: pd.DataFrame, t7: pd.DataFrame) -> None:
    plt.style.use("ggplot")

    # Figure 1 (RQ1): API & Metadata Requests Over Time
    fig, ax = plt.subplots(figsize=(9, 4.8), dpi=200)
    ax.plot(t5["Minute_Label"], t5["nova_api_logs"], marker="o", label="Nova API")
    ax.plot(t5["Minute_Label"], t5["metadata_logs"], marker="s", label="Metadata Service")
    ax.plot(t5["Minute_Label"], t5["rq1_total"], marker="^", linestyle="--", label="RQ1 Total")
    ax.set_title("RQ1: API and Metadata Request Activity Over Time")
    ax.set_xlabel("Time (HH:MM, UTC)")
    ax.set_ylabel("Log Record Count per Minute")
    ax.tick_params(axis="x", rotation=45)
    ax.legend()
    fig.tight_layout()
    fig.savefig(OUTPUT_DIR / "fig5_rq1_api_metadata_timeline.png")
    plt.close(fig)

    # Figure 2 (RQ2): VM Operations & Resource Management by Component
    t6_plot = t6.sort_values("record_count", ascending=True)
    fig, ax = plt.subplots(figsize=(9, 4.8), dpi=200)
    bars = ax.barh(t6_plot["Component"], t6_plot["record_count"], color="#2b6cb0")
    ax.set_title("RQ2: VM Operations and Resource Management by Component")
    ax.set_xlabel("Log Record Count")
    ax.set_ylabel("Component")
    for bar in bars:
        w = bar.get_width()
        ax.text(w + 4, bar.get_y() + bar.get_height() / 2, f"{int(w)}", va="center", fontsize=9)
    ax.set_xlim(0, max(t6_plot["record_count"].max() * 1.15, 10))
    fig.tight_layout()
    fig.savefig(OUTPUT_DIR / "fig6_rq2_vm_resource_components.png")
    plt.close(fig)

    # Figure 3 (RQ3): Frequent Warnings, HTTP 404, and Exception Events
    t7_plot = t7[t7["Category"] != "RQ3 Combined (Unique Logs)"].sort_values("Count", ascending=True)
    fig, ax = plt.subplots(figsize=(8.5, 4.5), dpi=200)
    bars = ax.barh(t7_plot["Category"], t7_plot["Count"], color="#c53030")
    ax.set_title("RQ3: Distribution of Warnings, HTTP 404, and Exceptions")
    ax.set_xlabel("Event Count")
    ax.set_ylabel("Anomaly / Severity Category")
    for bar in bars:
        w = bar.get_width()
        ax.text(w + 1, bar.get_y() + bar.get_height() / 2, f"{int(w)}", va="center", fontsize=9)
    ax.set_xlim(0, max(t7_plot["Count"].max() * 1.2, 10))
    fig.tight_layout()
    fig.savefig(OUTPUT_DIR / "fig7_rq3_anomalies_breakdown.png")
    plt.close(fig)


def main() -> None:
    df = load_openstack_logs(LOG_PATH)
    print(f"Total parsed records: {len(df)}")
    print(f"RQ1 count: {int(df['is_rq1'].sum())} | RQ2 count: {int(df['is_rq2'].sum())} | RQ3 unique count: {int(df['is_rq3'].sum())}")
    t5, t6, t7 = make_tables(df)
    make_charts(t5, t6, t7)
    print("Saved table5~table7 and fig5~fig7 to outputs/")


if __name__ == "__main__":
    main()