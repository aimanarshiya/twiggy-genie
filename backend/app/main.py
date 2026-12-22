
from fastapi import FastAPI

app = FastAPI(
    title="Twiggy Genie API",
    description="AI-powered food commerce backend",
    version="1.0.0"
)

@app.get("/")
def home():
    return {
        "message": "Welcome to Twiggy Genie API!",
        "status": "running"
    }

@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "service": "twiggy-genie-backend"
    }