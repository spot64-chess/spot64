# JSON Schemas

Each file here is generated from Spot64's models. The document that describes a format names the command that writes its schema.

## Identifiers

Every schema of a versioned format has the `$id` `urn:spot64:<name>:<version>`: `<name>` is the file name without `.schema.json`, and `<version>` is the format version the schema describes. A schema that covers several versions, such as `lesson-pack.schema.json`, names the newest one.

- The `$id` names the schema and is not an address. To fetch a schema, use its file in this repository, at the release tag you need.
- When a format's version rises, the `$id` rises with it, so two different formats never share one.
- `events.schema.json` and `taxonomy.schema.json` describe records without a format version and have no `$id`.
