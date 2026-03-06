# SAP Functional Spec Assistant

This repository contains utilities to extract structured information from `.docx` files, create semantic chunks, and perform similarity searches with an LLM-powered change suggestion engine.

## Features

- Parse Word documents into sections and tables
- Create text chunks and build a vector index using SentenceTransformers + FAISS
- Search by natural language requirement and surface best matching document/section
- Generate change suggestions using `ollama` and `llama3` model
- Produce an updated Word file with suggested modifications (preserves formatting)
- **Web UI (Streamlit)** to upload documents, perform queries, and download revisions

## Getting Started

1. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

2. **Run the Streamlit UI**
   ```bash
   streamlit run app.py
   ```

   The UI allows you to:
   - Upload one or more `.docx` files (they'll be stored in `uploads/` and processed)
   - Rebuild the index manually if needed
   - Enter a new requirement and let the system find the closest existing spec
   - View LLM-generated change suggestions and download an updated document

3. **Command-line usage**
   You can still run `extractor.py` directly if you prefer the CLI workflow.

## Folder Structure

```
all_chunks.json
app.py          # Streamlit web interface
extractor.py
requirements.txt
structured_json/           # output from document parsing
uploads/                    # incoming user uploads (used by the UI)
vector.index
```

> ⚠️ The UI currently stores uploaded files under `uploads/`; make sure this folder is writable.

## Notes

- The `ollama` model `llama3` must be available locally; use `ollama pull llama3` beforehand.
- The index rebuild process may take a while depending on document volume.

Enjoy building SAP specs! 😊
