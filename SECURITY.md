# Security and privacy

## Supported scope

The 1.0.x bridge targets one previously paired and registered iPad and upstream 0.1.0 beta 6. The local macOS user, the selected Codex client and its installed services are trusted. A process running as the same user may be able to use underlying application services. This is not a sandbox or a user-authentication system.

## Before enabling control

- Use only a device and account you are entitled to operate. Pair devices yourself and match the codes on both screens. Never paste codes or account credentials into an issue or chat.
- Review the upstream application, the local modifications and permissions. Camera permission can include Mac cameras. The bridge uses the USB feed selected for the bound tablet and does not request microphone access.
- Keep the iPad in sight. Pause control from the menu bar if a page changes unexpectedly. Check the current screen before any new action.
- The service has no network listener. It uses stdio with the client and local Unix sockets with the application. The build step separately downloads the pinned public source. The MCP client receives requested images and message arguments and can have its own network and history settings.
- OCR and hover detection can be wrong. Avoid financial, account security, irreversible and other sensitive actions. A chat title alone is insufficient for disambiguating two people.

## Data lifetime

Device bindings, local application logs, code releases and restore snapshots remain outside the repository. Configuration snapshots can contain sensitive settings. Treat their entire directory as private. The pointer service does not write chat transcripts or screenshots to files. It keeps short-lived image references and draft confirmation data in process memory for at most 120 seconds per reference. It retains a short-lived reference to a verified built-in File Transfer selection, without message text.

A successful send result requires evidence of an outgoing bubble and cleared input. Do not infer delivery. Do not retry an ambiguous submission. The `authorized` flag records the caller's assertion of user intent. The client is responsible for obtaining that authorization. Lower-level tools can also affect the visible app.

## Report a problem privately

Use the repository's [security page](https://github.com/Irvingao/mac-ipad-control/security) if private reporting is available. Otherwise contact the maintainer privately through their [GitHub profile](https://github.com/Irvingao), or open a minimal issue requesting a private channel without disclosing details. Use generated data only. Omit screenshots, logs containing personal text, device names, addresses, account information, tokens and configuration backups.
