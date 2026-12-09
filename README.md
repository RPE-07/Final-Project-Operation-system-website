# Operating Systems Final Project — OpenStack Cloud Log Analysis

**Project Title:** Investigating Operating System & Cloud Infrastructure Behavior Through OpenStack Nova Log Analysis  
**Course:** EEB310 Operating Systems — Yuan Ze University  
**Instructor:** Isack Farady  
**Status:** Completed Final Project  

[View Live Report Website](https://rpe-07.github.io/Final-Project-Operation-system-website/) · [GitHub Repository](https://github.com/RPE-07/Final-Project-Operation-system-website) · [Reproduce the Analysis](#7-reproduce-the-analysis)

---

## 1. Project Overview & Motivation

Modern cloud infrastructure platforms like **OpenStack** rely on distributed operating-system services—managing REST APIs, inter-process communication (IPC), virtual machine lifecycles, and physical compute resources. System logs serve as the primary diagnostic record of these operations. However, raw log volume is heavily dominated by repetitive background polling, and critical fault signals frequently appear under `INFO` severity rather than explicit `ERROR` tags.

This project investigates 2,000 structured OpenStack Nova log records (`OpenStack_2k.log`) collected over a 15-minute operational window (`00:00:00`–`00:14:47` UTC, May 16, 2017) across 10 system components to answer three research questions:

### Research Questions

1. **RQ1 (Traffic & API Behavior):** *How do OpenStack services process API and metadata requests, and how do their activity patterns fluctuate over time?*
2. **RQ2 (VM & Resource Management):** *How does OpenStack manage virtual machine lifecycle operations and allocate computing resources across its service activities?*
3. **RQ3 (Anomaly & Error Analysis):** *What are the most frequent warning, error, and abnormal events recorded in the OpenStack logs, and which components generate them?*

---

## 2. Dataset Profile & Methodology

- **Source:** [Loghub (LogPAI) — OpenStack Dataset](https://github.com/logpai/loghub/tree/master/OpenStack) (`OpenStack_2k.log`)
- **Scope:** 2,000 raw log lines parsed at a **100% match rate** (`table1_dataset_profile.csv`) across 10 Nova components and 43 abstracted event templates (`EventId` `E1`–`E43`).
- **Severity Distribution:** 1,969 `INFO` (98.45%), 31 `WARNING` (1.55%), and 0 `ERROR` (0.00%).
- **Throughput Baseline:** Average of **133.33 records/min** (ranging from a low of 116 at `00:08` to a peak of 163 at `00:09`).

### Analytical Pipeline

1. **Deterministic Regex & Template Extraction:** Parses `Date`, `Time`, `Pid`, `Level`, `Component`, `ADDR` (`req-<UUID>`), and `Content`, replacing dynamic tokens (UUIDs, IPs, file paths, durations) with `<*>`.
2. **Component & Payload Classification:** Maps logs into RQ1 (1,060 API & metadata records), RQ2 (933 VM & compute resource records), and RQ3 (93 unique warning, HTTP `404`, and runtime exception records).
3. **Temporal & Cross-Component Correlation:** Aggregates minute-by-minute activity and aligns timestamps across `nova-api` and `nova-compute` to trace asynchronous race conditions and burst workloads.

---

## 3. Results & Analysis Summary

| Research Question | Scope & Volume | Key Analytical Findings |
| :--- | :--- | :--- |
| **RQ1: API & Metadata Traffic** | **1,060 records** (53.00%) | **Nova API** maintains a steady polling baseline of **852 records** (42–67 req/min, avg. 56.80/min), while **Metadata Service** traffic (**208 records**) arrives in sharp boot-driven bursts—peaking at **31 req/min** (`00:07`) and **28 req/min** (`00:09`). |
| **RQ2: VM & Resource Mgmt** | **933 records** (46.65%) | Workload is coordinated across five compute/virtualization components: `nova.virt.libvirt.imagecache` (**336** / 36.01%), `nova.compute.manager` (**262** / 28.08%), `nova.compute.claims` (**168** / 18.01%), `nova.virt.libvirt.driver` (**107** / 11.47%), and `nova.compute.resource_tracker` (**60** / 6.43%). |
| **RQ3: Anomalies & Reliability** | **93 unique events** (4.65%) | Despite **0 raw `ERROR` logs**, payload filtering uncovers **41 HTTP `404` / Not Found** responses, **31 `WARNING` logs** (30 from `imagecache`), and **21 HTTP / runtime exceptions**—proving that 66.67% of anomalies are masked under `INFO` severity. |

---

## 4. Discussion & Key Technical Takeaways

- **Steady Control-Plane Polling vs. Episodic Metadata Bursts:** Background `GET /servers/detail` polling (852 records) creates a predictable operational baseline, whereas guest OS `cloud-init` metadata queries (208 records) spike sharply during VM boot waves.
- **Tiered Compute & Virtualization Coordination:** OpenStack enforces atomic admission control (`nova.compute.claims`, 168 records) and base-image checks (`imagecache`, 336 records) prior to hypervisor execution (~20s per VM build across `compute.manager` and `libvirt.driver`), continuously reconciling host capacity (`64,172 MB RAM`, `16 vCPUs`) via `resource_tracker`.
- **Severity Does Not Equal Failure Severity:** Zero records carried an `ERROR` tag, yet 93 abnormal events occurred—highlighting that payload-level inspection and event-template grouping are mandatory in distributed OS monitoring.
- **Sub-Second Distributed Race Conditions:** Aligning timestamps across `nova-api` and `nova-compute` reveals that delayed network unplug callbacks (`No instances found for any event`, HTTP `404`) occur 1–2 seconds after VM destruction—representing benign asynchronous teardown races rather than service crashes.

---

## 5. Repository Structure

```text
Final-Project-Operation-system-website/
├── README.md                                   # Complete project documentation and reproduction guide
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
```

---

## 6. Visualizations (`docs/figures/`)

| Figure | File Name | Format | Section | Analytical Purpose & OS Interpretation |
| :--- | :--- | :---: | :--- | :--- |
| **Figure 01** | `fig1_component_distribution.svg` | SVG | Overall Baseline | Distribution of all 2,000 log records across the 10 Nova components, showing API and image-cache dominance. |
| **Figure 02** | `fig2_activity_timeline.svg` | SVG | Overall Baseline | Minute-by-minute system throughput (`00:00`–`00:14`, averaging 133.33 logs/min) establishing the operational baseline. |
| **Figure 03** | `fig3_template_frequency.svg` | SVG | Overall Baseline | Frequency of top event templates, highlighting HTTP `GET` polling (`E25`: 931 records) and cache verification pairs. |
| **Figure 04** | `fig5_rq1_api_metadata_timeline.png` | PNG | RQ1 Analysis | Contrasts steady Nova API polling (852 logs) against bursty Metadata Service spikes (`00:07`, `00:09`). |
| **Figure 05** | `fig6_rq2_vm_resource_components.png` | PNG | RQ2 Analysis | Workload distribution across the five compute and virtualization components (`933` records) managing VM lifecycles and resources. |
| **Figure 06** | `fig7_rq3_anomalies_breakdown.png` | PNG | RQ3 Analysis | Breakdown of HTTP `404`s (41), `WARNING`s (31), and runtime exceptions (21) vs. zero raw `ERROR` logs. |
| **Figure 07** | `fig4_anomaly_burst_timeline.svg` | SVG | RQ3 Analysis | Temporal clustering of anomalies and instance-level fluctuation evaluation across 45 VM UUIDs. |

---

## 7. Reproduce the Analysis

Python 3.10 or later is recommended.

```bash
# 1. Clone the repository
git clone https://github.com/RPE-07/Final-Project-Operation-system-website.git
cd Final-Project-Operation-system-website

# 2. Create and activate a virtual environment
python -m venv .venv
source .venv/bin/activate      # Windows PowerShell: .venv\Scripts\Activate.ps1

# 3. Install dependencies
pip install -r requirements.txt

# 4. Run the parsing, analysis, and visualization scripts
python src/run_openstack_analysis.py
python src/make_tables_5_to_7.py
```

---

## 8. Team Contributions

| Member Name | Student ID | Primary Responsibilities | Contribution |
| :--- | :--- | :--- | :---: |
| **Raihan** | 1133741 | Website architecture & GitHub Pages deployment, research methodology design, and report integration | **25%** |
| **于承右** | 1140418 | Python log-parsing pipeline, quantitative data analysis (RQ1–RQ3), and technical sections | **20%** |
| **沈冠廷** | 1140430 | Section 05 — Results interpretation and figure preparation | **13%** |
| **賴丞維** | 1140426 | Section 06 — Discussion and cross-RQ synthesis | **13%** |
| **張凱傑** | 1140403 | Section 07 — Key technical takeaways (What We Learned) | **13%** |
| **張富陽** | 1140427 | Section 08 — Conclusion and summary of findings | **13%** |
| **翁百諒** | 1140441 | Section 05 — Results and figure support | **3%** |

---

## 9. References

1. **Operating System Concepts (10th Edition):** A. Silberschatz, P. B. Galvin, and G. Gagne, *Operating System Concepts*, 10th ed., Wiley, 2018 (Process Management, Virtualization, and File System Principles)[cite: 11].
2. **Course Lecture Notes:** Isack Farady, *EEB310 Operating Systems — Chapter 2: System & OS Log Analysis Basics*, Yuan Ze University[cite: 9, 12].
3. **Loghub (LogPAI):** J. Zhu et al., *"Loghub: A Large Collection of System Log Datasets for AI-driven Log Analytics,"* IEEE ISSRE, 2023. Dataset URL: [https://github.com/logpai/loghub/tree/master/OpenStack](https://github.com/logpai/loghub/tree/master/OpenStack)
4. **Pandas Documentation:** The pandas development team, *pandas-dev/pandas: Pandas Documentation*, [https://pandas.pydata.org/docs/](https://pandas.pydata.org/docs/)
5. **Matplotlib Documentation:** J. D. Hunter, *"Matplotlib: A 2D Graphics Environment,"* Computing in Science & Engineering, 2007, [https://matplotlib.org/stable/](https://matplotlib.org/stable/)