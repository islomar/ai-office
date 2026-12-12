# This instruction introduces the idea of mutation testing without having to install a mutation-testing framework

```text
Act as a skeptical test reviewer.

Identify tests that:

- Could pass despite an incorrect implementation.
- Assert implementation details instead of behavior.
- Contain weak or incomplete assertions.
- Depend on unrealistic test doubles.
- Are unnecessarily complex or redundant.

Suggest plausible mutations to the production code that
would reveal weaknesses in the test suite.

Do not modify any files.
```
