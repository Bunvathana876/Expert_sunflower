# Admin command permissions

The admin command widget is shown to agronomists and admins. Backend permissions remain authoritative: reading requires `disease:read`; creating, updating, and deleting records require the corresponding disease or symptom permission. Every proposed mutation requires explicit confirmation before execution, and the backend checks permissions again at execution.

Growers can use the symptom-based diagnosis wizard and view their history. Agronomists and admins can upload catalog images through the existing media routes. Images are not automatic diagnostic inputs.

See [Admin commands](AI_ADMIN_COMMANDS.md) for supported commands.
