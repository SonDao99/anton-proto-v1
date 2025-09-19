from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# Import configuration first to ensure .env is loaded
from .core.config import settings

# Import routers
from .api.agent import router as agent_router

# Create FastAPI app
app = FastAPI(
    title="Anton AI Agent",
    description="AI-powered UI automation agent",
    version="1.0.0",
)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Configure as needed for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(agent_router, prefix="/agent", tags=["agent"])


@app.get("/")
async def root():
    """Root endpoint"""
    return {
        "message": "Anton AI Agent API - AI-Driven UI Automation",
        "version": "1.0.0",
        "ai_provider": settings.ai_provider,
        "description": "Send natural language commands to /agent/run for AI-powered automation",
    }


@app.get("/health")
async def health_check():
    """Overall health check"""
    return {
        "status": "healthy",
        "ai_provider": settings.ai_provider,
        "endpoints": ["/agent/run", "/agent/health"],
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=3100)
