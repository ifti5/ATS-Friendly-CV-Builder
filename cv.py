from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape
import os
import re
import threading
import webbrowser

from flask import (
    Flask,
    jsonify,
    render_template_string,
    request,
    send_file,
)
from reportlab import rl_config
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    HRFlowable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
)


# =========================================================
# APP SETUP
# =========================================================

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 1_000_000


# =========================================================
# SAMPLE CV DATA
# Based on the provided PDF.
# Passport number is intentionally blank and must be entered.
# =========================================================

SAMPLE_CV = {
    "name": "MD AKRAM KHALIL",
    "title": "Professional Butcher",
    "location": "Ashuganj, Brahmanbaria, Bangladesh",
    "dob": "29 March 1999",
    "nationality": "Bangladeshi",
    "passport": "",
    "summary": (
        "Professional butcher with 5 years of hands-on experience and formal "
        "training. Skilled in cutting, trimming, deboning and portioning beef, "
        "mutton and other meats to a high standard of quality and hygiene. "
        "Reliable, hardworking and ready to join immediately. Seeking a "
        "butcher position abroad."
    ),
    "skills": (
        "Meat cutting, deboning and portioning (beef, mutton and other meats)\n"
        "Safe use of butcher knives and tools\n"
        "Food hygiene and workplace cleanliness\n"
        "Meat storage and freshness control\n"
        "Customer service and communication\n"
        "Working under pressure\n"
        "Honesty, punctuality and strong work ethic\n"
        "Willingness to learn and follow employer standards"
    ),
    "experience": [
        {
            "role": "Butcher",
            "employer": "",
            "location": "Ashuganj, Nabinagar, Brahmanbaria, Bangladesh",
            "period": "2021 – Present (5 years)",
            "duties": (
                "Cut, trim, debone and portion beef, mutton and other meat "
                "to customer requirements.\n"
                "Prepare fresh cuts for retail sale in a busy market, serving "
                "orders on time.\n"
                "Keep workstation, knives, tools and equipment clean and "
                "hygienic.\n"
                "Handle and store meat safely to keep it fresh and reduce "
                "waste.\n"
                "Advise customers on suitable cuts and provide polite, "
                "dependable service."
            ),
        }
    ],
    "training": [
        {
            "course": "Professional Butcher Course",
            "year": "2020",
            "institution": "Pacific Butcher Training Center, Dhaka",
            "details": (
                "Professional training in butchery, meat cutting techniques "
                "and safe handling of meat."
            ),
        }
    ],
    "education": [
        {
            "qualification": "Higher Secondary Certificate (HSC)",
            "year": "2021",
            "grade": "GPA 4.38 / 5.00",
            "institution": (
                "Bangabandhu Technical and Commercial College, Brahmanbaria"
            ),
        },
        {
            "qualification": "Secondary School Certificate (SSC)",
            "year": "2017",
            "grade": "GPA 2.61 / 5.00",
            "institution": "Araisidha K.B. High School, Araisidha",
        },
    ],
    "languages": "Bengali (Native) | English",
    "declaration": (
        "I declare that the information given above is true and correct to "
        "the best of my knowledge. I am ready to join immediately and work "
        "abroad."
    ),
    "signature": "MD Akram Khalil",
}


TEXT_FIELDS = [
    "name",
    "title",
    "location",
    "dob",
    "nationality",
    "passport",
    "summary",
    "skills",
    "languages",
    "declaration",
    "signature",
]

RECORD_FIELDS = {
    "experience": ["role", "employer", "location", "period", "duties"],
    "training": ["course", "year", "institution", "details"],
    "education": ["qualification", "year", "grade", "institution"],
}


# =========================================================
# PDF FONT SETUP
# Optional:
# Put DejaVuSans.ttf and DejaVuSans-Bold.ttf beside this file
# for broader language support.
# =========================================================

def configure_fonts():
    base = Path(__file__).resolve().parent
    windows = Path(os.environ.get("WINDIR", "C:/Windows"))

    candidates = [
        (
            base / "DejaVuSans.ttf",
            base / "DejaVuSans-Bold.ttf",
        ),
        (
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        ),
        (
            windows / "Fonts" / "arial.ttf",
            windows / "Fonts" / "arialbd.ttf",
        ),
    ]

    for directory in rl_config.TTFSearchPath:
        candidates.append(
            (
                Path(directory) / "Vera.ttf",
                Path(directory) / "VeraBd.ttf",
            )
        )

    for regular, bold in candidates:
        if not regular.is_file() or not bold.is_file():
            continue

        try:
            pdfmetrics.registerFont(TTFont("CVRegular", str(regular)))
            pdfmetrics.registerFont(TTFont("CVBold", str(bold)))
            pdfmetrics.registerFontFamily(
                "CVRegular",
                normal="CVRegular",
                bold="CVBold",
                italic="CVRegular",
                boldItalic="CVBold",
            )
            return "CVRegular", "CVBold"
        except Exception:
            continue

    return "Helvetica", "Helvetica-Bold"


FONT, BOLD_FONT = configure_fonts()


# =========================================================
# DATA VALIDATION
# =========================================================

def clean_text(value):
    if value is None:
        return ""

    if not isinstance(value, str):
        raise ValueError("Text fields must contain text.")

    if len(value) > 15000:
        raise ValueError("A text field exceeds the 15,000-character limit.")

    # Remove unsafe control characters while preserving newlines.
    value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", value)
    return value.strip()


def normalize_cv(payload, require_passport=False):
    if not isinstance(payload, dict):
        raise ValueError("Invalid CV data.")

    data = {
        field: clean_text(payload.get(field, ""))
        for field in TEXT_FIELDS
    }

    for section, fields in RECORD_FIELDS.items():
        entries = payload.get(section, [])

        if not isinstance(entries, list) or len(entries) > 20:
            raise ValueError(
                f"{section.title()} must contain no more than 20 entries."
            )

        data[section] = []

        for entry in entries:
            if not isinstance(entry, dict):
                raise ValueError(f"Invalid {section} entry.")

            data[section].append({
                field: clean_text(entry.get(field, ""))
                for field in fields
            })

    if require_passport:
        if not data["name"]:
            raise ValueError("Please enter the client's full name.")

        if not data["passport"]:
            raise ValueError("Passport number is required for PDF export.")

    if len(data["passport"]) > 100:
        raise ValueError("Passport number is too long.")

    return data


def pdf_text(value):
    return escape(str(value or "")).replace("\n", "<br/>")


def bullet_lines(value):
    result = []

    for line in value.splitlines():
        line = line.strip()
        line = re.sub(r"^[•●▪]\s*", "", line)
        line = re.sub(r"^[-*]\s+", "", line)

        if line:
            result.append(line)

    return result


# =========================================================
# PDF BUILDER
# =========================================================

def build_pdf(data):
    output = BytesIO()

    document = SimpleDocTemplate(
        output,
        pagesize=A4,
        leftMargin=38,
        rightMargin=38,
        topMargin=29,
        bottomMargin=29,
        title=f"{data['name'] or 'Client'} - CV",
        author=data["name"],
        allowSplitting=True,
    )

    body = ParagraphStyle(
        "Body",
        fontName=FONT,
        fontSize=9,
        leading=12,
        textColor=colors.HexColor("#182234"),
        spaceAfter=3,
        splitLongWords=True,
    )

    styles = {
        "body": body,
        "name": ParagraphStyle(
            "Name",
            parent=body,
            fontName=BOLD_FONT,
            fontSize=21,
            leading=25,
            alignment=TA_CENTER,
            spaceAfter=3,
        ),
        "title": ParagraphStyle(
            "JobTitle",
            parent=body,
            fontName=BOLD_FONT,
            fontSize=11,
            leading=14,
            alignment=TA_CENTER,
        ),
        "center": ParagraphStyle(
            "Centered",
            parent=body,
            fontSize=8.5,
            leading=11.5,
            alignment=TA_CENTER,
        ),
        "heading": ParagraphStyle(
            "SectionHeading",
            parent=body,
            fontName=BOLD_FONT,
            fontSize=10,
            leading=13,
            textColor=colors.HexColor("#193b61"),
            spaceBefore=7,
            spaceAfter=2,
            keepWithNext=True,
        ),
        "bold": ParagraphStyle(
            "Bold",
            parent=body,
            fontName=BOLD_FONT,
        ),
        "bullet": ParagraphStyle(
            "Bullet",
            parent=body,
            leftIndent=11,
            bulletIndent=0,
            bulletFontName=FONT,
            bulletFontSize=9,
            spaceAfter=1.5,
        ),
    }

    story = []

    def paragraph(value, style="body"):
        if value and value.strip():
            story.append(Paragraph(pdf_text(value), styles[style]))

    def heading(value):
        story.append(Paragraph(value, styles["heading"]))
        story.append(HRFlowable(
            width="100%",
            thickness=0.5,
            color=colors.HexColor("#cbd5e1"),
            spaceAfter=4,
        ))

    def bullets(value):
        for line in bullet_lines(value):
            story.append(Paragraph(
                pdf_text(line),
                styles["bullet"],
                bulletText="•",
            ))

    paragraph(data["name"] or "CLIENT NAME", "name")
    paragraph(data["title"], "title")
    paragraph(data["location"], "center")

    personal_details = []

    if data["dob"]:
        personal_details.append(f"Date of Birth: {data['dob']}")

    if data["nationality"]:
        personal_details.append(f"Nationality: {data['nationality']}")

    personal_details.append(
        f"Passport No: {data['passport'] or '[Required for export]'}"
    )

    paragraph(" | ".join(personal_details), "center")

    heading("PROFESSIONAL SUMMARY")
    paragraph(data["summary"])

    heading("CORE SKILLS")
    bullets(data["skills"])

    heading("WORK EXPERIENCE")
    for entry in data["experience"]:
        if not any(entry.values()):
            continue

        paragraph(
            " — ".join(filter(None, [
                entry["role"],
                entry["employer"],
            ])),
            "bold",
        )

        paragraph(
            " | ".join(filter(None, [
                entry["location"],
                entry["period"],
            ]))
        )

        bullets(entry["duties"])
        story.append(Spacer(1, 3))

    heading("TRAINING")
    for entry in data["training"]:
        if not any(entry.values()):
            continue

        paragraph(
            ", ".join(filter(None, [
                entry["course"],
                entry["year"],
            ])),
            "bold",
        )
        paragraph(entry["institution"])
        paragraph(entry["details"])

    heading("EDUCATION")
    for entry in data["education"]:
        if not any(entry.values()):
            continue

        qualification = ", ".join(filter(None, [
            entry["qualification"],
            entry["year"],
        ]))

        paragraph(
            " | ".join(filter(None, [
                qualification,
                entry["grade"],
            ])),
            "bold",
        )
        paragraph(entry["institution"])

    heading("LANGUAGES")
    paragraph(data["languages"])

    heading("DECLARATION")
    paragraph(data["declaration"])
    story.append(Spacer(1, 7))
    paragraph(data["signature"] or data["name"], "bold")

    document.build(story)
    output.seek(0)
    return output


# =========================================================
# HTML / CSS / JAVASCRIPT DASHBOARD
# =========================================================

DASHBOARD_HTML = r"""
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Brahmanbaria Export Ltd | Client CV Builder</title>

<style>
:root {
    --bg: #eef2f8;
    --panel: #ffffff;
    --text: #172033;
    --muted: #718096;
    --border: #e2e8f0;
    --primary: #4f46e5;
    --primary-dark: #3730a3;
    --danger: #dc2626;
    --success: #16a34a;
}

* {
    box-sizing: border-box;
}

body {
    margin: 0;
    color: var(--text);
    background: var(--bg);
    font-family: Inter, system-ui, -apple-system, BlinkMacSystemFont,
                 "Segoe UI", sans-serif;
}

button,
input,
textarea {
    font: inherit;
}

button {
    cursor: pointer;
}

.topbar {
    position: sticky;
    top: 0;
    z-index: 20;
    background: rgba(255, 255, 255, .97);
    border-bottom: 1px solid var(--border);
    backdrop-filter: blur(14px);
    padding: 15px 25px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 16px;
}

.brand {
    display: flex;
    align-items: center;
    gap: 12px;
}

.logo {
    width: 43px;
    height: 43px;
    border-radius: 13px;
    display: grid;
    place-items: center;
    color: white;
    font-weight: 800;
    background: linear-gradient(135deg, #818cf8, #4338ca);
}

.brand h1 {
    margin: 0;
    font-size: 19px;
    letter-spacing: -.5px;
}

.brand p {
    margin: 3px 0 0;
    font-size: 12px;
    color: var(--muted);
}

.actions {
    display: flex;
    gap: 9px;
    flex-wrap: wrap;
}

.btn {
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 10px 15px;
    background: white;
    color: var(--text);
    font-size: 13px;
    font-weight: 650;
    transition: .15s ease;
}

.btn:hover {
    background: #f1f5f9;
}

.btn.primary {
    background: var(--primary);
    border-color: var(--primary);
    color: white;
    box-shadow: 0 4px 12px #4f46e522;
}

.btn.primary:hover {
    background: var(--primary-dark);
}

.btn.danger {
    color: var(--danger);
}

.btn:disabled {
    opacity: .6;
    cursor: wait;
}

.layout {
    display: grid;
    grid-template-columns: minmax(350px, .9fr) minmax(440px, 1.1fr);
    align-items: start;
    gap: 23px;
    max-width: 1700px;
    margin: auto;
    padding: 25px;
}

.intro {
    margin: 0 0 20px;
}

.eyebrow {
    color: var(--primary);
    text-transform: uppercase;
    letter-spacing: 1.6px;
    font-size: 11px;
    font-weight: 800;
}

.intro h2 {
    margin: 7px 0;
    font-size: 26px;
    letter-spacing: -.8px;
}

.intro p {
    margin: 0;
    color: var(--muted);
    font-size: 13px;
    line-height: 1.65;
}

.card {
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 17px;
    padding: 21px;
    margin-bottom: 16px;
    box-shadow: 0 4px 18px #15223804;
}

.card-head {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 10px;
    margin-bottom: 17px;
}

.card-head h3 {
    margin: 0;
    font-size: 15px;
}

.badge {
    display: inline-grid;
    place-items: center;
    width: 25px;
    height: 25px;
    border-radius: 8px;
    background: #eef2ff;
    color: var(--primary);
    font-size: 12px;
    font-weight: 800;
}

.grid-2 {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 13px;
}

.field {
    margin-bottom: 13px;
}

.field label {
    display: block;
    margin-bottom: 6px;
    font-size: 12px;
    font-weight: 750;
    color: #334155;
}

.hint {
    display: block;
    margin-top: 5px;
    color: var(--muted);
    font-size: 11px;
    line-height: 1.4;
}

input,
textarea {
    width: 100%;
    border: 1px solid #d7dee9;
    border-radius: 10px;
    padding: 10px 11px;
    color: var(--text);
    background: #fbfcfe;
    outline: none;
    transition: border-color .15s, box-shadow .15s, background .15s;
}

input:focus,
textarea:focus {
    border-color: var(--primary);
    background: white;
    box-shadow: 0 0 0 3px #4f46e514;
}

textarea {
    resize: vertical;
    min-height: 86px;
    line-height: 1.5;
}

.required {
    color: var(--danger);
}

.entry {
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 15px;
    margin-bottom: 13px;
    background: #fbfcff;
}

.entry-title {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 10px;
    margin-bottom: 12px;
}

.entry-title strong {
    font-size: 13px;
}

.small-btn {
    border: 0;
    border-radius: 8px;
    padding: 7px 10px;
    background: #fee2e2;
    color: var(--danger);
    font-size: 12px;
    font-weight: 700;
}

.add-btn {
    width: 100%;
    border: 1px dashed #a5b4fc;
    border-radius: 11px;
    padding: 11px;
    background: #f5f7ff;
    color: var(--primary);
    font-weight: 750;
}

.preview-panel {
    position: sticky;
    top: 91px;
}

.preview-toolbar {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    margin-bottom: 12px;
    padding: 0 3px;
}

.preview-toolbar strong {
    font-size: 14px;
}

.live {
    display: inline-flex;
    align-items: center;
    gap: 7px;
    color: var(--success);
    font-size: 12px;
    font-weight: 750;
}

.dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: var(--success);
    box-shadow: 0 0 0 4px #16a34a18;
}

.pdf-frame {
    width: 100%;
    height: calc(100vh - 145px);
    min-height: 720px;
    border: 0;
    border-radius: 15px;
    background: white;
    box-shadow: 0 12px 35px #15223814;
}

.toast {
    position: fixed;
    right: 24px;
    bottom: 24px;
    z-index: 50;
    max-width: 390px;
    padding: 14px 17px;
    border-radius: 12px;
    color: white;
    background: #111827;
    box-shadow: 0 12px 30px #00000026;
    font-size: 13px;
    line-height: 1.45;
    opacity: 0;
    transform: translateY(12px);
    pointer-events: none;
    transition: .2s ease;
}

.toast.show {
    opacity: 1;
    transform: translateY(0);
}

.toast.error {
    background: #991b1b;
}

@media (max-width: 1050px) {
    .layout {
        grid-template-columns: 1fr;
    }

    .preview-panel {
        position: static;
    }

    .pdf-frame {
        height: 80vh;
        min-height: 600px;
    }
}

@media (max-width: 650px) {
    .topbar {
        align-items: flex-start;
        flex-direction: column;
    }

    .grid-2 {
        grid-template-columns: 1fr;
    }

    .layout {
        padding: 15px;
    }
}
</style>
</head>

<body>

<header class="topbar">
    <div class="brand">
        <div class="logo">CV</div>
        <div>
            <h1>Brahmanbaria Export LTD CV Tool</h1>
            <p>Manage and Developed by Brahmanbaria Export Ltd</p>
        </div>
    </div>

    <div class="actions">
        <button class="btn" id="resetBtn" type="button">Reset Sample</button>
        <button class="btn" id="clearBtn" type="button">Clear Form</button>
        <button class="btn primary" id="exportBtn" type="button">
            Export PDF
        </button>
    </div>
</header>

<main class="layout">
    <section class="editor">
        <div class="intro">
            <div class="eyebrow">Dashboard</div>
            <h2>Build your client's professional CV</h2>
            <p>
                Edit the form and the CV preview updates in real time.
                Phone and email are not included. Passport number is required
                before exporting.
            </p>
        </div>

        <form id="cvForm">
            <div class="card">
                <div class="card-head">
                    <h3><span class="badge">1</span> Personal Details</h3>
                </div>

                <div class="field">
                    <label for="name">
                        Full Name <span class="required">*</span>
                    </label>
                    <input id="name" data-field="name" type="text">
                </div>

                <div class="grid-2">
                    <div class="field">
                        <label for="title">Professional Title</label>
                        <input id="title" data-field="title" type="text">
                    </div>

                    <div class="field">
                        <label for="location">Location</label>
                        <input id="location" data-field="location" type="text">
                    </div>
                </div>

                <div class="grid-2">
                    <div class="field">
                        <label for="dob">Date of Birth</label>
                        <input id="dob" data-field="dob" type="text">
                    </div>

                    <div class="field">
                        <label for="nationality">Nationality</label>
                        <input
                            id="nationality"
                            data-field="nationality"
                            type="text"
                        >
                    </div>
                </div>

                <div class="field">
                    <label for="passport">
                        Passport Number <span class="required">*</span>
                    </label>
                    <input
                        id="passport"
                        data-field="passport"
                        type="text"
                        autocomplete="off"
                    >
                    <span class="hint">
                        Required for PDF export. No phone number or email
                        field is used.
                    </span>
                </div>
            </div>

            <div class="card">
                <div class="card-head">
                    <h3><span class="badge">2</span> Professional Summary</h3>
                </div>

                <div class="field">
                    <textarea
                        data-field="summary"
                        rows="6"
                    ></textarea>
                </div>
            </div>

            <div class="card">
                <div class="card-head">
                    <h3><span class="badge">3</span> Core Skills</h3>
                </div>

                <div class="field">
                    <textarea
                        data-field="skills"
                        rows="9"
                    ></textarea>
                    <span class="hint">
                        Put one skill on each line. Each line becomes a bullet.
                    </span>
                </div>
            </div>

            <div class="card">
                <div class="card-head">
                    <h3><span class="badge">4</span> Work Experience</h3>
                </div>
                <div id="experienceList"></div>
                <button
                    class="add-btn"
                    type="button"
                    data-add="experience"
                >
                    + Add Work Experience
                </button>
            </div>

            <div class="card">
                <div class="card-head">
                    <h3><span class="badge">5</span> Training</h3>
                </div>
                <div id="trainingList"></div>
                <button
                    class="add-btn"
                    type="button"
                    data-add="training"
                >
                    + Add Training
                </button>
            </div>

            <div class="card">
                <div class="card-head">
                    <h3><span class="badge">6</span> Education</h3>
                </div>
                <div id="educationList"></div>
                <button
                    class="add-btn"
                    type="button"
                    data-add="education"
                >
                    + Add Education
                </button>
            </div>

            <div class="card">
                <div class="card-head">
                    <h3><span class="badge">7</span> Languages</h3>
                </div>
                <div class="field">
                    <input data-field="languages" type="text">
                </div>
            </div>

            <div class="card">
                <div class="card-head">
                    <h3><span class="badge">8</span> Declaration & Signature</h3>
                </div>

                <div class="field">
                    <label for="declaration">Declaration</label>
                    <textarea
                        id="declaration"
                        data-field="declaration"
                        rows="4"
                    ></textarea>
                </div>

                <div class="field">
                    <label for="signature">Signature Name</label>
                    <input id="signature" data-field="signature" type="text">
                </div>
            </div>
        </form>
    </section>

    <section class="preview-panel">
        <div class="preview-toolbar">
            <strong>Live A4 CV Preview</strong>
            <span class="live"><span class="dot"></span> Real-time preview</span>
        </div>

        <iframe
            id="previewFrame"
            class="pdf-frame"
            title="Live CV Preview"
        ></iframe>
    </section>
</main>

<div class="toast" id="toast"></div>

<script>
const SAMPLE_CV = {{ sample_cv | tojson }};

const SECTION_CONFIG = {
    experience: {
        container: "experienceList",
        label: "Work Experience",
        fields: [
            { key: "role", label: "Job Role", type: "input" },
            { key: "employer", label: "Employer / Company", type: "input" },
            { key: "location", label: "Location", type: "input" },
            { key: "period", label: "Period", type: "input" },
            { key: "duties", label: "Duties / Responsibilities", type: "textarea" },
        ],
    },
    training: {
        container: "trainingList",
        label: "Training",
        fields: [
            { key: "course", label: "Course Name", type: "input" },
            { key: "year", label: "Year", type: "input" },
            { key: "institution", label: "Institution", type: "input" },
            { key: "details", label: "Details", type: "textarea" },
        ],
    },
    education: {
        container: "educationList",
        label: "Education",
        fields: [
            { key: "qualification", label: "Qualification", type: "input" },
            { key: "year", label: "Year", type: "input" },
            { key: "grade", label: "Grade / Result", type: "input" },
            { key: "institution", label: "Institution", type: "input" },
        ],
    },
};

let cvData = structuredClone(SAMPLE_CV);
let previewTimer = null;

const form = document.getElementById("cvForm");
const previewFrame = document.getElementById("previewFrame");
const toast = document.getElementById("toast");
const exportBtn = document.getElementById("exportBtn");


function showToast(message, isError = false) {
    toast.textContent = message;
    toast.classList.toggle("error", isError);
    toast.classList.add("show");

    clearTimeout(showToast.timer);
    showToast.timer = setTimeout(() => {
        toast.classList.remove("show");
    }, 3500);
}


function escapeHtml(value) {
    return String(value ?? "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#039;");
}


function renderSimpleFields() {
    document.querySelectorAll("[data-field]").forEach((element) => {
        const key = element.dataset.field;
        if (!key.includes(".")) {
            element.value = cvData[key] ?? "";
        }
    });
}


function renderRepeatingSections() {
    Object.entries(SECTION_CONFIG).forEach(([sectionKey, config]) => {
        const container = document.getElementById(config.container);
        container.innerHTML = "";

        cvData[sectionKey].forEach((entry, index) => {
            const block = document.createElement("div");
            block.className = "entry";

            let html = `
                <div class="entry-title">
                    <strong>${config.label} ${index + 1}</strong>
                    <button
                        class="small-btn"
                        type="button"
                        data-remove="${sectionKey}"
                        data-index="${index}"
                    >Remove</button>
                </div>
            `;

            config.fields.forEach((field) => {
                const value = escapeHtml(entry[field.key]);

                if (field.type === "textarea") {
                    html += `
                        <div class="field">
                            <label>${escapeHtml(field.label)}</label>
                            <textarea
                                data-section="${sectionKey}"
                                data-index="${index}"
                                data-key="${field.key}"
                                rows="6"
                            >${value}</textarea>
                        </div>
                    `;
                } else {
                    html += `
                        <div class="field">
                            <label>${escapeHtml(field.label)}</label>
                            <input
                                data-section="${sectionKey}"
                                data-index="${index}"
                                data-key="${field.key}"
                                type="text"
                                value="${value}"
                            >
                        </div>
                    `;
                }
            });

            block.innerHTML = html;
            container.appendChild(block);
        });
    });
}


function renderAll() {
    renderSimpleFields();
    renderRepeatingSections();
    schedulePreview();
}


function schedulePreview() {
    clearTimeout(previewTimer);
    previewTimer = setTimeout(updatePreview, 180);
}


function bulletList(text) {
    const lines = String(text || "")
        .split("\n")
        .map(line => line.trim())
        .filter(Boolean);

    if (!lines.length) return "";

    return `
        <ul>
            ${lines.map(line => `<li>${escapeHtml(line)}</li>`).join("")}
        </ul>
    `;
}


function sectionTitle(title) {
    return `
        <h2>${escapeHtml(title)}</h2>
        <div class="section-line"></div>
    `;
}


function buildPreviewDocument() {
    const details = [];

    if (cvData.dob) {
        details.push(`Date of Birth: ${cvData.dob}`);
    }

    if (cvData.nationality) {
        details.push(`Nationality: ${cvData.nationality}`);
    }

    details.push(
        `Passport No: ${cvData.passport || "[Required for export]"}`
    );

    const experienceHtml = cvData.experience.map(entry => {
        const heading = [entry.role, entry.employer]
            .filter(Boolean)
            .join(" — ");

        const meta = [entry.location, entry.period]
            .filter(Boolean)
            .join(" | ");

        return `
            <div class="record">
                ${heading ? `<div class="record-title">${escapeHtml(heading)}</div>` : ""}
                ${meta ? `<div class="record-meta">${escapeHtml(meta)}</div>` : ""}
                ${bulletList(entry.duties)}
            </div>
        `;
    }).join("");

    const trainingHtml = cvData.training.map(entry => {
        const title = [entry.course, entry.year]
            .filter(Boolean)
            .join(", ");

        return `
            <div class="record">
                ${title ? `<div class="record-title">${escapeHtml(title)}</div>` : ""}
                ${entry.institution ? `<p>${escapeHtml(entry.institution)}</p>` : ""}
                ${entry.details ? `<p>${escapeHtml(entry.details)}</p>` : ""}
            </div>
        `;
    }).join("");

    const educationHtml = cvData.education.map(entry => {
        const title = [entry.qualification, entry.year]
            .filter(Boolean)
            .join(", ");

        const meta = [title, entry.grade]
            .filter(Boolean)
            .join(" | ");

        return `
            <div class="record">
                ${meta ? `<div class="record-title">${escapeHtml(meta)}</div>` : ""}
                ${entry.institution ? `<p>${escapeHtml(entry.institution)}</p>` : ""}
            </div>
        `;
    }).join("");

    return `
<!DOCTYPE html>
<html>
<head>
<meta charset="UTF-8">
<title>CV Preview</title>
<style>
@page {
    size: A4;
}

body {
    margin: 0;
    background: #e9edf5;
    padding: 18px;
    color: #182234;
    font-family: Arial, Helvetica, sans-serif;
}

.page {
    width: 210mm;
    min-height: 297mm;
    margin: 0 auto;
    padding: 15mm 14mm;
    background: white;
    box-shadow: 0 8px 28px #00000018;
}

h1 {
    margin: 0;
    text-align: center;
    font-size: 25px;
    letter-spacing: .5px;
}

.job-title {
    margin: 4px 0 7px;
    text-align: center;
    font-size: 13px;
    font-weight: 700;
}

.location,
.personal-details {
    text-align: center;
    font-size: 10.5px;
    line-height: 1.5;
}

h2 {
    margin: 14px 0 3px;
    color: #193b61;
    font-size: 12px;
    letter-spacing: .6px;
}

.section-line {
    height: 1px;
    background: #cbd5e1;
    margin-bottom: 7px;
}

p {
    margin: 0 0 5px;
    font-size: 10.5px;
    line-height: 1.45;
    white-space: pre-line;
}

ul {
    margin: 3px 0 7px 17px;
    padding: 0;
}

li {
    margin-bottom: 2px;
    font-size: 10.5px;
    line-height: 1.42;
}

.record {
    margin-bottom: 8px;
}

.record-title {
    font-size: 10.8px;
    font-weight: 700;
}

.record-meta {
    font-size: 10.2px;
    margin-bottom: 3px;
}

.signature {
    margin-top: 18px;
    font-weight: 700;
}

@media print {
    body {
        padding: 0;
        background: white;
    }

    .page {
        width: auto;
        min-height: auto;
        margin: 0;
        padding: 0;
        box-shadow: none;
    }
}
</style>
</head>

<body>
    <div class="page">
        <h1>${escapeHtml(cvData.name || "CLIENT NAME")}</h1>

        ${cvData.title ? `
            <div class="job-title">${escapeHtml(cvData.title)}</div>
        ` : ""}

        ${cvData.location ? `
            <div class="location">${escapeHtml(cvData.location)}</div>
        ` : ""}

        <div class="personal-details">
            ${details.map(escapeHtml).join(" | ")}
        </div>

        ${sectionTitle("PROFESSIONAL SUMMARY")}
        <p>${escapeHtml(cvData.summary)}</p>

        ${sectionTitle("CORE SKILLS")}
        ${bulletList(cvData.skills)}

        ${sectionTitle("WORK EXPERIENCE")}
        ${experienceHtml}

        ${sectionTitle("TRAINING")}
        ${trainingHtml}

        ${sectionTitle("EDUCATION")}
        ${educationHtml}

        ${sectionTitle("LANGUAGES")}
        <p>${escapeHtml(cvData.languages)}</p>

        ${sectionTitle("DECLARATION")}
        <p>${escapeHtml(cvData.declaration)}</p>

        <div class="signature">
            ${escapeHtml(cvData.signature || cvData.name || "")}
        </div>
    </div>
</body>
</html>
    `;
}


function updatePreview() {
    const documentHtml = buildPreviewDocument();
    previewFrame.srcdoc = documentHtml;
}


form.addEventListener("input", (event) => {
    const target = event.target;

    if (target.matches("[data-field]:not([data-section])")) {
        cvData[target.dataset.field] = target.value;
        schedulePreview();
        return;
    }

    const section = target.dataset.section;
    const index = Number(target.dataset.index);
    const key = target.dataset.key;

    if (section && cvData[section] && cvData[section][index]) {
        cvData[section][index][key] = target.value;
        schedulePreview();
    }
});


document.querySelectorAll("[data-add]").forEach(button => {
    button.addEventListener("click", () => {
        const section = button.dataset.add;
        const fields = SECTION_CONFIG[section].fields;

        const blank = {};
        fields.forEach(field => {
            blank[field.key] = "";
        });

        cvData[section].push(blank);
        renderRepeatingSections();
        schedulePreview();
    });
});


form.addEventListener("click", (event) => {
    const button = event.target.closest("[data-remove]");
    if (!button) return;

    const section = button.dataset.remove;
    const index = Number(button.dataset.index);

    cvData[section].splice(index, 1);
    renderRepeatingSections();
    schedulePreview();
});


document.getElementById("resetBtn").addEventListener("click", () => {
    cvData = structuredClone(SAMPLE_CV);
    renderAll();
    showToast("Sample CV restored.");
});


document.getElementById("clearBtn").addEventListener("click", () => {
    if (!confirm("Clear all CV fields?")) return;

    cvData = {
        name: "",
        title: "",
        location: "",
        dob: "",
        nationality: "",
        passport: "",
        summary: "",
        skills: "",
        experience: [],
        training: [],
        education: [],
        languages: "",
        declaration: "",
        signature: "",
    };

    renderAll();
    showToast("Form cleared.");
});


async function exportPdf() {
    if (!cvData.name.trim()) {
        showToast("Please enter the client's full name.", true);
        document.getElementById("name").focus();
        return;
    }

    if (!cvData.passport.trim()) {
        showToast("Passport number is required before exporting.", true);
        document.getElementById("passport").focus();
        return;
    }

    exportBtn.disabled = true;
    exportBtn.textContent = "Generating PDF...";

    try {
        const response = await fetch("/api/export", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
            },
            body: JSON.stringify(cvData),
        });

        if (!response.ok) {
            let message = "PDF generation failed.";

            try {
                const result = await response.json();
                message = result.error || message;
            } catch (_) {}

            throw new Error(message);
        }

        const blob = await response.blob();
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");

        const safeName = (cvData.name || "client")
            .toLowerCase()
            .replace(/[^a-z0-9]+/g, "_")
            .replace(/^_+|_+$/g, "") || "client";

        link.href = url;
        link.download = `${safeName}_cv.pdf`;
        document.body.appendChild(link);
        link.click();
        link.remove();
        URL.revokeObjectURL(url);

        showToast("PDF exported successfully.");
    } catch (error) {
        showToast(error.message, true);
    } finally {
        exportBtn.disabled = false;
        exportBtn.textContent = "Export PDF";
    }
}


document.getElementById("exportBtn").addEventListener("click", exportPdf);

renderAll();
</script>

</body>
</html>
"""


# =========================================================
# FLASK ROUTES
# =========================================================

@app.route("/")
def dashboard():
    return render_template_string(
        DASHBOARD_HTML,
        sample_cv=SAMPLE_CV,
    )


@app.route("/api/export", methods=["POST"])
def api_export():
    try:
        payload = request.get_json(force=True, silent=False)
        data = normalize_cv(payload, require_passport=True)
        pdf = build_pdf(data)

        safe_name = re.sub(r"[^A-Za-z0-9]+", "_", data["name"]).strip("_")
        filename = f"{safe_name or 'client'}_cv.pdf"

        return send_file(
            pdf,
            as_attachment=True,
            download_name=filename,
            mimetype="application/pdf",
        )

    except ValueError as error:
        return jsonify({"error": str(error)}), 400

    except Exception as error:
        return jsonify({
            "error": f"Could not generate PDF: {error}",
        }), 500


# =========================================================
# RUN APPLICATION
# =========================================================

def open_browser():
    webbrowser.open("http://127.0.0.1:5000")


if __name__ == "__main__":
    threading.Timer(1.2, open_browser).start()

    print("\nCV Studio is running: http://127.0.0.1:5000")
    print("Close this window to stop the application.\n")

    app.run(
        host="127.0.0.1",
        port=5000,
        debug=False,
    )

