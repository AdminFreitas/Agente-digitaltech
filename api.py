"""Compatibilidade legada: reutiliza a aplicação FastAPI única do Procfile.

A API Central está definida em routers.central_api e montada por app:app.
Este módulo não instancia um segundo servidor.
"""
from app import app

__all__ = ["app"]
