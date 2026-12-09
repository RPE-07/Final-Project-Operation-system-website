# Operating Systems Final Project — OpenStack Cloud Log Analysis

**Project Title:** Investigating Operating System & Cloud Infrastructure Behavior Through OpenStack Nova Log Analysis  
**Course:** EEB310 Operating Systems — Yuan Ze University  
**Status:** Completed Final Project  

[View Live Report Website](https://rpe-07.github.io/Final-Project-Operation-system-website/) · [GitHub Repository](https://github.com/RPE-07/Final-Project-Operation-system-website) · [Reproduce the Analysis](#reproduce-the-analysis)

---

## Project Overview & Motivation

Modern cloud infrastructure platforms like **OpenStack** rely on distributed operating-system services—managing REST APIs, inter-process communication (IPC), virtual machine lifecycles, and physical compute resources. System logs serve as the primary diagnostic record of these operations. However, raw log volume is heavily dominated by repetitive background polling, and critical fault signals frequently appear under `INFO` severity rather than explicit `ERROR` tags.

This project investigates 2,000 structured OpenStack Nova log records (`OpenStack_2k.log`) collected over a 15-minute operational window (`00:00:00`–`00:14:47` UTC, May 16, 2017) across 10 system components to answer three research questions:

### Research Questions

1. **RQ1 (Traffic & API Behavior):** *How do OpenStack services process API and metadata requests, and how do their activity patterns fluctuate over time?*
2. **RQ2 (VM & Resource Management):** *How does OpenStack manage virtual machine lifecycle operations and allocate computing resources across its service activities?*
3. **RQ3 (Anomaly & Error Analysis):** *What are the most frequent warning, error, and abnormal events recorded in the OpenStack logs, and which components generate them?*

---

## Dataset Profile & Methodology

* **Source:** [Loghub (LogPAI) — OpenStack Dataset](https://github.com/logpai/loghub/tree/master/OpenStack) (`OpenStack_2k.log`)
* **Scope:** 2,000 raw log lines parsed at a **100% match rate** (`table1_dataset_profile.csv`) across 10 Nova components and 43 abstracted event templates (`EventId` `E1`–`E43`).
* **Severity Distribution:** 1,969 `INFO` (98.45%), 31 `WARNING` (1.55%), and 0 `ERROR` (0.00%).
* **Analytical Pipeline:**
  1. **Deterministic Regex & Template Extraction:** Parses `Date`, `Time`, `Pid`, `Level`, `Component`, `ADDR` (`req-<UUID>`), and `Content`, replacing dynamic tokens (UUIDs, IPs, paths, durations) with `<*>`.
  2. **Component & Payload Classification:** Maps logs into RQ1 (1,060 API & metadata records), RQ2 (933 VM & compute resource records), and RQ3 (93 unique warning, HTTP `404`, and runtime exception records).
  3. **Temporal & Cross-Component Correlation:** Aggregates minute-by-minute activity and aligns timestamps across `nova-api` and `nova-compute` to trace asynchronous race conditions and burst workloads.

---

## Summary of Key Findings

| Research Question | Scope & Volume | Key Analytical Findings |
| :--- | :--- | :--- |
| **RQ1: API & Metadata Traffic** | **1,060 records** (53.00%) | **Nova API** maintains a steady polling baseline of **852 records** (42–67 req/min, avg. 56.80/min), while **Metadata Service** traffic (**208 records**) arrives in sharp boot-driven bursts—peaking at **31 req/min** (`00:07`) and **28 req/min** (`00:09`). |
| **RQ2: VM & Resource Mgmt** | **933 records** (46.65%) | Workload is coordinated across five compute/virtualization components: `imagecache` (**336** / 36.01%), `compute.manager` (**262** / 28.08%), `claims` (**168** / 18.01%), `libvirt.driver` (**107** / 11.47%), and `resource_tracker` (**60** / 6.43%), balancing ~20s VM builds against host capacity (`64,172 MB RAM`, `16 vCPUs`). |
| **RQ3: Anomalies & Reliability** | **93 unique events** (4.65%) | Despite **0 raw `ERROR` logs**, payload filtering uncovers **41 HTTP `404` / Not Found** responses, **31 `WARNING` logs** (30 from `imagecache`), and **21 HTTP / runtime exceptions**—proving that 66.67% of anomalies are masked under `INFO` severity due to benign asynchronous teardown races. |

---

## Repository Structure

```text
Final-Project-Operation-system-website/
├── README.md                                   # Project documentation and reproduction guide
├── requirements.txt                            # Python dependencies (pandas, matplotlib)
├── data/
│   ├── OpenStack_2k.log                        # Raw 2,000-line Loghub OpenStack dataset
│   ├── OpenStack_2k.log_structured.csv         # Structured parsed records
│   └── OpenStack_2k.log_templates.csv          # Extracted event templates (E1–E43)
├── src/
│   ├── run_openstack_analysis.py               # Main log parser, metrics generator & SVG chart builder
│   └── make_tables_5_to_7.py                   # RQ1–RQ3 temporal/component aggregation & PNG figure builder
├── analysis_results/
│   ├── table1_dataset_profile.csv              # Dataset line count and 100% parse rate verification
│   ├── table2_representative_records.csv       # Sample parsed log records
│   ├── table3_detection_metrics.csv            # Instance-level evaluation metrics (TP/FP/TN/FN)
│   ├── table4_anomaly_event_sequences.csv      # Event sequence traces for false-positive fluctuations
│   ├── table5_rq1_timeline.csv                 # Minute-by-minute API vs. Metadata traffic (00:00–00:14)
│   ├── table6_rq2_vm_resources.csv             # VM & resource component breakdown (933 records)
│   └── table7_rq3_anomalies.csv                # Warning, HTTP 404, and exception counts (93 unique logs)
└── docs/
    ├── index.html                              # Complete interactive GitHub Pages report website
    ├── index.md                                # Plain Markdown report overview
    ├── assets/style.css                        # Custom responsive stylesheet & flow pipelines
    └── figures/                                # Seven generated figures (4 SVG + 3 PNG)