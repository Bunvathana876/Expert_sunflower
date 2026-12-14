# Developer setup

Follow the [README quick start](../../README.md#-quick-start) for Docker Compose or native development. Configure a persistent `JWT_SECRET`, an `ADMIN_PASSWORD` for seeding, and unique PostgreSQL and pgAdmin passwords. For native development, also configure the database URLs. The Docker Compose startup sequence runs migrations before the API.

Diagnosis uses selected symptoms, the knowledge base, and the rule engine. No local model, AI service, or special hardware is required. Catalog images can be uploaded; they are not analyzed automatically.

Agronomists and admins can use [admin commands](../ai/AI_ADMIN_COMMANDS.md) to manage catalog data with explicit confirmation.
