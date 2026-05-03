# YouTube Video Library Flask

Local video library app with FastAPI, SQLite and FFmpeg.

PT-BR: app local para catalogar e assistir videos em uma rede local, mantido como projeto de estudo.

## Overview

This project scans a local video folder, stores metadata in SQLite and serves a simple browser interface for watching and organizing videos on a local network.

## Stack

- Python
- FastAPI
- Uvicorn
- SQLite
- FFmpeg
- Jinja2

## Architecture

- `app.py` exposes the web application.
- `database.py` handles local SQLite persistence.
- `templates/` contains the HTML views.
- FFmpeg is used for media metadata and thumbnails.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Install FFmpeg and update `VIDEO_PATH` in `app.py` for your local media folder.

## Usage

```bash
uvicorn app:app --reload
```

Open the local URL in a browser and scan your configured video folder.

## Project Status

`study`

This is a supporting project that shows practical FastAPI, SQLite and media-processing work.

## Roadmap

- Move path configuration to environment variables.
- Add sample screenshots.
- Add a small smoke test for app startup.
