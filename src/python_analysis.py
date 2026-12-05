
import re
from pathlib import Path

import pandas as pd
import matplotlib.pyplot as plt


# =========================================================
# 1. CONFIGURATION
# =========================================================

LOG_FILE = "OpenStack_2k.log"
OUTPUT_DIR = Path("analysis_results")
OUTPUT_DIR.mkdir(exist_ok=True)

# Components used for each research question
RQ1_COMPONENTS = [
    "nova.osapi_compute.wsgi.server",
    "nova.metadata.wsgi.server"
]

RQ2_COMPONENTS = [
    "nova.compute.manager",
    "nova.compute.claims",
    "nova.compute.resource_tracker",
    "nova.virt.libvirt.driver",
    "nova.virt.libvirt.imagecache"
]


# =========================================================
# 2. READ AND PARSE THE RAW LOG FILE
# =========================================================

# Expected format:
# source date time PID LEVEL COMPONENT message

log_pattern = re.compile(
    r"^(?P<source>\S+)\s+"
    r"(?P<date>\d{4}-\d{2}-\d{2})\s+"
    r"(?P<time>\d{2}:\d{2}:\d{2}\.\d+)\s+"
    r"(?P<pid>\d+)\s+"
    r"(?P<level>[A-Z]+)\s+"
    r"(?P<component>\S+)\s+"
    r"(?P<content>.*)$"
)

rows = []

with open(LOG_FILE, "r", encoding="utf-8", errors="replace") as file:
    for line_number, line in enumerate(file, start=1):
        line = line.strip()

        match = log_pattern.match(line)

        if not match:
            print(f"Could not parse line {line_number}")
            continue

        rows.append(match.groupdict())


df = pd.DataFrame(rows)

# Convert data types
df["timestamp"] = pd.to_datetime(
    df["date"] + " " + df["time"],
    errors="coerce"
)

df["pid"] = pd.to_numeric(df["pid"], errors="coerce")

df["status"] = pd.to_numeric(
    df["content"].str.extract(r"status:\s*(\d{3})")[0],
    errors="coerce"
)

# Extract HTTP method and endpoint
request_info = df["content"].str.extract(
    r'"(?P<method>GET|POST|PUT|DELETE|PATCH|HEAD)\s+'
    r'(?P<endpoint>\S+)\s+HTTP/'
)

df["method"] = request_info["method"]
df["endpoint"] = request_info["endpoint"]

# Add time grouping
df["minute"] = df["timestamp"].dt.floor("min")

print("\n========== DATASET SUMMARY ==========")
print("Total parsed records:", len(df))
print("Time range:", df["timestamp"].min(), "to", df["timestamp"].max())

print("\nLog levels:")
print(df["level"].value_counts())

print("\nComponents:")
print(df["component"].value_counts())


# =========================================================
# 3. RQ1: API AND METADATA REQUEST ANALYSIS
# =========================================================

print("\n========== RQ1: API AND METADATA ==========")

rq1 = df[df["component"].isin(RQ1_COMPONENTS)].copy()

print("RQ1 records:", len(rq1))

# A. Number of records by component
rq1_component_count = rq1["component"].value_counts()

print("\nRecords by component:")
print(rq1_component_count)

rq1_component_count.to_csv(
    OUTPUT_DIR / "rq1_component_counts.csv"
)

# B. HTTP methods
method_count = rq1["method"].value_counts()

print("\nHTTP methods:")
print(method_count)

method_count.to_csv(
    OUTPUT_DIR / "rq1_http_methods.csv"
)

# C. HTTP response statuses
status_count = rq1["status"].value_counts().sort_index()

print("\nHTTP response statuses:")
print(status_count)

status_count.to_csv(
    OUTPUT_DIR / "rq1_http_status.csv"
)

# D. Most frequent endpoints
endpoint_count = (
    rq1["endpoint"]
    .dropna()
    .value_counts()
    .head(10)
)

print("\nTop 10 endpoints:")
print(endpoint_count)

endpoint_count.to_csv(
    OUTPUT_DIR / "rq1_top_endpoints.csv"
)

# E. Request activity over time
rq1_per_minute = (
    rq1.set_index("timestamp")
    .resample("1min")
    .size()
)

rq1_per_minute.to_csv(
    OUTPUT_DIR / "rq1_requests_per_minute.csv"
)

plt.figure(figsize=(10, 5))
rq1_per_minute.plot(kind="line", marker="o")
plt.title("RQ1 - API and Metadata Activity per Minute")
plt.xlabel("Time")
plt.ylabel("Number of Log Records")
plt.xticks(rotation=45)
plt.tight_layout()
plt.savefig(OUTPUT_DIR / "rq1_activity_per_minute.png")
plt.close()


# =========================================================
# 4. RQ2: VM AND RESOURCE MANAGEMENT ANALYSIS
# =========================================================

print("\n========== RQ2: VM AND RESOURCES ==========")

rq2 = df[df["component"].isin(RQ2_COMPONENTS)].copy()

print("RQ2 records:", len(rq2))

# A. Records by compute component
rq2_component_count = rq2["component"].value_counts()

print("\nRecords by component:")
print(rq2_component_count)

rq2_component_count.to_csv(
    OUTPUT_DIR / "rq2_component_counts.csv"
)

plt.figure(figsize=(10, 5))
rq2_component_count.sort_values().plot(kind="barh")
plt.title("RQ2 - Log Records by VM and Resource Component")
plt.xlabel("Number of Records")
plt.ylabel("Nova Component")
plt.tight_layout()
plt.savefig(OUTPUT_DIR / "rq2_component_counts.png")
plt.close()

# B. Search for common VM and resource-related keywords
keywords = {
    "VM lifecycle": [
        "spawn", "started", "stopped", "paused",
        "resumed", "deleted", "terminated"
    ],
    "Resource management": [
        "claim", "resource", "memory", "disk",
        "vcpus", "allocation"
    ],
    "Image cache": [
        "image", "base file", "cache"
    ]
}

# Count records containing each keyword group.
# A single record may match more than one group.
keyword_counts = {}

for category, words in keywords.items():
    pattern = "|".join(re.escape(word) for word in words)

    matches = rq2["content"].str.contains(
        pattern,
        case=False,
        na=False
    )

    keyword_counts[category] = int(matches.sum())

keyword_summary = pd.Series(keyword_counts)

print("\nVM and resource keyword groups:")
print(keyword_summary)

keyword_summary.to_csv(
    OUTPUT_DIR / "rq2_keyword_counts.csv"
)

plt.figure(figsize=(9, 5))
keyword_summary.sort_values().plot(kind="barh")
plt.title("RQ2 - VM and Resource Activity Keywords")
plt.xlabel("Number of Matching Log Records")
plt.tight_layout()
plt.savefig(OUTPUT_DIR / "rq2_keyword_counts.png")
plt.close()

# C. Save relevant log messages for manual interpretation
rq2[
    ["timestamp", "level", "component", "content"]
].to_csv(
    OUTPUT_DIR / "rq2_vm_resource_messages.csv",
    index=False
)


# =========================================================
# 5. RQ3: WARNINGS AND ABNORMAL EVENTS
# =========================================================

print("\n========== RQ3: WARNINGS AND ABNORMAL EVENTS ==========")

# A. WARNING-level records
warnings = df[df["level"] == "WARNING"].copy()

print("\nTotal WARNING records:", len(warnings))

print("\nWarning components:")
print(warnings["component"].value_counts())

# B. HTTP 404 responses
http_404 = df[df["status"] == 404].copy()

print("\nTotal HTTP 404 records:", len(http_404))

print("\nComponents producing HTTP 404:")
print(http_404["component"].value_counts())

# C. Selected exception messages
exception_mask = df["content"].str.contains(
    r"HTTP exception thrown|exception",
    case=False,
    na=False,
    regex=True
)

exceptions = df[exception_mask].copy()

print("\nSelected exception messages:", len(exceptions))

# D. Summary of RQ3 categories
# These categories can overlap at the request/incident level.
rq3_summary = pd.Series({
    "WARNING records": len(warnings),
    "HTTP 404 records": len(http_404),
    "Selected exception records": len(exceptions)
})

print("\nRQ3 event summary:")
print(rq3_summary)

rq3_summary.to_csv(
    OUTPUT_DIR / "rq3_event_summary.csv"
)

# E. Most frequent warning messages
warning_messages = (
    warnings["content"]
    .value_counts()
    .head(10)
)

print("\nMost frequent warning messages:")
print(warning_messages)

warning_messages.to_csv(
    OUTPUT_DIR / "rq3_top_warnings.csv"
)

# F. Save abnormal records for detailed inspection
abnormal_records = df[
    (df["level"] == "WARNING") |
    (df["status"] == 404) |
    exception_mask
].copy()

abnormal_records[
    ["timestamp", "level", "component", "status", "content"]
].to_csv(
    OUTPUT_DIR / "rq3_abnormal_records.csv",
    index=False
)

# G. Visualize event categories
plt.figure(figsize=(9, 5))
rq3_summary.plot(kind="bar")
plt.title("RQ3 - Selected Warning and Abnormal Log Records")
plt.xlabel("Event Category")
plt.ylabel("Number of Log Records")
plt.xticks(rotation=20)
plt.tight_layout()
plt.savefig(OUTPUT_DIR / "rq3_event_summary.png")
plt.close()


# =========================================================
# 6. OVERALL LOG ACTIVITY
# =========================================================

# Count all log records per minute
all_per_minute = (
    df.set_index("timestamp")
    .resample("1min")
    .size()
)

all_per_minute.to_csv(
    OUTPUT_DIR / "overall_records_per_minute.csv"
)

peak_minute = all_per_minute.idxmax()
peak_count = all_per_minute.max()

print("\n========== OVERALL ACTIVITY ==========")
print("Busiest minute:", peak_minute)
print("Records during busiest minute:", peak_count)

plt.figure(figsize=(10, 5))
all_per_minute.plot(kind="bar")
plt.title("Overall OpenStack Log Activity per Minute")
plt.xlabel("Time")
plt.ylabel("Number of Log Records")
plt.xticks(rotation=45)
plt.tight_layout()
plt.savefig(OUTPUT_DIR / "overall_activity_per_minute.png")
plt.close()


# =========================================================
# 7. EXPORT THE PARSED DATASET
# =========================================================

df.to_csv(
    OUTPUT_DIR / "parsed_openstack_logs.csv",
    index=False
)

print("\n======================================")
print("ANALYSIS COMPLETED")
print("All CSV files and charts are saved in:")
print(OUTPUT_DIR.resolve())
print("======================================")
