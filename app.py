"""
YouTube Clone - Local LAN Video Streaming Application
A lightweight YouTube-like web app for local network video streaming.

Features:
- Non-blocking startup with instant URL availability
- Background video scanning and thumbnail generation
- SQLite persistence for processing status
- Hardware-accelerated thumbnail generation (NVIDIA CUDA)
"""

import os
import socket
import hashlib
import asyncio
import threading
from pathlib import Path
from typing import Optional
from concurrent.futures import ThreadPoolExecutor

import ffmpeg
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse, StreamingResponse, FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

import uvicorn

from database import (
    init_db, 
    upsert_video, 
    update_thumbnail_status, 
    get_thumbnail_status,
    get_all_videos, 
    get_pending_videos, 
    get_video_counts,
    get_video_by_id,
    remove_missing_videos,
)

# =============================================================================
# CONFIGURATION
# =============================================================================

# Global variable: Path to the directory containing video files
VIDEO_PATH = r"D:/"

# Supported video extensions
VIDEO_EXTENSIONS = {".mp4", ".mkv"}

# Directory to store generated thumbnails
THUMBNAILS_DIR = Path(__file__).parent / "thumbnails"

# Thread pool for CPU-bound ffmpeg work
executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="thumbnail_worker")

# Processing state
processing_lock = threading.Lock()
is_processing = False

# =============================================================================
# APPLICATION SETUP
# =============================================================================

app = FastAPI(title="YouTube Clone LAN")

# Create templates directory
templates_dir = Path(__file__).parent / "templates"
templates_dir.mkdir(exist_ok=True)
templates = Jinja2Templates(directory=str(templates_dir))

# Create thumbnails directory
THUMBNAILS_DIR.mkdir(exist_ok=True)


def get_video_id(filepath: str) -> str:
    """Generate a unique ID for a video based on its path."""
    return hashlib.md5(filepath.encode()).hexdigest()


def get_local_ip() -> str:
    """Get the local IP address of this machine."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def scan_videos(video_path: str) -> list[dict]:
    """
    Recursively scan the video directory for supported video files.
    Returns a list of video metadata dictionaries.
    """
    videos = []
    video_dir = Path(video_path)
    
    if not video_dir.exists():
        print(f"[WARNING] Video directory does not exist: {video_path}")
        return videos
    
    for filepath in video_dir.rglob("*"):
        if filepath.suffix.lower() in VIDEO_EXTENSIONS:
            try:
                video_id = get_video_id(str(filepath))
                videos.append({
                    "id": video_id,
                    "name": filepath.stem,
                    "filename": filepath.name,
                    "path": str(filepath),
                    "size": filepath.stat().st_size,
                    "extension": filepath.suffix.lower(),
                })
            except Exception as e:
                print(f"[WARNING] Could not process {filepath}: {e}")
    
    return videos


def generate_thumbnail_hardware(video_path: str, video_id: str) -> bool:
    """
    Generate a thumbnail for a video using hardware acceleration.
    Falls back to software decoding if CUDA is not available.
    Returns True if successful, False otherwise.
    """
    thumbnail_path = THUMBNAILS_DIR / f"{video_id}.jpg"
    
    # Skip if thumbnail already exists
    if thumbnail_path.exists():
        return True
    
    # Try hardware acceleration first (NVIDIA CUDA)
    try:
        (
            ffmpeg
            .input(video_path, ss=5, hwaccel='cuda', hwaccel_device='0')
            .filter('scale', 320, -1)
            .output(str(thumbnail_path), vframes=1, format='image2', vcodec='mjpeg')
            .overwrite_output()
            .run(capture_stdout=True, capture_stderr=True)
        )
        print(f"[OK] Generated thumbnail (CUDA): {thumbnail_path.name}")
        return True
    except ffmpeg.Error:
        # Fallback to software decoding
        pass
    except Exception:
        pass
    
    # Fallback: software decoding
    try:
        (
            ffmpeg
            .input(video_path, ss=5)
            .filter('scale', 320, -1)
            .output(str(thumbnail_path), vframes=1, format='image2', vcodec='mjpeg')
            .overwrite_output()
            .run(capture_stdout=True, capture_stderr=True)
        )
        print(f"[OK] Generated thumbnail (CPU): {thumbnail_path.name}")
        return True
    except ffmpeg.Error as e:
        print(f"[ERROR] Failed to generate thumbnail for {video_path}: {e.stderr.decode() if e.stderr else str(e)}")
        return False
    except Exception as e:
        print(f"[ERROR] Failed to generate thumbnail for {video_path}: {e}")
        return False


def scan_and_process_videos():
    """
    Thread-safe video scanning and thumbnail generation.
    This runs in a background thread to avoid blocking the server.
    """
    global is_processing
    
    with processing_lock:
        is_processing = True
    
    try:
        print(f"\n[SCAN] Starting video scan in: {VIDEO_PATH}")
        
        # Scan for videos
        videos = scan_videos(VIDEO_PATH)
        print(f"[SCAN] Found {len(videos)} video(s)")
        
        # Get set of valid IDs for cleanup
        valid_ids = {v["id"] for v in videos}
        
        # Remove stale entries from database
        removed = remove_missing_videos(valid_ids)
        if removed > 0:
            print(f"[SCAN] Removed {removed} stale video(s) from database")
        
        # Upsert all videos to database
        for video in videos:
            upsert_video(video)
        
        # Process pending thumbnails
        pending = get_pending_videos()
        if pending:
            print(f"\n[THUMB] Processing {len(pending)} thumbnail(s)...")
            
            for i, video in enumerate(pending, 1):
                video_id = video["id"]
                update_thumbnail_status(video_id, "processing")
                
                success = generate_thumbnail_hardware(video["path"], video_id)
                status = "completed" if success else "failed"
                update_thumbnail_status(video_id, status)
                
                # Progress indicator
                if i % 10 == 0:
                    print(f"[THUMB] Progress: {i}/{len(pending)}")
        
        print(f"\n[SCAN] Processing complete!")
        
    except Exception as e:
        print(f"[ERROR] Background processing failed: {e}")
    
    finally:
        with processing_lock:
            is_processing = False


async def background_video_processor():
    """Start the video processor in a background thread."""
    loop = asyncio.get_event_loop()
    await loop.run_in_executor(executor, scan_and_process_videos)


# =============================================================================
# API ROUTES
# =============================================================================

@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    """Serve the main HTML page."""
    return templates.TemplateResponse("index.html", {"request": request})


@app.get("/api/videos")
async def api_get_videos():
    """Return list of all available videos from database."""
    videos = get_all_videos()
    result = []
    for video in videos:
        has_thumbnail = video.get("thumbnail_status") == "completed"
        result.append({
            "id": video["id"],
            "name": video["name"],
            "filename": video["filename"],
            "size": video["size"],
            "extension": video["extension"],
            "has_thumbnail": has_thumbnail,
            "thumbnail_status": video.get("thumbnail_status", "pending"),
        })
    return JSONResponse(content=result)


@app.get("/api/status")
async def get_processing_status():
    """Return current processing status."""
    total, pending, completed = get_video_counts()
    with processing_lock:
        currently_processing = is_processing
    
    return JSONResponse(content={
        "total": total,
        "pending": pending,
        "completed": completed,
        "is_processing": currently_processing or pending > 0,
    })


@app.get("/thumbnail/{video_id}")
async def get_thumbnail(video_id: str):
    """Serve the thumbnail for a video."""
    thumbnail_path = THUMBNAILS_DIR / f"{video_id}.jpg"
    
    if thumbnail_path.exists():
        return FileResponse(
            str(thumbnail_path),
            media_type="image/jpeg",
            headers={"Cache-Control": "public, max-age=86400"}
        )
    
    raise HTTPException(status_code=404, detail="Thumbnail not found")


@app.get("/video/{video_id}")
async def stream_video(video_id: str, request: Request):
    """
    Stream video with byte-range support for seeking.
    Implements HTTP Range Requests (RFC 7233).
    """
    video = get_video_by_id(video_id)
    if not video:
        raise HTTPException(status_code=404, detail="Video not found")
    
    video_path = Path(video["path"])
    
    if not video_path.exists():
        raise HTTPException(status_code=404, detail="Video file not found")
    
    file_size = video_path.stat().st_size
    
    # Determine content type based on extension
    content_type = "video/mp4" if video["extension"] == ".mp4" else "video/x-matroska"
    
    # Parse Range header
    range_header = request.headers.get("range")
    
    if range_header:
        # Parse byte range (e.g., "bytes=0-1023")
        range_match = range_header.replace("bytes=", "").split("-")
        start = int(range_match[0]) if range_match[0] else 0
        end = int(range_match[1]) if range_match[1] else file_size - 1
        
        # Ensure valid range
        if start >= file_size:
            raise HTTPException(status_code=416, detail="Range not satisfiable")
        
        end = min(end, file_size - 1)
        content_length = end - start + 1
        
        # Generator to stream the requested byte range
        def iter_file():
            with open(video_path, "rb") as f:
                f.seek(start)
                remaining = content_length
                chunk_size = 1024 * 1024  # 1MB chunks
                
                while remaining > 0:
                    chunk = f.read(min(chunk_size, remaining))
                    if not chunk:
                        break
                    remaining -= len(chunk)
                    yield chunk
        
        return StreamingResponse(
            iter_file(),
            status_code=206,
            media_type=content_type,
            headers={
                "Content-Range": f"bytes {start}-{end}/{file_size}",
                "Accept-Ranges": "bytes",
                "Content-Length": str(content_length),
                "Cache-Control": "no-cache",
            }
        )
    else:
        # No range requested, stream entire file
        def iter_full_file():
            with open(video_path, "rb") as f:
                chunk_size = 1024 * 1024  # 1MB chunks
                while chunk := f.read(chunk_size):
                    yield chunk
        
        return StreamingResponse(
            iter_full_file(),
            media_type=content_type,
            headers={
                "Accept-Ranges": "bytes",
                "Content-Length": str(file_size),
            }
        )


# =============================================================================
# STARTUP (NON-BLOCKING)
# =============================================================================

@app.on_event("startup")
async def startup_event():
    """
    Initialize database and start background processing.
    The server URL is available immediately - video processing happens in background.
    """
    # Initialize database
    init_db()
    
    # Print server info immediately (non-blocking)
    local_ip = get_local_ip()
    print(f"\n{'='*60}")
    print("🎬 YouTube Clone LAN - Server Ready!")
    print(f"{'='*60}")
    print(f"📁 Video directory: {VIDEO_PATH}")
    print(f"\n🌐 Server running at:")
    print(f"   Local:   http://127.0.0.1:5000")
    print(f"   Network: http://{local_ip}:5000")
    print(f"\n📱 Other devices on your network can access: http://{local_ip}:5000")
    print(f"\n⏳ Video scanning started in background...")
    print(f"{'='*60}\n")
    
    # Start background processing (non-blocking)
    asyncio.create_task(background_video_processor())


@app.on_event("shutdown")
async def shutdown_event():
    """Cleanup on shutdown."""
    executor.shutdown(wait=False)


if __name__ == "__main__":
    uvicorn.run(
        "app:app",
        host="0.0.0.0",
        port=5000,
        reload=False,
        log_level="info"
    )
