## Skills Knowledge Graph

A taxonomy of **114 canonical skills** across five domains. Each arrow is a `transferable_to` link: how much experience in one skill carries over to another (weight from 0 to 1).

| Domain | Skills | Transfer links |
|---|---|---|
| Software Engineering | 27 | 54 |
| Healthcare | 22 | 44 |
| Finance | 22 | 44 |
| AI / ML | 23 | 46 |
| Sales | 20 | 40 |

**How to read the diagrams**

- Arrow labels are transfer weights.
- A **thick** line means a weight of 0.80 or higher.
- A double-headed arrow means both directions have the same weight. Where the two directions differ, they are drawn as two separate arrows.
- Colored groups are only for readability and are not part of the data. There are no links between domains.

---

### Software Engineering

```mermaid
flowchart LR
  subgraph SWE_LANG["Backend & Systems Languages"]
    SWE_GO["Go (Golang)"]
    SWE_RUST["Rust"]
    SWE_CPP["C++"]
  end
  subgraph SWE_WEB["Web & JavaScript"]
    SWE_TS["TypeScript"]
    SWE_NODE["Node.js"]
    SWE_REACT["React"]
    SWE_NEXTJS["Next.js"]
    SWE_WEBPERF["Web Performance"]
    SWE_CYPRESS["Cypress E2E Testing"]
    SWE_DESIGN_SYS["Design Systems"]
  end
  subgraph SWE_DATA["Data & APIs"]
    SWE_KAFKA["Apache Kafka"]
    SWE_POSTGRES["PostgreSQL"]
    SWE_GRPC["gRPC"]
    SWE_GRAPHQL["GraphQL"]
  end
  subgraph SWE_CLOUD["Cloud & DevOps"]
    SWE_K8S["Kubernetes"]
    SWE_TERRAFORM["Terraform"]
    SWE_AWS["AWS Cloud"]
    SWE_PROMETHEUS["Prometheus & Observability"]
    SWE_LINUX["Linux Systems Administration"]
    SWE_CICD["CI/CD Automation"]
    SWE_SECURITY["Cloud Security & IAM"]
  end
  subgraph SWE_EMB["Embedded & Hardware"]
    SWE_RTOS["RTOS"]
    SWE_EMBLINUX["Embedded Linux"]
    SWE_CANBUS["CAN Bus Protocols"]
    SWE_YOCTO["Yocto Project"]
    SWE_FPGA["FPGA / Verilog"]
    SWE_JTAG["Hardware Bring-up & JTAG"]
  end

  SWE_GO <-->|0.58| SWE_NODE
  SWE_RUST <-->|0.78| SWE_CPP
  SWE_K8S <-->|0.65| SWE_TERRAFORM
  SWE_K8S <-->|0.60| SWE_LINUX
  SWE_GRPC <-->|0.62| SWE_GRAPHQL
  SWE_TS <==>|0.80| SWE_NODE
  SWE_TS <-->|0.72| SWE_REACT
  SWE_REACT <==>|0.85| SWE_NEXTJS
  SWE_NEXTJS <-->|0.68| SWE_WEBPERF
  SWE_CPP <-->|0.70| SWE_RTOS
  SWE_EMBLINUX <==>|0.82| SWE_YOCTO
  SWE_EMBLINUX <-->|0.76| SWE_LINUX
  SWE_CANBUS <-->|0.60| SWE_JTAG

  SWE_GO -->|0.72| SWE_RUST
  SWE_RUST -->|0.70| SWE_GO
  SWE_KAFKA -->|0.45| SWE_POSTGRES
  SWE_POSTGRES -->|0.40| SWE_KAFKA
  SWE_TERRAFORM -->|0.70| SWE_AWS
  SWE_AWS -->|0.68| SWE_TERRAFORM

  SWE_KAFKA -->|0.55| SWE_GRPC
  SWE_POSTGRES -->|0.45| SWE_GRAPHQL
  SWE_GRPC -->|0.55| SWE_GO
  SWE_AWS -->|0.62| SWE_K8S
  SWE_GRAPHQL -->|0.55| SWE_TS
  SWE_WEBPERF -->|0.65| SWE_REACT
  SWE_CYPRESS -->|0.60| SWE_TS
  SWE_CYPRESS -->|0.50| SWE_DESIGN_SYS
  SWE_DESIGN_SYS -->|0.70| SWE_REACT
  SWE_DESIGN_SYS -->|0.55| SWE_WEBPERF
  SWE_RTOS -->|0.75| SWE_EMBLINUX
  SWE_CANBUS -->|0.68| SWE_RTOS
  SWE_JTAG -->|0.64| SWE_RTOS
  SWE_YOCTO -->|0.70| SWE_LINUX
  SWE_FPGA -->|0.55| SWE_CPP
  SWE_FPGA -->|0.65| SWE_JTAG
  SWE_PROMETHEUS -->|0.65| SWE_K8S
  SWE_PROMETHEUS -->|0.60| SWE_LINUX
  SWE_CICD -->|0.66| SWE_TERRAFORM
  SWE_CICD -->|0.64| SWE_K8S
  SWE_SECURITY -->|0.65| SWE_AWS
  SWE_SECURITY -->|0.60| SWE_LINUX

  classDef g1 fill:#dbeafe,stroke:#3b82f6,color:#111
  classDef g2 fill:#dcfce7,stroke:#22c55e,color:#111
  classDef g3 fill:#fef3c7,stroke:#f59e0b,color:#111
  classDef g4 fill:#fce7f3,stroke:#ec4899,color:#111
  classDef g5 fill:#ede9fe,stroke:#8b5cf6,color:#111
  class SWE_GO,SWE_RUST,SWE_CPP g1
  class SWE_TS,SWE_NODE,SWE_REACT,SWE_NEXTJS,SWE_WEBPERF,SWE_CYPRESS,SWE_DESIGN_SYS g2
  class SWE_KAFKA,SWE_POSTGRES,SWE_GRPC,SWE_GRAPHQL g3
  class SWE_K8S,SWE_TERRAFORM,SWE_AWS,SWE_PROMETHEUS,SWE_LINUX,SWE_CICD,SWE_SECURITY g4
  class SWE_RTOS,SWE_EMBLINUX,SWE_CANBUS,SWE_YOCTO,SWE_FPGA,SWE_JTAG g5
```

---

### Healthcare

```mermaid
flowchart LR
  subgraph HC_CRIT["Critical & Acute Care"]
    HC_ICU["Critical Care / ICU Nursing"]
    HC_VENT["Mechanical Ventilation"]
    HC_ACLS["ACLS / Code Response"]
    HC_HEMO["Hemodynamic Monitoring"]
    HC_TRIAGE["Clinical Triage & Assessment"]
  end
  subgraph HC_HIT["Health IT & Interoperability"]
    HC_EPIC["Epic EHR"]
    HC_FHIR["HL7 FHIR Interoperability"]
    HC_EPIC_CLARITY["Epic Clarity & Caboodle"]
    HC_SNOMED["Clinical Terminologies (SNOMED/LOINC)"]
    HC_CDS["Clinical Decision Support"]
    HC_SQL_HC["Healthcare SQL & Analytics"]
    HC_ICD10["ICD-10 & CPT Coding"]
  end
  subgraph HC_AMB["Ambulatory & Population Health"]
    HC_CHRONIC["Chronic Disease Management"]
    HC_TELEHEALTH["Telehealth Delivery"]
    HC_CARE_COORD["Care Coordination"]
    HC_PREVENT["Preventive Medicine & Screening"]
  end
  subgraph HC_RES["Clinical Research & Regulatory"]
    HC_HIPAA["HIPAA & Healthcare Compliance"]
    HC_GCP["ICH-GCP Compliance"]
    HC_PROTOCOLS["Phase II/III Trial Protocols"]
    HC_EDC["EDC Systems (Medidata Rave)"]
    HC_FDA["FDA Regulatory Submissions"]
    HC_BIOSTAT["Biostatistics & Clinical Data"]
  end

  HC_FHIR <-->|0.74| HC_SNOMED
  HC_FHIR <-->|0.70| HC_EPIC_CLARITY
  HC_EPIC_CLARITY <==>|0.82| HC_SQL_HC
  HC_SNOMED <-->|0.75| HC_ICD10
  HC_SQL_HC <-->|0.68| HC_BIOSTAT
  HC_CHRONIC <==>|0.80| HC_CARE_COORD
  HC_CHRONIC <-->|0.78| HC_PREVENT
  HC_CARE_COORD <-->|0.74| HC_PREVENT
  HC_GCP <==>|0.82| HC_PROTOCOLS
  HC_PROTOCOLS <-->|0.74| HC_EDC

  HC_ICU -->|0.78| HC_TRIAGE
  HC_TRIAGE -->|0.76| HC_ICU
  HC_ICU ==>|0.80| HC_HEMO
  HC_HEMO ==>|0.82| HC_ICU
  HC_GCP -->|0.76| HC_FDA
  HC_FDA -->|0.78| HC_GCP
  HC_EDC -->|0.65| HC_BIOSTAT
  HC_BIOSTAT -->|0.66| HC_EDC

  HC_VENT ==>|0.82| HC_ICU
  HC_VENT -->|0.72| HC_ACLS
  HC_ACLS -->|0.76| HC_TRIAGE
  HC_ACLS -->|0.75| HC_ICU
  HC_HEMO -->|0.74| HC_VENT
  HC_EPIC -->|0.72| HC_EPIC_CLARITY
  HC_EPIC -->|0.60| HC_CARE_COORD
  HC_TRIAGE -->|0.65| HC_CHRONIC
  HC_HIPAA -->|0.65| HC_GCP
  HC_HIPAA -->|0.62| HC_FDA
  HC_CDS -->|0.72| HC_EPIC_CLARITY
  HC_CDS -->|0.70| HC_EPIC
  HC_TELEHEALTH -->|0.72| HC_CARE_COORD
  HC_TELEHEALTH -->|0.70| HC_CHRONIC
  HC_ICD10 -->|0.62| HC_HIPAA
  HC_FDA -->|0.64| HC_HIPAA

  classDef g1 fill:#dbeafe,stroke:#3b82f6,color:#111
  classDef g2 fill:#dcfce7,stroke:#22c55e,color:#111
  classDef g3 fill:#fef3c7,stroke:#f59e0b,color:#111
  classDef g4 fill:#fce7f3,stroke:#ec4899,color:#111
  class HC_ICU,HC_VENT,HC_ACLS,HC_HEMO,HC_TRIAGE g1
  class HC_EPIC,HC_FHIR,HC_EPIC_CLARITY,HC_SNOMED,HC_CDS,HC_SQL_HC,HC_ICD10 g2
  class HC_CHRONIC,HC_TELEHEALTH,HC_CARE_COORD,HC_PREVENT g3
  class HC_HIPAA,HC_GCP,HC_PROTOCOLS,HC_EDC,HC_FDA,HC_BIOSTAT g4
```

---

### Finance

```mermaid
flowchart LR
  subgraph FIN_VAL["Valuation & Deals"]
    FIN_DCF["DCF Valuation"]
    FIN_LBO["LBO Modeling"]
    FIN_MA_DD["M&A Due Diligence"]
    FIN_CAPMKT["Capital Markets & Deal Execution"]
    FIN_BLOOMBERG["Bloomberg & Capital IQ"]
  end
  subgraph FIN_FPA["FP&A & Reporting"]
    FIN_FORECAST["Financial Forecasting & AOP"]
    FIN_VARIANCE["Budget vs. Actual Variance Analysis"]
    FIN_EXEC_REP["CFO & Board Financial Reporting"]
    FIN_NETSUITE["NetSuite / SAP ERP"]
    FIN_SAAS_ECON["Unit Economics & Cohort Modeling"]
    FIN_EXCEL["Advanced Excel / VBA"]
  end
  subgraph FIN_RISK["Risk & Quant"]
    FIN_VAR["Value-at-Risk (VaR) Modeling"]
    FIN_MONTECARLO["Monte Carlo Simulation"]
    FIN_BASEL["Basel III / CCAR Regulatory Risk"]
    FIN_DERIV["Derivatives Pricing & Greeks"]
    FIN_PY_QUANT["Python / R Quantitative Finance"]
    FIN_SQL_FIN["Financial SQL & BI"]
  end
  subgraph FIN_ACCT["Accounting, Audit & Compliance"]
    FIN_GAAP["US GAAP & IFRS Accounting"]
    FIN_SOX["SOX 404 Internal Controls"]
    FIN_AUDIT["External & Internal Audit"]
    FIN_TAX["Corporate Tax Provisioning"]
    FIN_WORKIVA["SEC Reporting & Workiva"]
  end

  FIN_DCF <==>|0.84| FIN_LBO
  FIN_DCF <-->|0.72| FIN_FORECAST
  FIN_LBO <-->|0.74| FIN_CAPMKT
  FIN_FORECAST <==>|0.85| FIN_VARIANCE
  FIN_VARIANCE <-->|0.76| FIN_EXEC_REP
  FIN_NETSUITE <-->|0.68| FIN_WORKIVA
  FIN_VAR <==>|0.84| FIN_MONTECARLO
  FIN_VAR <-->|0.78| FIN_BASEL
  FIN_MONTECARLO <==>|0.80| FIN_PY_QUANT
  FIN_PY_QUANT <-->|0.72| FIN_SQL_FIN
  FIN_GAAP <==>|0.80| FIN_SOX
  FIN_GAAP <==>|0.84| FIN_AUDIT
  FIN_SOX <==>|0.86| FIN_AUDIT

  FIN_BLOOMBERG -->|0.64| FIN_DERIV
  FIN_DERIV -->|0.68| FIN_BLOOMBERG
  FIN_SAAS_ECON -->|0.65| FIN_SQL_FIN
  FIN_SQL_FIN -->|0.68| FIN_SAAS_ECON

  FIN_MA_DD -->|0.76| FIN_DCF
  FIN_MA_DD -->|0.65| FIN_AUDIT
  FIN_BLOOMBERG -->|0.75| FIN_CAPMKT
  FIN_CAPMKT -->|0.76| FIN_MA_DD
  FIN_NETSUITE -->|0.65| FIN_VARIANCE
  FIN_SAAS_ECON -->|0.78| FIN_FORECAST
  FIN_EXEC_REP -->|0.66| FIN_CAPMKT
  FIN_BASEL -->|0.58| FIN_SOX
  FIN_DERIV -->|0.76| FIN_VAR
  FIN_TAX -->|0.74| FIN_GAAP
  FIN_TAX -->|0.68| FIN_AUDIT
  FIN_WORKIVA -->|0.76| FIN_GAAP
  FIN_EXCEL -->|0.70| FIN_FORECAST
  FIN_EXCEL -->|0.68| FIN_DCF

  classDef g1 fill:#dbeafe,stroke:#3b82f6,color:#111
  classDef g2 fill:#dcfce7,stroke:#22c55e,color:#111
  classDef g3 fill:#fef3c7,stroke:#f59e0b,color:#111
  classDef g4 fill:#fce7f3,stroke:#ec4899,color:#111
  class FIN_DCF,FIN_LBO,FIN_MA_DD,FIN_CAPMKT,FIN_BLOOMBERG g1
  class FIN_FORECAST,FIN_VARIANCE,FIN_EXEC_REP,FIN_NETSUITE,FIN_SAAS_ECON,FIN_EXCEL g2
  class FIN_VAR,FIN_MONTECARLO,FIN_BASEL,FIN_DERIV,FIN_PY_QUANT,FIN_SQL_FIN g3
  class FIN_GAAP,FIN_SOX,FIN_AUDIT,FIN_TAX,FIN_WORKIVA g4
```

---

### AI / ML

```mermaid
flowchart LR
  subgraph ML_LLM["Deep Learning & LLMs"]
    ML_PYTORCH["PyTorch"]
    ML_TRANSFORMERS["Transformers & LLMs"]
    ML_RLHF["RLHF / DPO Alignment"]
    ML_DIST_TRAIN["Distributed Training (FSDP/DeepSpeed)"]
    ML_EVALS["LLM & Model Evaluation"]
  end
  subgraph ML_INF["Inference & GPU Optimization"]
    ML_VLLM["vLLM / LLM Inference Serving"]
    ML_CUDA["CUDA & GPU Optimization"]
    ML_TENSORRT["ONNX & TensorRT Optimization"]
    ML_CPP_ML["C++ ML Runtime Engineering"]
  end
  subgraph ML_PERC["Perception & Robotics"]
    ML_CV["Computer Vision & OpenCV"]
    ML_3D_PERC["3D Perception & Sensor Fusion"]
    ML_SLAM["SLAM & Localization"]
  end
  subgraph ML_OPS["MLOps & Data Platforms"]
    ML_KUBEFLOW["Kubeflow & ML Pipelines"]
    ML_MLFLOW["MLflow & Model Registry"]
    ML_FEAST["Feature Stores (Feast/Tecton)"]
    ML_RAY["Ray Distributed Compute"]
    ML_SPARK["Apache Spark / PySpark"]
    ML_FE["Feature Engineering & SQL"]
  end
  subgraph ML_RANK["Search, Ranking & Experimentation"]
    ML_RAG["RAG & Hybrid Retrieval"]
    ML_TWOTOWER["Two-Tower & Contrastive Retrieval"]
    ML_LTR["Learning-to-Rank (LambdaMART)"]
    ML_XGB["XGBoost / LightGBM"]
    ML_ABTEST["A/B Testing & Experimentation"]
  end

  ML_PYTORCH <==>|0.80| ML_TRANSFORMERS
  ML_PYTORCH <-->|0.78| ML_CV
  ML_TRANSFORMERS <==>|0.82| ML_RLHF
  ML_VLLM <-->|0.78| ML_TENSORRT
  ML_VLLM <-->|0.74| ML_CUDA
  ML_RAG <==>|0.82| ML_TWOTOWER
  ML_EVALS <-->|0.76| ML_ABTEST
  ML_CV <==>|0.84| ML_3D_PERC
  ML_3D_PERC <==>|0.80| ML_SLAM
  ML_CPP_ML <-->|0.70| ML_SLAM
  ML_KUBEFLOW <==>|0.80| ML_MLFLOW
  ML_FEAST <-->|0.76| ML_SPARK
  ML_FEAST <-->|0.78| ML_FE
  ML_LTR <==>|0.85| ML_TWOTOWER
  ML_LTR <==>|0.84| ML_XGB
  ML_XGB <==>|0.82| ML_FE

  ML_CUDA -->|0.78| ML_TENSORRT
  ML_TENSORRT -->|0.76| ML_CUDA
  ML_DIST_TRAIN -->|0.72| ML_RAY
  ML_RAY -->|0.74| ML_DIST_TRAIN

  ML_RLHF -->|0.75| ML_EVALS
  ML_RAG -->|0.76| ML_LTR
  ML_DIST_TRAIN -->|0.78| ML_PYTORCH
  ML_EVALS -->|0.72| ML_RAG
  ML_CPP_ML -->|0.74| ML_TENSORRT
  ML_KUBEFLOW -->|0.74| ML_FEAST
  ML_MLFLOW -->|0.68| ML_EVALS
  ML_RAY -->|0.72| ML_SPARK
  ML_SPARK -->|0.74| ML_FE
  ML_ABTEST -->|0.70| ML_LTR

  classDef g1 fill:#dbeafe,stroke:#3b82f6,color:#111
  classDef g2 fill:#dcfce7,stroke:#22c55e,color:#111
  classDef g3 fill:#fef3c7,stroke:#f59e0b,color:#111
  classDef g4 fill:#fce7f3,stroke:#ec4899,color:#111
  classDef g5 fill:#ede9fe,stroke:#8b5cf6,color:#111
  class ML_PYTORCH,ML_TRANSFORMERS,ML_RLHF,ML_DIST_TRAIN,ML_EVALS g1
  class ML_VLLM,ML_CUDA,ML_TENSORRT,ML_CPP_ML g2
  class ML_CV,ML_3D_PERC,ML_SLAM g3
  class ML_KUBEFLOW,ML_MLFLOW,ML_FEAST,ML_RAY,ML_SPARK,ML_FE g4
  class ML_RAG,ML_TWOTOWER,ML_LTR,ML_XGB,ML_ABTEST g5
```

---

### Sales

```mermaid
flowchart LR
  subgraph SLS_ENT["Enterprise Deal Execution"]
    SLS_MEDDPICC["MEDDPICC Qualification"]
    SLS_CSUITE["C-Suite Multi-Threading"]
    SLS_ENT_ACV["Enterprise $500K+ ACV Closing"]
    SLS_PROCURE["Procurement & Legal Redlines"]
    SLS_NEGOT["Commercial Negotiation"]
  end
  subgraph SLS_PIPE["CRM & Pipeline Management"]
    SLS_SFDC["Salesforce CRM"]
    SLS_HUBSPOT["HubSpot CRM"]
    SLS_FORECAST["Pipeline & Revenue Forecasting"]
    SLS_QUOTA["Consistent Quota Attainment"]
  end
  subgraph SLS_VEL["Velocity & Prospecting"]
    SLS_VELOCITY["High-Velocity Closing"]
    SLS_OUTBOUND["Outbound Prospecting"]
    SLS_DEMO["Product Discovery & Demos"]
  end
  subgraph SLS_TECH["Technical / Solutions Selling"]
    SLS_DISC_TECH["Technical Discovery"]
    SLS_POC["Proof-of-Concept (PoC) Delivery"]
    SLS_API_DEMO["API & Integration Demos"]
    SLS_SEC_Q["RFP & InfoSec Questionnaires"]
  end
  subgraph SLS_CHAN["Channel & Partnerships"]
    SLS_PARTNER["Channel & GSI Alliances"]
    SLS_COSELL["Co-Selling & Marketplace Deals"]
    SLS_GTM["Joint Go-To-Market (GTM)"]
    SLS_REVSHARE["Reseller & Rev-Share Structuring"]
  end

  SLS_MEDDPICC <==>|0.80| SLS_CSUITE
  SLS_MEDDPICC <==>|0.82| SLS_ENT_ACV
  SLS_ENT_ACV <==>|0.80| SLS_PROCURE
  SLS_PROCURE <==>|0.82| SLS_NEGOT
  SLS_SFDC <==>|0.82| SLS_HUBSPOT
  SLS_SFDC <-->|0.76| SLS_FORECAST
  SLS_FORECAST <-->|0.74| SLS_QUOTA
  SLS_VELOCITY <==>|0.82| SLS_DEMO
  SLS_VELOCITY <==>|0.80| SLS_QUOTA
  SLS_DISC_TECH <==>|0.85| SLS_POC
  SLS_POC <==>|0.82| SLS_API_DEMO
  SLS_PARTNER <==>|0.86| SLS_COSELL
  SLS_PARTNER <==>|0.82| SLS_GTM
  SLS_COSELL <-->|0.78| SLS_REVSHARE

  SLS_NEGOT -->|0.72| SLS_REVSHARE
  SLS_REVSHARE -->|0.74| SLS_NEGOT

  SLS_CSUITE -->|0.76| SLS_NEGOT
  SLS_OUTBOUND -->|0.76| SLS_VELOCITY
  SLS_OUTBOUND -->|0.72| SLS_DEMO
  SLS_DEMO -->|0.72| SLS_DISC_TECH
  SLS_HUBSPOT -->|0.68| SLS_OUTBOUND
  SLS_DISC_TECH ==>|0.80| SLS_API_DEMO
  SLS_API_DEMO -->|0.70| SLS_SEC_Q
  SLS_SEC_Q -->|0.68| SLS_PROCURE
  SLS_SEC_Q -->|0.72| SLS_DISC_TECH
  SLS_GTM -->|0.78| SLS_COSELL

  classDef g1 fill:#dbeafe,stroke:#3b82f6,color:#111
  classDef g2 fill:#dcfce7,stroke:#22c55e,color:#111
  classDef g3 fill:#fef3c7,stroke:#f59e0b,color:#111
  classDef g4 fill:#fce7f3,stroke:#ec4899,color:#111
  classDef g5 fill:#ede9fe,stroke:#8b5cf6,color:#111
  class SLS_MEDDPICC,SLS_CSUITE,SLS_ENT_ACV,SLS_PROCURE,SLS_NEGOT g1
  class SLS_SFDC,SLS_HUBSPOT,SLS_FORECAST,SLS_QUOTA g2
  class SLS_VELOCITY,SLS_OUTBOUND,SLS_DEMO g3
  class SLS_DISC_TECH,SLS_POC,SLS_API_DEMO,SLS_SEC_Q g4
  class SLS_PARTNER,SLS_COSELL,SLS_GTM,SLS_REVSHARE g5
```
