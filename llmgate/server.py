import uvicorn

from llmgate.core.config import get_settings


def main() -> None:
    settings = get_settings()
    uvicorn.run(
        "llmgate.main:app",
        host=settings.server.host,
        port=settings.server.port,
        log_level=settings.server.log_level,
    )


if __name__ == "__main__":
    main()
