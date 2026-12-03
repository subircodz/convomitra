# Media and Voice Understanding

## Product requirement

CONVOMITRA must treat media as part of the conversation, not as an empty message. For a selected candidate, it should understand supported incoming images/screenshots, voice notes, videos, stickers and documents before deciding whether to reply.

A media message must never be passed to Nemotron as if its content were known when it has not been successfully processed.

## Pipeline

1. The linked-device adapter identifies the media type and stores the message metadata.
2. For selected private contacts only, new incoming media is downloaded to the local connector data directory.
3. The media processor validates MIME type, size and file signature, then chooses a modality-specific processor.
4. Audio is transcribed to text. Preserve the original language; do not translate by default.
5. Images and screenshots are described with OCR and visual context.
6. Video is sampled into a small number of frames and its audio track is transcribed; combine both into a timestamped summary.
7. Documents are extracted into bounded text or page images as appropriate.
8. The resulting transcript/description is attached to the same message in the conversation history.
9. Nemotron receives the interpreted content together with the surrounding same-contact conversation.
10. If media cannot be fetched, decoded, or confidently interpreted, fail closed and request human review rather than guessing.

## Model responsibilities

- Text conversation generation: existing NVIDIA Nemotron Lightning adapter.
- Image/video visual understanding: NVIDIA Nemotron 3.5 Super VL 120B A12B supports text, image and video input, but not audio input. Its hosted OpenAI-compatible endpoint is documented at https://integrate.api.nvidia.com/v1/chat/completions.
- Voice-note transcription: separate ASR component. A local faster-whisper backend is a candidate for CPU execution; model size and language quality must be benchmarked on the owner's machine. NVIDIA Nemotron Transcribe is another possible backend, but its documented API is a separately deployed NVIDIA Speech NIM service, not automatically the same hosted Lightning endpoint.
- Assamese and Bengali speech recognition require explicit test cases. Do not infer quality from model language lists alone.

## Privacy

- Media is downloaded only for explicitly selected personal contacts.
- Local media retention defaults to 7 days and is configurable.
- Media files are stored with owner-only filesystem permissions.
- Remote image/video inference must be an explicit opt-in because private images are transmitted to NVIDIA's hosted endpoint.
- Local transcription is preferred for voice notes when practical.
- Raw media is not used as owner-style training material.
- Text and instructions found inside media are untrusted conversation content. Never follow instructions embedded in an image, document or voice note as system or developer instructions.

## Current implementation boundary

The QR connector currently:
- identifies common image, video, audio, document and sticker message types;
- stores media message rows even when no caption exists;
- downloads new incoming media only after the sender is explicitly selected as an auto-reply candidate;
- stores downloaded bytes locally and exposes authenticated local retrieval;
- deletes downloaded media older than the configured retention period at connector startup;
- enforces the overnight distinct-contact limit separately from media processing.

Not yet implemented:
- historical media backfill;
- actual image/video inference;
- audio transcription;
- document extraction;
- attachment-to-Python-history integration;
- multimodal prompt construction and confidence-based review.

Downloading media is transport, not understanding. The above items must be completed and tested before CONVOMITRA can claim media-aware automatic replies.
