from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
import shutil
import os
import uuid
from typing import Optional
from statement_parser import parse_statement_pdf
from dataclasses import asdict

app = FastAPI()

# Allow CORS for frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # For dev, allow all. In prod, lock this down.
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.post("/parse")
async def parse_pdf(file: UploadFile = File(...), password: Optional[str] = Form(None)):
    temp_filename = f"temp_{uuid.uuid4()}.pdf"
    try:
        # Save upload to temp file
        with open(temp_filename, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
        
        # Parse
        print(f"Parsing {file.filename} with password: {'***' if password else 'None'}")
        transactions = parse_statement_pdf(temp_filename, password=password)
        
        # Convert to dict
        data = [asdict(t) for t in transactions]
        
        return {"filename": file.filename, "transactions": data}

    except Exception as e:
        print(f"Error parsing PDF: {e}")
        # Return error as valid JSON to frontend so it can handle it
        return {"error": str(e)}
    finally:
        # Cleanup
        if os.path.exists(temp_filename):
            os.remove(temp_filename)

@app.get("/")
def read_root():
    return {"status": "ok", "message": "Financial App Backend is running"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
