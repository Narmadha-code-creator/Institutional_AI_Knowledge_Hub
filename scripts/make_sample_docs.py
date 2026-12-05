"""Generate SYNTHETIC sample institutional documents (a fictional 'Greenfield Institute of Technology').

Nothing here is real institutional data, so it is safe to use for development, demos and tests.
Outputs: PDF, DOCX and TXT files, manifest.json and test_questions.csv in data/sample_docs/.
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "sample_docs"

ACADEMIC = ("Academic Regulations", [
    ("Attendance Requirements",
     "Every student must maintain a minimum of 75% attendance in each course to be eligible for the end-semester examination. "
     "Students with attendance between 65% and 74% may apply for condonation by submitting a medical certificate and paying a "
     "condonation fee of Rs. 500 per course. Students with attendance below 65% are detained and must repeat the course in the next "
     "offering. Attendance is recorded by the course instructor for every scheduled class and published on the student portal weekly."),
    ("Grading System",
     "Grades are awarded on a ten-point scale: O (10), A+ (9), A (8), B+ (7), B (6), C (5) and F (0, fail). A student must score at least "
     "50% overall in a course to pass. The Cumulative Grade Point Average (CGPA) is the credit-weighted mean of grade points across all "
     "completed courses. A minimum CGPA of 5.0 is required to graduate."),
    ("Examination Pattern",
     "Each theory course is assessed through continuous assessment worth 40 marks and an end-semester examination worth 60 marks. "
     "Continuous assessment includes two internal tests, one assignment and one quiz. Practical courses are assessed through "
     "laboratory records and a practical examination."),
    ("Revaluation and Supplementary Examinations",
     "A student who is dissatisfied with a result may apply for revaluation within 7 days of the publication of results. The revaluation "
     "fee is Rs. 1000 per paper. Supplementary examinations for failed courses are conducted once every semester, and a student may "
     "attempt a failed course up to four times."),
    ("Academic Misconduct",
     "Use of unfair means in any examination results in a fail grade (F) in that course and a report to the Disciplinary Committee. "
     "A repeat offence leads to suspension for one semester. Plagiarism in projects and reports is treated as academic misconduct."),
    ("Credit Requirements and Duration",
     "The B.Tech programme requires the completion of 160 credits. The normal duration is eight semesters, and the maximum permitted "
     "duration is 12 semesters (6 years) from the date of admission. Students who exceed this limit are discontinued."),
])

HANDBOOK = ("Student Handbook", [
    ("Code of Conduct",
     "Students must carry their identity card at all times on campus and show it on request. Mobile phones must be silent in classrooms "
     "and laboratories. Smoking, alcohol and any illegal substances are prohibited anywhere on campus."),
    ("Anti-Ragging Policy",
     "Ragging in any form is strictly prohibited. A student found guilty of ragging faces penalties ranging from suspension to "
     "expulsion from the institute, and the matter is reported to the police. Complaints can be made to the Anti-Ragging Committee "
     "at extension 2200 at any time."),
    ("Grievance Redressal",
     "Students may submit a grievance through the student portal within 30 days of the event. The Grievance Committee acknowledges "
     "the complaint within 3 working days and gives a written response within 15 working days."),
    ("Scholarships",
     "Students who secure a CGPA of 9.0 or above in the previous academic year are eligible for the merit scholarship, which "
     "provides a 50% tuition fee waiver. Applications must be submitted to the Accounts Office by 31 August every year."),
    ("Campus Placements",
     "To attend campus placement drives a student must have a CGPA of at least 7.0 and no active arrears (pending failed courses). "
     "The Placement Cell shares the drive schedule on the portal at least one week in advance."),
    ("Student Clubs",
     "A new student club may be registered with the Dean of Student Affairs if it has at least 15 members and a faculty advisor. "
     "Clubs must submit an annual activity report."),
])

LIBRARY = ("Library Manual", [
    ("Opening Hours",
     "The central library is open from 8:30 AM to 8:00 PM, Monday to Saturday. It is closed on Sundays and public holidays. "
     "During examination periods the reading hall stays open until 10:00 PM."),
    ("Borrowing Rules",
     "Undergraduate students may borrow up to 4 books for 14 days. Postgraduate students may borrow up to 6 books for 21 days. "
     "Reference books, journals and previous-year question papers cannot be taken out of the library. Books may be renewed twice "
     "online if no other member has reserved them."),
    ("Fines and Lost Books",
     "An overdue fine of Rs. 2 per day is charged for each book returned late. If a book is lost, the member must pay its replacement "
     "cost plus a processing fee of Rs. 200. Borrowing privileges are suspended until all dues are cleared."),
    ("Digital Library",
     "The digital library gives access to e-journals and e-books from inside and outside the campus using the institute email login. "
     "Downloading entire journal volumes is not permitted."),
])

HOSTEL = ("Hostel and Transport Policy", [
    ("Hostel Timings",
     "The curfew for the boys' hostel is 10:00 PM and for the girls' hostel is 9:30 PM. Late entry requires prior written permission "
     "from the warden. Visitors are allowed only on Sundays between 10:00 AM and 5:00 PM in the visitors' lounge."),
    ("Hostel Fees",
     "The mess fee is Rs. 3,800 per month, payable in advance each semester. A refundable caution deposit of Rs. 10,000 is collected "
     "at admission and returned when the student vacates the room without dues. Room allotment is based on seniority and CGPA."),
    ("Transport Services",
     "The institute runs buses on 14 routes. The annual bus pass costs Rs. 12,000. Buses leave the campus at 4:45 PM and again at "
     "6:00 PM on working days."),
])

STAFF = ("Staff Leave Policy", [
    ("Casual Leave",
     "Faculty and staff are entitled to 12 days of casual leave per calendar year. Casual leave must be applied for to the Head of "
     "Department at least 3 days in advance except in emergencies. No more than 3 consecutive days of casual leave may be taken."),
    ("Earned and Medical Leave",
     "Earned leave accrues at 30 days per year for full-time staff. Medical leave of up to 10 days per year is granted on submission "
     "of a registered medical practitioner's certificate."),
    ("Maternity Leave",
     "Female employees are entitled to 26 weeks of paid maternity leave. The application should be submitted to the Registrar's "
     "office at least 8 weeks before the expected date of delivery."),
])

FILES = [
    (ACADEMIC, "Academic_Regulations.pdf", "Academics", "student"),
    (HANDBOOK, "Student_Handbook.docx", "Student Affairs", "student"),
    (LIBRARY, "Library_Manual.txt", "Library", "student"),
    (HOSTEL, "Hostel_and_Transport_Policy.txt", "Campus Services", "student"),
    (STAFF, "Staff_Leave_Policy.txt", "Human Resources", "staff"),
]

QUESTIONS = [
    ("What is the minimum attendance required to write the end-semester exam?", "Academic_Regulations", "75%", 1),
    ("How much is the condonation fee for low attendance?", "Academic_Regulations", "Rs. 500", 1),
    ("What CGPA is required to graduate?", "Academic_Regulations", "5.0", 1),
    ("How many credits are needed to complete the B.Tech programme?", "Academic_Regulations", "160 credits", 1),
    ("What is the revaluation fee per paper?", "Academic_Regulations", "Rs. 1000", 1),
    ("What is the penalty for ragging?", "Student_Handbook", "expulsion", 1),
    ("Who is eligible for the merit scholarship?", "Student_Handbook", "9.0", 1),
    ("What CGPA is needed to attend campus placements?", "Student_Handbook", "7.0", 1),
    ("What are the library opening hours?", "Library_Manual", "8:30 AM", 1),
    ("How many books can a postgraduate student borrow?", "Library_Manual", "6 books", 1),
    ("What is the overdue fine per day for library books?", "Library_Manual", "Rs. 2", 1),
    ("What time is the hostel curfew for boys?", "Hostel_and_Transport_Policy", "10:00 PM", 1),
    ("What is the monthly mess fee?", "Hostel_and_Transport_Policy", "Rs. 3,800", 1),
    ("How many casual leave days do staff get per year?", "Staff_Leave_Policy", "12 days", 1),
    ("What is on the cafeteria menu this Friday?", "", "", 0),
    ("Who won the cricket world cup in 2011?", "", "", 0),
    ("What is the tuition fee for the MBA programme?", "", "", 0),
]


def write_pdf(path: Path, title: str, sections) -> None:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

    styles = getSampleStyleSheet()

    def decorate(canvas, doc):  # running header + page number, to exercise header/footer cleaning
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.drawString(50, 810, f"Greenfield Institute of Technology | {title}")
        canvas.drawRightString(545, 30, f"Page {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(str(path), pagesize=A4, title=title)
    story = [Paragraph(title, styles["Title"]), Spacer(1, 12)]
    for i, (heading, body) in enumerate(sections, 1):
        story += [Paragraph(f"{i}. {heading}", styles["Heading2"]), Paragraph(body, styles["BodyText"]), Spacer(1, 10)]
        if i % 2 == 0 and i < len(sections):
            story.append(PageBreak())
    doc.build(story, onFirstPage=decorate, onLaterPages=decorate)


def write_docx(path: Path, title: str, sections) -> None:
    from docx import Document

    d = Document()
    d.add_heading(title, level=0)
    for heading, body in sections:
        d.add_heading(heading, level=1)
        d.add_paragraph(body)
    d.save(str(path))


def write_txt(path: Path, title: str, sections) -> None:
    lines = [title.upper(), ""]
    for i, (heading, body) in enumerate(sections, 1):
        lines += [f"{i}. {heading}", body, ""]
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = []
    for (title, sections), fname, category, role in FILES:
        path = OUT / fname
        {".pdf": write_pdf, ".docx": write_docx, ".txt": write_txt}[path.suffix](path, title, sections)
        manifest.append({"file": fname, "category": category, "min_role": role})
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2))
    with open(OUT / "test_questions.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["question", "expected_doc", "expected_keywords", "answerable"])
        w.writerows(QUESTIONS)
    print(f"Wrote {len(FILES)} sample documents and {len(QUESTIONS)} test questions to {OUT}")


if __name__ == "__main__":
    sys.exit(main())
