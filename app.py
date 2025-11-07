import json
import datetime
import re
from flask import Flask, request, jsonify, render_template
from pymongo import MongoClient
from werkzeug.utils import secure_filename
from docx import Document  # for .docx parsing

# ------------------ Configuration ------------------
ALLOWED_EXTENSIONS = {"json", "txt", "docx"}

# 🔹 Hardcoded MongoDB URI (replace with your credentials)
MONGODB_URI = "mongodb+srv://varshini:varshini@cluster0.6ajswoh.mongodb.net/?appName=Cluster0"
DB_NAME = "Admindb"

"""------------------ Mongo Connection ------------------"""
try:
    client = MongoClient(MONGODB_URI)
    db = client[DB_NAME]
    templates_col = db["branching_templates"]
    print("✅ Connected to MongoDB successfully.")
except Exception as e:
    raise RuntimeError(f"❌ Failed to connect to MongoDB: {str(e)}")

# ------------------ Flask App ------------------
app = Flask(__name__)

# ------------------ Helpers ------------------
def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

def extract_text_from_docx(file_stream):
    """Extract plain text from a DOCX file."""
    doc = Document(file_stream)
    paragraphs = [p.text for p in doc.paragraphs if p.text]
    return "\n".join(paragraphs)

def clean_json_text(text):
    """Clean common JSON formatting issues from Word documents."""
    # Remove escaped brackets that Word sometimes adds
    text = text.replace('\\[', '[').replace('\\]', ']')
    
    # Replace curly quotes with straight quotes (Word's auto-formatting)
    text = text.replace('"', '"').replace('"', '"')  # Curly double quotes
    text = text.replace(''', "'").replace(''', "'")  # Curly single quotes
    
    # Replace em-dash and en-dash with regular dash
    text = text.replace('—', '-').replace('–', '-')
    
    # Remove zero-width spaces and other invisible characters
    text = text.replace('\u200b', '').replace('\ufeff', '')
    
    # Remove any other common escape sequences that aren't valid JSON
    text = re.sub(r'\\(?!["\\/bfnrtu])', '', text)
    
    return text

def parse_json_from_text(text):
    """Try to parse JSON text after cleaning."""
    try:
        # Clean the text first
        cleaned_text = clean_json_text(text)
        
        # Debug: Print first 500 chars to see what we're trying to parse
        print("=" * 50)
        print("DEBUG: First 500 characters of cleaned text:")
        print(repr(cleaned_text[:500]))
        print("=" * 50)
        
        return json.loads(cleaned_text)
    except json.JSONDecodeError as e:
        # Print more context around the error
        print(f"JSON Error at position {e.pos}: {e.msg}")
        if e.pos > 0:
            start = max(0, e.pos - 50)
            end = min(len(cleaned_text), e.pos + 50)
            print(f"Context: ...{repr(cleaned_text[start:end])}...")
        raise e

def basic_validate_template(obj):
    """Validate structure of uploaded branching logic JSON."""
    errors = []
    if not isinstance(obj, dict):
        errors.append("Root JSON must be an object/dictionary.")
        return errors
    if "templateRef" not in obj or not isinstance(obj["templateRef"], str):
        errors.append("Missing or invalid 'templateRef' (must be string).")
    if "rootQuestion" not in obj or not isinstance(obj["rootQuestion"], str):
        errors.append("Missing or invalid 'rootQuestion' (must be string).")
    if "questions" not in obj or not isinstance(obj["questions"], list):
        errors.append("Missing or invalid 'questions' (must be an array).")
    else:
        for i, q in enumerate(obj["questions"]):
            if not isinstance(q, dict):
                errors.append(f"questions[{i}] must be an object.")
                continue
            if "id" not in q:
                errors.append(f"questions[{i}] missing 'id'.")
            if "question" not in q:
                errors.append(f"questions[{i}] missing 'question'.")
    return errors

# ------------------ Routes ------------------
@app.route("/")
def index():
    return render_template("index.html")

@app.route("/upload-branching-logic", methods=["POST"])
def upload_branching_logic():
    if "file" not in request.files:
        return jsonify({"ok": False, "error": "No file part"}), 400
    file = request.files["file"]
    if file.filename == "":
        return jsonify({"ok": False, "error": "No selected file"}), 400
    if not allowed_file(file.filename):
        return jsonify({"ok": False, "error": f"File type not allowed. Allowed: {', '.join(ALLOWED_EXTENSIONS)}"}), 400

    filename = secure_filename(file.filename)
    ext = filename.rsplit(".", 1)[1].lower()

    try:
        file.stream.seek(0)
        if ext == "docx":
            text = extract_text_from_docx(file.stream)
        else:
            bytes_data = file.read()
            try:
                text = bytes_data.decode("utf-8")
            except:
                text = bytes_data.decode("latin-1")

        # Parse JSON depending on file type
        if ext == "json":
            # Clean JSON text before parsing for all file types
            cleaned_text = clean_json_text(text)
            parsed = json.loads(cleaned_text)
        else:
            # parse_json_from_text already includes cleaning
            parsed = parse_json_from_text(text)

        # Validate structure
        validation_errors = basic_validate_template(parsed)

        now = datetime.datetime.utcnow()
        doc = {
            "templateRef": parsed.get("templateRef"),
            "rootQuestion": parsed.get("rootQuestion"),
            "questions": parsed.get("questions"),
            "rawFileName": filename,
            "rawText": text if len(text) < 200000 else text[:200000],
            "validationErrors": validation_errors,
            "version": 1,
            "uploader": None,
            "createdAt": now,
            "updatedAt": now,
        }

        # Insert into MongoDB
        result = templates_col.insert_one(doc)
        response = {"ok": True, "id": str(result.inserted_id)}

        if validation_errors:
            response["warning"] = "Validation issues found. Template saved with warnings."
            response["validationErrors"] = validation_errors

        return jsonify(response), 201

    except json.JSONDecodeError as e:
        return jsonify({"ok": False, "error": f"JSON parse error: {str(e)}"}), 400
    except Exception as e:
        return jsonify({"ok": False, "error": f"Server error: {str(e)}"}), 500

# ------------------ Run App ------------------
if __name__ == "__main__":
    app.run(port=5000, debug=True)