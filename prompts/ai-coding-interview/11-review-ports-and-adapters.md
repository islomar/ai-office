```text
Review the current changes against the existing
ports-and-adapters architecture.

Verify that:

- Source-code dependencies point inward.
- The domain remains pure and infrastructure-independent.
- Ports express business needs, not technical mechanisms.
- Application code orchestrates behavior through ports.
- Concrete adapters implement infrastructure concerns.
- Dependencies are injected, not instantiated by use cases.
- Concrete wiring happens in the composition root.
- Tests can execute without external infrastructure.

Identify unnecessary abstractions as well as boundary
violations.

Reference concrete files and functions.
Prioritize findings by severity.

Do not modify any code.
```
