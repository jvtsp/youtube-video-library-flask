# YouTube Video Library Flask

Aplicacao local para catalogar e assistir videos em uma rede local. O app escaneia uma pasta de videos, registra metadados em SQLite e gera thumbnails em segundo plano.

## Tecnologias

- Python
- FastAPI
- Uvicorn
- SQLite
- FFmpeg
- Jinja2

## Como executar

Instale as dependencias:

```bash
pip install -r requirements.txt
```

Garanta que o FFmpeg esteja instalado e disponivel no PATH.

No arquivo `app.py`, ajuste `VIDEO_PATH` para a pasta local onde estao seus videos:

```python
VIDEO_PATH = r"D:/"
```

Execute:

```bash
python app.py
```

## Observacoes

Arquivos locais como `videos.db` e a pasta `thumbnails/` nao entram no repositorio. Eles sao gerados durante o uso.

## Status

Projeto de estudo para FastAPI, streaming local, persistencia leve e processamento em background.
