"""Voice loop: mic -> Whisper -> LLM (tool calls into the TV MCP server) -> Kokoro -> speaker.

Needs the `voice` extra:  uv sync --extra voice   (and PortAudio: brew install portaudio / apt install portaudio19-dev)
"""
