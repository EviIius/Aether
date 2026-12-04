# Security policy

Aether is a personal project that runs on one Mac and is reached over Tailscale. It is not offered as a hosted service.

## Reporting a vulnerability

Please report security problems privately through GitHub: open the repository's **Security** tab and choose **Report a vulnerability**. Don't open a public issue for anything that could put someone's data at risk.

Useful details: what you found, how to reproduce it, and what an attacker could do with it. You'll get a reply as soon as it's been looked at.

## Scope

- The FastAPI server in `server/` and the web app in `web/`.
- The image worker in `image_worker/` and the transcription engine in `transcribe/`.
- Deployment scripts in `scripts/`.

Out of scope: vulnerabilities in Ollama, Tailscale, model weights or other third-party software, which should go to their maintainers.
