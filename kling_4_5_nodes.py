"""ComfyUI nodes for Kling video generation through Muapi.

Kling 4.5 Preview is live on Muapi: the "Kling 4.5 Preview" nodes call kling-4.5-text-to-video,
kling-4.5-image-to-video,
kling-4.5-reference-to-video and kling-4.5-draft-to-video (3-45 seconds, 1080p or 480p Draft Mode).
The original Kling 4.0 nodes are kept; their model slug prefix is configurable via the
KLING_MODEL env var (default "kling-4.0") and does not affect the Kling 4.5 Preview nodes.

The nodes mirror the current Kling 4.0 API contract:

* text-to-video with aspect ratio, 720p/1080p/4K resolution, SDR/HDR and 3-30 second duration;
* keyframe-to-video with a first frame and an optional last frame; and
* reference-to-video with up to 10 reference images and up to 5 reference videos.

Every generation node submits a task, polls the standard Muapi prediction
endpoint, and returns the generated video URL, a decoded first frame, and the
request ID.  The implementation is intentionally self-contained so the pack
can be installed into ComfyUI without installing a Kling SDK.
"""

import io
import json
import mimetypes
import os
import pathlib
import tempfile
import time
from typing import Any, Dict, Iterable, Optional

import numpy as np
import requests
import torch
from PIL import Image


BASE_URL = os.getenv(
    "KLING_4_5_API_BASE_URL",
    os.getenv("MUAPI_API_BASE_URL", "https://api.muapi.ai/api/v1"),
)
MODEL_PREFIX = os.getenv("KLING_MODEL", "kling-4.0").strip() or "kling-4.0"
POLL_INTERVAL = float(os.getenv("KLING_4_5_POLL_INTERVAL", "5"))
MAX_WAIT = float(os.getenv("KLING_4_5_MAX_WAIT", "1800"))

_NONE_CHOICE = "(none)"
_ASPECT_RATIOS = ["16:9", "9:16", "1:1", "21:9"]
_REFERENCE_ASPECT_RATIOS = ["auto"] + _ASPECT_RATIOS
_RESOLUTIONS = ["720p", "1080p", "4k"]
_DYNAMIC_RANGES = ["sdr", "hdr"]
_DURATIONS = list(range(3, 31))
_VIDEO_EXTS = (".mp4", ".mov", ".webm", ".mkv", ".avi", ".m4v")


def _input_directory() -> Optional[str]:
    try:
        import folder_paths

        return folder_paths.get_input_directory()
    except Exception:
        return None


def _list_input_files(extensions: Iterable[str]):
    """Return ComfyUI input files suitable for a dropdown widget."""
    input_dir = _input_directory()
    if not input_dir or not os.path.isdir(input_dir):
        return [_NONE_CHOICE]
    try:
        names = [
            name
            for name in os.listdir(input_dir)
            if os.path.isfile(os.path.join(input_dir, name))
            and name.lower().endswith(tuple(extensions))
        ]
    except OSError:
        return [_NONE_CHOICE]
    return [_NONE_CHOICE] + sorted(names)


def _load_api_key(api_key_input: str = "") -> str:
    """Resolve a key from the node, environment, or Muapi CLI config."""
    if api_key_input and str(api_key_input).strip():
        return str(api_key_input).strip()

    for env_name in ("MUAPI_API_KEY", "KLING_4_5_API_KEY"):
        value = os.getenv(env_name, "").strip()
        if value:
            return value

    config_path = os.path.expanduser("~/.muapi/config.json")
    if os.path.isfile(config_path):
        try:
            with open(config_path, "r", encoding="utf-8") as handle:
                config = json.load(handle)
            value = config.get("api_key") or config.get("MUAPI_API_KEY") or ""
            if str(value).strip():
                return str(value).strip()
        except (OSError, ValueError, TypeError):
            pass

    raise RuntimeError(
        "No Muapi key found. Paste one into the API Key node, set MUAPI_API_KEY, "
        "or run `muapi auth configure --api-key YOUR_KEY`."
    )


def _endpoint(kind: str) -> str:
    """Build "<prefix>-<kind>" from KLING_MODEL (read at call time)."""
    prefix = os.getenv("KLING_MODEL", MODEL_PREFIX).strip() or "kling-4.0"
    return f"{prefix}-{kind}"


def _api_url(endpoint: str) -> str:
    return f"{BASE_URL.rstrip('/')}/{endpoint.lstrip('/')}"


def _check_response(response: requests.Response) -> None:
    if response.status_code == 401:
        raise RuntimeError("Muapi authentication failed. Check the API key.")
    if response.status_code == 402:
        raise RuntimeError("Muapi rejected the request because the account lacks credits.")
    if response.status_code == 429:
        raise RuntimeError("Muapi rate limit reached. Retry the workflow later.")
    if response.ok:
        return

    try:
        detail = response.json()
    except ValueError:
        detail = response.text[:500]
    raise RuntimeError(f"Muapi HTTP {response.status_code}: {detail}")


def _submit(api_key: str, endpoint: str, payload: Dict[str, Any]) -> str:
    try:
        response = requests.post(
            _api_url(endpoint),
            headers={"x-api-key": api_key, "Content-Type": "application/json"},
            json=payload,
            timeout=120,
        )
    except requests.RequestException as exc:
        raise RuntimeError(f"Could not submit the Muapi request: {exc}") from exc

    _check_response(response)
    try:
        data = response.json()
    except ValueError as exc:
        raise RuntimeError("Muapi returned a non-JSON submission response.") from exc

    request_id = data.get("request_id") or data.get("id")
    if not request_id:
        raise RuntimeError(f"Muapi submission did not include request_id: {data}")
    return str(request_id)


def _poll(api_key: str, request_id: str) -> Dict[str, Any]:
    deadline = time.monotonic() + MAX_WAIT
    while time.monotonic() < deadline:
        try:
            response = requests.get(
                _api_url(f"predictions/{request_id}/result"),
                headers={"x-api-key": api_key},
                timeout=60,
            )
        except requests.RequestException as exc:
            raise RuntimeError(f"Could not poll Muapi request {request_id}: {exc}") from exc

        _check_response(response)
        try:
            data = response.json()
        except ValueError as exc:
            raise RuntimeError("Muapi returned a non-JSON polling response.") from exc

        status = str(data.get("status", "")).strip().lower()
        print(f"[Kling] {status or 'unknown'} — {request_id}")
        if status in {"completed", "complete", "succeeded", "success", "done"}:
            return data
        if status in {"failed", "failure", "error", "cancelled", "canceled"}:
            error = data.get("error") or data.get("message") or data
            raise RuntimeError(f"Kling generation failed: {error}")

        # Some Muapi-compatible responses omit status when the output is
        # already present. Accept that shape without weakening failure checks.
        if any(_output_value(data.get(key)) for key in ("video", "video_url", "outputs", "output")):
            return data
        time.sleep(POLL_INTERVAL)

    raise RuntimeError(f"Timed out waiting for Kling request {request_id}.")


def _output_value(value: Any) -> Optional[str]:
    """Find the first HTTP media URL in a nested API response value."""
    if isinstance(value, str):
        value = value.strip()
        if value.lower().startswith(("http://", "https://")):
            return value
        return None
    if isinstance(value, dict):
        for key in ("url", "video", "video_url", "image_url", "file_url", "output"):
            found = _output_value(value.get(key))
            if found:
                return found
        return None
    if isinstance(value, (list, tuple)):
        for item in value:
            found = _output_value(item)
            if found:
                return found
    return None


def _output_url(result: Dict[str, Any]) -> str:
    for key in ("video", "video_url", "outputs", "output", "url", "file_url"):
        found = _output_value(result.get(key))
        if found:
            return found
    raise RuntimeError(f"Muapi result did not contain a video URL: {result}")


def _first_frame(video_url: str):
    """Download the generated video and return its first frame as IMAGE."""
    temp_path = None
    try:
        import cv2

        response = requests.get(video_url, timeout=180, stream=True)
        response.raise_for_status()
        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as handle:
            temp_path = handle.name
            for chunk in response.iter_content(1024 * 32):
                if chunk:
                    handle.write(chunk)

        capture = cv2.VideoCapture(temp_path)
        ok, frame = capture.read()
        capture.release()
        if not ok:
            raise RuntimeError("the downloaded video had no readable first frame")
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
        return torch.from_numpy(rgb).unsqueeze(0)
    except Exception as exc:
        print(f"[Kling] Could not decode first frame: {exc}")
        return torch.zeros(1, 64, 64, 3)
    finally:
        if temp_path:
            try:
                os.remove(temp_path)
            except OSError:
                pass


def _image_bytes(image_tensor: Any) -> io.BytesIO:
    if image_tensor is None:
        raise ValueError("An image input is required.")
    tensor = image_tensor.detach() if hasattr(image_tensor, "detach") else image_tensor
    if getattr(tensor, "dim", lambda: 0)() == 4:
        tensor = tensor[0]
    array = tensor.cpu().numpy() if hasattr(tensor, "cpu") else np.asarray(tensor)
    if array.ndim != 3:
        raise ValueError("Expected a ComfyUI IMAGE tensor with shape [H, W, C].")
    array = array.astype(np.float32)
    if array.size and float(np.max(array)) > 1.0:
        array /= 255.0
    if array.shape[-1] == 1:
        array = np.repeat(array, 3, axis=-1)
    if array.shape[-1] < 3:
        raise ValueError("The image input must have at least one color channel.")
    array = np.clip(array[..., :3], 0.0, 1.0)
    buffer = io.BytesIO()
    Image.fromarray((array * 255.0).round().astype(np.uint8), "RGB").save(
        buffer, format="JPEG", quality=95
    )
    buffer.seek(0)
    return buffer


def _upload_file(api_key: str, filename: str, content: Any, mime: str, kind: str) -> str:
    try:
        response = requests.post(
            _api_url("upload_file"),
            headers={"x-api-key": api_key},
            files={"file": (filename, content, mime)},
            timeout=600,
        )
    except requests.RequestException as exc:
        raise RuntimeError(f"Could not upload {kind} to Muapi: {exc}") from exc
    _check_response(response)
    try:
        data = response.json()
    except ValueError as exc:
        raise RuntimeError(f"Muapi returned a non-JSON {kind} upload response.") from exc
    url = _output_value(data)
    if not url:
        raise RuntimeError(f"Muapi {kind} upload did not return a URL: {data}")
    return url


def _upload_image(api_key: str, image_tensor: Any) -> str:
    return _upload_file(api_key, "image.jpg", _image_bytes(image_tensor), "image/jpeg", "image")


def _resolve_media_ref(api_key: str, reference: Any, kind: str) -> Optional[str]:
    """Resolve a URL or local ComfyUI/input path to a remote URL."""
    if not reference or not str(reference).strip() or str(reference).strip() == _NONE_CHOICE:
        return None
    reference = str(reference).strip().strip('"').strip("'")
    if reference.lower().startswith(("http://", "https://")):
        return reference

    path = pathlib.Path(os.path.expanduser(reference))
    if not path.is_file():
        input_dir = _input_directory()
        if input_dir:
            candidate = pathlib.Path(input_dir) / reference
            if candidate.is_file():
                path = candidate
    if not path.is_file():
        raise RuntimeError(
            f"{kind.title()} reference not found: {reference!r}. Use an http(s) URL, "
            "an absolute path, or a file in ComfyUI/input."
        )

    mime = mimetypes.guess_type(path.name)[0]
    if not mime:
        mime = {"image": "image/jpeg", "video": "video/mp4", "audio": "audio/mpeg"}.get(
            kind, "application/octet-stream"
        )
    try:
        with path.open("rb") as handle:
            return _upload_file(api_key, path.name, handle, mime, kind)
    except OSError as exc:
        raise RuntimeError(f"Could not read {kind} reference {path}: {exc}") from exc


def _generation_inputs(aspect_ratios=None):
    required = {
        "prompt": (
            "STRING",
            {
                "multiline": True,
                "default": "A cinematic tracking shot with natural motion and detailed lighting",
            },
        )
    }
    if aspect_ratios:
        required["aspect_ratio"] = (aspect_ratios, {"default": aspect_ratios[0]})
    required.update(
        {
            "resolution": (_RESOLUTIONS, {"default": "720p"}),
            "dynamic_range": (_DYNAMIC_RANGES, {"default": "sdr", "tooltip": "HDR is available at 1080p and 4k and adds a per-second surcharge."}),
            "duration": (_DURATIONS, {"default": 5}),
        }
    )
    return required


def _reference_inputs():
    optional = {
        "api_key": (
            "STRING",
            {
                "multiline": False,
                "default": "",
                "tooltip": "Optional when MUAPI_API_KEY or the Muapi CLI config is set.",
            },
        )
    }
    for index in range(1, 6):
        optional[f"image_{index}"] = ("IMAGE",)
        optional[f"image_url_{index}"] = (
            "STRING",
            {"multiline": False, "default": "", "tooltip": "Remote URL or local path; used when the IMAGE slot is empty."},
        )
    video_choices = _list_input_files(_VIDEO_EXTS)
    for index in range(1, 4):
        optional[f"video_file_{index}"] = (video_choices, {"default": _NONE_CHOICE})
        optional[f"video_url_{index}"] = (
            "STRING",
            {"multiline": False, "default": "", "tooltip": "Remote URL or local path; overrides the file dropdown."},
        )
    optional["keep_original_sound"] = ("BOOLEAN", {"default": False, "tooltip": "Keep the audio of the reference videos."})
    return optional


class _Kling45GenerationNode:
    def _complete(self, api_key: str, endpoint: str, payload: Dict[str, Any], label: str):
        print(f"[{label}] Submitting to {endpoint}...")
        request_id = _submit(api_key, endpoint, payload)
        result = _poll(api_key, request_id)
        video_url = _output_url(result)
        print(f"[{label}] Done — request_id={request_id}")
        return video_url, _first_frame(video_url), request_id


class Kling45ApiKey:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "api_key": (
                    "STRING",
                    {
                        "multiline": False,
                        "default": "",
                        "tooltip": "Muapi key. Get one at muapi.ai → Dashboard → API Keys.",
                    },
                )
            }
        }

    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("api_key",)
    FUNCTION = "run"
    CATEGORY = "🎬 Kling Video"

    def run(self, api_key):
        return (_load_api_key(api_key),)


class Kling45TextToVideo(_Kling45GenerationNode):
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": _generation_inputs(_ASPECT_RATIOS),
            "optional": {"api_key": ("STRING", {"multiline": False, "default": ""})},
        }

    RETURN_TYPES = ("STRING", "IMAGE", "STRING")
    RETURN_NAMES = ("video_url", "first_frame", "request_id")
    FUNCTION = "run"
    CATEGORY = "🎬 Kling Video"

    def run(self, prompt, aspect_ratio, resolution, dynamic_range, duration, api_key=""):
        payload = {
            "prompt": prompt.strip(),
            "aspect_ratio": aspect_ratio,
            "resolution": resolution,
            "dynamic_range": dynamic_range,
            "duration": int(duration),
        }
        return self._complete(
            _load_api_key(api_key),
            _endpoint("text-to-video"),
            payload,
            "Kling T2V",
        )


class Kling45KeyframeToVideo(_Kling45GenerationNode):
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": _generation_inputs(),
            "optional": {
                "api_key": ("STRING", {"multiline": False, "default": ""}),
                "image": ("IMAGE",),
                "image_url": (
                    "STRING",
                    {
                        "multiline": False,
                        "default": "",
                        "tooltip": "First frame: remote URL or local path; used when IMAGE is not connected.",
                    },
                ),
                "last_image": ("IMAGE",),
                "last_image_url": (
                    "STRING",
                    {
                        "multiline": False,
                        "default": "",
                        "tooltip": "Optional last frame: remote URL or local path; used when last_image is not connected.",
                    },
                ),
            },
        }

    RETURN_TYPES = ("STRING", "IMAGE", "STRING")
    RETURN_NAMES = ("video_url", "first_frame", "request_id")
    FUNCTION = "run"
    CATEGORY = "🎬 Kling Video"

    def run(self, prompt, resolution, dynamic_range, duration, api_key="", image=None, image_url="",
            last_image=None, last_image_url=""):
        key = _load_api_key(api_key)
        if image is not None:
            source_url = _upload_image(key, image)
        else:
            source_url = _resolve_media_ref(key, image_url, "image")
        if not source_url:
            raise ValueError(
                "Connect an IMAGE or provide image_url to the Kling Keyframe-to-Video node."
            )

        payload = {
            "prompt": prompt.strip(),
            "image_url": source_url,
            "resolution": resolution,
            "dynamic_range": dynamic_range,
            "duration": int(duration),
        }
        if last_image is not None:
            payload["last_image"] = _upload_image(key, last_image)
        else:
            end_url = _resolve_media_ref(key, last_image_url, "image")
            if end_url:
                payload["last_image"] = end_url
        return self._complete(
            key,
            _endpoint("keyframe-to-video"),
            payload,
            "Kling Keyframe",
        )


class Kling45ReferenceToVideo(_Kling45GenerationNode):
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": _generation_inputs(_REFERENCE_ASPECT_RATIOS),
            "optional": _reference_inputs(),
        }

    RETURN_TYPES = ("STRING", "IMAGE", "STRING")
    RETURN_NAMES = ("video_url", "first_frame", "request_id")
    FUNCTION = "run"
    CATEGORY = "🎬 Kling Video"

    def run(self, prompt, aspect_ratio, resolution, dynamic_range, duration, api_key="", **kwargs):
        key = _load_api_key(api_key)
        reference_images = []
        for index in range(1, 6):
            image = kwargs.get(f"image_{index}")
            if image is not None:
                print(f"[Kling R2V] Uploading reference image {index}...")
                reference_images.append(_upload_image(key, image))
            else:
                image_url = _resolve_media_ref(
                    key, kwargs.get(f"image_url_{index}", ""), "image"
                )
                if image_url:
                    reference_images.append(image_url)

        reference_videos = []
        for index in range(1, 4):
            url_override = kwargs.get(f"video_url_{index}", "")
            selected_file = kwargs.get(f"video_file_{index}") or _NONE_CHOICE
            reference = url_override if str(url_override).strip() else selected_file
            resolved = _resolve_media_ref(key, reference, "video")
            if resolved:
                reference_videos.append(resolved)

        if not reference_images and not reference_videos:
            raise ValueError(
                "Connect at least one reference IMAGE or provide at least one reference video."
            )

        payload = {
            "prompt": prompt.strip(),
            "aspect_ratio": aspect_ratio,
            "resolution": resolution,
            "dynamic_range": dynamic_range,
            "duration": int(duration),
        }
        if reference_images:
            payload["images_list"] = reference_images
        if reference_videos:
            payload["videos_list"] = reference_videos
            payload["keep_original_sound"] = bool(kwargs.get("keep_original_sound", False))
        print(
            "[Kling R2V] Submitting "
            f"({len(reference_images)} image(s), {len(reference_videos)} video(s))..."
        )
        return self._complete(
            key,
            _endpoint("reference-to-video"),
            payload,
            "Kling R2V",
        )


_KLING_45_ASPECT_RATIOS = ["auto", "16:9", "9:16", "1:1", "4:3", "3:4", "21:9"]
_KLING_45_RESOLUTIONS = ["1080p", "480p"]
_KLING_45_DURATIONS = list(range(3, 46))


def _kling_45_inputs(aspect_ratios=None):
    required = {
        "prompt": (
            "STRING",
            {"multiline": True, "default": "A cinematic tracking shot with natural motion and detailed lighting"},
        ),
        "resolution": (
            _KLING_45_RESOLUTIONS,
            {"default": "1080p", "tooltip": "1080p is $0.246/s. 480p is a cheaper Draft Mode ($0.066/s) that can be converted with the Draft-to-Video node within 7 days."},
        ),
        "duration": (_KLING_45_DURATIONS, {"default": 10}),
    }
    if aspect_ratios:
        required["aspect_ratio"] = (aspect_ratios, {"default": "16:9"})
    return required


class Kling45PreviewTextToVideo(_Kling45GenerationNode):
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": _kling_45_inputs(_KLING_45_ASPECT_RATIOS),
            "optional": {"api_key": ("STRING", {"multiline": False, "default": ""})},
        }

    RETURN_TYPES = ("STRING", "IMAGE", "STRING")
    RETURN_NAMES = ("video_url", "first_frame", "request_id")
    FUNCTION = "run"
    CATEGORY = "🎬 Kling Video"

    def run(self, prompt, resolution, duration, aspect_ratio, api_key=""):
        payload = {
            "prompt": prompt.strip(),
            "duration": int(duration),
            "resolution": resolution,
            "aspect_ratio": aspect_ratio,
        }
        return self._complete(_load_api_key(api_key), "kling-4.5-text-to-video", payload, "Kling 4.5 T2V")


class Kling45PreviewImageToVideo(_Kling45GenerationNode):
    @classmethod
    def INPUT_TYPES(cls):
        url_tip = "Remote URL or local path; used when the IMAGE input is not connected."
        return {
            "required": {
                "resolution": _kling_45_inputs()["resolution"],
                "duration": _kling_45_inputs()["duration"],
            },
            "optional": {
                "api_key": ("STRING", {"multiline": False, "default": ""}),
                "prompt": ("STRING", {"multiline": True, "default": "", "tooltip": "Optional. @image_1 is the start frame, @image_2 the end frame."}),
                "start_image": ("IMAGE",),
                "start_image_url": ("STRING", {"multiline": False, "default": "", "tooltip": url_tip}),
                "end_image": ("IMAGE",),
                "end_image_url": ("STRING", {"multiline": False, "default": "", "tooltip": url_tip}),
            },
        }

    RETURN_TYPES = ("STRING", "IMAGE", "STRING")
    RETURN_NAMES = ("video_url", "first_frame", "request_id")
    FUNCTION = "run"
    CATEGORY = "🎬 Kling Video"

    def run(self, resolution, duration, api_key="", prompt="", start_image=None, start_image_url="",
            end_image=None, end_image_url=""):
        key = _load_api_key(api_key)
        start = _upload_image(key, start_image) if start_image is not None else _resolve_media_ref(key, start_image_url, "image")
        end = _upload_image(key, end_image) if end_image is not None else _resolve_media_ref(key, end_image_url, "image")
        if not start:
            raise ValueError("Connect a start IMAGE or provide start_image_url (the end image is optional).")
        payload = {"duration": int(duration), "resolution": resolution}
        if prompt and prompt.strip():
            payload["prompt"] = prompt.strip()
        payload["start_image_url"] = start
        if end:
            payload["end_image_url"] = end
        return self._complete(key, "kling-4.5-image-to-video", payload, "Kling 4.5 I2V")


class Kling45PreviewReferenceToVideo(_Kling45GenerationNode):
    @classmethod
    def INPUT_TYPES(cls):
        required = _kling_45_inputs(_KLING_45_ASPECT_RATIOS)
        required["aspect_ratio"] = (_KLING_45_ASPECT_RATIOS, {"default": "auto"})
        optional = {"api_key": ("STRING", {"multiline": False, "default": ""})}
        for index in range(1, 10):
            optional[f"image_{index}"] = ("IMAGE",)
            optional[f"image_url_{index}"] = (
                "STRING",
                {"multiline": False, "default": "", "tooltip": "Remote URL or local path; used when the IMAGE slot is empty."},
            )
        return {"required": required, "optional": optional}

    RETURN_TYPES = ("STRING", "IMAGE", "STRING")
    RETURN_NAMES = ("video_url", "first_frame", "request_id")
    FUNCTION = "run"
    CATEGORY = "🎬 Kling Video"

    def run(self, prompt, resolution, duration, aspect_ratio, api_key="", **kwargs):
        key = _load_api_key(api_key)
        images = []
        for index in range(1, 10):
            image = kwargs.get(f"image_{index}")
            url = _upload_image(key, image) if image is not None else _resolve_media_ref(key, kwargs.get(f"image_url_{index}", ""), "image")
            if url:
                images.append(url)
        if not images:
            raise ValueError("Connect at least one reference IMAGE or provide an image URL.")
        payload = {
            "prompt": prompt.strip(),
            "images_list": images,
            "duration": int(duration),
            "resolution": resolution,
            "aspect_ratio": aspect_ratio,
        }
        return self._complete(key, "kling-4.5-reference-to-video", payload, "Kling 4.5 R2V")


class Kling45PreviewDraftToVideo(_Kling45GenerationNode):
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "draft_request_id": (
                    "STRING",
                    {"multiline": False, "default": "", "tooltip": "request_id of a completed 480p Kling 4.5 draft from your account (under 7 days old). Billed $0.246 per second of the draft."},
                ),
            },
            "optional": {"api_key": ("STRING", {"multiline": False, "default": ""})},
        }

    RETURN_TYPES = ("STRING", "IMAGE", "STRING")
    RETURN_NAMES = ("video_url", "first_frame", "request_id")
    FUNCTION = "run"
    CATEGORY = "🎬 Kling Video"

    def run(self, draft_request_id, api_key=""):
        if not draft_request_id or not draft_request_id.strip():
            raise ValueError("Provide the request_id of a completed 480p Kling 4.5 draft.")
        return self._complete(
            _load_api_key(api_key), "kling-4.5-draft-to-video",
            {"request_id": draft_request_id.strip()}, "Kling 4.5 Draft",
        )


NODE_CLASS_MAPPINGS = {
    "Kling45ApiKey": Kling45ApiKey,
    "Kling45PreviewTextToVideo": Kling45PreviewTextToVideo,
    "Kling45PreviewImageToVideo": Kling45PreviewImageToVideo,
    "Kling45PreviewReferenceToVideo": Kling45PreviewReferenceToVideo,
    "Kling45PreviewDraftToVideo": Kling45PreviewDraftToVideo,
    "Kling45TextToVideo": Kling45TextToVideo,
    "Kling45KeyframeToVideo": Kling45KeyframeToVideo,
    "Kling45ReferenceToVideo": Kling45ReferenceToVideo,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "Kling45ApiKey": "🔑 Kling Video API Key",
    "Kling45PreviewTextToVideo": "🎬 Kling 4.5 Preview Text-to-Video",
    "Kling45PreviewImageToVideo": "🎬 Kling 4.5 Preview Image-to-Video",
    "Kling45PreviewReferenceToVideo": "🎬 Kling 4.5 Preview Reference-to-Video",
    "Kling45PreviewDraftToVideo": "🎬 Kling 4.5 Preview Draft-to-Video (480p → 1080p)",
    "Kling45TextToVideo": "🎬 Kling 4.0 Text-to-Video",
    "Kling45KeyframeToVideo": "🎬 Kling 4.0 Keyframe-to-Video",
    "Kling45ReferenceToVideo": "🎬 Kling 4.0 Reference-to-Video",
}
