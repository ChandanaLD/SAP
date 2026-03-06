import zipfile
import json
import uuid
import os
import numpy as np
from lxml import etree
from sentence_transformers import SentenceTransformer
import faiss
import ollama
from docx import Document

NAMESPACE = {
    'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
}

MODEL_NAME = "all-MiniLM-L6-v2"
CHUNKS_FILE = "all_chunks.json"
INDEX_FILE = "vector.index"
STRUCTURED_FOLDER = "structured_json"


# -------------------------------------------------------
# Extract Structured Sections
# -------------------------------------------------------
def extract_structured_docx(file_path):
    with zipfile.ZipFile(file_path) as docx:
        xml_content = docx.read("word/document.xml")

    root = etree.XML(xml_content)
    body = root.find("w:body", NAMESPACE)

    document_data = {
        "document_id": str(uuid.uuid4()),
        "file_name": os.path.abspath(file_path),
        "sections": []
    }

    current_section = None

    for element in body:

        if element.tag.endswith('p'):
            texts = element.findall(".//w:t", NAMESPACE)
            full_text = "".join([t.text for t in texts if t.text]).strip()

            if not full_text:
                continue

            p_style = element.find(".//w:pStyle", NAMESPACE)
            style_val = None
            if p_style is not None:
                style_val = p_style.get(f"{{{NAMESPACE['w']}}}val")

            if style_val and style_val.lower().startswith("heading"):
                current_section = {
                    "section_id": str(uuid.uuid4()),
                    "title": full_text,
                    "content": [],
                    "tables": []
                }
                document_data["sections"].append(current_section)
            else:
                if current_section is None:
                    current_section = {
                        "section_id": str(uuid.uuid4()),
                        "title": "Untitled Section",
                        "content": [],
                        "tables": []
                    }
                    document_data["sections"].append(current_section)

                current_section["content"].append(full_text)

        elif element.tag.endswith('tbl'):
            table_data = []
            rows = element.findall(".//w:tr", NAMESPACE)

            for row in rows:
                row_data = []
                cells = row.findall(".//w:tc", NAMESPACE)

                for cell in cells:
                    texts = cell.findall(".//w:t", NAMESPACE)
                    cell_text = "".join([t.text for t in texts if t.text]).strip()
                    row_data.append(cell_text)

                table_data.append(row_data)

            if current_section:
                current_section["tables"].append(table_data)

    return document_data


# -------------------------------------------------------
# Create Chunks
# -------------------------------------------------------
def create_chunks(structured_data, max_chars=500):
    chunks = []

    for section in structured_data["sections"]:
        section_text = " ".join(section["content"])

        for table in section["tables"]:
            for row in table:
                section_text += " " + " | ".join(row)

        start = 0
        while start < len(section_text):
            chunk_text = section_text[start:start + max_chars]

            chunks.append({
                "chunk_id": str(uuid.uuid4()),
                "document_id": structured_data["document_id"],
                "file_name": structured_data["file_name"],
                "section_title": section["title"],
                "text": chunk_text
            })

            start += max_chars

    return chunks


# -------------------------------------------------------
# Incremental Extraction
# -------------------------------------------------------
def process_documents(folder_path):

    os.makedirs(STRUCTURED_FOLDER, exist_ok=True)
    new_files_detected = False

    for file in os.listdir(folder_path):
        if file.endswith(".docx"):

            structured_path = os.path.join(
                STRUCTURED_FOLDER,
                file.replace(".docx", "_structured.json")
            )

            if not os.path.exists(structured_path):
                print(f"New file detected → Extracting: {file}")
                full_path = os.path.join(folder_path, file)

                structured = extract_structured_docx(full_path)

                with open(structured_path, "w", encoding="utf-8") as f:
                    json.dump(structured, f, indent=2)

                new_files_detected = True
            else:
                print(f"Skipping already processed: {file}")

    return new_files_detected


# -------------------------------------------------------
# Build Chunks
# -------------------------------------------------------
def rebuild_chunks_from_structured():

    all_chunks = []

    for file in os.listdir(STRUCTURED_FOLDER):
        if file.endswith("_structured.json"):
            path = os.path.join(STRUCTURED_FOLDER, file)

            with open(path, "r", encoding="utf-8") as f:
                structured = json.load(f)

            chunks = create_chunks(structured)
            all_chunks.extend(chunks)

    with open(CHUNKS_FILE, "w", encoding="utf-8") as f:
        json.dump(all_chunks, f, indent=2)

    return all_chunks


# -------------------------------------------------------
# Vector Index
# -------------------------------------------------------
def build_vector_index(chunks):

    print("Building vector index...")
    model = SentenceTransformer(MODEL_NAME)

    texts = [chunk["text"] for chunk in chunks]
    embeddings = model.encode(texts)

    embeddings = np.array(embeddings).astype("float32")
    faiss.normalize_L2(embeddings)

    dimension = embeddings.shape[1]
    index = faiss.IndexFlatIP(dimension)
    index.add(embeddings)

    faiss.write_index(index, INDEX_FILE)

    return model, index


def load_existing_system():
    print("Loading existing system...")

    with open(CHUNKS_FILE, "r", encoding="utf-8") as f:
        chunks = json.load(f)

    index = faiss.read_index(INDEX_FILE)
    model = SentenceTransformer(MODEL_NAME)

    return model, index, chunks


# -------------------------------------------------------
# Search
# -------------------------------------------------------
def search(query, model, index, chunks, top_k=15):

    query_embedding = model.encode([query])
    query_embedding = np.array(query_embedding).astype("float32")
    faiss.normalize_L2(query_embedding)

    similarities, indices = index.search(query_embedding, top_k)

    doc_scores = {}

    for i, idx in enumerate(indices[0]):
        score = float(similarities[0][i])
        chunk = chunks[idx]
        file_name = chunk["file_name"]

        if file_name not in doc_scores:
            doc_scores[file_name] = {
                "total_score": 0,
                "count": 0,
                "best_score": score,
                "best_section": chunk["section_title"],
                "best_text": chunk["text"]
            }

        doc_scores[file_name]["total_score"] += score
        doc_scores[file_name]["count"] += 1

        if score > doc_scores[file_name]["best_score"]:
            doc_scores[file_name]["best_score"] = score
            doc_scores[file_name]["best_section"] = chunk["section_title"]
            doc_scores[file_name]["best_text"] = chunk["text"]

    ranked_documents = []

    for file_name, data in doc_scores.items():
        avg_score = data["total_score"] / data["count"]

        ranked_documents.append({
            "file_name": file_name,
            "average_score": round(avg_score, 4),
            "best_score": round(data["best_score"], 4),
            "best_section": data["best_section"],
            "best_text": data["best_text"]
        })

    ranked_documents.sort(key=lambda x: x["best_score"], reverse=True)

    return ranked_documents[:3]


# -------------------------------------------------------
# LLM Change Suggestion Engine
# -------------------------------------------------------
def generate_change_suggestions(existing_text, new_requirement):

    prompt = f"""
You are a SAP Functional Specification expert.

Existing Specification Section:
{existing_text}

New Requirement:
{new_requirement}

Provide structured change suggestions:

1. New fields to add
2. Fields to modify
3. Validation rule changes
4. Database impacts
5. UI impacts

Be precise and structured.
"""

    response = ollama.chat(
        model='llama3',
        messages=[{'role': 'user', 'content': prompt}]
    )

    return response['message']['content']

# -------------------------------------------------------
# Create Updated DOCX Version (Preserve Formatting)
# -------------------------------------------------------
def create_updated_docx(original_file, section_title, new_content):

    doc = Document(original_file)
    print("Trying to open:", os.path.abspath(original_file))
    inside_target_section = False

    for para in doc.paragraphs:

        # Detect heading that matches best section
        if section_title.lower() in para.text.lower():
            inside_target_section = True
            continue

        # Stop when next heading appears
        if inside_target_section and para.style.name.startswith("Heading"):
            break

        # Replace first paragraph under section
        if inside_target_section and para.text.strip():
            para.text = new_content
            break

    base_name = os.path.splitext(os.path.basename(original_file))[0]
    new_file_name = os.path.join(
    os.path.dirname(original_file),
    f"{base_name}_v1.docx"
)

    doc.save(new_file_name)

    return new_file_name
# -------------------------------------------------------
# MAIN
# -------------------------------------------------------
if __name__ == "__main__":

    folder_path = "."

    new_files = process_documents(folder_path)

    if new_files or not os.path.exists(INDEX_FILE):
        print("Rebuilding chunks and index...")
        chunks = rebuild_chunks_from_structured()
        model, index = build_vector_index(chunks)
    else:
        model, index, chunks = load_existing_system()

    print(f"\nSystem ready. Total chunks: {len(chunks)}")

    while True:
        query = input("\nEnter new requirement (or type 'exit'): ")

        if query.lower() == "exit":
            break

        results = search(query, model, index, chunks)

        if not results:
            print("No match found.")
            continue

        best_doc = results[0]

        print("\nBest Matching Document:\n")
        print("Document:", os.path.basename(best_doc["file_name"]))
        print("Best Section:", best_doc["best_section"])
        print("Similarity:", best_doc["best_score"])
        print("Preview:", best_doc["best_text"][:300])
        print("-----")

        print("\nGenerating Intelligent Change Suggestions...\n")

        suggestions = generate_change_suggestions(
            best_doc["best_text"],
            query
        )

        print(suggestions)
        print("\nCreating updated version of document...\n")

        original_path = os.path.join(folder_path, best_doc["file_name"])

        new_file = create_updated_docx(
            original_path,
            best_doc["best_section"],
            suggestions
        )

        print(f"New document created: {new_file}")