# VeriViz – ChartCheck
### AI-Powered Misleading Data Visualization Detector

<p align="center">
  <b>Making Data Honest, Transparent, and Trustworthy.</b>
</p>

## About the Project

**VeriViz (ChartCheck)** is an AI-powered platform designed to identify misleading data visualizations and deceptive graphical representations.

Charts and graphs are widely used to communicate information, but improper scales, manipulated axes, distorted proportions, and selective data presentation can lead to incorrect interpretations.

VeriViz aims to analyze visualizations, identify potentially misleading design techniques, and provide understandable explanations backed by numerical evidence.

Our mission is to make data interpretation more transparent, reliable, and accessible to everyone.

## Problem Statement

Data visualizations influence decisions in education, journalism, business, research, and everyday life.

However, misleading charts can:
- Distort the actual meaning of data.
- Exaggerate or minimize differences.
- Hide important information.
- Create false impressions through inappropriate scales.
- Encourage unsupported conclusions.

Most people may not recognize these techniques, making it difficult to distinguish trustworthy visualizations from deceptive ones.

## Our Solution

VeriViz provides an intelligent approach to evaluating data visualizations by identifying suspicious chart designs and highlighting potential issues.

The platform aims to help users understand not just what a chart displays, but whether its presentation accurately represents the underlying data.

## Key Features

- **Chart Analysis:** Analyze data visualizations for potentially misleading elements.
- **Misleading Design Detection:** Identify issues such as truncated axes, incorrect scales, and distorted proportions.
- **Evidence-Based Explanations:** Show numerical evidence supporting detected findings.
- **Data Integrity Checks:** Identify inconsistencies between chart representations and supplied data.
- **Claim Verification:** Evaluate whether conclusions are supported by the available data.
- **Interactive Analysis:** Present findings in an understandable format.

## Technology Stack

| Component | Technology |
|---|---|
| Backend | Python, FastAPI |
| Frontend | HTML, CSS, JavaScript (as applicable) |
| Data Processing | Python |
| API Framework | FastAPI |
| Testing | Pytest |
| Version Control | Git & GitHub |
| Deployment | Vercel |

## Project Structure

```text
VeriViz/
│
├── app/                # Application modules
├── browser_extension/  # Browser extension
├── demo_audit/         # Demonstration and audit resources
├── sample_data/        # Sample datasets
├── static/             # Static assets
├── tests/              # Test cases
│
├── main.py             # Main application entry point
├── requirements.txt    # Python dependencies
├── README.md           # Project documentation
└── .gitignore
```

## Getting Started

### 1. Clone the Repository

```bash
git clone https://github.com/mifranaaz/VeriViz.git
```

### 2. Navigate to the Project

```bash
cd VeriViz
```

### 3. Create a Virtual Environment

```bash
python -m venv venv
```

Activate it:

**Windows**
```bash
venv\Scripts\activate
```

**Linux / macOS**
```bash
source venv/bin/activate
```

### 4. Install Dependencies

```bash
pip install -r requirements.txt
```

### 5. Run the Application

```bash
uvicorn main:app --reload
```

Open your browser:

```text
http://127.0.0.1:8000
```

*Note: The run command assumes the FastAPI application is exposed as `app` inside `main.py`.*

## How VeriViz Works

1. **Input:** The user provides chart data, visualization settings, and optionally a claim.
2. **Analysis:** The system examines the supplied information for potentially misleading patterns.
3. **Detection:** Suspicious visualization techniques and inconsistencies are identified.
4. **Evidence:** Numerical evidence is presented to support each finding.
5. **Explanation:** Users receive understandable insights to help them interpret the visualization.

## Testing

Run the project tests using:

```bash
pytest
```

## Project Objectives

- Promote data literacy and responsible visualization.
- Improve awareness of misleading graphical techniques.
- Encourage evidence-based decision-making.
- Make chart interpretation easier for non-technical users.
- Improve transparency and trust in data communication.

## Future Scope

- Advanced AI-based chart image analysis.
- OCR-based data extraction from chart images.
- Support for additional visualization formats.
- Enhanced claim verification.
- Browser extension integration.
- Multilingual explanations.
- Advanced explainable AI capabilities.

## Contributors

Developed as a collaborative project with the goal of making data visualization more transparent and trustworthy.

## License

This project is intended for educational, research, and innovation purposes.

---

<p align="center">
  <b>VeriViz – Don't Just Trust the Chart. Verify It.</b>
</p>
## Live Demo

<badge>Deployed on Vercel</badge>

**Live Application:** [VeriViz – ChartCheck]https://veri-viz.vercel.app/


Experience VeriViz live and explore how it identifies potentially misleading data visualizations and provides evidence-based explanations.

## Deployment

VeriViz is deployed using **Vercel**, providing a publicly accessible web application.

- **Hosting Platform:** Vercel
- **Source Code:** GitHub
- **Backend Framework:** FastAPI
- **Deployment Type:** Cloud Deployment
