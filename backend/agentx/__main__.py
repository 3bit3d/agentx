import uvicorn

from agentx.core.config import get_settings

if __name__ == "__main__":
    s = get_settings()
    uvicorn.run("agentx.main:create_app", factory=True, host=s.host, port=s.port, log_level="info")
