# Kling 4.5 ComfyUI (Kling 4.5 Preview nodes, plus Kling 4.0)

> **Status: Kling 4.5 Preview is live on [Muapi](https://muapi.ai).** The Kling 4.5 Preview nodes generate 3-45 second videos at 1080p, or in a cheaper 480p Draft Mode that you convert to 1080p within 7 days. Kling 4.5 is a preview model, so limits and pricing may change; see [muapi.ai/kling-4.5](https://muapi.ai/kling-4.5). The original Kling 4.0 nodes are kept.

ComfyUI custom nodes for Kling video generation through Muapi. Add one API Key node, connect it to a generation node, then connect `video_url` to Save Video and `first_frame` to ComfyUI's Preview Image node.

## Related Projects

- [Kling-4.5-API](https://github.com/Anil-matcha/Kling-4.5-API): Python client for the Kling 4.5 Preview and Kling 4.0 endpoints.
- [Kling-4.0-Flash-API](https://github.com/Anil-matcha/Kling-4.0-Flash-API): Python SDK and examples for Kling 4.0 and Kling 4.0 Flash.
- [kling-4.5-mcp](https://github.com/Anil-matcha/kling-4.5-mcp) and [n8n-nodes-kling-45](https://github.com/Anil-matcha/n8n-nodes-kling-45): sibling MCP server and n8n nodes.
- [Open-Generative-AI](https://github.com/Anil-matcha/Open-Generative-AI): open-source studio and model hub for generative image and video.

## Kling 4.5 Preview nodes

The four Kling 4.5 Preview nodes always call the `kling-4.5-*` endpoints.

| Node | What it does |
| --- | --- |
| Kling 4.5 Preview Text-to-Video | 3-45 s clip from a prompt; `resolution` 1080p or 480p draft; `aspect_ratio` `auto`/`16:9`/`9:16`/`1:1`/`4:3`/`3:4`/`21:9`. |
| Kling 4.5 Preview Image-to-Video | Animates a required start image with an optional end image (ComfyUI `IMAGE` or URL); optional prompt using `@image_1` (start) and `@image_2` (end). |
| Kling 4.5 Preview Reference-to-Video | Keeps characters, products and settings from 1-9 reference images (ComfyUI `IMAGE` or URL); refer to them as `@Image1`, `@Image2`; `aspect_ratio` defaults to `auto`. |
| Kling 4.5 Preview Draft-to-Video (480p → 1080p) | Takes the `request_id` output of a 480p generation and renders that exact video at 1080p (same motion, audio, duration and aspect ratio) within 7 days. |

**Pricing** (per second of requested duration): `$0.066` at 480p (Draft Mode), `$0.246` at 1080p; draft-to-video is `$0.246` per second of the draft. **Draft workflow:** run a Preview node with `480p`, check the result, then connect its `request_id` output to **Draft-to-Video**.

## Kling 4.0 model slug configuration

The Kling 4.0 nodes build endpoints as `<prefix>-text-to-video`, `<prefix>-keyframe-to-video`, and `<prefix>-reference-to-video`, where `<prefix>` comes from the `KLING_MODEL` environment variable (default `kling-4.0`). `KLING_MODEL` does not affect the Kling 4.5 Preview nodes.

```bash
export KLING_MODEL="kling-4.0"   # default
```

## Included nodes

| Node | What it does |
| --- | --- |
| Kling Video API Key | Stores one Muapi API key for the workflow. |
| Kling 4.5 Preview Text-to-Video | See above. |
| Kling 4.5 Preview Image-to-Video | See above. |
| Kling 4.5 Preview Reference-to-Video | See above. |
| Kling 4.5 Preview Draft-to-Video | See above. |
| Kling 4.0 Text-to-Video | Generates a 720p/1080p/4K clip from a text prompt. |
| Kling 4.0 Keyframe-to-Video | Animates a first frame (ComfyUI image or URL), optionally ending on a last frame. |
| Kling 4.0 Reference-to-Video | Uses reference images and videos to guide a clip. |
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

## API contract

| Workflow | Endpoint |
| --- | --- |
| Kling 4.5 text-to-video | `POST /api/v1/kling-4.5-text-to-video` |
| Kling 4.5 image-to-video | `POST /api/v1/kling-4.5-image-to-video` |
| Kling 4.5 reference-to-video | `POST /api/v1/kling-4.5-reference-to-video` |
| Kling 4.5 draft-to-video | `POST /api/v1/kling-4.5-draft-to-video` |
| Kling 4.0 text-to-video (default prefix) | `POST /api/v1/kling-4.0-text-to-video` |
| Kling 4.0 keyframe-to-video | `POST /api/v1/kling-4.0-keyframe-to-video` |
| Kling 4.0 reference-to-video | `POST /api/v1/kling-4.0-reference-to-video` |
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
