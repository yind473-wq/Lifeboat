# Security and trust model

Lifeboat treats imported archives, project source, handoff records and reports
as untrusted data. The browser does not execute imported code or upload files.
The CLI verifies archive content before optional execution. The MCP server is
local, read-only and logically scoped to a dedicated directory; it is not an
OS sandbox. Read MCP.md and SDK.md before integration.

Integrity is not authenticity. A malicious author can rewrite an archive and
its hashes. A passing offline execution profile does not prove an application
works, or that executing it is safe. Run untrusted code only on a disposable
isolated host; Docker shares the host kernel. Do not supply credentials.

The default secret exclusion is heuristic, not a secret scanner. Archives are
unencrypted. Review all outputs before sharing; keep your original project
and do not use the only copy for testing. Repacking can lose omission history.

## Reporting

Use the repository's private vulnerability reporting option if enabled.
Otherwise open an issue describing only the general class of problem and
request a private contact method. Do not post secrets, private source or
working exploits publicly. This is a volunteer preview project; no response
time or security certification is promised.

## RC scope

The RC tightens path validation and duplicate JSON key handling. Old
well-formed v1 bundles remain supported; ambiguous or unsafe older archives
may now be rejected. Unicode comparison can vary by platform/version, and
the format does not guarantee extraction on every filesystem.
