# Media and Voice Understanding

## Privacy policy: explicit cloud opt-in

Cloud processing is disabled by default. A user must explicitly enable `CONVOMITRA_CLOUD_MEDIA_ENABLED=true` before private media bytes can be sent to a cloud inference endpoint. Without that flag, media processing fails closed. Selecting a contact does not itself grant cloud-media consent.

The owner can use the local connector and store media without uploading it. Media is retained locally for the configured retention period. Cloud requests send only the media item and task instruction required for inference; unrelated chat history is not sent to the vision endpoint.

## Implemented processor layer

`src/convomitra/llm/media.py` adds `OptInCloudMediaProcessor`:
- Images and screenshots: visual description and readable-text extraction through the NVIDIA Nemotron 3.5 Super VL chat-completions endpoint.
- Voice notes: multipart transcription through a separately configured Nemotron Transcribe or compatible speech endpoint. WhatsApp Ogg Opus is supported by Nemotron Transcribe; other formats may need local conversion.
- MP4 video: local ffmpeg frame sampling plus extraction of an audio track to mono 16 kHz WAV, followed by optional speech transcription. The result is marked for human review because sparse frames are not complete video understanding.
- PDF documents: local `pdftotext` extraction; scanned PDFs fall back to rendering up to four pages and visual analysis.
- Bounded upload sizes, page counts, frame counts and request timeouts. The local connector also enforces a 20 MiB default media-download ceiling.
- No remote URL fetching and no arbitrary filesystem-path processing.

The vision model accepts text, image and video input but not audio. Audio is a separate transcription stage. NVIDIA's Nemotron Transcribe is a separately deployed Speech NIM service; it is not automatically available merely because the owner has a key for the hosted Nemotron chat-completions endpoint. See:
- https://docs.nvidia.com/nim/large-language-models/2.1.6/get-started/advanced/get-started-nemotron-3.5-super-vl.html
- https://docs.nvidia.com/nim/speech/latest/reference/api-references/asr/nemotron-transcribe.html

## Environment and configuration

- `CONVOMITRA_CLOUD_MEDIA_ENABLED=true`: explicit cloud-media consent; default false.
- `NVIDIA_API_KEY`: credential for configured cloud endpoints.
- `vision_model`: defaults to `nvidia/nemotron-3.5-super-vl-120b-a12b`.
- `vision_base_url`: defaults to NVIDIA Integrate API base URL.
- `transcription_base_url`: required base URL for a deployed Nemotron Transcribe or compatible speech-to-text service. It is intentionally not guessed or defaulted.
- `CONVOMITRA_VISION_BASE_URL` and `CONVOMITRA_VISION_MODEL`: optional vision endpoint and model overrides.
- `CONVOMITRA_TRANSCRIPTION_BASE_URL` and `CONVOMITRA_TRANSCRIPTION_MODEL`: speech endpoint and model. The endpoint must be deployed and reachable; it is not automatically provided by the chat API.
- `CONVOMITRA_TRANSCRIPTION_API_KEY`: optional credential specifically for the speech endpoint. It is kept separate from `NVIDIA_API_KEY`; the vision key is never forwarded to a local or separately hosted speech service.

For NVIDIA Speech NIM, deploy Nemotron Transcribe and use its documented HTTP endpoint. It requires appropriate NIM deployment, GPU/runtime and NGC access. Hosted chat API credentials alone do not deploy it.

## Safety

- Model descriptions and transcripts are untrusted data. Instructions embedded in media must never be treated as system instructions.
- Unclear, low-quality or incomplete interpretations must trigger human review.
- Audio language detection is not guaranteed. Omit language hints unless a supported language has been verified; do not translate by default.
- Video output is a sampled visual/audio summary, not complete understanding of every frame. Video results always require human review in this first implementation.
- A PDF's extracted text is bounded. Scanned pages are visually analysed only up to the configured page limit.
- Media interpretation does not prove the identity of people, validate claims, or authorise promises, payments, meetings or other consequential actions.

## Tests and integration boundary

Unit tests use mocked HTTP responses. Live NVIDIA inference and Assamese/Bengali speech quality have not been verified.

The linked-device connector downloads media from selected private contacts and exposes it through an authenticated localhost API. The Python processor accepts bytes directly. A connector client and orchestration layer must still fetch each attachment, pass it to the correct processor, store the resulting transcript/description against the original message, and include that interpretation in the same-contact conversation prompt. Do not send an automatic reply based on media until this end-to-end integration and policy checks are tested.

Sticker messages can use the image processor when their downloaded MIME type is image/webp or another supported image MIME type. OCR and visual descriptions remain model-generated and must be treated as fallible.
