from pathlib import Path
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

BASE_DIR = Path(__file__).resolve().parent
app = FastAPI(title="Messenger")

app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")

@app.get("/api/health")
async def health():
    return {"status": "ok", "service": "messenger"}

@app.get("/")
async def index():
    return FileResponse(BASE_DIR / "static" / "index.html")
