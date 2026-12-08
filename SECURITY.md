# Security and privacy

Anime Study is a local, single-user application, not a hardened public service.
Keep its default loopback binding. For remote access use a trusted VPN or an
HTTPS reverse proxy and set the application's web password. Do not expose an
unauthenticated instance directly to the Internet.

## Report a vulnerability

Use this repository's **Security → Report a vulnerability** feature when enabled.
If unavailable, open an issue requesting a private contact without including the
exploit, credentials, media, personal paths, or raw job logs. Maintainers will
arrange a private channel. There is no guaranteed response time.

## What is local and what leaves your machine

- Video decoding, OCR, Whisper speech recognition, layout and encoding are local.
- Codex/Claude receive selected dialogue, nearby context, English subtitle text
  and the requested annotation structure. For a limited number of uncertain
  captions, full video frames may be sent to the selected provider.
- Provider processing follows your account's terms/settings; local processing
  does not make the entire pipeline private or offline.
- Startup downloads the speech model if absent. Docker builds fetch dependencies,
  Whisper source and the Codex CLI. Codex login and provider requests use network
  connections. See [the architecture](docs/architecture.md) for destinations.
- The app has no built-in project telemetry or advertising. External dependencies
  and providers have their own behavior and terms.

## Sensitive data and persistence

| Location | Contents | Share publicly? |
| --- | --- | --- |
| Host media folder | Your sources, output videos and `.meta.json` statistics | Only after your own review |
| `app-data` volume | Job DB, extracted dialogue, OCR images, saved annotations, API key and settings | No |
| `codex-login` volume | Codex-managed account authentication | No |
| `model-cache` volume | Downloaded Whisper models | Check the model's license before redistributing |
| Exported release image | Application and dependencies; no mounted data or credentials | Yes, after review |

Metadata and logs can reveal filenames, absolute paths, dialogue and model
responses. Do not upload your `.env`, job database, screenshots of your real
library, metadata, or provider logs to issues without sanitizing them. Never
post `auth.json`, access/refresh tokens, or API keys. The app stores a GUI-entered
Claude key privately in the app-data volume; it is not encrypted at rest.

## Container boundaries

The application runs as UID 10001. Mount only the media directory it needs,
not your entire home directory. Outputs require write permission there. Do not
mount Docker's socket into the application container. Codex annotation executes
with a read-only sandbox setting, but this is not a substitute for container,
filesystem or account isolation. Keep dependencies and the Docker host patched.

## Supported versions and scope

Security work targets the latest release. MIT is the software license; third-
party components and example media retain their own licenses. Automated secret
scanning is a useful check, not a guarantee that a repository or image is safe.
