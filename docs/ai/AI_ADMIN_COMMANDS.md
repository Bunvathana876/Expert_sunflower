# Admin commands

The admin command widget is available to agronomists and admins. It uses keyword-based commands and the existing database; no model or AI service is required. Growers use the symptom-based diagnosis wizard instead.

Supported commands include `list diseases`, `list symptoms`, `search <term>`, `create disease <name> with pathogen <type>`, `update disease <name>`, `delete disease <name>`, and corresponding symptom commands. Enter `help` for the command list. Unsupported messages return that list.

Commands call `POST /api/v1/ai/admin/chat` for compatibility with existing clients. A create, update, or delete command returns a proposed action; it changes no data until the user explicitly confirms it using the widget or `POST /api/v1/ai/admin/actions/confirm`. Users can cancel with `POST /api/v1/ai/admin/actions/cancel`. Permissions are checked when proposing and executing an action. Deletions require `disease:delete` or `symptom:delete`.

`AI_ENABLED` remains an optional flag for these admin commands. It does not enable a model, image recognition, or a grower chatbot. Catalog images are stored as media and are not automatically diagnosed.
