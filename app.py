import re
import random
import sqlite3
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st
import fitz

st.set_page_config(page_title="IntelliStudy", page_icon="📘", layout="wide")
DB_PATH = Path(__file__).with_name("intellistudy.db")

# ---------- Storage ----------
def init_db():
    with sqlite3.connect(DB_PATH) as con:
        con.execute("""CREATE TABLE IF NOT EXISTS quiz_results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            topic TEXT NOT NULL,
            score INTEGER NOT NULL,
            total INTEGER NOT NULL,
            accuracy REAL NOT NULL
        )""")

def save_result(topic, score, total):
    with sqlite3.connect(DB_PATH) as con:
        con.execute("INSERT INTO quiz_results(created_at, topic, score, total, accuracy) VALUES(?,?,?,?,?)",
                    (datetime.now().isoformat(timespec="seconds"), topic, score, total, score / total * 100 if total else 0))

def get_results():
    with sqlite3.connect(DB_PATH) as con:
        return pd.read_sql_query("SELECT created_at, topic, score, total, accuracy FROM quiz_results ORDER BY id DESC", con)

# ---------- Text processing ----------
STOP = set("a an the and or but if then is are was were be been being to of in on for with by from as at into about this that these those it its their they them he she we you your i can may might will would should has have had do does did not no than also such using used use".split())

def extract_pdf(upload):
    data = upload.getvalue()
    doc = fitz.open(stream=data, filetype="pdf")
    pages = [p.get_text("text") for p in doc]
    return "\n".join(pages).strip(), len(doc)

def clean_sentences(text):
    text = re.sub(r"\s+", " ", text)
    parts = re.split(r"(?<=[.!?])\s+", text)
    return [p.strip() for p in parts if len(p.strip().split()) >= 7]

def keywords(text, limit=12):
    words = re.findall(r"[A-Za-z][A-Za-z0-9-]{2,}", text.lower())
    counts = {}
    for w in words:
        if w not in STOP:
            counts[w] = counts.get(w, 0) + 1
    return sorted(counts, key=counts.get, reverse=True)[:limit]

def summarize(text, count=6):
    sentences = clean_sentences(text)
    if not sentences:
        return "Not enough readable text was found to create a summary."
    terms = keywords(text, 40)
    weights = {w: i + 1 for i, w in enumerate(reversed(terms))}
    scored = []
    for idx, sentence in enumerate(sentences):
        ws = re.findall(r"[A-Za-z][A-Za-z0-9-]{2,}", sentence.lower())
        score = sum(weights.get(w, 0) for w in ws) / max(len(ws), 1)
        scored.append((score, idx, sentence))
    chosen = sorted(sorted(scored, reverse=True)[:count], key=lambda x: x[1])
    return "\n\n".join("• " + s for _, _, s in chosen)

def make_questions(text, limit=8):
    sents = clean_sentences(text)
    qs = []
    for sentence in sents:
        words = re.findall(r"\b[A-Za-z][A-Za-z-]{3,}\b", sentence)
        candidates = [w for w in words if w.lower() not in STOP]
        if len(candidates) < 2:
            continue
        answer = max(candidates, key=len)
        prompt = re.sub(r"\b" + re.escape(answer) + r"\b", "________", sentence, count=1, flags=re.I)
        if prompt != sentence:
            qs.append({"question": prompt, "answer": answer, "source": sentence})
        if len(qs) >= limit:
            break
    return qs

def answer_from_notes(question, text):
    q_terms = [w for w in re.findall(r"[A-Za-z]{3,}", question.lower()) if w not in STOP]
    sentences = clean_sentences(text)
    scored = []
    for s in sentences:
        sw = set(re.findall(r"[A-Za-z]{3,}", s.lower()))
        score = sum(1 for w in q_terms if w in sw)
        if score:
            scored.append((score, s))
    scored.sort(key=lambda x: x[0], reverse=True)
    if not scored:
        return "I couldn't find a matching passage in the uploaded notes. Try using keywords that appear in the PDF."
    return " ".join(s for _, s in scored[:3])

init_db()
if "doc_text" not in st.session_state:
    st.session_state.doc_text = ""
if "doc_name" not in st.session_state:
    st.session_state.doc_name = ""
if "quiz" not in st.session_state:
    st.session_state.quiz = []
if "quiz_submitted" not in st.session_state:
    st.session_state.quiz_submitted = False

# ---------- Sidebar ----------
st.sidebar.title("📘 IntelliStudy")
st.sidebar.caption("Your personal study companion")
page = st.sidebar.radio("Navigate", ["Dashboard", "Upload & Smart Notes", "Question Generator", "Ask Your Notes", "Smart Quiz", "Performance Analysis", "Study Planner"])
st.sidebar.divider()
st.sidebar.caption("Tip: Upload a text-based PDF to get started. Scanned image-only PDFs may need OCR, which is not included in this demo.")

st.title("📘 IntelliStudy")
st.caption("AI-powered personalized learning and assessment system")

if page == "Dashboard":
    st.subheader("Welcome to your learning workspace")
    a, b, c = st.columns(3)
    a.metric("Study material", "Uploaded" if st.session_state.doc_text else "Not uploaded")
    b.metric("Document", st.session_state.doc_name or "—")
    hist = get_results()
    c.metric("Quizzes attempted", len(hist))
    st.markdown("### How it works")
    cols = st.columns(4)
    for col, icon, label in zip(cols, ["📄", "📝", "❓", "📊"], ["Upload PDF", "Create short notes", "Practise with quizzes", "Review your progress"]):
        with col:
            st.markdown(f"<div style='padding:18px;border:1px solid #ddd;border-radius:12px;text-align:center'><div style='font-size:30px'>{icon}</div><b>{label}</b></div>", unsafe_allow_html=True)
    st.info("Start with **Upload & Smart Notes** in the sidebar. Your uploaded text is used by the other study tools during this session.")
    st.markdown("### Project overview")
    st.write("IntelliStudy helps students turn study PDFs into concise notes, practice questions and quizzes. It also records quiz results and highlights topics that may need more revision.")

elif page == "Upload & Smart Notes":
    st.subheader("Upload study material")
    file = st.file_uploader("Choose a PDF file", type=["pdf"])
    if file and st.button("Process PDF", type="primary"):
        try:
            with st.spinner("Extracting text from your PDF..."):
                text, pages = extract_pdf(file)
            if not text:
                st.error("No selectable text was found. This demo supports text-based PDFs, not scanned image-only PDFs.")
            else:
                st.session_state.doc_text = text
                st.session_state.doc_name = file.name
                st.success(f"Processed {file.name} ({pages} pages). Extracted {len(text.split())} words.")
        except Exception as exc:
            st.error(f"Could not read this PDF: {exc}")
    if st.session_state.doc_text:
        st.markdown(f"**Current document:** {st.session_state.doc_name}")
        with st.expander("Preview extracted text"):
            st.text(st.session_state.doc_text[:5000] + ("…" if len(st.session_state.doc_text) > 5000 else ""))
        st.markdown("### Smart summary")
        n = st.slider("Number of key sentences", 3, 12, 6)
        if st.button("Generate summary"):
            st.write(summarize(st.session_state.doc_text, n))
        st.markdown("### Important keywords")
        st.write(", ".join(keywords(st.session_state.doc_text, 15)))
    else:
        st.warning("Upload and process a PDF to unlock the study tools.")

elif page == "Question Generator":
    st.subheader("Generate practice questions")
    if not st.session_state.doc_text:
        st.warning("Upload a PDF first.")
    else:
        n = st.slider("Number of questions", 3, 12, 6)
        if st.button("Generate questions", type="primary"):
            st.session_state.generated_questions = make_questions(st.session_state.doc_text, n)
        for i, q in enumerate(st.session_state.get("generated_questions", []), 1):
            st.markdown(f"**Q{i}. {q['question']}**")
            st.caption("Answer: " + q["answer"])

elif page == "Ask Your Notes":
    st.subheader("Ask a question about your PDF")
    if not st.session_state.doc_text:
        st.warning("Upload a PDF first.")
    else:
        question = st.text_input("Enter your question", placeholder="What is machine learning?")
        if st.button("Find answer", type="primary", disabled=not question.strip()):
            st.markdown("**Answer from your uploaded notes**")
            st.write(answer_from_notes(question, st.session_state.doc_text))
            st.caption("Answers are retrieved from matching sentences in your PDF; this is not a general-purpose chatbot.")

elif page == "Smart Quiz":
    st.subheader("Test your understanding")
    if not st.session_state.doc_text:
        st.warning("Upload a PDF first.")
    else:
        if st.button("Create a new quiz", type="primary"):
            st.session_state.quiz = make_questions(st.session_state.doc_text, 5)
            st.session_state.quiz_submitted = False
            st.session_state.quiz_id = datetime.now().timestamp()
        if st.session_state.quiz:
            with st.form("quiz_form"):
                answers = []
                for i, q in enumerate(st.session_state.quiz):
                    answers.append(st.text_input(f"Q{i+1}. {q['question']}", key=f"answer_{st.session_state.quiz_id}_{i}"))
                submitted = st.form_submit_button("Submit quiz")
            if submitted and not st.session_state.quiz_submitted:
                score = 0
                for user, q in zip(answers, st.session_state.quiz):
                    if user.strip().lower() == q["answer"].lower():
                        score += 1
                st.session_state.quiz_score = score
                st.session_state.quiz_submitted = True
                topic = ", ".join(keywords(st.session_state.doc_text, 3)) or "General"
                save_result(topic, score, len(st.session_state.quiz))
            if st.session_state.quiz_submitted:
                st.success(f"Your score: {st.session_state.quiz_score}/{len(st.session_state.quiz)} ({st.session_state.quiz_score/len(st.session_state.quiz)*100:.0f}%)")
                with st.expander("Review correct answers"):
                    for i, q in enumerate(st.session_state.quiz, 1):
                        st.write(f"{i}. {q['answer']} — {q['source']}")

elif page == "Performance Analysis":
    st.subheader("Your learning performance")
    df = get_results()
    if df.empty:
        st.info("No quiz attempts yet. Complete a quiz to see your performance.")
    else:
        x, y = st.columns(2)
        x.metric("Quizzes attempted", len(df))
        y.metric("Average accuracy", f"{df.accuracy.mean():.1f}%")
        st.line_chart(df.iloc[::-1].set_index("created_at")["accuracy"])
        st.dataframe(df, use_container_width=True, hide_index=True)
        if df.accuracy.mean() < 60:
            st.warning("Your recent accuracy suggests you should revise the uploaded material and practise again.")
        else:
            st.success("Good progress. Keep practising to maintain your understanding.")

elif page == "Study Planner":
    st.subheader("Suggested study plan")
    if not st.session_state.doc_text:
        st.warning("Upload a PDF first to create a study plan.")
    else:
        terms = keywords(st.session_state.doc_text, 8)
        st.write("Use these frequently occurring concepts as a starting point for revision:")
        for i, term in enumerate(terms, 1):
            st.checkbox(f"Revise {term.title()}", key=f"plan_{term}")
        st.caption("This basic planner uses frequent terms from the uploaded document. More advanced topic modelling can be added later.")

st.divider()
st.caption("IntelliStudy student demo • Python + Streamlit • PDF text extraction and rule-based NLP • Educational prototype")
