from __future__ import annotations

import ipaddress
import json
import logging
import mimetypes
import os
import re
import shutil
import subprocess
import tempfile
import uuid
import zipfile
from logging.handlers import RotatingFileHandler
from pathlib import Path
from urllib.parse import urlparse

import cv2
import numpy as np
import requests
import uvicorn
from fastapi import Body, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from action_library import ActionLibrary, ActionLibraryError
from providers import GenerationInput, ImageInput, ProviderError, create_provider, get_catalog, get_model


PROJECT_DIR = Path(__file__).resolve().parent
STATIC_DIR = PROJECT_DIR / "web_demo"
ASSETS_DIR = STATIC_DIR / "assets"
GENERATED_DIR = STATIC_DIR / "generated"
LOG_DIR = PROJECT_DIR / "logs"
ACTION_LIBRARY_PATH = PROJECT_DIR / "action_library.json"
GENERATED_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR.mkdir(parents=True, exist_ok=True)

MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_VIDEO_BYTES = 300 * 1024 * 1024
VIDEO_ID_PATTERN = re.compile(r"^GEN_[A-F0-9]{12}$")
TEMPLATE_PATTERN = re.compile(r"^[a-z0-9_-]{1,40}$")
action_library = ActionLibrary(ACTION_LIBRARY_PATH)


def configure_logging() -> logging.Logger:
    logger = logging.getLogger("meomeo")
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    formatter = logging.Formatter("%(asctime)s | %(levelname)s | %(message)s")
    file_handler = RotatingFileHandler(
        LOG_DIR / "MEOMEO桌宠.log",
        maxBytes=2 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
    logger.addHandler(logging.StreamHandler())
    return logger


logger = configure_logging()
app = FastAPI(title="MEOMEO · AI桌宠制作器 Local API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["null", "http://127.0.0.1:8000", "http://localhost:8000"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Content-Type"],
)

app.mount("/static/generated", StaticFiles(directory=GENERATED_DIR), name="generated")
app.mount("/assets", StaticFiles(directory=ASSETS_DIR), name="assets")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", response_class=HTMLResponse)
def get_index() -> str:
    index_path = STATIC_DIR / "index.html"
    if not index_path.exists():
        return "<h3>MEOMEO page not found.</h3>"
    return index_path.read_text(encoding="utf-8")


@app.get("/qwebchannel.js", include_in_schema=False)
def qwebchannel_script() -> FileResponse:
    """让 HTTP 预览和本地 file:// 页面使用同一份 Qt 桥接脚本。"""
    return FileResponse(STATIC_DIR / "qwebchannel.js", media_type="application/javascript")


@app.get("/api/health")
def health() -> dict:
    return {
        "status": "ok",
        "app": "MEOMEO",
        "mode": "open_source_byok",
        "instance_id": os.environ.get("MEOMEO_INSTANCE_ID", "direct"),
        "process_id": os.getpid(),
    }


@app.get("/api/providers")
def providers_catalog() -> dict:
    return {
        "status": "success",
        "default_provider": "minimax",
        "default_model": "minimax-h3",
        "providers": get_catalog(),
    }


def _action_library_failure(exc: ActionLibraryError) -> HTTPException:
    logger.warning("动作库读取或保存失败：%s", exc)
    return HTTPException(status_code=400, detail=str(exc))


@app.get("/api/action-library")
def get_action_library() -> dict:
    try:
        return {"status": "success", "actions": action_library.list_actions()}
    except ActionLibraryError as exc:
        raise _action_library_failure(exc) from exc


@app.post("/api/action-library", status_code=201)
def create_action_library_item(payload: dict = Body(...)) -> dict:
    try:
        return {"status": "success", "action": action_library.create(payload)}
    except ActionLibraryError as exc:
        raise _action_library_failure(exc) from exc


@app.put("/api/action-library/{action_id}")
def update_action_library_item(action_id: str, payload: dict = Body(...)) -> dict:
    try:
        return {"status": "success", "action": action_library.update(action_id, payload)}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="找不到这个动作，可能已被删除。") from exc
    except ActionLibraryError as exc:
        raise _action_library_failure(exc) from exc


@app.delete("/api/action-library/{action_id}")
def delete_action_library_item(action_id: str) -> dict:
    try:
        action_library.delete(action_id)
        return {"status": "success"}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="找不到这个动作，可能已被删除。") from exc
    except ActionLibraryError as exc:
        raise _action_library_failure(exc) from exc


def _read_image_bytes(file: UploadFile, content: bytes) -> ImageInput:
    if not content:
        raise HTTPException(status_code=400, detail="上传的宠物图片是空文件。")
    if len(content) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="单张宠物图片不能超过 20MB。")

    guessed_type = mimetypes.guess_type(file.filename or "")[0]
    content_type = (file.content_type or guessed_type or "").lower()
    if content_type not in {"image/jpeg", "image/jpg", "image/png", "image/webp"}:
        raise HTTPException(status_code=415, detail="图片仅支持 JPG、PNG 或 WebP。")

    image_array = np.frombuffer(content, dtype=np.uint8)
    decoded = cv2.imdecode(image_array, cv2.IMREAD_COLOR)
    if decoded is None:
        raise HTTPException(status_code=415, detail="这张图片无法读取，请换一张 JPG、PNG 或 WebP。")
    height, width = decoded.shape[:2]
    if min(width, height) < 256:
        raise HTTPException(status_code=400, detail="图片太小，短边至少需要 256 像素。")

    return ImageInput(
        filename=Path(file.filename or "pet.jpg").name,
        content_type="image/jpeg" if content_type == "image/jpg" else content_type,
        data=content,
    )


def _build_prompt(pet_type: str, image_prompt: str, video_prompt: str, image_count: int) -> str:
    pet_names = {
        "cat": "猫咪",
        "dog": "狗狗",
        "other": "宠物",
    }
    pet_name = pet_names.get(pet_type, "宠物")
    refs = "、".join(f"图片{i}" for i in range(1, image_count + 1))
    return (
        f"{refs}中的主体是同一只{pet_name}，请准确保持它的毛色、花纹、脸型和体型。\n"
        f"外观与起始姿态：{image_prompt.strip()}\n"
        f"动作：{video_prompt.strip()}\n"
        "固定相机，主体全身完整可见并始终位于画面中央；纯白无纹理背景，光线均匀，地面无杂物；"
        "不要出现文字、水印、边框、人手或其他动物。动作首尾自然衔接，适合循环播放。"
    )


def _validate_remote_video_url(video_url: str) -> None:
    parsed = urlparse(video_url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ProviderError("厂家返回的视频地址无效。", code="invalid_video_url")
    host = parsed.hostname.lower()
    if host in {"localhost", "127.0.0.1", "::1"} or host.endswith(".local"):
        raise ProviderError("厂家返回了不安全的视频地址。", code="unsafe_video_url")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return
    if address.is_private or address.is_loopback or address.is_link_local or address.is_reserved:
        raise ProviderError("厂家返回了不安全的视频地址。", code="unsafe_video_url")


def _download_video(video_url: str, destination: Path) -> None:
    _validate_remote_video_url(video_url)
    temporary_path = destination.with_suffix(destination.suffix + ".part")
    temporary_path.unlink(missing_ok=True)
    downloaded = 0
    try:
        with requests.get(video_url, stream=True, timeout=(20, 180)) as response, temporary_path.open("wb") as output:
            response.raise_for_status()
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                if not chunk:
                    continue
                downloaded += len(chunk)
                if downloaded > MAX_VIDEO_BYTES:
                    raise ProviderError("生成视频超过 300MB，已停止下载。", code="video_too_large", status_code=413)
                output.write(chunk)
        if downloaded < 1024:
            raise ProviderError("厂家返回的视频文件为空。", code="empty_video")
        temporary_path.replace(destination)
    except ProviderError:
        temporary_path.unlink(missing_ok=True)
        raise
    except requests.RequestException as exc:
        temporary_path.unlink(missing_ok=True)
        raise ProviderError("生成完成，但下载视频失败，请检查网络后重试。", code="video_download_failed") from exc


@app.post("/api/import-hosted-video")
async def import_hosted_video(video: UploadFile = File(...)) -> dict:
    """接收托管服务已签名下载的视频，落到本机后复用原有预览、切帧与安装流程。"""
    content_type = (video.content_type or "").lower()
    if content_type and content_type not in {"video/mp4", "application/octet-stream"}:
        raise HTTPException(status_code=415, detail="托管服务返回的视频格式不正确。")
    video_id = "GEN_" + uuid.uuid4().hex[:12].upper()
    destination = GENERATED_DIR / f"{video_id}.mp4"
    temporary_path = destination.with_suffix(".mp4.part")
    temporary_path.unlink(missing_ok=True)
    total = 0
    try:
        with temporary_path.open("wb") as output:
            while True:
                chunk = await video.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_VIDEO_BYTES:
                    raise HTTPException(status_code=413, detail="托管视频超过 300MB，无法导入。")
                output.write(chunk)
        if total < 1024:
            raise HTTPException(status_code=422, detail="托管视频为空，请重新生成。")
        capture = cv2.VideoCapture(str(temporary_path))
        valid = capture.isOpened() and int(capture.get(cv2.CAP_PROP_FRAME_COUNT)) > 0
        capture.release()
        if not valid:
            raise HTTPException(status_code=422, detail="托管视频无法读取，请重新生成。")
        temporary_path.replace(destination)
        webm_path = GENERATED_DIR / f"{video_id}.webm"
        transcode_ok = await run_in_threadpool(_convert_mp4_to_webm, destination, webm_path)
        preview_filename = webm_path.name if transcode_ok else destination.name
        logger.info("托管视频已导入本机：video_id=%s", video_id)
        return {
            "status": "success",
            "video_id": video_id,
            "video_url": f"http://127.0.0.1:8000/static/generated/{preview_filename}",
            "billing": "hosted_meo",
        }
    except HTTPException:
        raise
    except OSError as exc:
        logger.warning("托管视频写入失败：%s", exc)
        raise HTTPException(status_code=500, detail="托管视频导入失败，请稍后重试。") from exc
    finally:
        temporary_path.unlink(missing_ok=True)
        await video.close()


def _ffmpeg_executable() -> str:
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return shutil.which("ffmpeg") or "ffmpeg"


def _convert_mp4_to_webm(mp4_path: Path, webm_path: Path) -> bool:
    command = [
        _ffmpeg_executable(), "-y", "-i", str(mp4_path),
        "-c:v", "libvpx", "-b:v", "1000k", "-speed", "4", "-an", str(webm_path),
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=180)
        return result.returncode == 0 and webm_path.exists() and webm_path.stat().st_size > 1024
    except (OSError, subprocess.TimeoutExpired) as exc:
        logger.warning("WebM 转码失败：%s", exc)
        return False


@app.post("/api/generate")
async def generate_action(
    provider_id: str = Form(...),
    model_id: str = Form(...),
    api_key: str = Form(...),
    pet_type: str = Form("cat"),
    image_prompt: str = Form(...),
    video_prompt: str = Form(...),
    template: str = Form(...),
    duration: int = Form(5),
    resolution: str = Form(""),
    file1: UploadFile | None = File(None),
    file2: UploadFile | None = File(None),
    file3: UploadFile | None = File(None),
) -> dict:
    clean_key = api_key.strip()
    if not clean_key:
        raise HTTPException(status_code=400, detail="请填写所选厂家提供的 API Key。")
    if not TEMPLATE_PATTERN.fullmatch(template):
        raise HTTPException(status_code=400, detail="动作模板编号不合法。")
    if len(image_prompt.strip()) > 1200 or len(video_prompt.strip()) > 2400:
        raise HTTPException(status_code=400, detail="提示词太长，请适当精简后重试。")

    try:
        model = get_model(provider_id, model_id)
        images: list[ImageInput] = []
        for upload in (file1, file2, file3):
            if upload is None:
                continue
            content = await upload.read(MAX_IMAGE_BYTES + 1)
            images.append(_read_image_bytes(upload, content))
        if not images:
            raise HTTPException(status_code=400, detail="请至少上传 1 张宠物参考图。")

        allowed_durations = model.get("duration_options") or [model.get("default_duration", 5)]
        allowed_resolutions = model.get("resolution_options") or [model.get("default_resolution", "768P")]
        selected_duration = duration if duration in allowed_durations else None
        selected_resolution = resolution.strip() or model.get("default_resolution") or allowed_resolutions[0]
        if selected_duration is None:
            raise HTTPException(status_code=400, detail="这个模型不支持所选视频时长，请重新选择。")
        if selected_resolution not in allowed_resolutions:
            raise HTTPException(status_code=400, detail="这个模型不支持所选清晰度，请重新选择。")

        prompt = _build_prompt(pet_type, image_prompt, video_prompt, len(images))
        request = GenerationInput(
            api_key=clean_key,
            model_id=model["api_model"],
            prompt=prompt,
            images=tuple(images),
            duration=selected_duration,
            resolution=selected_resolution,
            ratio="1:1",
            generate_audio=False,
        )
        logger.info("开始生成：provider=%s model=%s template=%s images=%s", provider_id, model_id, template, len(images))
        adapter = create_provider(provider_id)
        video_url = await run_in_threadpool(adapter.generate, request)

        video_id = "GEN_" + uuid.uuid4().hex[:12].upper()
        mp4_path = GENERATED_DIR / f"{video_id}.mp4"
        await run_in_threadpool(_download_video, video_url, mp4_path)

        webm_path = GENERATED_DIR / f"{video_id}.webm"
        transcode_ok = await run_in_threadpool(_convert_mp4_to_webm, mp4_path, webm_path)
        preview_filename = webm_path.name if transcode_ok else mp4_path.name
        logger.info("生成完成：provider=%s model=%s video_id=%s", provider_id, model_id, video_id)
        return {
            "status": "success",
            "video_id": video_id,
            "video_url": f"http://127.0.0.1:8000/static/generated/{preview_filename}",
            "template": template,
            "billing": "provider",
        }
    except HTTPException:
        raise
    except ProviderError as exc:
        logger.warning("厂家生成失败：provider=%s model=%s code=%s", provider_id, model_id, exc.code)
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("生成流程出现未预期错误")
        raise HTTPException(status_code=500, detail="生成时出现内部错误，请查看 logs/MEOMEO桌宠.log。") from exc


def _remove_white_background(frame: np.ndarray, threshold: int = 238) -> np.ndarray:
    """只删除与画面边缘连通的近白区域，尽量保留白色宠物毛发。"""
    near_white = np.all(frame >= threshold, axis=2).astype(np.uint8)
    count, labels = cv2.connectedComponents(near_white, connectivity=8)
    background_labels: set[int] = set()
    if count > 1:
        background_labels.update(np.unique(labels[0, :]).tolist())
        background_labels.update(np.unique(labels[-1, :]).tolist())
        background_labels.update(np.unique(labels[:, 0]).tolist())
        background_labels.update(np.unique(labels[:, -1]).tolist())
    background_labels.discard(0)
    background = np.isin(labels, list(background_labels)) if background_labels else np.zeros(labels.shape, dtype=bool)
    alpha = np.where(background, 0, 255).astype(np.uint8)
    alpha = cv2.GaussianBlur(alpha, (3, 3), 0)
    result = cv2.cvtColor(frame, cv2.COLOR_BGR2BGRA)
    result[:, :, 3] = alpha
    return result


def _make_square_and_resize(image: np.ndarray, target_size: int = 256) -> np.ndarray:
    height, width = image.shape[:2]
    padding = max(2, int(max(height, width) * 0.06))
    side = max(height, width) + padding * 2
    square = np.zeros((side, side, 4), dtype=np.uint8)
    x = (side - width) // 2
    y = side - height - padding
    square[y:y + height, x:x + width] = image
    interpolation = cv2.INTER_AREA if side >= target_size else cv2.INTER_CUBIC
    return cv2.resize(square, (target_size, target_size), interpolation=interpolation)


def _extract_frames(video_path: Path, output_dir: Path) -> int:
    capture = cv2.VideoCapture(str(video_path))
    if not capture.isOpened():
        raise ProviderError("生成的视频无法读取，不能制作桌宠。", code="video_decode_failed", status_code=422)
    total_frames = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
    if total_frames <= 0:
        capture.release()
        raise ProviderError("生成的视频没有可用画面。", code="empty_video_frames", status_code=422)

    indices = np.linspace(0, max(0, total_frames - 1), 30, dtype=int)
    saved = 0
    for output_index, source_index in enumerate(indices):
        capture.set(cv2.CAP_PROP_POS_FRAMES, int(source_index))
        ok, frame = capture.read()
        if not ok:
            continue
        rgba = _remove_white_background(frame)
        square = _make_square_and_resize(rgba)
        square = cv2.flip(square, 1)
        if cv2.imwrite(str(output_dir / f"frame_{output_index}.png"), square):
            saved += 1
    capture.release()
    if saved != 30:
        raise ProviderError(f"视频分帧不完整（只得到 {saved}/30 帧），请重新生成。", code="frame_extract_failed", status_code=422)
    return saved


def _extract_audio(video_path: Path, output_dir: Path) -> None:
    wav_path = output_dir / "sound.wav"
    command = [
        _ffmpeg_executable(), "-y", "-i", str(video_path), "-vn",
        "-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1", str(wav_path),
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=60)
        if result.returncode != 0 or not wav_path.exists() or wav_path.stat().st_size <= 44:
            wav_path.unlink(missing_ok=True)
    except (OSError, subprocess.TimeoutExpired):
        wav_path.unlink(missing_ok=True)


@app.post("/api/convert")
async def convert_video(
    video_id: str = Form(...),
    template: str = Form(...),
    template_name: str = Form("宠物动作"),
) -> dict:
    if not VIDEO_ID_PATTERN.fullmatch(video_id):
        raise HTTPException(status_code=400, detail="视频编号无效，请先重新生成动作视频。")
    if not TEMPLATE_PATTERN.fullmatch(template):
        raise HTTPException(status_code=400, detail="动作模板编号不合法。")
    video_path = GENERATED_DIR / f"{video_id}.mp4"
    if not video_path.exists():
        raise HTTPException(status_code=404, detail="找不到生成视频，请先重新生成。")

    clean_name = re.sub(r"[\x00-\x1f\\/:*?\"<>|]", "", template_name).strip()[:32] or "宠物动作"
    suffix = uuid.uuid4().hex[:8]
    action_id = f"{template}_{suffix}"
    action_name = f"{clean_name}_{suffix}"
    zip_filename = f"{action_id}.zip"
    zip_path = GENERATED_DIR / zip_filename

    try:
        with tempfile.TemporaryDirectory(prefix="meomeo_") as temp_name:
            temp_dir = Path(temp_name)
            (temp_dir / "config.json").write_text(
                json.dumps({"action_id": action_id, "action_name": action_name}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            await run_in_threadpool(_extract_frames, video_path, temp_dir)
            await run_in_threadpool(_extract_audio, video_path, temp_dir)
            with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as archive:
                for item in sorted(temp_dir.iterdir()):
                    if item.suffix.lower() in {".png", ".json", ".wav"}:
                        archive.write(item, item.name)
        logger.info("动作包制作完成：video_id=%s action_id=%s", video_id, action_id)
        return {
            "status": "success",
            "action_id": action_id,
            "action_name": action_name,
            "zip_url": f"http://127.0.0.1:8000/static/generated/{zip_filename}",
        }
    except ProviderError as exc:
        logger.warning("动作包制作失败：video_id=%s code=%s", video_id, exc.code)
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("动作包制作出现未预期错误")
        raise HTTPException(status_code=500, detail="制作桌宠时出现内部错误，请查看 logs/MEOMEO桌宠.log。") from exc


if __name__ == "__main__":
    uvicorn.run("saas_server:app", host="127.0.0.1", port=8000, reload=False)
