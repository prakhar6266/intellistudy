import re, random, sqlite3, hashlib, json
from datetime import datetime
from pathlib import Path

import fitz
import pandas as pd
import streamlit as st
try:
    from google import genai
    from google.genai import types
except Exception:
    genai = None
    types = None

st.set_page_config(page_title="IntelliStudy | Learning Studio", page_icon="📘", layout="wide", initial_sidebar_state="expanded")
DB_PATH = Path(__file__).with_name("intellistudy.db")

# -------------------- Visual system --------------------
st_style = """
<style>
:root { --ink:#172033; --muted:#64748b; --line:#e7ebf2; --brand:#6257e8; --brand2:#8b5cf6; }
.block-container {max-width: 1180px; padding-top: 2rem; padding-bottom: 3rem;}
[data-testid="stSidebar"] {background: linear-gradient(180deg,#171a2b 0%,#222641 100%);}
[data-testid="stSidebar"] * {color:#f7f7ff !important;}
[data-testid="stSidebar"] [data-testid="stRadio"] label {padding: .35rem .15rem;}
.hero {background:linear-gradient(120deg,#28245f,#5b4ee5 60%,#8b5cf6);padding:30px 34px;border-radius:22px;color:white;margin-bottom:22px;box-shadow:0 12px 32px #6257e822;}
.hero h1 {font-size:2.15rem;margin:0 0 7px 0;color:white;}
.hero p {margin:0;color:#e7e5ff;font-size:1rem;}
.eyebrow {font-size:.76rem;letter-spacing:.12em;text-transform:uppercase;font-weight:700;color:#c7c3ff;margin-bottom:8px;}
.panel {border:1px solid var(--line);border-radius:16px;padding:18px 20px;background:white;margin-bottom:14px;}
.kpi {border:1px solid var(--line);border-radius:16px;padding:16px 18px;background:linear-gradient(180deg,#fff,#fafaff);}
.kpi .label {font-size:.8rem;color:#64748b;margin-bottom:5px;}
.kpi .value {font-size:1.55rem;font-weight:750;color:#202844;}
.question {border:1px solid #e5e7f0;border-radius:15px;padding:17px 18px;margin:12px 0;background:#fff;}
.question small {color:#7168d8;font-weight:700;letter-spacing:.04em;}
.muted {color:#64748b;font-size:.9rem;}
div.stButton > button[kind="primary"] {background:linear-gradient(90deg,#5b50df,#8058e9);border:0;border-radius:10px;}
</style>
"""
st.markdown(st_style, unsafe_allow_html=True)

# -------------------- Persistence --------------------
def init_db():
    with sqlite3.connect(DB_PATH) as con:
        con.execute("""CREATE TABLE IF NOT EXISTS quiz_results(
            id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT, topic TEXT,
            score INTEGER, total INTEGER, accuracy REAL)""")
        cols = {row[1] for row in con.execute("PRAGMA table_info(quiz_results)").fetchall()}
        if "document" not in cols:
            con.execute("ALTER TABLE quiz_results ADD COLUMN document TEXT DEFAULT ''")

def save_result(document, topic, score, total):
    with sqlite3.connect(DB_PATH) as con:
        con.execute("INSERT INTO quiz_results(created_at,document,topic,score,total,accuracy) VALUES(?,?,?,?,?,?)",
                    (datetime.now().strftime('%Y-%m-%d %H:%M'), document, topic, score, total, score/total*100 if total else 0))

def results():
    with sqlite3.connect(DB_PATH) as con:
        return pd.read_sql_query("SELECT created_at,document,topic,score,total,accuracy FROM quiz_results ORDER BY id DESC", con)

# -------------------- Real generative AI (Gemini) --------------------
MODEL = "gemini-3.8-flash"

def get_api_key():
    key = st.session_state.get("gemini_key", "").strip()
    if key:
        return key
    try:
        return str(st.secrets.get("GEMINI_API_KEY", "")).strip()
    except Exception:
        return ""

def ai_ready():
    return bool(genai and get_api_key())

def gemini_text(prompt, json_mode=False):
    if genai is None:
        raise RuntimeError("Gemini SDK is missing. Update requirements.txt and redeploy.")
    key = get_api_key()
    if not key:
        raise RuntimeError("Add your Gemini API key in the left sidebar to enable real AI understanding.")
    client = genai.Client(api_key=key)
    config = types.GenerateContentConfig(temperature=0.25,
        response_mime_type="application/json" if json_mode else "text/plain")
    try:
        response = client.models.generate_content(model=MODEL, contents=prompt, config=config)
    except Exception as exc:
        message = str(exc)
        if "API_KEY_INVALID" in message or "API key not valid" in message or "401" in message:
            raise RuntimeError("Gemini rejected this API key. Create a valid Gemini API key in Google AI Studio and replace the key in the sidebar or Streamlit Secrets.") from None
        if "404" in message or "NOT_FOUND" in message or "model" in message.lower():
            raise RuntimeError(f"Gemini could not access model '{MODEL}'. Check that this model is available to your API project. Original error: {message[:500]}") from None
        if "429" in message or "RESOURCE_EXHAUSTED" in message:
            raise RuntimeError("Gemini rate limit or quota reached. Wait and retry, or check your Google AI Studio usage and limits.") from None
        raise RuntimeError(f"Gemini request failed: {message[:700]}") from None
    answer = (response.text or "").strip()
    if not answer:
        raise RuntimeError("Gemini returned an empty response. Please try again.")
    return answer

def source_context(text, max_chars=18000):
    # Keep a broad, bounded context window while avoiding page furniture.
    paras = [x.strip() for x in re.split(r"\n\s*\n", text) if len(x.strip()) > 35]
    return "\n\n".join(paras[:80])[:max_chars]

# -------------------- PDF processing --------------------
STOP = set("a an the and or but if then is are was were be been being to of in on for with by from as at into about this that these those it its their they them he she we you your i can may might will would should has have had do does did not no than also such using used use which when where what why how each every both more most less very generally common typical basic main example examples include includes including known called also may can such another than per all any are".split())

def extract_pdf(upload):
    doc = fitz.open(stream=upload.getvalue(), filetype="pdf")
    page_texts=[]
    for i, page in enumerate(doc):
        txt=page.get_text("text", sort=True)
        lines=[]
        for line in txt.splitlines():
            line=re.sub(r"\s+"," ",line).strip()
            if not line: continue
            if re.fullmatch(r"page\s+\d+(\s+of\s+\d+)?",line,re.I): continue
            if re.fullmatch(r"\d+",line): continue
            if "intellistudy test document" in line.lower(): continue
            if "sample pdf for testing intellistudy" in line.lower(): continue
            lines.append(line)
        page_texts.append(" ".join(lines))
    return "\n".join(page_texts), len(doc)

def normalize_text(text):
    text=text.replace("\u00a0"," ").replace("\u2011","-")
    text=re.sub(r"[ \t]+"," ",text)
    text=re.sub(r"\n+","\n",text)
    return text.strip()

def split_sentences(text):
    text=normalize_text(text.replace("\n"," "))
    raw=re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])",text)
    out=[]
    for s in raw:
        s=s.strip(" •-\t")
        words=re.findall(r"[A-Za-z][A-Za-z'-]*",s)
        if len(words)<7 or len(words)>65: continue
        if re.match(r"^(data structures|quick study notes|topics covered|testing purpose|end of notes|page \d+)\b",s,re.I): continue
        if sum(ch.isalpha() for ch in s)/max(len(s),1)<.55: continue
        out.append(s)
    return out

def tokenize(text):
    return [w.lower() for w in re.findall(r"[A-Za-z][A-Za-z'-]{2,}",text) if w.lower() not in STOP]

def keyword_counts(text, limit=15):
    from collections import Counter
    c=Counter(tokenize(text))
    return c.most_common(limit)

def summarize(text, count=6):
    if ai_ready():
        prompt = f"""You are IntelliStudy, an excellent university study tutor. Create {count} clear, exam-ready key points from the source below. Explain concepts in simple language, preserve definitions, steps, examples and complexity values. Use headings and bullets. Do not mention document titles, page numbers or testing instructions. Do not invent facts; if information is unclear, say so.\nSOURCE:\n{source_context(text)}"""
        return gemini_text(prompt)
    sents=split_sentences(text)
    if not sents: return "The PDF did not contain enough clean, selectable text to create a reliable summary."
    freq=dict(keyword_counts(text,100)); ranked=[]
    for i,sent in enumerate(sents):
        terms=tokenize(sent); score=sum(freq.get(t,0) for t in terms)/max(len(terms),1)
        if len(terms)>=8: ranked.append((score,i,sent))
    chosen=sorted(sorted(ranked,key=lambda x:x[0],reverse=True)[:count],key=lambda x:x[1])
    return "\n\n".join(f"{i+1}. {sent}" for i,(_,_,sent) in enumerate(chosen)) or "Not enough meaningful sentences were found."

# -------------------- Question generation --------------------
def concept_candidates(text):
    """Extract clean concept/definition pairs from explanatory sentences."""
    pairs=[]
    for s in split_sentences(text):
        patterns=[
            r"^A[n]?\s+([A-Za-z][A-Za-z -]{1,35}?)\s+(?:is|are)\s+(.+)$",
            r"^([A-Z][A-Za-z -]{2,32})\s+(?:is|are)\s+(.+)$",
            r"^([A-Z][A-Za-z -]{2,32})\s+follows\s+([A-Z][A-Za-z ,()-]{2,45})[.]?$",
        ]
        for pat in patterns:
            m=re.match(pat,s)
            if m:
                concept=re.sub(r"^(a|an)\s+","",m.group(1),flags=re.I).strip()
                definition=m.group(2).strip().rstrip(".")
                if 1<=len(concept.split())<=5 and len(definition.split())>=5:
                    pairs.append((concept,definition,s))
                break
    # Also identify high-value terms and use source sentences as context.
    seen=set(); clean=[]
    for p in pairs:
        key=p[0].lower()
        if key not in seen:
            seen.add(key); clean.append(p)
    return clean

def build_mcqs(text, limit=8, seed=None):
    if ai_ready():
        prompt = f"""You are an expert university examiner. Create up to {limit} distinct, high-quality MCQs using ONLY the source notes below. Test actual understanding and application, not headings, page numbers, document metadata or phrases like 'which term appears'. Each question must have exactly four plausible options, one unambiguous correct option, a concise explanation and a topic label. If the source supports fewer questions, return fewer. Return valid JSON only in this schema: {{\"questions\":[{{\"question\":\"...\",\"options\":[\"...\",\"...\",\"...\",\"...\"],\"answer\":\"exact option text\",\"explanation\":\"...\",\"topic\":\"...\"}}]}}\nSOURCE NOTES:\n{source_context(text)}"""
        raw = gemini_text(prompt, json_mode=True)
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            raise RuntimeError("Gemini returned an invalid question format. Please generate the practice set again.") from None
        if not isinstance(data, dict):
            raise RuntimeError("Gemini returned an unexpected question format. Please try again.")
        out=[]
        for q in data.get("questions",[]):
            opts=q.get("options",[]); ans=str(q.get("answer", "")).strip()
            if len(opts)==4 and ans in opts and q.get("question"):
                out.append({"question":str(q["question"]),"options":[str(x) for x in opts],"answer":ans,
                            "explanation":str(q.get("explanation","")),"topic":str(q.get("topic","General"))})
        return out[:limit]
    pairs=concept_candidates(text); rng=random.Random(seed); concepts=[p[0] for p in pairs]; questions=[]
    for concept,definition,source in pairs:
        distractors=[c for c in concepts if c.lower()!=concept.lower()]
        fallback=["Stack","Queue","Linked List","Binary Tree","Graph","Array","Kruskal's Algorithm","AVL Tree"]
        distractors += [d for d in fallback if d.lower()!=concept.lower() and d.lower() not in [x.lower() for x in distractors]]
        if len(distractors)<3: continue
        opts=rng.sample(distractors,3)+[concept]; rng.shuffle(opts)
        questions.append({"question":f"Which concept is described by this statement?\n\n{definition}","options":opts,"answer":concept,
                          "source":source,"explanation":f"The notes describe {concept} as: {definition}.","topic":concept})
    return questions[:limit]

def answer_from_notes(question,text):
    if ai_ready():
        # Retrieve the most relevant paragraphs before asking the model.
        qwords=set(tokenize(question)); paras=[p.strip() for p in re.split(r"\n\s*\n|(?<=[.!?])\s+(?=[A-Z])",text) if len(p.strip())>35]
        scored=[]
        for para in paras:
            overlap=len(qwords & set(tokenize(para)))
            if overlap: scored.append((overlap,para))
        scored.sort(key=lambda x:x[0],reverse=True)
        context="\n\n".join(p for _,p in scored[:8])[:10000] or source_context(text,9000)
        prompt=f"""You are IntelliStudy, a patient BTech-level AI tutor. Answer the student's question using the uploaded course notes as the primary source. Give a direct answer, explain the reasoning in simple language, and include a relevant example if useful. Never invent a claim or pretend the PDF contains something it does not. If the notes do not cover it, say so clearly and then optionally add a separately labelled general explanation.\nSTUDENT QUESTION: {question}\nRELEVANT EXCERPTS FROM THE PDF:\n{context}"""
        return gemini_text(prompt)
    q=set(tokenize(question)); scored=[]
    for sent in split_sentences(text):
        terms=set(tokenize(sent)); overlap=len(q & terms)
        if overlap: scored.append((overlap/(len(q)**.5 or 1),sent))
    scored.sort(key=lambda x:x[0],reverse=True)
    if not scored: return "I couldn't find a close match in this PDF. Try asking with a term used in the notes."
    return " ".join(sent for _,sent in scored[:3])

# -------------------- Session state --------------------
init_db()
for key,default in {"doc_text":"","doc_name":"","questions":[],"quiz":[],"quiz_submitted":False,"summary":""}.items():
    if key not in st.session_state: st.session_state[key]=default

# -------------------- Navigation --------------------
st.sidebar.markdown("<div style='padding:10px 4px 18px'><div style='font-size:2rem'>📘 <b>IntelliStudy</b></div><div style='color:#c8c8df;font-size:.9rem'>Your personal study companion</div></div>",unsafe_allow_html=True)
st.sidebar.markdown("**AI tutor connection**")
key_value=st.sidebar.text_input("Gemini API key", type="password", placeholder="Paste your key", help="Get a key from Google AI Studio. Never paste it into GitHub or app.py.")
if key_value: st.session_state.gemini_key=key_value
if ai_ready(): st.sidebar.info("Gemini API key entered — it will be verified when you generate content.")
else: st.sidebar.warning("Add a Gemini API key to enable AI generation.")
st.sidebar.caption("You can also save GEMINI_API_KEY in Streamlit Settings → Secrets.")
pages=["Overview","Upload & Notes","Practice Questions","Ask Your Notes","Smart Quiz","My Progress","Study Planner"]
if "page_choice" not in st.session_state:
    st.session_state.page_choice = "Overview"
page=st.sidebar.radio("LEARNING SPACE",pages,key="page_choice",label_visibility="visible")
st.sidebar.markdown("---")
if st.session_state.doc_text:
    st.sidebar.success(f"Loaded: {st.session_state.doc_name}")
else:
    st.sidebar.info("Upload a PDF to begin your study session.")
st.sidebar.caption("Text-based PDFs are supported. Scanned PDFs require OCR and may not extract text.")

# -------------------- Header --------------------
st.markdown("<div class='hero'><div class='eyebrow'>PERSONALIZED LEARNING WORKSPACE</div><h1>Learn smarter with IntelliStudy</h1><p>Turn your study material into clear notes, meaningful practice and measurable progress.</p></div>",unsafe_allow_html=True)

if page=="Overview":
    hist=results(); total_quizzes=len(hist); avg=float(hist.accuracy.mean()) if total_quizzes else 0
    c1,c2,c3=st.columns(3)
    for col,label,value in [(c1,"STUDY MATERIAL", "Ready" if st.session_state.doc_text else "Not uploaded"),(c2,"QUIZZES COMPLETED",str(total_quizzes)),(c3,"AVERAGE ACCURACY",f"{avg:.0f}%" if total_quizzes else "—")]:
        with col: st.markdown(f"<div class='kpi'><div class='label'>{label}</div><div class='value'>{value}</div></div>",unsafe_allow_html=True)
    st.write("")
    left,right=st.columns([1.25,1])
    with left:
        st.markdown("### Your study workflow")
        for num,title,desc in [("01","Upload a PDF","Bring your lecture notes, textbook extract or study guide."),("02","Understand concepts","Create concise notes and ask questions about your material."),("03","Practise & improve","Attempt MCQs, review explanations and track your progress.")]:
            st.markdown(f"<div class='panel'><b style='color:#6257e8'>{num} &nbsp; {title}</b><div class='muted' style='margin-top:5px'>{desc}</div></div>",unsafe_allow_html=True)
    with right:
        st.markdown("### Quick start")
        st.markdown("<div class='panel'><div style='font-size:2rem'>📚</div><b>Start with your study material</b><p class='muted'>Upload a text-based PDF. IntelliStudy cleans the extracted text before generating study resources.</p></div>",unsafe_allow_html=True)
        if st.button("Upload study material →",type="primary",use_container_width=True):
            st.session_state.page_choice="Upload & Notes"
            st.rerun()
    if total_quizzes:
        st.markdown("### Recent quiz activity")
        st.dataframe(hist.head(5),use_container_width=True,hide_index=True)

elif page=="Upload & Notes":
    st.subheader("📄 Upload your study material")
    file=st.file_uploader("Choose a text-based PDF",type=["pdf"],help="PDF text is extracted and cleaned before being used by the study tools.")
    if file and st.button("Process study material",type="primary"):
        try:
            with st.spinner("Reading pages and cleaning document text..."):
                text,pages=extract_pdf(file); text=normalize_text(text)
            if len(tokenize(text))<20:
                st.error("Very little selectable text was found. This may be a scanned PDF; OCR is not enabled in this version.")
            else:
                st.session_state.doc_text=text; st.session_state.doc_name=file.name
                st.session_state.questions=[]; st.session_state.quiz=[]; st.session_state.quiz_submitted=False
                st.success(f"Ready! Read {pages} pages and extracted approximately {len(text.split())} words.")
        except Exception as e: st.error(f"Could not process this PDF: {e}")
    if st.session_state.doc_text:
        st.markdown("### Document insights")
        a,b,c=st.columns(3)
        a.metric("Words extracted",f"{len(st.session_state.doc_text.split()):,}")
        b.metric("Clean sentences",len(split_sentences(st.session_state.doc_text)))
        c.metric("Key concepts",len(concept_candidates(st.session_state.doc_text)))
        with st.expander("Preview cleaned text"): st.text(st.session_state.doc_text[:6000])
        st.markdown("### Smart summary")
        count=st.slider("Key points",3,10,5)
        if st.button("Generate summary",type="primary"):
            try:
                with st.spinner("Creating your study summary..."):
                    st.session_state.summary=summarize(st.session_state.doc_text,count)
            except Exception as e:
                st.error(str(e))
        if st.session_state.summary: st.markdown(f"<div class='panel'>{st.session_state.summary.replace(chr(10),'<br><br>')}</div>",unsafe_allow_html=True)
        st.markdown("### Key terms")
        st.write(" · ".join(f"**{w.title()}**" for w,_ in keyword_counts(st.session_state.doc_text,12)))
    else: st.info("Upload and process a PDF to unlock summaries, practice questions and quizzes.")

elif page=="Practice Questions":
    st.subheader("🧠 Practice with meaningful MCQs")
    if not st.session_state.doc_text: st.info("Upload a PDF first.")
    else:
        n=st.slider("Number of questions",3,10,5)
        if st.button("Generate practice set",type="primary"):
            try:
                with st.spinner("Generating questions from your notes..."):
                    st.session_state.questions=build_mcqs(st.session_state.doc_text,n,seed=42)
                if not st.session_state.questions:
                    st.warning("No reliable questions could be generated from this PDF. Try a longer text-based PDF with clear definitions.")
            except Exception as e:
                st.error(str(e))
        if st.session_state.questions:
            for i,q in enumerate(st.session_state.questions,1):
                st.markdown(f"<div class='question'><small>QUESTION {i:02d}</small><br><b>{q['question'].replace(chr(10),'<br>')}</b></div>",unsafe_allow_html=True)
                st.write("**Options**")
                for opt in q['options']: st.write(f"○ {opt}")
                with st.expander("Show answer & explanation"):
                    st.success(f"Answer: {q['answer']}")
                    st.write(q['explanation'])

elif page=="Ask Your Notes":
    st.subheader("💬 Ask a question from your material")
    if not st.session_state.doc_text: st.info("Upload a PDF first.")
    else:
        q=st.text_input("Your question",placeholder="Example: What is the balance factor of an AVL tree?")
        if st.button("Find answer in notes",type="primary",disabled=not q.strip()):
            try:
                with st.spinner("Searching your notes..."):
                    answer = answer_from_notes(q,st.session_state.doc_text)
                st.markdown("### Answer from your PDF")
                st.markdown(f"<div class='panel'>{answer.replace(chr(10), '<br>')}</div>",unsafe_allow_html=True)
                st.caption("Answers are grounded in relevant passages from your PDF. Gemini is used when a valid API key is configured; otherwise local text matching is used.")
            except Exception as e:
                st.error(str(e))

elif page=="Smart Quiz":
    st.subheader("🎯 Test your understanding")
    if not st.session_state.doc_text: st.info("Upload a PDF first.")
    else:
        n=st.selectbox("Questions in this quiz",[5,8,10],index=0)
        if st.button("Create new quiz",type="primary"):
            try:
                with st.spinner("Building your quiz..."):
                    st.session_state.quiz=build_mcqs(st.session_state.doc_text,n,seed=random.randint(1,999999))
                st.session_state.quiz_submitted=False
                st.session_state.quiz_id=hashlib.md5(str(datetime.now()).encode()).hexdigest()[:8]
                if not st.session_state.quiz:
                    st.warning("No questions could be generated from this PDF. Try clearer or more detailed notes.")
            except Exception as e:
                st.error(str(e))
        if st.session_state.quiz:
            if not st.session_state.quiz_submitted:
                with st.form("mcq_quiz"):
                    chosen=[]
                    for i,q in enumerate(st.session_state.quiz):
                        st.markdown(f"**Q{i+1}. {q['question']}**")
                        chosen.append(st.radio("Choose one",q['options'],key=f"quiz_{st.session_state.quiz_id}_{i}",index=None,label_visibility="collapsed"))
                        st.divider()
                    submit=st.form_submit_button("Submit answers",type="primary",use_container_width=True)
                if submit:
                    score=sum(1 for ans,q in zip(chosen,st.session_state.quiz) if ans==q['answer'])
                    st.session_state.quiz_score=score; st.session_state.quiz_submitted=True
                    topic=", ".join([q['topic'] for q in st.session_state.quiz[:3]]) or "General"
                    save_result(st.session_state.doc_name,topic,score,len(st.session_state.quiz)); st.rerun()
            else:
                score=st.session_state.quiz_score; total=len(st.session_state.quiz); pct=score/total*100
                st.markdown(f"<div class='hero'><div class='eyebrow'>QUIZ COMPLETE</div><h1>{score} / {total} correct</h1><p>Your accuracy: {pct:.0f}%</p></div>",unsafe_allow_html=True)
                for i,q in enumerate(st.session_state.quiz,1):
                    st.markdown(f"**Q{i}. {q['question']}**")
                    st.write(f"Correct answer: **{q['answer']}**")
                    st.caption(q['explanation'])
                    st.divider()
                if st.button("Try another quiz",type="primary"):
                    st.session_state.quiz=[]; st.session_state.quiz_submitted=False; st.rerun()

elif page=="My Progress":
    st.subheader("📈 Your learning progress")
    df=results()
    if df.empty: st.info("Complete a quiz to start building your progress history.")
    else:
        x,y,z=st.columns(3); x.metric("Attempts",len(df)); y.metric("Average accuracy",f"{df.accuracy.mean():.1f}%"); z.metric("Best score",f"{df.accuracy.max():.0f}%")
        st.line_chart(df.iloc[::-1].set_index("created_at")["accuracy"])
        st.dataframe(df,use_container_width=True,hide_index=True)
        if df.accuracy.mean()<60: st.warning("Your results suggest revisiting the material and practising the topics you missed.")
        else: st.success("Good progress. Keep practising to strengthen retention.")

elif page=="Study Planner":
    st.subheader("🗓️ Personal revision checklist")
    if not st.session_state.doc_text: st.info("Upload a PDF first.")
    else:
        terms=[w.title() for w,_ in keyword_counts(st.session_state.doc_text,10)]
        st.write("Use the key terms below to organise your next revision session.")
        for term in terms: st.checkbox(f"Revise {term}",key=f"revise_{term}")
        st.caption("Suggestions are based on recurring terms in the uploaded document.")

st.markdown("---")
st.caption("IntelliStudy • Streamlit + Gemini AI when an API key is configured. Without a key, limited local text retrieval is used.")
