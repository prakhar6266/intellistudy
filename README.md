# IntelliStudy

A Streamlit web app prototype for studying from text-based PDF files.

## Features
- PDF text extraction
- Extractive summary and frequent keywords
- Basic practice-question generation
- Search-based answers from uploaded notes
- Fill-in-the-blank quiz with scoring
- Quiz history and performance chart (SQLite)
- Simple keyword-based revision checklist

## Run locally
```bash
py -m pip install -r requirements.txt
py -m streamlit run app.py
```

## Deploy free with Streamlit Community Cloud
1. Create a GitHub repository and upload `app.py`, `requirements.txt`, and `README.md`.
2. Visit https://share.streamlit.io/ and sign in with GitHub.
3. Choose **New app**, select your repository and branch, and set the main file to `app.py`.
4. Click **Deploy**. Share the generated `*.streamlit.app` URL.

## Important limitations
This is an educational prototype. It uses extractive/rule-based text processing, not a connected large language model. The Q&A feature retrieves matching sentences from the uploaded PDF. Scanned image-only PDFs are not OCR processed. Uploaded documents are held in app session memory and are not stored as a permanent personal library. Quiz history is stored in a local SQLite database; on cloud hosting, local files may not be durable across restarts/redeployments.
