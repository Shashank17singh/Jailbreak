"""Hugging Face Space entry point (Gradio SDK, free CPU tier).

The Space runs `python app.py` and expects a server on port 7860. This starts the FastAPI
lab directly in public mode: visitors bring their own keys. Gradio's UI is not used.
"""

import os

os.environ.setdefault("LAB_MODE", "public")
os.environ.setdefault("PORT", "7860")

if __name__ == "__main__":
    import uvicorn

    from jailbreak import rag
    from jailbreak.app import create_app
    from jailbreak.config import load_settings

    rag.get_collection()  # build the vector index once at boot, not on a visitor's first message
    settings = load_settings()
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port,
                proxy_headers=True, forwarded_allow_ips="*")
