# Kling 4.5 ComfyUI (Kling 4.5 API nodes; preview watch, works today on Kling 4.0)

> **Status: Kling 4.5 Preview is in early access at Kling AI and is not yet available on Muapi.** Kling AI has opened early access to Kling 4.5 Preview, but [Muapi](https://muapi.ai) has **no Kling 4.5 endpoint**. This repo invents no Kling 4.5 specs. The nodes work **today** against the live **Kling 4.0** endpoints, and the model slug prefix is configurable so they can be pointed at a Kling 4.5 slug if and when Muapi publishes one. Track the keyword at [muapi.ai/kling-4.5](https://muapi.ai/kling-4.5); see the live model at [muapi.ai/kling-4](https://muapi.ai/kling-4).

ComfyUI custom nodes for Kling video generation through Muapi. Add one API Key node, connect it to a generation node, then connect `video_url` to Save Video and `first_frame` to ComfyUI's Preview Image node.

## Related Projects

- [Kling-4.5-API](https://github.com/Anil-matcha/Kling-4.5-API): Python client for the same Kling 4.0 endpoints (Kling 4.5 preview watch).
- [Kling-4.0-Flash-API](https://github.com/Anil-matcha/Kling-4.0-Flash-API): Python SDK and examples for Kling 4.0 and Kling 4.0 Flash.
- [kling-4.5-mcp](https://github.com/Anil-matcha/kling-4.5-mcp) and [n8n-nodes-kling-45](https://github.com/Anil-matcha/n8n-nodes-kling-45): sibling MCP server and n8n nodes.
- [Open-Generative-AI](https://github.com/Anil-matcha/Open-Generative-AI): open-source studio and model hub for generative image and video.

## Model slug configuration

Endpoints are built as `<prefix>-text-to-video`, `<prefix>-keyframe-to-video`, and `<prefix>-reference-to-video`, where `<prefix>` comes from the `KLING_MODEL` environment variable (default `kling-4.0`).

```bash
export KLING_MODEL="kling-4.0"   # default, live today
```

Setting `KLING_MODEL=kling-4.5` would produce `kling-4.5-text-to-video` and so on, but **that slug naming is an unverified assumption** about how Muapi might name a Kling 4.5 model once it is published. Until then such requests will fail. Keep the default.

## Included nodes

| Node | What it does |
| --- | --- |
| Kling Video API Key | Stores one Muapi API key for the workflow. |
| Kling Text-to-Video (4.0 live, 4.5-ready) | Generates a 720p/1080p/4K clip from a text prompt. |
| Kling Keyframe-to-Video (4.0 live, 4.5-ready) | Animates a first frame (ComfyUI image or URL), optionally ending on a last frame. |
| Kling Reference-to-Video (4.0 live, 4.5-ready) | Uses reference images and videos to guide a clip. |
| Kling Save Video | Downloads a generated URL to `ComfyUI/output` and returns decoded frames. |

## Installation

Copy this directory into `ComfyUI/custom_nodes/kling-4.5-comfyui`, then install the Python dependencies in the same environment ComfyUI uses:

```bash
pip install -r ComfyUI/custom_nodes/kling-4.5-comfyui/requirements.txt
```

Restart ComfyUI. The example workflows can be loaded with **File → Load**:

- `Kling45_T2V_Example.json`
- `Kling45_KeyframeToVideo_Example.json`
- `Kling45_ReferenceToVideo_Example.json`

## API key

Create a key at [muapi.ai/access-keys](https://muapi.ai/access-keys), paste it into the **Kling Video API Key** node, or leave the node field empty and configure one of these:

```bash
export MUAPI_API_KEY="your_muapi_key"
```

or the Muapi CLI:

```bash
muapi auth configure --api-key YOUR_KEY
```

The nodes also read `~/.muapi/config.json` when it contains an `api_key` field.

## Quick workflows

### Text-to-video

1. Add **Kling Video API Key**.
2. Add **Kling Text-to-Video**.
3. Choose an aspect ratio, resolution (`720p`, `1080p`, `4k`), SDR/HDR, and a duration from 3 to 30 seconds.
4. Connect `video_url` to **Kling Save Video**.
5. Connect `first_frame` to **Preview Image**.

### Keyframe-to-video

Connect **Load Image → image** on **Kling Keyframe-to-Video**. The node uploads the ComfyUI `IMAGE` tensor and sends the resulting URL as `image_url` (the first frame). Optionally connect `last_image` (or fill `last_image_url`) so the clip ends on a target frame. URL/path fields work when the source is already hosted or is a local file.

### Reference-to-video

The reference node provides five image slots and three video slots (the API accepts up to 10 images and 5 videos). Image slots accept a connected `IMAGE` or a URL/path field. Video slots accept a URL/path field or a file from `ComfyUI/input`; a URL/path overrides the dropdown. At least one image or video reference is required. Mention media in the prompt as `@image_1`, `@video_1`. Enable `keep_original_sound` to keep the reference videos' audio.

## API contract (Kling 4.0, live)

| Workflow | Endpoint (default prefix) |
| --- | --- |
| Text-to-video | `POST /api/v1/kling-4.0-text-to-video` |
| Keyframe-to-video | `POST /api/v1/kling-4.0-keyframe-to-video` |
| Reference-to-video | `POST /api/v1/kling-4.0-reference-to-video` |
| Poll task | `GET /api/v1/predictions/{request_id}/result` |
| Upload local media | `POST /api/v1/upload_file` |

Text-to-video exposes aspect ratios `16:9`, `9:16`, `1:1`, `21:9`; reference-to-video adds `auto`; keyframe-to-video follows the first frame. All nodes expose `720p`/`1080p`/`4k`, `sdr`/`hdr` (HDR at 1080p and 4k only, with a per-second surcharge) and integer durations from 3 through 30 seconds. These values reflect the Kling 4.0 contract only. Requests use the `x-api-key` header and are asynchronous: submit, poll, return the media URL plus a decoded first frame. See [muapi.ai/kling-4](https://muapi.ai/kling-4) for current pricing.

## Tests

```bash
python -m unittest
```

The contract tests need the PyTorch runtime bundled with ComfyUI and are skipped when `torch` is not installed.

## Requirements

Python 3.8+, `requests`, `Pillow`, `numpy`, and `opencv-python`. ComfyUI supplies PyTorch. For in-ComfyUI video playback, install [ComfyUI-VideoHelperSuite](https://github.com/Kosinkadink/ComfyUI-VideoHelperSuite).

## License

MIT
