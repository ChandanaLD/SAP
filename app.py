import os
import streamlit as st
from extractor import (
    process_documents,
    rebuild_chunks_from_structured,
    build_vector_index,
    load_existing_system,
    search,
    generate_change_suggestions,
    create_updated_docx,
)

# constants (must match ones in extractor)
STRUCTURED_FOLDER = "structured_json"
INDEX_FILE = "vector.index"
CHUNKS_FILE = "all_chunks.json"

# ensure upload directory exists
UPLOAD_DIR = "uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)

st.title("📄 SAP Functional Spec Assistant")

# ------------------------------------------------------------------
# Helper functions for state initialization
# ------------------------------------------------------------------

def initialize_system():
    """Load existing vectors or rebuild if needed."""
    if (os.path.exists(CHUNKS_FILE) and os.path.exists(INDEX_FILE)):
        model, index, chunks = load_existing_system()
    else:
        chunks = rebuild_chunks_from_structured()
        model, index = build_vector_index(chunks)
    st.session_state.model = model
    st.session_state.index = index
    st.session_state.chunks = chunks


# ------------------------------------------------------------------
# Sidebar for document ingestion
# ------------------------------------------------------------------

st.sidebar.header("Document Management")

uploaded_files = st.sidebar.file_uploader(
    "Upload one or more DOCX files",
    type="docx",
    accept_multiple_files=True,
)

if uploaded_files:
    for upl in uploaded_files:
        save_path = os.path.join(UPLOAD_DIR, upl.name)
        with open(save_path, "wb") as f:
            f.write(upl.getbuffer())

    new_added = process_documents(UPLOAD_DIR)
    if new_added or not os.path.exists(INDEX_FILE):
        st.sidebar.info("Processing and re‑indexing files...")
        chunks = rebuild_chunks_from_structured()
        model, index = build_vector_index(chunks)
        st.session_state.model = model
        st.session_state.index = index
        st.session_state.chunks = chunks
    else:
        st.sidebar.success("No new documents detected")

# allow manual rebuild
if st.sidebar.button("Rebuild index from structured data"):
    chunks = rebuild_chunks_from_structured()
    model, index = build_vector_index(chunks)
    st.session_state.model = model
    st.session_state.index = index
    st.session_state.chunks = chunks
    st.sidebar.success("Index rebuilt")

# ------------------------------------------------------------------
# Initialize on first load
# ------------------------------------------------------------------

if "model" not in st.session_state:
    initialize_system()

# ------------------------------------------------------------------
# Main interaction area
# ------------------------------------------------------------------

st.header("Ask a new requirement")
query = st.text_input("Describe the change or requirement:")

if st.button("Search and Suggest") and query.strip():
    with st.spinner("Searching for best match..."):
        results = search(query, st.session_state.model, st.session_state.index, st.session_state.chunks)

    if not results:
        st.warning("No document matched your requirement.")
    else:
        best = results[0]
        st.subheader("Top matching document")
        st.write(f"**File:** {os.path.basename(best['file_name'])}")
        st.write(f"**Section:** {best['best_section']}")
        st.write(f"**Similarity:** {best['best_score']}")
        st.write("---")
        st.write(best['best_text'])

        st.subheader("Change suggestions from LLM")
        with st.spinner("Generating suggestions..."):
            suggestions = generate_change_suggestions(best['best_text'], query)
        st.code(suggestions, language="text")

        st.subheader("Download updated document")
        original_path = best['file_name']
        if not os.path.isabs(original_path):
            original_path = os.path.join(os.getcwd(), original_path)

        new_doc = create_updated_docx(original_path, best['best_section'], suggestions)
        with open(new_doc, "rb") as f:
            btn = st.download_button(
                label="Download revised .docx",
                data=f,
                file_name=os.path.basename(new_doc),
                mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )

# ------------------------------------------------------------------
# Show list of processed documents for reference
# ------------------------------------------------------------------

st.sidebar.header("Structured Documents")
files = []
for fname in os.listdir(STRUCTURED_FOLDER):
    if fname.endswith("_structured.json"):
        files.append(fname)

if files:
    st.sidebar.write("Processed files:")
    for f in files:
        st.sidebar.write(f)
else:
    st.sidebar.write("(none yet)")
