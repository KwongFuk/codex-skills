# Package Guide

This reference captures the package-style Codex setup notes provided by the user. Treat subscription details and pricing as user-supplied operational notes, not independently verified facts.

## Quick Start

1. Activate the package at `https://active.mol.us.ci`.
2. Register an account during activation and keep the username/password outside the repo.
3. Log in at `https://api.mol.us.ci`.
4. Open the left-side token management page and create a personal API key.
5. Use the API endpoint `https://api.mol.us.ci/v1` when configuring Codex.

## Hosted Model Notes

- User-supplied note: `1 USD == 500000 tokens`
- Available hosted models from the user note:
  - `gpt-5.1`
  - `gpt-5.1-codex`
  - `gpt-5.1-codex-mini`
  - `gpt-5.1-codex-max`
  - `gpt-5.2`
  - `gpt-5.2-codex`
  - `gpt-5.3-codex`
  - `gpt-5.4`

## Subscription Notes

- Day cards remain valid for 24 hours after redemption.
- Quotas refresh 24 hours after activation.
- Packages with the same nominal amount and period are considered the same group.
- Different package groups can be switched from the API-key backend without interrupting terminal usage.

## Codex Install

```bash
npm install -g @openai/codex@latest
```

## cc-switch Flow

If the user wants GUI-based switching instead of editing files manually:

1. Download `cc-switch` from `https://github.com/farion1231/cc-switch/releases/tag/v3.12.2`.
2. Choose the Codex product inside the app.
3. Add a custom configuration targeting `https://api.mol.us.ci/v1`.
4. Enable the configuration and restart the Codex client.

The skill does not depend on screenshots from the original note. Use the manual configuration below if the GUI flow is unclear.

## Manual Codex Configuration

### `config.toml`

Use the same content on Windows, macOS, and Linux. Only the file path changes.

```toml
model_provider = "custom"
model = "gpt-5.4"
model_reasoning_effort = "high"
disable_response_storage = true

[model_providers.custom]
name = "custom"
wire_api = "responses"
requires_openai_auth = true
base_url = "https://api.mol.us.ci/v1"
```

### `auth.json`

Never commit a real secret. Keep a placeholder in docs and store the live value locally only.

```json
{
  "OPENAI_API_KEY": "<your-sk-key>"
}
```

### File Paths

- Windows global config: `C:\\Users\\<username>\\.codex\\config.toml`
- Windows workspace override: `<workspace>\\.codex\\config.toml` and `<workspace>\\.codex\\auth.json`
- macOS/Linux global config: `~/.codex/config.toml` and `~/.codex/auth.json`

## Common Errors

- `401` after setup usually means `config.toml` or `auth.json` was not created, not replaced, or the client was not restarted.
- If requests still go to official OpenAI endpoints, the custom `base_url` was not loaded.
- If the key works in the browser but Codex still fails, re-open the IDE or desktop client so it reloads configuration files.

## Security Rule

- Do not write the account password or real `sk-...` key into any tracked file.
- If a key was pasted in a chat or note, rotate it and update the local `auth.json`.
